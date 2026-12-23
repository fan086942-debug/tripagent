"""Build visitor-facing details from the chosen route, after constraints are checked."""
from dining import meal
from highlights import activity
from scenic import distance
from visits import annotate
from math import ceil
from evening import night_only


# Suggested routes within a ticketed area. Shuttle timing is a planning allowance.
SUBROUTES = {
    "玉龙雪山": (
        "云杉坪", "按预约时段换乘景区车和索道，走开放栈道看林间草甸和雪山。给排队与下行留出时间。",
        "蓝月谷", "按当日接驳班次前往蓝月谷，选一段开放栈道，看湖水颜色随光线变化。索道或接驳延误时缩短这一段。",
        "https://lcj.yn.gov.cn/gsgg/202610/P020261021376719915649.pdf"),
    "喀纳斯湖": (
        "湖岸观景", "抵达后核对返程区间车班次，沿开放湖岸步道拍林线和湖水。",
        "月亮湾", "按现场区间车停靠安排，在月亮湾观景台看河道转弯和林带。班次紧张时优先返程。",
        "https://jtyst.xinjiang.gov.cn/xjjtysj/zwgg/202609/57644a3cda6c4cdaa9fd29081bff42d4.shtml"),
}


def outing_details(day, city, trip):
    item = day["items"][0]
    p = item["place"]
    start = item["start"]
    duration = p["minutes"]
    route = SUBROUTES.get(p["name"])
    if route and any(avoid in route[0] or avoid in route[2] for avoid in trip.avoid):
        route = None
        item["activity"] = "核对景区当日开放范围，选择一段可通行的观景线路，留出候车和返回入口的时间。"
    if route:
        head, first, tail, last, url = route
        item["route_source"] = url
    else:
        head, first = p["name"], item["activity"]
        tail = "返程前的短线游览"
        last = "沿来时的开放路线返回，挑一处不同角度拍照。按当天接驳班次提前到候车点。"
        if p["category"] == "湖泊":
            tail, last = "湖岸漫步", "沿同一侧湖岸选一段开放步道，看近岸植被和远处山形，给回到上车点留出时间。"
    morning = min(duration, max(60,min(735-start, round(duration*.6/5)*5)))
    if duration-morning < 45:
        morning=duration
    noon = max(690, start+morning+15)
    day["lunch"] = dict(meal(city,p,"lunch",day["day"]), start=noon, end=noon+60)
    day["segments"] = [dict(start=start,end=start+morning,title=head,activity=first)]
    finish = noon+60
    if morning < duration:
        afternoon = finish + (35 if route else 15)
        finish = afternoon + duration-morning
        day["segments"].append(dict(start=afternoon,end=finish,title=tail,activity=last))
    item["end"] = finish
    day["departure"] = start-day["outing"]["out"]
    day["return_at"] = finish+day["outing"]["back"]


def describe_day(day, city, trip):
    items = day["items"]
    for i,item in enumerate(items):
        if item["period"]=="lunch":
            anchor = {} if items[i-1].get("flexible") else items[i-1]["place"]
            food = meal(city,anchor,"lunch",day["day"])
            if not item["place"]["id"].startswith("meal-"):
                food["area"] = item["place"]["name"]
                food["tip"] = "这是地图中的餐饮候选，菜单和营业时间需现场确认。"
            item["food"] = food
        elif item.get("flexible"):
            item["activity"] = "在住处附近休息或自由探索，午餐前不安排固定景点。"
        else:
            annotate(item,city)
    if day["outing"]:
        outing_details(day,city,trip)
        dinner_from, anchor = day["return_at"], {}
    else:
        last = items[-2] if items[-1].get("food") else items[-1]
        dinner_from, anchor = items[-1]["end"], {} if last.get("flexible") else last["place"]
    dinner = max(1050, ceil((dinner_from+20)/5)*5)
    day["dinner"] = dict(meal(city,anchor,"dinner",day["day"]),start=dinner,end=dinner+75)
    day["summary"] = " → ".join([s["title"] for s in day["segments"]] if day.get("segments")
                                else [i["place"]["name"] for i in items
                                      if not i.get("food") and not i.get("flexible")])


def short_walks(days,pool,scores,trip,revision):
    """Only offer a round-trip detour when it fits the existing break and walking cap."""
    if trip.pace!="充实":
        return
    used = {i["place"]["name"] for d in days for i in d["items"]}
    used.update(i["walk_stop"]["name"] for d in days for i in d["items"] if i.get("walk_stop"))
    for day in days:
        if day.get("outing") or len(day["items"])>=4 or day.get("adjustment") or revision and revision.day!=day["day"]:
            continue
        items = day["items"]
        for i,item in enumerate(items):
            anchor = item["place"]
            if item.get("food") or anchor["latitude"] is None:
                continue
            next_stop = items[i+1] if i+1<len(items) else None
            until = (next_stop["start"]-next_stop["leg"]["minutes"] if next_stop else day["dinner"]["start"]-20)
            gap = until-item["end"]
            if gap<50:
                continue
            for p in sorted(pool,key=lambda p:-scores[p.id]):
                if (p.name in used or p.minutes>60 or p.indoor or p.latitude is None or
                        p.theme=="美食" or night_only(p) or p.closed or p.opening or p.opening_note or p.price or scores[p.id]<0):
                    continue
                km = distance(anchor,vars(p))*1.35
                walk = max(5,ceil(km*3)*5)
                if km>.65 or km<.05 or p.minutes + walk*2+10>gap:
                    continue
                if trip.walk_limit is not None and day["walk"]+km*2>trip.walk_limit:
                    continue
                start = item["end"]+5+walk
                item["walk_stop"] = dict(name=p.name,start=start,end=start+p.minutes,walk=walk,
                                         activity=activity(p.name), latitude=p.latitude,longitude=p.longitude)
                used.add(p.name)
                break
            if item.get("walk_stop"):
                break


def remaining(days,city,pool,scores,trip):
    used = {i["place"]["name"] for d in days for i in d["items"]}
    used.update(d["evening"]["place"]["name"] for d in days if d.get("evening",{}).get("place"))
    used.update(s["title"] for d in days for s in d.get("segments",[]))
    used.update(i["walk_stop"]["name"] for d in days for i in d["items"] if i.get("walk_stop"))
    choices = []
    for r in city.get("excursions",[]):
        p = r["place"]
        if p["name"] in used or any(word in p["name"] for word in trip.avoid):
            continue
        choices.append(dict(r, note=activity(p["name"]) or "请核对游览入口与开放情况。"))
    if "latitude" in city:
        for p in pool:
            if p.theme=="美食" or p.name in used or p.latitude is None or scores[p.id]<0:
                continue
            choices.append(dict(place=vars(p),km=round(distance(city,vars(p)),1),
                                note=activity(p.name),priority=scores[p.id]))
    return sorted(choices,key=lambda x:(-x.get("priority",0),x["km"]))[:10]
