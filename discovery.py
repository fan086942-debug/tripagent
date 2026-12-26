"""Bounded map queries for each new itinerary. No trip history or scoring inputs."""
from concurrent.futures import ThreadPoolExecutor, wait
from http.client import HTTPException
import logging
import re
from threading import BoundedSemaphore, Lock
from time import monotonic
from urllib.error import HTTPError
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from urllib.parse import urlencode

import amap_budget
import map_search
import landmarks
from map_cache import hourly_cache
from international import ALIASES, CITIES
from places import fetch_json
from scenic import distance
from site_rules import folded, non_visit

log = logging.getLogger(__name__)
_workers = ThreadPoolExecutor(max_workers=5, thread_name_prefix="sights")
_capacity = BoundedSemaphore(12)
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


def _submit(fn,*args):
    if not _capacity.acquire(blocking=False):
        return None
    try:
        future = amap_budget.submit(_workers,fn,*args)
    except RuntimeError:
        _capacity.release()
        raise
    future.add_done_callback(lambda _: _capacity.release())
    return future


def search(city, places, trip, timeout=4.5):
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
    jobs = [(word,_submit(map_search.discover,dict(city),center,word,km,2)) for center,word,km in queries]
    jobs.append(("百科",_submit(encyclopedia,city["name"],topics)))
    if city["country_code"] not in {"CN","HK","TW","MO"}:
        jobs.append(("英文百科",_submit(translated_sites,city["name"],topics)))
    if hints:
        jobs.append(("地标核验", _submit(landmarks.resolve_cached, hints)))
    if native:
        jobs.append(("韩文地标", _submit(landmarks.resolve_cached,(native["term"],),"ko")))
    pending = [job for _,job in jobs if job]
    done,unfinished = wait(pending,timeout=timeout)
    for job in unfinished:
        job.cancel()
    results = {}
    # Preserve request order even if external response times vary.
    meta = dict(lookup_titles=len(hints), raw=0, radius_rejected=0, avoid_rejected=0, duplicate_ids=0,
                radius_km=radius,widened=wide,centers=len({q[0] for q in queries}),
                keywords=[q[1] for q in queries],timed_out=len(unfinished),
                skipped=len(jobs)-len(pending),errors=0)
    meta["providers"] = {}
    if lead:
        meta["map_hint"] = lead
    meta["rejected"] = []
    for word,job in jobs:
        if job not in done:
            continue
        try:
            for row in job.result():
                hint = native if word=="韩文地标" else lead if lead and word==lead["term"] else None
                if hint:
                    if folded(row["name"]) not in (folded(hint["term"]), folded(hint["title"])):
                        continue
                    row = dict(row, name=hint["title"], aliases=(*row.get("aliases",()),hint["term"]))
                meta["raw"] += 1
                source = row.get("source","unknown")
                meta["providers"][source] = meta["providers"].get(source,0) + 1
                if distance(city,row) > radius:
                    reason = "radius_rejected"
                elif any(s.casefold() in row["name"].casefold() for s in trip.avoid):
                    reason = "avoid_rejected"
                elif row["id"] in results:
                    reason = "duplicate_ids"
                    first = results[row["id"]]
                    aliases = (*first.get("aliases",()),row["name"],*row.get("aliases",()))
                    results[row["id"]] = dict(first,aliases=tuple(dict.fromkeys(aliases)))
                else:
                    results[row["id"]] = row
                    continue
                meta[reason] += 1
                meta["rejected"].append([row["id"], source, reason])
        except (OSError,HTTPException,ValueError,KeyError,TypeError,AttributeError) as exc:
            log.info("Optional search failed topic=%s cause=%s",word,type(exc).__name__)
            meta["errors"]+=1
    city["discovery"] = dict(meta,returned=len(results))
    return tuple(results.values())
