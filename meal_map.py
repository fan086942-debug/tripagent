"""Compare actual restaurant pins against the available meal and travel windows."""
from datetime import date
from math import ceil
import re
from urllib.parse import urlencode

from conditions import windows
from dining import specialties
from restaurant_map import restaurants
from scenic import distance


CHAIN = re.compile(r"肯德基|麦当劳|必胜客|汉堡王|星巴克|德克士|华莱士|瑞幸|海底捞|KFC|McDonald|Pizza Hut|Burger King|Starbucks",re.I)
SNACK = re.compile("面馆|小面|拌面|米线|粉店|饭团|饺子|豆花|豆腐脑|包子|馄饨|抄手|小吃|豆汤饭|盖饭|粉馆|肉夹馍|素面")
FEAST = re.compile("宴会|酒楼|海鲜|自助|烤全羊|牛排|私房菜|火锅|烧烤")
SWEET = re.compile("甜品|糕点|奶茶|冰淇淋|蛋烘糕|蛋糕|咖啡|甜点|烘焙")


def dish_hint(name,dishes):
    label = name.replace("翘脚","跷脚").replace("薛旺子","血旺")
    return next((d for d in sorted(dishes,key=len,reverse=True)
                 if len(d)>=2 and d.replace("翘脚","跷脚") in label),"")


def meal_budget(stay,trip,period):
    # Keep 20% for breakfast/snacks. Round down so all shares fit the group budget.
    share = 35 if period=="lunch" else 45
    return stay["allocation"]["food"]*share//(100*trip.days*trip.travelers)


def select(food,origin,dest,rows,trip,dishes,seen,weekday,walk_left,before,after=None):
    budget = food["per_person"]
    prefer = "美食" in trip.themes
    food["matches"] = []
    food.pop("recommended",None)
    if origin.get("latitude") is None or not budget:
        return 0
    food["from_name"] = origin["name"]
    candidates = []
    for r in rows:
        name = r["name"]
        if prefer and (CHAIN.search(name) or SWEET.search(name)):
            continue
        hours = windows(r.get("opening_hours"),weekday)
        if hours is not None and not any(a<=food["start"] and food["end"]<=b for a,b in hours):
            continue
        km = distance(origin,r)
        walk = max(2,ceil(km*1.35*15))
        if km>1.2 or walk>before:
            continue
        extra = distance(r,dest)-distance(origin,dest) if dest and dest.get("latitude") is not None else km
        if after is not None and ceil(max(0,extra)*1.35*15)>after:
            continue
        if km*2*1.35>walk_left:
            continue
        dish = dish_hint(name,dishes)
        detour = max(0,km+extra)
        score = -km*3-detour*6
        rating = r.get("rating")
        if type(rating) in (float,int) and 0 < rating <= 5:
            score += (rating-4)*.25
        if prefer:
            score += 10 if dish else 0
            score -= 12 if name in seen else 0
            if budget<35:
                score += 5 if SNACK.search(name) or r.get("kind")=="快餐店" else 0
                if FEAST.search(name):
                    continue
        candidates.append((score,dict(r,km=round(km,2),walk=walk,dish=dish)))
    ranked = sorted(candidates,key=lambda pair:-pair[0])
    food["matches"] = [row for _,row in ranked[:2]]
    if not prefer or not ranked:
        return 0
    pick = food["recommended"] = ranked[0][1]
    if pick["name"] in seen and not pick["dish"]:
        food.pop("recommended")
        return 0
    if dest and dest.get("latitude") is not None and dest!=origin:
        food["towards"] = dest["name"]
    return distance(origin,pick)*2*1.35


def attach_meals(city,days,stay,trip,revision=None,base=None):
    dishes = specialties(city)
    anchors = []
    stops = []
    for day in days:
        items=day["items"]
        lunch=day.get("lunch")
        origin=items[0]["place"]
        dest=None
        before=15
        after=None
        fixed=None
        for i,item in enumerate(items):
            if not item.get("food"):
                continue
            lunch=item["food"]
            if not revision or day["day"]==revision.day:
                lunch.update(start=item["start"],end=item["end"])
            origin=items[i-1]["place"]
            before=item["start"]-items[i-1]["end"]
            if i+1<len(items):
                following=items[i+1]
                dest=following["place"]
                after=following["start"]-item["end"]-following["leg"]["minutes"]
            if not item["place"]["id"].startswith("meal-"):
                fixed=item["place"]
            break
        last=city if day.get("outing") else next(
            (it["place"] for it in reversed(items) if not it.get("food") and not it.get("flexible")),city)
        anchors.extend([origin,last])
        stops.append((lunch,origin,dest,before,after,fixed,last))
    hotels=stay["options"]
    anchors.extend(h for h in hotels if not h.get("area_only"))
    listings=[r for r in restaurants(city,anchors) if not any(
        word.casefold() in r["name"].casefold() for word in [*trip.avoid,"早饭","早餐","早点"])] if city.get("country_code") else []
    seen=set()
    histories=[set() for _ in hotels]
    old_hotels={h["name"]:h for h in ((base or {}).get("stay_plan") or {}).get("options",[])}
    for h in hotels:
        h["dinners"]=[]
    for i,(lunch,origin,dest,before,after,fixed,last) in enumerate(stops):
        day=days[i]
        if revision and day["day"]!=revision.day:
            for food in (lunch,day.get("dinner")):
                if food and food.get("recommended"):
                    seen.add(food["recommended"]["name"])
            if i<len(days)-1:
                for h,history in zip(hotels,histories):
                    saved=old_hotels.get(h["name"],{}).get("dinners",[])
                    h["dinners"].append(saved[i] if i<len(saved) else day["dinner"])
                    history.update(seen)
            continue
        weekday=date.fromisoformat(day["date"]).weekday()
        left=float("inf") if trip.walk_limit is None else max(0,trip.walk_limit-day["walk"])
        left-=sum(it["walk_stop"]["walk"]*2/15 for it in day["items"] if it.get("walk_stop"))
        if lunch:
            lunch["per_person"]=meal_budget(stay,trip,"lunch")
            if fixed:
                lunch["recommended"]=dict(fixed,dish=dish_hint(fixed["name"],dishes))
            else:
                left-=select(lunch,origin,dest,listings,trip,dishes,seen,weekday,left,before,after)
            if lunch.get("recommended"):
                picked = lunch["recommended"]
                if not fixed and picked.get("km") is not None:
                    # Do not replace the following leg, which still starts at the sight.
                    item = next((it for it in day["items"] if it.get("food") is lunch), None)
                    if item and item.get("leg") and item["place"]["id"].startswith("meal-"):
                        item["leg"] = dict(item["leg"], distance=round(picked["km"]*1.35,2),
                            distance_source="坐标估算", estimated=True,
                            source="按推荐餐厅坐标估算，含绕行余量。下一段按午餐前景点估算。")
                name=picked["name"]
                seen.add(name)
                for history in histories:
                    history.add(name)
        dinner=day["dinner"]
        dinner["per_person"]=meal_budget(stay,trip,"dinner")
        finish=day.get("return_at",day["items"][-1]["end"])
        before=dinner["start"]-finish
        select(dinner,last,None,listings,trip,dishes,seen,weekday,left,before)
        if dinner.get("recommended"):
            seen.add(dinner["recommended"]["name"])
        if i==len(days)-1:
            continue
        for h,history in zip(hotels,histories):
            option=dict(dinner)
            home=None if h.get("area_only") else h
            select(option,last,home,listings,trip,dishes,history,weekday,left,before)
            if home and (day.get("outing") or not option["matches"]):
                # Only route via the hotel when the return fits before dinner.
                back=ceil(distance(last,home)*5+12) if last.get("latitude") is not None else before
                if back<before:
                    near=dict(dinner)
                    select(near,home,home,listings,trip,dishes,history,weekday,left,before-back)
                    if near["matches"]:
                        option=near
                        option.update(area=h["name"]+"附近",home_first=True,tip="先回住处，再就近用餐。")
                        query=city["name"]+" "+h["name"]+" 附近餐厅"
                        option["search_url"]="https://www.google.com/maps/search/?"+urlencode({"api":1,"query":query})
            h["dinners"].append(option)
            if option.get("recommended"):
                history.add(option["recommended"]["name"])
