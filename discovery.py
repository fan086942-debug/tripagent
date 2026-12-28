"""Bounded map queries for each new itinerary. No trip history or scoring inputs."""
from collections import Counter
from concurrent.futures import Future, CancelledError
from search_queue import queue
from http.client import HTTPException
import logging
import re
from threading import Lock
from time import monotonic
from urllib.error import HTTPError
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from urllib.parse import urlencode

import map_search
import amap_budget
import amap_service
import landmarks
from map_cache import hourly_cache, query_stages
from international import ALIASES, CITIES
from places import fetch_json
from scenic import distance
from site_rules import folded, non_visit

log = logging.getLogger(__name__)
_submit = queue.submit
_TERMS = {"自然":"公园","文化":"博物馆","摄影":"观景台","美食":"夜市"}
_EN = {"公园":"park","博物馆":"museum","观景台":"viewpoint","夜市":"night market","景区":"attraction",
       "雪山":"mountain","湖泊":"lake","草原":"grassland","冰川":"glacier","瀑布":"waterfall","峡谷":"canyon",
       "古镇":"historic","寺庙":"temple","风景区":"national park"}
_PLACES = re.compile(r"博物[馆館院]|美[术術][馆館]|纪念馆|紀念館|风景|風景|景区|景區|古城|古镇|古鎮|公[园園]|"
                     r"花[园園]|教堂|神社|王宫|皇宮|城堡|大桥|大橋|夜市|步行街|瀑布|国家公园|"
                     r"(?:湖|寺|塔|山|宫|宮|庙|廟|陵|海滩|古街|广场|廣場|峡谷|草原|植物园|植物園|"
                     r"桥|阁|楼|遗址|古迹|窟|碑|俑|庭园|园林|古道|堤|长城|湿地|古村|古寨|古塔|宗祠|"
                     r"艺圃|狮子林|沧浪亭|滇池|颐和园)$")


def _wiki_place(name, description=""):
    label = folded(name)
    if (non_visit(name) or re.search(r"列表|事故|事件|车站|地铁|拆除|行政区划|电影|电视剧|小说|歌曲|游戏|站$",label)):
        return False
    # A title may have a parenthesized geographic disambiguator. Permit
    # names with no category suffix only with independent place evidence.
    title = re.sub(r"\s*\([^()]*\)$","",label)
    return bool(_PLACES.search(title) or re.search(
        r"文化遗产|文物保护单位|历史建筑|旅游景点|名胜古迹|古典园林|自然保护区|考古遗址",folded(description or "")))


def rural(city):
    return city.get("level") in {"乡","镇","村","寨","乡镇","村庄","县"}


def local_radius(city):
    # Straight-line eligibility only. Search may reach farther for excursions.
    return 8 if rural(city) else 18


def sparse_note(city, count, days):
    if rural(city) and days > 1 and count < days*2:
        return f"{city['name']}可核实的游览地点较少，建议缩短停留或与邻近城市组合。"
    return ""


_cooldown_lock = Lock()
_wiki_resume = {}


def _wiki_json(host, params):
    with _cooldown_lock:
        if monotonic() < _wiki_resume.get(host, 0):
            raise TimeoutError("Wikipedia cooldown")
    try:
        return fetch_json(f"https://{host}.wikipedia.org/w/api.php?" + urlencode(params), timeout=3)
    except HTTPError as exc:
        if exc.code == 429:
            value = (exc.headers or {}).get("Retry-After", "")
            try:
                delay = int(value) if value.isdigit() else (
                    parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
            except (TypeError, ValueError, OverflowError):
                delay = 60
            with _cooldown_lock:
                _wiki_resume[host] = max(_wiki_resume.get(host, 0), monotonic() + max(15, delay))
        raise


@hourly_cache(128)
def encyclopedia(city_name, topics):
    # One query even with several interests. Search hits without coordinates are unusable.
    term = re.sub(r'[^\w· -]', '', city_name)
    params = dict(action="query", generator="search", gsrsearch=term+" ("+" OR ".join(topics)+")",
                  gsrlimit=40, gsrnamespace=0, prop="coordinates|description", coprimary="primary",format="json")
    data = _wiki_json("zh", params)
    hits = []
    for page in data.get("query",{}).get("pages",{}).values():
        name = page.get("title","")
        if not _wiki_place(name,page.get("description")):
            continue
        for point in page.get("coordinates",[])[:1]:
            if point.get("globe","earth")!="earth":
                continue
            lat,lon = point.get("lat"),point.get("lon")
            if not isinstance(lat,(int,float)) or not isinstance(lon,(int,float)) or not (-90<=lat<=90 and -180<=lon<=180):
                continue
            pid = str(page["pageid"])
            tag = "museum" if re.search("博物|美术|美術|纪念馆",name) else "attraction"
            hits.append(dict(name=name,id="wiki-"+pid,tag="tourism:"+tag,latitude=lat,longitude=lon,
                             source="维基百科 · 地区与主题",source_url="https://zh.wikipedia.org/?curid="+pid,
                             country_code="",province=""))
    return tuple(hits)


@hourly_cache(128)
def translated_sites(city_name, topics):
    """Resolve overseas landmarks through English titles and linked Chinese labels."""
    # Use English and local spellings in the same request, including when
    # the geocoder returned the endonym rather than our Chinese city name.
    canonical = ALIASES.get(city_name.casefold(), city_name)
    spellings = CITIES.get(canonical, ("",city_name))[1:]
    terms = [n for n in spellings if re.fullmatch(r"[\w .'-]+",n) and not re.search("[一-鿿]",n)]
    if not terms:
        return ()
    name = "(" + " OR ".join(terms) + ")"
    words = list(dict.fromkeys([_EN[t] for t in topics if t in _EN]+[
        "palace","cathedral","castle","opera house","historic centre","monument"]))
    params = dict(action="query",generator="search",gsrsearch=name+" ("+" OR ".join(words)+")",
                  gsrlimit=50,prop="coordinates|langlinks",lllang="zh",lllimit=50,format="json")
    data = _wiki_json("en", params)
    results = []
    for page in data.get("query",{}).get("pages",{}).values():
        title = page.get("title","")
        if not page.get("coordinates") or not page.get("langlinks"):
            continue
        label = page["langlinks"][0].get("*","")
        if not label or non_visit(label) or not (_wiki_place(label) or re.search(
                r"\b(museum|gardens?|park|palace|temple|cathedral|castle|tower|monument|gallery|basilica|bridge|opera house|historic cent(?:re|er))\b",title,re.I)):
            continue
        if re.search(r"station|hotel|stadium|airport|university|school|list of|metro|disaster",title,re.I):
            continue
        point = page["coordinates"][0]
        if point.get("globe","earth")!="earth":
            continue
        lat, lon = point.get("lat"), point.get("lon")
        if not isinstance(lat,(int,float)) or not isinstance(lon,(int,float)) or not (-90<=lat<=90 and -180<=lon<=180):
            continue
        pid = str(page["pageid"])
        tag = "museum" if "museum" in title.lower() else "attraction"
        results.append(dict(name=label,aliases=(title,),id="enwiki-"+pid,tag="tourism:"+tag,latitude=point["lat"],
                            longitude=point["lon"],source="Wikipedia · 中文别名",
                            source_url="https://en.wikipedia.org/?curid="+pid,country_code="",province=""))
    return results


def _queries(city, places, trip):
    origin = (city["latitude"],city["longitude"])
    local = city["country_code"] in {"CN","HK","MO","TW"}
    available = [(distance(city,vars(p)),p) for p in places if p.latitude is not None and p.theme!="美食"
                 and not any(word in p.name for word in trip.avoid)]
    few = len(available) < trip.days*2
    wide = few or trip.days>5
    radius = max(local_radius(city), 12 if not wide else (30 if trip.mobility=="自驾" else 20))
    # Select a second known point, preferring an explicitly requested stop.
    anchors = [(p.name in trip.must,km,p.id,p) for km,p in available if 2<=km<=radius]
    anchor = max(anchors,key=lambda item:item[:3])[-1] if anchors else None
    secondary = (anchor.latitude,anchor.longitude) if anchor else origin
    terms = list(dict.fromkeys(([trip.landscape] if trip.landscape else []) +
                               [_TERMS[t] for t in trip.themes if t in _TERMS])) or ["景区"]
    if few or len(terms)==1:
        terms.append("古镇" if rural(city) else "风景区" if "自然" in trip.themes else "景区")
    queries = []
    for i,term in enumerate(dict.fromkeys(terms)):
        center = secondary if i%2 else origin
        queries.append((center,term if local else _EN[term],radius if center==origin else min(10,radius)))
    if anchor and len(queries)==1:
        queries.append((secondary,queries[0][1],8))
    topics = terms + ["景区","博物馆","公园","古迹","文化遗产","宫殿","教堂","寺庙","名胜"]
    return queries[:5],tuple(dict.fromkeys(topics)),radius,wide


def _map_query(*args):
    with query_stages(), amap_budget.discovery_channel("base"):
        return map_search.discover(*args)


_INTEREST_TERMS = {
    "自然": ("湖泊", "山峰", "峡谷", "海岛", "瀑布", "湿地"),
    "文化": ("古城", "历史街区", "老街", "寺庙", "陵墓"),
    "美食": ("夜市", "老街", "美食街"),
    "摄影": ("山峰", "海岛", "峡谷", "历史街区"),
}


def _type_term(trip, places, queries):
    # Spend a single slot on a missing theme underrepresented in the base pool.
    names = [p.name for p in places]
    themes = Counter(getattr(p,"theme","") for p in places)
    terms = [term for theme in sorted(trip.themes,key=lambda t: themes[t])
             for term in _INTEREST_TERMS.get(theme, ())]
    if not terms:
        terms = ["古城","湖泊","老街"]
    covered = {word for _,word,_ in queries}
    missing = [term for term in terms if term not in covered and
               not any(term in name for name in names) and not any(x in term for x in trip.avoid)]
    evidence = " ".join(names)
    contextual = (("海岸|海滨|海滩|沙滩|渔港","海岛"),("登山|山脉|雪山|山顶","山峰"),
                  ("古镇|古街|古村","历史街区"),("石窟|佛塔|佛寺","寺庙"),
                  ("峡谷|溪流|瀑布","峡谷"),("古墓|陵园","陵墓"))
    return next((term for pattern,term in contextual if term in missing and re.search(pattern,evidence)),
                missing[0] if missing else "")


def _supplement(*args):
    with query_stages():
        return amap_service.supplemental(*args)


def _expansion(city, places, trip, queries, radius):
    mode = amap_budget.expansion_mode()
    if mode=="base" or not amap_service.mainland(city) or not amap_service.key():
        return []
    # Reserve room for the existing query plan plus food and lodging.
    slots = int(amap_budget.remaining()) - len(queries) - amap_budget.hospitality_reserve()
    if slots<=0:
        return []
    area = max(radius, 15 if rural(city) else 30)
    extra = [("grade","",area)]
    if mode in ("type","full"):
        term = _type_term(trip, places, queries)
        if term:
            extra.append(("type",term,radius))
    if mode=="full" and slots > len(extra):
        from e2_seeds import seed_names
        known = {folded(p.name) for p in places} | {folded(x) for x in trip.must}
        for name in seed_names(city):
            label = folded(name)
            if not label or label in known or any(folded(x) in label for x in trip.avoid):
                continue
            known.add(label)
            extra.append(("seed",name,area))
            if sum(c=="seed" for c,_,_ in extra)>=2:
                break
    return [(channel,_supplement,(dict(city),channel,term,km)) for channel,term,km in extra[:slots]]


def _source_states(source, state, evidence):
    """Keep unknown dispatches unknown when a task never returned its evidence."""
    if source != "map":
        return {"optional": {source: state}}
    if evidence.get("anchor_rejected"):
        return {"primary": {"map": "anchor_rejected"}}
    photon = next((key for key in ("keyword_busy","backoff","upstream_timeout","provider_error")
                   if evidence.get("photon_"+key)), None)
    if "photon_returned" in evidence:
        photon = "ok" if evidence["photon_returned"] else "empty"
    if evidence.get("amap_disabled") or evidence.get("amap_outside"):
        return {"primary": {"photon": photon or state}}
    if evidence.get("amap_scope_rejected"):
        amap = "scope_rejected"
    elif evidence.get("amap_failed"):
        amap = "failed"
    elif "amap_returned" in evidence:
        amap = "ok" if evidence["amap_returned"] else "empty"
    else:
        return {"primary": {"map": state}}
    return {"primary": {"amap": amap}, "optional": {"photon": photon} if photon else {}}


def search(city, places, trip, timeout=4.5):
    deadline = monotonic() + timeout
    queries,topics,radius,wide = _queries(city,places,trip)
    hints = landmarks.pending(city, places, trip)
    lead = landmarks.map_hint(hints)
    native = lead if city["country_code"]=="KR" else None
    if lead:
        radius = max(radius, 25)
        # Reuse a generic slot, never replace an explicit interest or add
        # a billable AMap call. The encyclopedia batch remains independent.
        if len(queries)>1 and queries[-1][1] in {"景区","风景区","attraction","national park"}:
            queries[-1] = ((city["latitude"],city["longitude"]),lead["term"],radius)
        else:
            lead = None
    jobs = [("map", _map_query, (dict(city),center,word,km,2)) for center,word,km in queries]
    jobs.extend(_expansion(city,places,trip,queries,radius))
    jobs.append(("wiki", encyclopedia, (city["name"],topics)))
    if city["country_code"] not in {"CN","HK","TW","MO"}:
        jobs.append(("wiki_en", translated_sites, (city["name"],topics)))
    if hints:
        jobs.append(("landmark", landmarks.resolve_cached, (hints,)))
    if native:
        jobs.append(("landmark_ko", landmarks.resolve_cached, ((native["term"],),"ko")))
    tasks = queue.dispatch([(fn,args) for _,fn,args in jobs], deadline)
    ledger = []
    events = Counter()
    results = {}
    # Preserve request order even if external response times vary.
    meta = dict(lookup_titles=len(hints), raw=0, radius_rejected=0, avoid_rejected=0, duplicate_ids=0,
                radius_km=radius,widened=wide,centers=len({q[0] for q in queries}),
                keywords=[q[1] for q in queries],tasks=ledger)
    meta["providers"] = {}
    if lead:
        meta["map_hint"] = lead
    meta["rejected"] = []
    for (source_type, _, args), task in zip(jobs, tasks):
        state = "provider_error"
        evidence = {}
        before = len(results)
        try:
            rows, state, evidence = task.result() if isinstance(task, Future) else task
            events.update(evidence)
            word = args[2] if source_type == "map" else None
            for row in rows:
                hint = native if source_type=="landmark_ko" else lead if lead and word==lead["term"] else None
                if hint:
                    if folded(row["name"]) not in (folded(hint["term"]), folded(hint["title"])):
                        continue
                    row = dict(row, name=hint["title"], aliases=(*row.get("aliases",()),hint["term"]))
                meta["raw"] += 1
                source = row.get("source","unknown")
                meta["providers"][source] = meta["providers"].get(source,0) + 1
                if distance(city,row) > (args[3] if source_type in ("grade","seed") else radius):
                    reason = "radius_rejected"
                elif any(s.casefold() in row["name"].casefold() for s in trip.avoid):
                    reason = "avoid_rejected"
                elif row["id"] in results:
                    reason = "duplicate_ids"
                    first = results[row["id"]]
                    aliases = (*first.get("aliases",()),row["name"],*row.get("aliases",()))
                    results[row["id"]] = dict(first,aliases=tuple(dict.fromkeys(aliases)))
                    if row.get("business"):
                        results[row["id"]]["business"] = row["business"] | first.get("business",{})
                else:
                    results[row["id"]] = row
                    continue
                meta[reason] += 1
                meta["rejected"].append([row["id"], source, reason])
        except CancelledError:
            state = "cancelled"
        except TimeoutError:
            state = "upstream_timeout"
        except (OSError,HTTPException,ValueError,KeyError,TypeError,AttributeError,IndexError,RuntimeError) as exc:
            state = "provider_error"
            log.info("Optional search failed source=%s cause=%s",source_type,type(exc).__name__)
        entry = dict(source=source_type,state=state,evidence=evidence,
                     added=len(results)-before,**_source_states(source_type,state,evidence))
        if source_type in ("grade","type","seed"):
            entry.update(radius_km=args[3], term=args[2])
        ledger.append(entry)
    meta["channels"] = dict(Counter(r.get("retrieval_channel","other") for r in results.values()))
    counts = Counter(t["state"] for t in ledger)
    meta.update(events=dict(events), outcomes=dict(counts), skipped=counts["rejected"],
                timed_out=counts["queue_timeout"] + counts["upstream_timeout"],
                errors=sum(n for k,n in counts.items() if k not in
                           {"rejected","queue_timeout","upstream_timeout","ok","empty"}))
    city["discovery"] = dict(meta,returned=len(results))
    return tuple(results.values())
