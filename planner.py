from datetime import timedelta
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

from intelligence import interpret_revision, rank_places
from places import Place, load_destination
from scenic import discover, choose_days, outing_item, distance as geographic_distance
from visits import local_pool, prepare, appeal, connections, transfer, focus, theme_weight
from dayplan import describe_day, remaining, short_walks
from stays import plan_stay
from meal_map import attach_meals


def schedule(trip, progress, base=None, revision=None):
    progress("正在查找目的地与周边地点")
    if base:
        city = base["city"]
        places = [Place(**row) for row in base["catalog"]]
        weather = {d["date"]:d.get("weather",{}) for d in base["days"]}
    else:
        city, places = load_destination(trip.destination, trip.days * (3 if trip.pace == "充实" else 2))
        with ThreadPoolExecutor(max_workers=2) as workers:
            forecast = workers.submit(travel_weather,dict(city),trip)
            places = local_pool(city,places,trip)
            progress("正在查找省内和周边景点，核对往返车程")
            places = tuple(places) + discover(city, places, trip)
            hours = workers.submit(enrich_hours,dict(city),places)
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
    outings = choose_days(city, trip, base, revision)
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
        required.add(match.id)
    # Unverified template activities must not crowd out a real visit or force a transfer.
    if not base and (city.get("template") or sum(p.latitude is not None and p.theme!="美食" for p in pool)>=trip.days*2):
        pool = [p for p in pool if not p.id.startswith("idea-") or p.id in required]
    lookup = {p.id: p for p in pool}
    ranking, mode = rank_places(trip, pool)
    matches = {p.id:focus(p.name,p.category,p.theme) for p in pool}
    scores = {p.id: appeal(p,city)+theme_weight(p,trip) for p in pool}
    interests = set(trip.themes) & {"自然","文化"}
    roads = connections(city,pool,trip)
    legs = {}
    fixed = {}
    previous = {}
    intent = {}
    if revision:
        if revision.day > trip.days:
            raise ValueError("调整日期超出行程。")
        intent, mode = interpret_revision(revision.text)
        for day in base["days"]:
            for item in day["items"]:
                key = item["key"]
                previous[key] = item
                if (day["day"] in outings or day["day"] != revision.day or key in revision.locks or
                        intent["period"] not in ("all", item["period"]) or item["place"]["id"] in required):
                    fixed[key] = item
        if set(revision.locks) - previous.keys():
            raise ValueError("锁定的活动已失效，请重新打开行程。")
        if len(fixed) == len(previous):
            raise ValueError("该时段全部锁定或属于必去地点，请更换时段或解除锁定。")
    progress("正在安排每天的路线")
    rich = bool(city.get("country_code"))
    night_ids = {p.id for p in pool if night_only(p)}
    night_must = required & night_ids
    required -= night_must
    visits = [p for p in pool if p.theme != "美食" and not p.id.startswith("flex-") and p.id not in night_ids]
    meals = [p for p in pool if p.theme == "美食" and p.id not in night_ids]
    real = len(visits)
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
        for label,pattern in (("历史纪念","纪念馆|故居|旧址"),("展馆","博物|图书馆|展馆|美术馆|艺术馆|科技馆|展覽|博物館"),
                              ("宗教建筑","寺|教堂|神社"),("山水","山公园|湿地|森林|风景区|湖畔"),
                              ("园林","公园|花园|公園|植物园"),
                              ("街区","古镇|老街|步行街|古城|巴扎|民街"),("广场","广场|廣場")):
            if re.search(pattern,p.name+p.category):
                return label
        return p.category if p.category not in ("景点","城市地标","文化","自然") else p.id
    groups = {p.id:experience(p) for p in visits}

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

    def try_day(states, d, date, times, lunch_slot, rest=None):
        """Build a whole day transactionally; failed attempts consume no places or money."""
        for slot, target in enumerate(times):
            key = f"{d+1}-{slot}"
            locked = fixed.get(key)
            if locked:
                candidates = [lookup[locked["place"]["id"]]]
            elif slot == lunch_slot:
                candidates = meals
            elif slot == 0 and rest:
                candidates = [rest]
            else:
                candidates = visits
            expanded = []
            rejected = set()
            for score, route, used, low, high, walked in states:
                last = route[-1] if slot else None
                today = route[-slot:] if slot else []
                prior = [groups[it["place"]["id"]] for it in today if it["place"]["id"] in groups]
                covered = {matches[it["place"]["id"]][0] for it in today if it["place"]["id"] in groups}
                recent = Counter(groups[it["place"]["id"]] for it in route[-slot-10:len(route)-slot]
                                 if it["place"]["id"] in groups)
                generic_lunch = False
                for p in candidates:
                    if p.id in used or date.weekday() in p.closed:
                        continue
                    if not locked:
                        if p.id in reserved or (intent.get("indoor") and not p.indoor):
                            continue
                        if key in previous and previous[key]["place"]["id"] == p.id:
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
                            legs[pair] = local_leg(transfer(origin, p, roads),trip)
                        leg = legs[pair]
                    if leg and p.id.startswith("meal-") and (origin.latitude is not None or origin.id.startswith("flex-")):
                        leg = {"mode": "附近午餐", "minutes": 15, "distance": None, "walk_km": 0,
                               "price": None, "source": "预留步行至附近餐馆的时间，下一段按午餐前的景点估算。", "estimated": False}
                    distance = (walked if last else 0) + (leg["walk_km"] if leg else 0)
                    if trip.walk_limit is not None and distance > trip.walk_limit:
                        rejected.add("步行上限过低")
                        continue
                    earliest = max(p.opening[0] if p.opening else 0, last["end"] + leg["minutes"] if last else 0)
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
                    start = locked["start"] if locked else 5*((max(preferred, earliest+buffer)+4)//5)
                    if hours is not None:
                        fits = [max(start,a) for a,b in hours if max(start,a)+p.minutes<=b and (not locked or start>=a)]
                        if not fits:
                            rejected.add("闭馆或开放时间不足")
                            continue
                        start = min(fits)
                    end = start + p.minutes
                    if start < earliest or end > 1140 or (rich and slot==lunch_slot and start>825):
                        rejected.add("开放时间或交通衔接冲突")
                        continue
                    costs = [p.price, leg["price"] if leg else None]
                    new_low = low + trip.travelers * sum(c[0] for c in costs if c)
                    new_high = high + trip.travelers * sum(c[1] for c in costs if c)
                    if new_high > trip.budget - (trip.fare or 0):
                        rejected.add("全团预算不足")
                        continue
                    value = 1000 * (p.id in required) + 12 * (p.theme=="美食" and "美食" in trip.themes)
                    value += scores[p.id]
                    tag,_,why = matches.get(p.id,("",0,""))
                    if tag in interests:
                        value += 18 if len(interests)==1 else 0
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
                        if not base and p.id not in required:
                            if groups[p.id] in ("宗教建筑","历史纪念") and repeats:
                                continue
                            if repeats>=2 or (repeats and len(prior)>=2 and tag not in interests):
                                continue
                            if len(prior)>=2:
                                # Optional stops must earn the extra travel and time.
                                spent = end-today[0]["start"]
                                if (spent > (495 if trip.pace=="充实" else 465)
                                    or leg["minutes"]>50 or value-leg["minutes"]*.25 < (9 if len(prior)==3 else 3)):
                                    continue
                            if prior and leg["minutes"]>65:
                                continue
                            if len(prior)>=1 and slot<lunch_slot and p.minutes>=85:
                                continue
                    if rich and slot==0 and p.latitude is not None:
                        value -= min(12, geographic_distance(city,vars(p))*.8)
                    if rich and slot>1 and p.indoor and end>1020:
                        value -= 22
                    if rich and slot>=2 and p.category in ("观景台","广场","古城","步行街"):
                        value += 6
                    if rich and leg:
                        value -= leg["minutes"]*.21
                        if origin.latitude is not None and p.latitude is not None:
                            value -= min(36,geographic_distance(vars(origin),vars(p))*3.5)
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
                    value += 4 * (p.id in ranking) - (leg["minutes"] / 8 if leg else 0)
                    value -= distance * (4 if intent.get("less_walk") or trip.pace == "慢游" else .4)
                    value -= new_high / trip.budget
                    reason = "结合相邻地点与可用时段安排"
                    if p.id in required:
                        reason = "你指定的必去地点"
                    elif photos.get(p.id):
                        reason = "摄影偏好 · 结合取景题材与可用光线安排"
                    elif tag in interests:
                        reason = f"{tag}偏好 · {why}"
                    elif p.theme in ("摄影","美食") and p.theme in trip.themes:
                        reason = f"符合你的{p.theme}偏好"
                    item = {"key": key, "period": "morning" if slot < lunch_slot else "lunch" if slot == lunch_slot else "afternoon",
                            "start": start, "end": end, "place": vars(p), "leg": leg,
                            "reason": locked["reason"] if locked else reason}
                    if advice:
                        item["timing"] = advice
                    if locked and d+1 != revision.day:
                        item = locked
                    elif p.id.startswith("flex-"):
                        item["flexible"] = True
                    expanded.append((score + value, route + [item], used | {p.id}, new_low, new_high, distance))
            if not expanded:
                return [], "、".join(sorted(rejected)) or "可选地点不足"
            expanded.sort(key=lambda state: -state[0])
            states = expanded[:32]
        return states, ""

    adjustments = {}
    local_index = 0
    # Bounded beam search retains alternatives when a cheaper route or a later opening is needed.
    states = [(0, [], set(), 0, 0, 0.0)]
    for d in range(trip.days):
        date = trip.start + timedelta(days=d)
        if d+1 in outings:
            item = outing_item(d+1, outings[d+1], trip.pace == "慢游")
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
                cost = max(0,n-2)*(5 if trip.pace=="充实" else 10)
                quality = result[0][0]-cost
                if not best_day or quality>=best_day[0]:
                    best_day = quality,result,n,attempt
                if not rich or base or n<=2:
                    break
                continue
            reasons.add(reason)
            if not attempt and not revision:
                progress(f"正在重新组合第 {d+1} 天的景点与午餐")
        if best_day:
            _,result,n,attempt = best_day
            if attempt:
                adjustments[d+1] = ("第二站安排在午餐后，留足用餐与转场时间。" if n==count
                                    else f"今天精选 {n} 站，留出休息和转场时间。")
            elif not base and count < slots:
                adjustments[d+1] = "根据可用景点分配游览时间，留出自由活动。"
        if not result and not revision:
            # A late-opening attraction can still be visited after lunch.
            rest = Place(f"flex-{d+1}", f"第 {d+1} 天自由活动", "自由活动", "休闲", False,
                         None, None, 90, None, (), None, "自主安排", None, None)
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
    days = []
    for d in range(trip.days):
        items = [item for item in route if item["key"].startswith(f"{d+1}-")]
        if revision and d+1 != revision.day:
            days.append(base["days"][d])
            continue
        days.append({"day": d + 1, "date": str(trip.start + timedelta(days=d)), "items": items,
                     "outing": outings.get(d+1),
                     "walk": round(sum(i["leg"]["walk_km"] for i in items if i["leg"]), 2)})
        if d+1 in adjustments:
            days[-1]["adjustment"] = adjustments[d+1]
        describe_day(days[-1], city, trip)
        when = trip.start + timedelta(days=d)
        days[-1]["weather"] = suns[when]
        if d+1 in outings:
            items[0]["timing"] = preference(Place(**items[0]["place"]),items[0]["start"],items[0]["end"],suns[when])[1]
        if "摄影" in trip.themes:
            highlight(days[-1])
    if rich:
        short_walks(days,pool,scores,trip,revision)
    unknown = any(not i["place"]["price"] or (i["leg"] and not i["leg"]["price"]) for i in route)
    changes = [{"from": previous[i["key"]]["place"]["name"], "to": i["place"]["name"]}
               for i in route if i["key"] in previous and i["key"] not in fixed]
    progress("正在分配预算，比较晚餐后和次日出发的住宿位置")
    stay_plan = plan_stay(city,days,trip,base)
    attach_meals(city,days,stay_plan,trip,revision,base)
    plan_evenings(days,city,pool,scores,trip,stay_plan,night_must,revision)
    return {"city": city, "days": days, "catalog": [vars(p) for p in places], "mode": mode,
            "stay_plan":stay_plan,
            "alternatives":remaining(days,city,pool,scores,trip),
            "cost": None if unknown else [low, high], "changes": changes,
            "locks": revision.locks if revision else [], "day": revision.day if revision else 1}

