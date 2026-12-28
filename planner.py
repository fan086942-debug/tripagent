from datetime import timedelta
import amap_budget
import scoring, site_groups
import day_quality
from site_policy import Sites
from collections import Counter
from dataclasses import replace
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
import re
from conditions import enrich_hours, hours_for, travel_weather
from visit_time import daylight, preference
from photography import align, highlight, shot, subject
from mobility import local_leg
from evening import plan_evenings, night_only

from copy import deepcopy
from map_cache import capture_failures
from revision_intent import Clarification, preview_meal, validate_request
from places import Place, load_destination
from scenic import discover, choose_days, outing_item, distance as geographic_distance
from visits import local_pool, prepare, appeal, connections, transfer, focus, visit_focus, theme_weight, ordinary_park, landmark_weight
from discovery import rural, sparse_note
from dayplan import describe_day, remaining, short_walks
from stays import plan_stay
from meal_map import attach_meals


def visit_windows(visits, dates, trip):
    """Exclude impossible stops from the daily capacity estimate."""
    windows = {}
    for p in visits:
        if p.price and p.price[1]*trip.travelers > trip.budget-(trip.fare or 0):
            continue
        available = []
        for date in dates:
            hours = hours_for(p,date.weekday())
            if hours is None or any(max(a, 0)+p.minutes <= min(b,1140) for a,b in hours):
                available.append(date)
        if available:
            windows[p.id] = available
    return windows


def schedule(trip, progress, base=None, revision=None, *, arrival_minute=0, overnight_before_transfer=False, other_cities=()):
    with amap_budget.city(trip.destination), capture_failures() as failed:
        plan = _schedule(trip, progress, base, revision, arrival_minute, overnight_before_transfer, other_cities)
    # Edits reuse the original search. Do not clear its degraded status on replay.
    city = plan["city"]
    meta = city.get("discovery", {})
    if failed or (not base and "discovery" in city):
        counts = {key: meta.get(key, 0) for key in ("skipped", "timed_out", "errors")}
        sources = sorted(set(failed).union(city.get("retrieval", {}).get("failed_sources", [])))
        missing = set(city.get("retrieval", {}).get("missing", []))
        if any(counts.values()):
            missing.add("景点")
        for source in sources:
            group = source.split(".")[0]
            missing.add({"conditions":"开放时间或天气", "meal_map":"餐饮", "lodging_map":"住宿",
                         "amap":"地图", "map_search":"地点", "places":"地点",
                         "landmarks":"景点"}.get(group, "地点资料"))
        plan["city"] = {**city, "retrieval": dict(counts, failed_sources=sources,
                        missing=sorted(missing), complete=not missing)}
    return plan


def _schedule(trip, progress, base, revision, arrival_minute, overnight_before_transfer, other_cities):
    intent = {}
    if revision:
        intent = validate_request(revision.text, base, revision.day, revision.locks)
        if intent.get("pick"):
            return preview_meal(base, revision, intent)
    progress("正在查找目的地与周边地点")
    if base:
        city = base["city"]
        places = [Place(**row) for row in base["catalog"]]
        weather = {d["date"]:d.get("weather",{}) for d in base["days"]}
    else:
        city, places = load_destination(trip.destination, trip.days * (3 if trip.pace == "充实" else 2))
        with ThreadPoolExecutor(max_workers=2) as workers:
            forecast = amap_budget.submit(workers, travel_weather,dict(city),trip)
            progress("正在按旅行偏好搜索地图景点")
            places = local_pool(city,places,trip)
            progress("正在查找省内和周边景点，核对往返车程")
            places = tuple(places) + discover(city, places, trip)
            hours = amap_budget.submit(workers, enrich_hours,dict(city),places)
            progress("正在比较代表景点、近期关注度和游览时长")
            places = prepare(city, places, trip)
            progress("正在核对景点开放时段与目的地天气")
            notes = {p.id:p for p in hours.result() if p.hours_url}
            places = tuple(replace(p,opening_note=notes[p.id].opening_note,hours_url=notes[p.id].hours_url)
                           if p.id in notes else p for p in places)
            weather = forecast.result()
    suns = {}
    for offset in range(trip.days):
        when = trip.start + timedelta(days=offset)
        suns[when] = daylight(city,when) | weather.get(str(when),{})
    if other_cities and city.get("excursions"):
        # Do not spend a day driving to another planned stop and back again.
        city["excursions"] = [
            option for option in city["excursions"]
            if option["place"]["name"] in trip.must or all(
                geographic_distance(city, option["place"]) <= geographic_distance(other, option["place"])
                for other in other_cities)
        ]
    outings = choose_days(city, trip, base, revision)
    if revision:
        target_day = base["days"][revision.day-1]
        if intent["later"]:
            if target_day["items"][0]["key"] in revision.locks:
                raise ValueError("首站已锁定，无法延后出发，已保留原行程。")
            if target_day.get("outing"):
                outings[revision.day] = target_day["outing"]
        if intent["less_walk"] and not target_day["walk"]:
            raise ValueError("没有可进一步缩短的已知段间步行，已保留原行程。")
    if not base and not trip.must:
        for index in list(outings):
            when = trip.start+timedelta(days=index-1)
            rain = suns[when].get("rain")
            departing = index==trip.days and trip.departure not in ("待定","当地出发")
            if not departing and (rain is None or rain<65):
                continue
            candidates = [(abs(j-index),j) for j,sun in enumerate(suns.values(),1)
                          if j not in outings and j<trip.days and (departing or sun.get("rain",100)<45)
                          and not ({j-1,j+1} & (set(outings)-{index}))]
            if candidates:
                outings[min(candidates)[1]] = outings.pop(index)
            elif departing:
                outings.pop(index)
    if arrival_minute and 1 in outings:
        first = outings.pop(1)
        free = next((n for n in range(2, trip.days+1) if n not in outings), None)
        if free and not base:
            outings[free] = first
        elif first["place"]["name"] in trip.must:
            raise ValueError("抵达日没有整天用于必去的周边游，请为该城市增加一天。")
    # Check after weather and arrival adjustments so a move cannot land on a closure.
    for index, option in list(outings.items()):
        if not option["place"].get("opening_note") or (base and index != revision.day):
            continue
        point = Place(**option["place"])
        def fits_outing(n):
            hours = hours_for(point, (trip.start+timedelta(days=n-1)).weekday())
            item = outing_item(n, option, trip.pace=="慢游")
            return hours is None or any(a<=item["start"] and item["end"]<=b for a,b in hours)
        if fits_outing(index):
            continue
        free = next((n for n in range(1,trip.days+1) if not base and n not in outings
                     and not (arrival_minute and n==1)
                     and not (n==trip.days and trip.departure not in ("待定","当地出发"))
                     and fits_outing(n)),None)
        if free:
            outings[free] = outings.pop(index)
        elif point.name in trip.must or base:
            raise ValueError(f"周边游「{point.name}」与已知开放时段冲突，请核对出游日期。")
        else:
            del outings[index]
    progress("正在筛选地点")
    pool = [p for p in places if p.id.startswith("meal-") or
            not any(x.casefold() in p.name.casefold() for x in trip.avoid)]
    required = set()
    for name in trip.must:
        if any(o["place"]["name"] == name for o in outings.values()):
            continue
        match = next((p for p in pool if name.casefold() == p.name.casefold()), None)
        if not match:
            raise ValueError(f"候选地点中找不到「{name}」，请核对全名、避开项或移除必去要求。")
        if match.id.startswith("idea-"):
            raise ValueError(f"「{name}」尚未核实位置，请补充具体地点全名或所在地区。")
        required.add(match.id)
    # Unverified template activities must not crowd out a real visit or force a transfer.
    if not base and (city.get("template") or city.get("guide") or sum(p.latitude is not None and p.theme!="美食" for p in pool)>=trip.days*2):
        pool = [p for p in pool if not p.id.startswith("idea-") or p.id in required]
    site_relations = {}
    if scoring.enabled() and city.get("country_code"):
        nearby = [Place(**e["place"]) for e in city.get("excursions", [])]
        site_relations = site_groups.build(city, [*pool, *nearby])
    sites = Sites(site_relations)
    if site_relations:
        city = {**city, "site_relations":site_relations}
        occupied = set(required)
        for index, option in sorted(outings.items(), key=lambda kv: kv[1]["place"]["name"] not in trip.must):
            point = option["place"]
            pid = point["id"]
            if not base and point["name"] not in trip.must and (pid in sites.folded or pid in sites.conflicts(occupied)):
                outings.pop(index)
            else:
                occupied.add(pid)
        sites.check(occupied, trip.days==1)
    lookup = {p.id: p for p in pool}
    c1 = scoring.enabled() and bool(city.get("country_code"))
    matches = {p.id: visit_focus(p) if c1 else focus(p.name, p.category, p.theme) for p in pool}
    record = c1 or scoring.mode()=="shadow"
    weights = scoring.weights()
    scores = {p.id: appeal(p,city)+theme_weight(p,trip) for p in pool if not c1 or p.theme=="美食"}
    interests = set(trip.themes) & {"自然","文化"}
    roads = connections(city,pool,trip)
    legs = {}
    fixed = {}
    previous = {}
    if revision:
        movable = set(intent.get("keys", []))
        if intent.get("fixed_meal"):
            movable.add(intent["fixed_meal"])
        for day in base["days"]:
            for item in day["items"]:
                key = item["key"]
                previous[key] = item
                if (day["day"] != revision.day or key in revision.locks or
                        (not intent["later"] and (key not in movable or item["place"]["id"] in required))):
                    fixed[key] = item
        if len(fixed) == len(previous):
            raise Clarification("该时段全部锁定或属于必去地点。要调整其他时段吗？")
    progress("正在安排每天的路线")
    rich = bool(city.get("country_code"))
    if c1 and not base:
        # Remove generic exercise facilities only when a real alternative exists.
        leisure = {p.id for p in pool if p.id not in required and p.theme!="美食"
                   and re.search("(?:健身|社区|街心|口袋|体育)公园$",p.name)}
        if leisure and any(p.id not in leisure and p.latitude is not None and p.theme!="美食" for p in pool):
            pool = [p for p in pool if p.id not in leisure]
    night_ids = {p.id for p in pool if night_only(p)}
    night_must = required & night_ids
    required -= night_must
    visits = [p for p in pool if p.theme != "美食" and not p.id.startswith("flex-") and p.id not in night_ids]
    meals = [p for p in pool if p.theme == "美食" and p.id not in night_ids]
    pinned = required | night_must | {item["place"]["id"] for item in fixed.values()} | {o["place"]["id"] for o in outings.values()}
    if site_relations:
        sites.check(pinned)
        visits = [p for p in visits if p.id not in sites.folded or p.id in pinned or p.id==intent.get("target_id") or intent.get("later")]
    local_dates = [date for index,date in enumerate(suns,1) if index not in outings]
    windows = visit_windows(visits,local_dates,trip)
    real = len(windows)
    local_days = max(1,trip.days-len(outings))
    slots = {"慢游":2,"适中":3,"充实":4}[trip.pace] if rich else (3 if trip.pace=="充实" else 2)
    base_slots = min(slots, max(1, real//local_days))
    extra = max(0, real-base_slots*local_days)
    if sum(p.id in required for p in visits) > local_days*slots or sum(p.id in required for p in meals) > local_days:
        raise ValueError("必去地点超过可安排的游览时段，请增加天数或提高旅行节奏。")
    reserved = {item["place"]["id"] for item in fixed.values()}
    for pid in required:
        if all(hours_for(lookup[pid],(trip.start + timedelta(days=i)).weekday()) == () for i in range(trip.days)):
            raise ValueError(f"必去地点「{lookup[pid].name}」在出行期间闭馆。")

    def experience(p):
        if c1 and rural(city) and p.name.endswith("桥"):
            return "桥梁"
        if c1 and re.search("博物馆|博物館|博物院|museum",p.name,re.I):
            return "展馆"
        for label,pattern in (("历史纪念","纪念馆|故居|旧址"),("展馆","博物|图书馆|展馆|美术馆|艺术馆|科技馆|展覽|博物館"),
                              ("宗教建筑","寺|教堂|神社"),("山水","山公园|湿地|森林|风景区|湖畔"),
                              ("园林","公园|花园|公園|植物园"),
                              ("街区","古镇|老街|步行街|古城|巴扎|民街"),("广场","广场|廣場")):
            if re.search(pattern,p.name+p.category):
                return label
        return p.category if p.category not in ("景点","城市地标","文化","自然") else p.id
    groups = {p.id:experience(p) for p in visits}
    parks = {p.id for p in visits if ordinary_park(p)}
    landmarks = {p.id:landmark_weight(p,city) for p in visits} if rich else {}
    major = {pid for pid,weight in landmarks.items() if weight>=30}
    long_stops = {p.id for p in visits if p.id in major and p.minutes>=135 and
                  (trip.days>1 or not interests or matches[p.id][0] in interests)}

    photos = {p.id:subject(p.name,p.category,p.indoor) for p in visits} if "摄影" in trip.themes else {}

    @lru_cache(maxsize=16384)
    def timing(pid,date,start):
        p = lookup[pid]
        bonus,advice = preference(p,start,start+p.minutes,suns[date])
        profile = photos.get(pid)
        if profile:
            pick = shot(profile,start,start+p.minutes,suns[date])
            bonus += pick["score"]-profile[0] if pick else -35
        return bonus,advice

    profiles = {}
    themes = (intent["theme"],) if intent.get("theme") else trip.themes
    if record:
        parts_count = Counter(r["root"] for r in site_relations.values()
                              if r["role"] in ("child", "independent") and not r["parent_missing"])
        for p in pool:
            if p.theme == "美食":
                continue
            role = site_relations.get(p.id, {}).get("role")
            profile = scoring.profile(p,city,landmarks.get(p.id,0),role,p.id in parks,weights,has_parts=parts_count[p.id]>=2)
            profiles[p.id] = profile
            if c1:
                # Non-daytime suggestions use only static evidence, centered at neutral.
                scores[p.id] = sum(s["contribution"] for s in profile.values()) - (
                    weights["prominence"] + weights["quality"])/2

    @lru_cache(maxsize=8192)
    def slot_score(pid,date,start):
        place = lookup[pid]
        parts, advice = scoring.slot(place, themes, matches[pid], photos.get(pid),
                                     start, suns[date], hours_for(place,date.weekday()), weights)
        return profiles[pid] | parts, advice

    def try_day(states, d, date, times, lunch_slot, rest=None):
        """Build a whole day transactionally; failed attempts consume no places or money."""
        for slot, target in enumerate(times):
            key = f"{d+1}-{slot}"
            locked = fixed.get(key)
            if locked:
                candidates = [lookup[locked["place"]["id"]]]
            elif intent.get("later"):
                candidates = [lookup[previous[key]["place"]["id"]]]
            elif slot == lunch_slot:
                if intent.get("fixed_meal"):
                    candidates = [m for m in meals if not m.id.startswith("meal-") and
                                  m.name != previous[key]["place"]["name"]]
                else:
                    candidates = meals
            elif intent.get("target_id"):
                candidates = [p for p in visits if p.id==intent["target_id"]]
            elif slot == 0 and rest:
                candidates = [rest]
            else:
                candidates = visits
            expanded = []
            next_fixed = next((fixed[f"{d+1}-{n}"]["place"]["id"] for n in range(slot+1,len(times))
                               if f"{d+1}-{n}" in fixed), None)
            rejected = set()
            for score, route, used, low, high, walked in states:
                last = route[-1] if slot else None
                today = route[-slot:] if slot else []
                prior = [groups[it["place"]["id"]] for it in today if it["place"]["id"] in groups]
                covered = {matches[it["place"]["id"]][0] for it in today if it["place"]["id"] in groups}
                recent = Counter(groups[it["place"]["id"]] for it in route[-slot-10:len(route)-slot]
                                 if it["place"]["id"] in groups)
                seen_interests = {matches[pid][0] for pid in used if pid in groups} if interests else set()
                generic_lunch = False
                siblings = []
                blocked = sites.conflicts(used | pinned, [it["place"]["id"] for it in today]) if site_relations else ()
                if site_relations and not locked:
                    # Reserve later fixed stops on the same day before expanding this slot.
                    for k,row in fixed.items():
                        if k.startswith(f"{d+1}-") and k != key:
                            blocked.update(sites.conflicts((), [row["place"]["id"]]))
                for p in candidates:
                    if p.id in used or date.weekday() in p.closed:
                        continue
                    if not locked:
                        if p.id in blocked and (p.id not in pinned or any(
                                sites.root(it["place"]["id"])==sites.root(p.id) for it in today)):
                            continue
                        if p.id in reserved or (slot!=lunch_slot and (
                                (intent.get("indoor") and not p.indoor) or (intent.get("outdoor") and p.indoor))):
                            continue
                        if (key in previous and previous[key]["place"]["id"] == p.id and slot!=lunch_slot
                                and not (intent["later"] or intent["less_walk"])):
                            continue
                        if (p.theme == "美食") != (slot == lunch_slot):
                            continue
                    # Equivalent lunch placeholders must not consume the entire beam.
                    if not locked and p.id.startswith("meal-"):
                        if generic_lunch:
                            continue
                        generic_lunch = True
                    origin = lookup[last["place"]["id"]] if last else None
                    if origin and origin.id.startswith("meal-"):
                        origin = lookup[route[-2]["place"]["id"]]
                    leg = None
                    if origin:
                        pair = origin.id,p.id
                        if pair not in legs:
                            road = transfer(origin, p, roads)
                            selected = local_leg(road, trip)
                            # For auto mode, compare a direct ride before discarding
                            # a stop just because the estimated bus leg exceeds an hour.
                            if (trip.mobility=="智能推荐" and selected["mode"]=="地铁 / 公交待查"
                                    and selected["minutes"]>65 and road["minutes"]<=65
                                    and (p.id in major or origin.id in major)):
                                selected = local_leg(road, trip.model_copy(update={"mobility":"打车"}))
                            legs[pair] = selected
                        leg = legs[pair]
                    if leg and p.id.startswith("meal-") and (origin.latitude is not None or origin.id.startswith("flex-")):
                        leg = {"mode": "附近午餐", "minutes": 15, "distance": None, "walk_km": 0,
                               "price": None, "source": "预留步行至附近餐馆的时间，下一段按午餐前的景点估算。", "estimated": False}
                    distance = (walked if last else 0) + (leg["walk_km"] if leg else 0)
                    if intent.get("less_walk") and d+1 == revision.day and round(distance,2) >= target_day["walk"]:
                        rejected.add("没有更短的段间步行路线")
                        continue
                    if trip.walk_limit is not None and distance > trip.walk_limit:
                        rejected.add("步行上限过低")
                        continue
                    earliest = max(p.opening[0] if p.opening else 0, last["end"] + leg["minutes"] if last else 0)
                    if not d and not slot and arrival_minute:
                        earliest = max(earliest, arrival_minute)
                    buffer = 10 if rich and slot and slot!=lunch_slot else 0
                    preferred = target
                    if rich and slot == 0 and p.category in ("观景台","自然","公园","花园"):
                        preferred -= 25
                    if rich and slot == 0 and p.indoor:
                        preferred = max(555, preferred)
                    if rich and not slot and not p.indoor and suns[date]["sunrise"]:
                        preferred = max(preferred,suns[date]["sunrise"]-10)
                    if rich and slot>lunch_slot and "日落" in p.name and suns[date]["sunset"]:
                        preferred = max(preferred,suns[date]["sunset"]-p.minutes+5)
                    hours = hours_for(p,date.weekday())
                    if not locked and p.id in photos and (slot==0 or slot==len(times)-1):
                        if slot:
                            preferred = max(preferred,earliest+buffer)
                        preferred = align(photos[p.id],preferred,p.minutes,suns[date],slot==0,hours,trip.pace)
                    if intent.get("later"):
                        preferred = target + (60 if slot==0 else 0)
                    start = locked["start"] if locked else 5*((max(preferred, earliest+buffer)+4)//5)
                    if hours is not None:
                        fits = [max(start,a) for a,b in hours if max(start,a)+p.minutes<=b and (not locked or start>=a)]
                        if not fits:
                            rejected.add("闭馆或开放时间不足")
                            continue
                        start = min(fits)
                    end = start + p.minutes
                    if revision and d+1==revision.day and not intent["later"] and end+20>target_day["dinner"]["start"]:
                        rejected.add("晚餐时间冲突")
                        continue
                    if start < earliest or end > 1140 or (rich and slot==lunch_slot and start>825):
                        rejected.add("开放时间或交通衔接冲突")
                        continue
                    costs = [p.price, leg["price"] if leg else None]
                    new_low = low + trip.travelers * sum(c[0] for c in costs if c)
                    new_high = high + trip.travelers * sum(c[1] for c in costs if c)
                    if new_high > trip.budget - (trip.fare or 0):
                        rejected.add("全团预算不足")
                        continue
                    parts = None
                    if record and p.id in groups:
                        static, advice = slot_score(p.id,date,start)
                        detour = None
                        if origin and next_fixed:
                            matrix = (roads.get((origin.id,p.id)), roads.get((p.id,next_fixed)),
                                      roads.get((origin.id,next_fixed)))
                            if all(matrix):
                                detour = max(0,matrix[0]+matrix[1]-matrix[2])
                        group = groups[p.id]
                        tag = matches[p.id][0]
                        parts = dict(static, route=scoring.route_signal(leg,detour,weights),
                                     diversity=scoring.diversity_signal(group,prior,recent[group],
                                                                         len(themes)==1 and tag in themes,weights,
                                                                         tag in covered and bool(interests-covered)))
                        if tag in themes:
                            parts["interest"] = scoring.contextual_interest(
                                parts["interest"], tag not in seen_interests and tag not in covered,
                                tag in covered and len(interests)>1 and group in prior, weights)
                    use_score = c1 and parts is not None
                    if use_score:
                        # All-neutral evidence contributes zero. This keeps optional
                        # stops comparable as each dimension is disabled in replay.
                        value = sum(s["contribution"] for s in parts.values()) - sum(weights.values())/2
                        # Prioritize one verified local landmark before a route fills
                        # with nearby minor venues. This scales with the active weight.
                        if (parts["prominence"]["raw"]["matched_title"] and not any(
                                it.get("score_detail",{}).get("prominence",{}).get("raw",{}).get("matched_title")
                                for it in today)):
                            extra_prominence = weights["prominence"] * .55
                            signal = parts["prominence"]
                            parts["prominence"] = dict(signal, raw=dict(signal["raw"],first_daily_bonus=extra_prominence))
                            value += extra_prominence
                        repeats = prior.count(group)
                    else:
                        value = 1000 * (p.id in required) + 12 * (p.theme=="美食" and "美食" in trip.themes)
                        value += scores[p.id]
                        # When choices are scarce, visit a closing site before one
                        # that can still be scheduled on a later day.
                        if not base and real <= local_days*2 and p.id in windows and date != local_dates[-1]:
                            if windows[p.id][-1] == date:
                                value += 100
                        tag,_,why = matches.get(p.id,("",0,""))
                        if rich and p.id in groups:
                            value += landmarks[p.id]
                            if p.id in major and not (major & used) and (trip.days>1 or not interests or tag in interests):
                                value += 26
                            if p.id in long_stops:
                                # A half-day visit replaces a second typical short stop.
                                value += min(38, (p.minutes-90)*.5)
                            if p.id in parks:
                                value -= 22 * sum(it["place"]["id"] in parks for it in today)
                        if rich and tag in interests and tag not in seen_interests:
                            value += 50 if p.id not in parks else 24
                        if tag in interests and (not rich or p.id not in parks):
                            value += 12 if len(interests)==1 else 0
                            if tag not in covered:
                                value += 40 if len(interests)>1 else 20
                        advice = ""
                        if rich and p.id in groups:
                            bonus,advice = timing(p.id,date,start)
                            if "美食" in trip.themes and re.search("民街|巴扎|小吃街|美食街",p.name):
                                bonus += 16 if start>=900 else 5
                            repeats = prior.count(groups[p.id])
                            value += bonus - repeats*26
                            if interests and groups[p.id] in ("宗教建筑","历史纪念","展馆","园林","街区"):
                                value -= 17 * recent[groups[p.id]]
                            if suns[date].get("rain",0)>=65:
                                value += 9 if p.indoor else -7
                    if rich and p.id in groups:
                        if not base and p.id not in required:
                            if groups[p.id] in ("宗教建筑","历史纪念") and repeats:
                                continue
                            if repeats>=2 or (repeats and len(prior)>=2 and tag not in interests):
                                continue
                            if len(prior)>=2:
                                if p.id in parks and "自然" in covered and landmarks[p.id]==0:
                                    continue
                                # Optional stops must earn the extra travel and time.
                                spent = end-today[0]["start"]
                                if (spent > (495 if trip.pace=="充实" else 465)
                                    or leg["minutes"]>50 or (value if use_score else value-leg["minutes"]*.25) < (9 if len(prior)==3 else 3)):
                                    continue
                            if prior and leg["minutes"]>65:
                                continue
                            if len(prior)>=1 and slot<lunch_slot and p.minutes>=85:
                                continue
                    if use_score:
                        reason = scoring.explain(parts)
                        # A long visit occupies up to two 90-minute slots.
                        # Compare equal time budgets, without adding a landmark bonus.
                        if p.minutes >= 135:
                            value *= min(2, p.minutes/90)
                        # Feasibility priorities are separate from recommendation evidence.
                        if p.id in required:
                            value += 1000
                            reason = "你指定的必去地点"
                        if not base and real <= local_days*2 and p.id in windows and date != local_dates[-1]:
                            if windows[p.id][-1] == date:
                                value += 100
                        if intent.get("less_walk"):
                            value -= distance * 60
                    else:
                        if rich and slot==0 and p.latitude is not None:
                            value -= min(12, geographic_distance(city,vars(p))*.8)
                        if rich and slot>1 and p.indoor and end>1020:
                            value -= 22
                        if rich and slot>=2 and p.category in ("观景台","广场","古城","步行街"):
                            value += 6
                        if rich and leg:
                            value -= leg["minutes"]*.21
                            if origin.latitude is not None and p.latitude is not None:
                                # Travel time already carries the main detour cost.
                                value -= min(14,geographic_distance(vars(origin),vars(p))*1.4)
                            if slot == lunch_slot:
                                value -= max(0, start-earliest-20)*.12
                        if rich and "日落" in p.name and start<930:
                            value -= 25
                        if intent.get("theme"):
                            value += 55 * ((tag or p.theme)==intent["theme"])
                        if slot > 1 and route[-slot]["place"]["category"] == p.category:
                            value -= 8
                        if p.theme in ("摄影","美食") and p.theme in trip.themes and not any(entry["place"]["theme"] == p.theme for entry in route):
                            value += 10
                        if leg and not rich:
                            value -= leg["minutes"] / 8
                        value -= distance * (60 if intent.get("less_walk") else 4 if trip.pace == "慢游" else .4)
                        value -= new_high / trip.budget
                        reason = "结合相邻地点与可用时段安排"
                        if p.id in required:
                            reason = "你指定的必去地点"
                        elif photos.get(p.id):
                            reason = "摄影偏好 · 结合取景题材与可用光线安排"
                        elif p.id in major:
                            reason = "当地代表景点 · 已结合游览时长和沿途交通安排"
                        elif tag in interests:
                            reason = f"{tag}偏好 · {why}"
                        elif p.theme in ("摄影","美食") and p.theme in trip.themes:
                            reason = f"符合你的{p.theme}偏好"
                    item = {"key": key, "period": "morning" if slot < lunch_slot else "lunch" if slot == lunch_slot else "afternoon",
                            "start": start, "end": end, "place": p.snapshot(), "leg": leg,
                            "reason": locked["reason"] if locked else reason}
                    if parts and not locked:
                        if use_score:
                            item["selection_value"] = round(value,4)
                        item["score_detail"] = parts
                        siblings.append((value, item))
                    if advice:
                        item["timing"] = advice
                    if locked and d+1 != revision.day:
                        item = locked
                    elif p.id.startswith("flex-"):
                        item["flexible"] = True
                    expanded.append((score + value, route + [item], used | {p.id}, new_low, new_high, distance))
                if siblings:
                    top = sorted(siblings, key=lambda entry:-entry[0])[:3]
                    for _, item in siblings:
                        item["score_alternatives"] = [
                            dict(id=other["place"]["id"], value=round(value,3))
                            for value,other in top if other is not item][:2]
            if not expanded:
                return [], "、".join(sorted(rejected)) or "可选地点不足"
            expanded.sort(key=lambda state: -state[0])
            if rich and slot!=lunch_slot and len(expanded)>32:
                # Keep distinct end points so one isolated top pick cannot use
                # every beam slot and erase all reachable next stops.
                distinct, overflow, seen = [], [], set()
                for state in expanded:
                    pid = state[1][-1]["place"]["id"]
                    if pid in seen or len(distinct)>=16:
                        overflow.append(state)
                    else:
                        distinct.append(state)
                        seen.add(pid)
                states = sorted(distinct+overflow[:32-len(distinct)],key=lambda state:-state[0])
            else:
                states = expanded[:32]
        if c1 and not base and not revision:
            states = day_quality.rank(states,len(times),groups,weights,trip.pace,themes)
        return states, ""

    adjustments = {}
    local_index = 0
    # Bounded beam search retains alternatives when a cheaper route or a later opening is needed.
    states = [(0, [], set(), 0, 0, 0.0)]
    for d in range(trip.days):
        date = trip.start + timedelta(days=d)
        if d+1 in outings:
            item = outing_item(d+1, outings[d+1], trip.pace == "慢游")
            if intent.get("later") and d+1 == revision.day:
                shift = target_day["items"][0]["start"] + 60 - item["start"]
                item["start"] += shift
                item["end"] += shift
                hours = hours_for(Place(**item["place"]),date.weekday())
                if hours is not None and not any(a<=item["start"] and item["end"]<=b for a,b in hours):
                    raise ValueError("延后出发将超出开放时段，已保留原行程。")
            states = [(score, route+[item], used, low, high, 0.0)
                      for score, route, used, low, high, walked in states]
            progress(f"已安排第 {d+1} 天周边游")
            continue
        count = base_slots + int(local_index < extra and base_slots < slots)
        local_index += 1
        first = {"慢游":585,"适中":540,"充实":495}[trip.pace]
        if base and not base["days"][d].get("outing"):
            original = base["days"][d]["items"]
            times = [it["start"] for it in original]
            lunch_slot = next(i for i,it in enumerate(original) if it["period"]=="lunch")
            attempts = [(times, lunch_slot)]
        else:
            # Two morning visits can push lunch beyond its window. Move the
            # second one after lunch before giving up any optional visits.
            attempts = []
            if count == 4:
                attempts.append(([first,600,725,810,915], 2))
            for n in range(count, 0, -1):
                attempts.append(([first,705,800,890,980][:n+1], 1))
        reasons = set()
        best_day = None
        for attempt, (times, lunch_slot) in enumerate(attempts):
            result, reason = try_day(states, d, date, times, lunch_slot)
            if result:
                # Compare the extra visits against a two-stop day. A feasible
                # full day can still lose to a shorter route with better stops.
                n = len(times)-1
                if n==1 and best_day:
                    result = [s for s in result if s[1][-2]["place"]["id"] in long_stops]
                    if not result:
                        break
                cost = max(0,n-2)*(5 if trip.pace=="充实" else 10)
                if c1:
                    # After the two core visits, require enough value to
                    # justify the time a third/fourth stop takes away.
                    cost = max(0,n-2)*(10 if trip.pace=="充实" else 14)
                quality = result[0][0]-cost
                if not best_day or quality>=best_day[0]:
                    best_day = quality,result,n,attempt
                if not rich or base or n==1 or (n==2 and not long_stops):
                    break
                continue
            reasons.add(reason)
            if not attempt and not revision:
                progress(f"正在重新组合第 {d+1} 天的景点与午餐")
        if best_day:
            _,result,n,attempt = best_day
            if n==1 and result[0][1][-2]["place"]["id"] in long_stops:
                adjustments[d+1] = "今天集中游览一处代表景点，留足往返和参观时间。"
            elif attempt:
                adjustments[d+1] = ("第二站安排在午餐后，留足用餐与转场时间。" if n==count
                                    else f"今天精选 {n} 站，留出休息和转场时间。")
            elif not base and count < slots:
                adjustments[d+1] = "根据可用景点分配游览时间，留出自由活动。"
        if not result and not revision:
            # A late-opening attraction can still be visited after lunch.
            rest = Place(f"flex-{d+1}", f"第 {d+1} 天自由活动", "自由活动", "休闲", False,
                         None, None, 20 if not d and arrival_minute else 90, None, (), None, "自主安排", None, None)
            lookup[rest.id] = rest
            scores[rest.id] = 0
            for n in range(min(3,count), -1, -1):
                result, reason = try_day(states,d,date,[570,705,800,890,980][:n+2],1,rest)
                if result:
                    places = (*places, rest)
                    adjustments[d+1] = ("上午留作自由活动，午餐后再出发。" if n else
                                        "当天没有合适的新增景点，预留自由活动和用餐时间。")
                    break
                reasons.add(reason)
        if not result:
            reason = "、".join(sorted(reasons))
            if revision:
                raise ValueError(f"第 {d+1} 天无法完成这次调整（{reason}），已保留原行程。")
            raise ValueError(f"第 {d+1} 天没有可行安排（{reason}）。")
        states = result
        progress(f"已安排第 {d+1} 天")
    progress("正在核对时间与预算")
    for _, route, used, low, high, _ in states:
        if required <= used:
            break
    else:
        missing = "、".join(sorted(lookup[pid].name for pid in required - states[0][2]))
        raise ValueError(f"已尝试重新排程，仍无法在出行条件内安排必去地点「{missing}」。")
    if not outings and not any(
        item["period"] != "lunch" and not item.get("flexible")
        and not item["place"]["id"].startswith(("meal-", "flex-"))
        and (city.get("guide") or not item["place"]["id"].startswith("idea-"))
        for item in route
    ):
        if note := sparse_note(city,0,trip.days):
            raise ValueError(note)
        raise ValueError("未找到可在本次行程中游览的景点，请核对目的地或补充附近景点名称。")
    if not revision:
        count = sum(i["period"]!="lunch" and not i.get("flexible")
                    and not i["place"]["id"].startswith(("idea-","flex-","meal-")) for i in route)
        if note := sparse_note(city,count,trip.days):
            adjustments[1] = (adjustments.get(1,"")+" "+note).strip()
    days = []
    for d in range(trip.days):
        items = [item for item in route if item["key"].startswith(f"{d+1}-")]
        if revision and d+1 != revision.day:
            days.append(deepcopy(base["days"][d]))
            continue
        days.append({"day": d + 1, "date": str(trip.start + timedelta(days=d)), "items": items,
                     "outing": outings.get(d+1),
                     "walk": round(sum(i["leg"]["walk_km"] for i in items if i["leg"]), 2)})
        if d+1 in adjustments:
            days[-1]["adjustment"] = adjustments[d+1]
        describe_day(days[-1], city, trip)
        if c1 and not base and not revision and d+1 not in outings:
            days[-1]["route_quality"] = day_quality.evaluate(items,groups,weights,trip.pace,themes)
        if site_relations:
            sites.annotate(days[-1], lookup)
        if intent.get("later") and d+1 in outings and (days[-1]["return_at"]>1200 or days[-1]["lunch"]["start"]>825):
            raise ValueError("延后出发将影响午餐或返程，已保留原行程。")
        when = trip.start + timedelta(days=d)
        days[-1]["weather"] = suns[when]
        if d+1 in outings:
            items[0]["timing"] = preference(Place(**items[0]["place"]),items[0]["start"],items[0]["end"],suns[when])[1]
        if "摄影" in trip.themes:
            highlight(days[-1])
    if rich and not revision:
        short_walks(days,sites.extras(days,pool,night_must),scores,trip,revision)
    unknown = any(not i["place"]["price"] or (i["leg"] and not i["leg"]["price"]) for i in route)
    changes = []
    if revision:
        edited = days[revision.day-1]
        for item in edited["items"]:
            old = previous.get(item["key"])
            if old and (old["place"]["name"],old["start"],old["end"]) == (item["place"]["name"],item["start"],item["end"]):
                continue
            changes.append({"key":item["key"], "from":old["place"]["name"] if old else "新增",
                            "to":item["place"]["name"], "start_before":old["start"] if old else None,
                            "end_before":old["end"] if old else None, "start_after":item["start"],
                            "end_after":item["end"], "walk_before":target_day["walk"], "walk_after":edited["walk"]})
        if not changes:
            raise ValueError("未找到符合要求的不同安排，已保留原行程。")
    progress("正在分配预算，比较晚餐后和次日出发的住宿位置")
    if revision and not intent["later"]:
        from revision_intent import preserve_surroundings
        stay_plan = preserve_surroundings(base, edited, fixed, trip, intent)
    elif overnight_before_transfer:
        # The next morning starts here, not at the first sight of the next city.
        checkout = {"items": [], "outing": True}
        stay_plan = plan_stay(city, days + [checkout], trip.model_copy(update={"days": trip.days+1}), base)
    else:
        stay_plan = plan_stay(city,days,trip,base)
    if not revision or intent["later"]:
        attach_meals(city,days,stay_plan,trip,revision,base)
        plan_evenings(days,city,sites.extras(days,pool,night_must),scores,trip,stay_plan,night_must,revision)
    if site_relations:
        occupied = []
        for day in days:
            ids = [i["place"]["id"] for i in day["items"]]
            if night := day.get("evening",{}).get("place"):
                ids.append(night["id"])
            sites.check(ids, same_day=True)
            occupied.extend(ids)
        sites.check(occupied)
    if "discovery" in city:
        # A revision can share the original city object. Do not mutate its trace.
        trace = scheduling_trace(places, pool, days, night_ids, windows, local_dates, trip, city.get("excursions", ()), sites.folded)
        city = {**city, "discovery": {**city["discovery"], "schedule": trace}}
    return {"city": city, "days": days, "catalog": [p.snapshot() for p in places], "mode": "本地规则",
            "stay_plan":stay_plan,
            "alternatives":remaining(days,city,pool,scores,trip),
            "cost": None if unknown else [low, high], "changes": changes,
            "locks": revision.locks if revision else [], "day": revision.day if revision else 1}



def scheduling_trace(places, pool, days, night_ids, windows, local_dates, trip, excursions=(), folded=()):
    """Classify daytime candidates without guessing why a feasible place lost."""
    selected = {i["place"]["id"] for d in days for i in d["items"]
                if i["period"] != "lunch" and not i.get("flexible")}
    available = {p.id for p in pool}
    reasons = {}
    for p in places:
        if p.theme == "美食" or p.id.startswith(("idea-", "flex-")):
            continue
        if p.id in selected:
            reason = "scheduled"
        elif p.id not in available:
            reason = "excluded"
        elif p.id in folded:
            reason = "folded_into_site"
        elif p.id in night_ids:
            reason = "night_only"
        elif not local_dates:
            reason = "outing_days"
        elif p.id not in windows:
            reason = "budget" if p.price and p.price[1]*trip.travelers > trip.budget-(trip.fare or 0) else "no_window"
        else:
            reason = "eligible_not_selected"
        reasons[p.id] = reason
    # Names, IDs and sources live in catalog / excursions. These status arrays
    # align by position even if a provider reused an ID.
    catalog = ["meal" if p.theme == "美食" else
               "flex" if p.id.startswith("flex-") else
               "unlocated" if p.latitude is None or p.longitude is None or p.id.startswith("idea-")
               else reasons[p.id] for p in places]
    nearby = ["scheduled" if item["place"]["id"] in selected else "outing_not_selected"
              for item in excursions]
    return dict(counts=dict(Counter(reasons.values())), by_id=reasons, daytime_stops=len(selected),
                catalog_status=catalog, catalog_counts=dict(Counter(catalog)), excursion_status=nearby)
