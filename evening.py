"""A short after-dinner option, separate from the fixed route."""
from datetime import date
from math import ceil
import re

from conditions import hours_for
from scenic import distance
from visit_time import night_kind


def night_only(p):
    return bool(re.search("夜市|夜街|夜间集市|夜間市集|不夜城|night market",p.name+" "+p.category,re.I))


def plan_evenings(days,city,pool,scores,trip,stay,must,revision):
    used = {item["place"]["name"] for d in days for item in d["items"]}
    used.update(item["walk_stop"]["name"] for d in days for item in d["items"] if item.get("walk_stop"))
    used.update(s["title"] for d in days for s in d.get("segments",[]))
    missing = set(must)
    for day in days:
        old = day.get("evening",{}).get("place")
        if old:
            used.add(old["name"])
            missing.discard(old["id"])
    options = [p for p in pool if p.latitude is not None and night_kind(p)]
    for i,day in enumerate(days):
        if revision and day["day"]!=revision.day:
            continue
        tomorrow = days[i+1] if i+1<len(days) else None
        dinner = day["dinner"]
        late = dinner["end"]>=1215
        early = tomorrow and tomorrow.get("departure",tomorrow["items"][0]["start"])<510
        busy = day.get("outing") or len(day["items"])>=5 or any(it.get("walk_stop") for it in day["items"])
        reason = ""
        if not tomorrow and trip.departure not in ("待定","当地出发"):
            reason="给取行李和返程留出时间。"
        elif late or early or busy:
            reason="明早出发较早，今晚早点休息。" if early else "今天已安排较多活动，晚餐后可以直接休息。"
        elif day.get("weather",{}).get("rain",0)>=65:
            reason="当天降水概率较高，建议留在室内休息。"
        elif trip.pace=="慢游":
            reason="按慢游节奏，晚餐后自由安排。"
        anchor = city if day.get("outing") else next((it["place"] for it in reversed(day["items"])
                                                       if not it.get("food") and not it.get("flexible")),city)
        def choose(origin,home=None):
            best = None
            for p in options:
                required = p.id in missing
                if (p.name in used or (reason and not required) or origin.get("latitude") is None
                        or (p.price and p.price[1]>0)):
                    continue
                km = distance(origin,vars(p))*1.35
                if km>(2 if required else 1.1) or km<.04:
                    continue
                if trip.walk_limit is not None and day["walk"]+2*km>trip.walk_limit:
                    continue
                walk = max(5,ceil(km*3)*5)
                start = dinner["end"]+15+walk
                length = 45 if trip.pace=="充实" else 35
                hours = hours_for(p,date.fromisoformat(day["date"]).weekday())
                if hours is not None:
                    start = min((max(start,a) for a,b in hours if max(start,a)+length<=b),default=1440)
                if start+length+walk>1290 or start-dinner["end"]>75:
                    continue
                value = 1000*required + 20*night_only(p) + scores[p.id] - 12*km
                back = round(distance(home,vars(p)),1) if home else None
                if back is not None:
                    value -= back
                if not best or value>best[0]:
                    best = (value,dict(place=vars(p),start=start,end=start+length,walk=walk,
                                       anchor=origin["name"],activity=night_kind(p),required=required,
                                       home_km=back,checked=hours is not None))
            if best:
                return best[1]
            # A street can be enjoyed after dinner without a second visit or transfer.
            last = next((p for p in options if p.id==origin.get("id")),None)
            if last and not reason and (trip.walk_limit is None or day["walk"]+.5<=trip.walk_limit):
                start = dinner["end"]+10
                hours = hours_for(last,date.fromisoformat(day["date"]).weekday())
                if not last.price and (hours is None or any(a<=start and start+25<=b for a,b in hours)):
                    return dict(place=vars(last),start=start,end=start+25,continuation=True,
                                activity="晚餐后留在原街区，沿主街散步看夜景，累了就直接回住处。",
                                home_km=round(distance(home,vars(last)),1) if home else None,
                                checked=hours is not None)
            return dict(rest=reason or "晚餐附近没有合适的夜游点，今晚自由安排。")

        day["evening"] = choose(anchor)
        suggestions = [day["evening"]]
        if tomorrow:
            for hotel in stay["options"]:
                if hotel.get("area_only"):
                    continue
                dinners = hotel.get("dinners",[])
                food = dinners[i] if i<len(dinners) else {}
                origin = hotel if food.get("area")==hotel["name"]+"附近" else anchor
                pick = choose(origin,hotel)
                if day["evening"].get("required"):
                    pick = day["evening"]
                elif pick.get("required"):
                    pick = dict(rest="晚餐后自由安排。")
                hotel.setdefault("evenings",{})[str(i)] = pick
                suggestions.append(pick)
        for pick in suggestions:
            if pick.get("place"):
                used.add(pick["place"]["name"])
                missing.discard(pick["place"]["id"])
    if missing:
        names = "、".join(p.name for p in pool if p.id in missing)
        raise ValueError(f"必去夜游地点「{names}」与晚餐位置、可用时间或步行限制不匹配。")
