"""Visit selection, stop durations and route notes shared by all itineraries."""
from dataclasses import replace
from functools import lru_cache
import re
import json
from pathlib import Path

from boundaries import within_area
from highlights import extra_places, activity
from map_search import visitor_sites
from places import infrastructure, Place, travel
from photography import photo_weight
from popularity import signals
from routing import road_matrix
from scenic import distance

SITES = json.loads(Path(__file__).with_name("city_sites.json").read_text(encoding="utf-8"))


def featured(city):
    for site in SITES.get(city["name"].removesuffix("市"), []):
        name = site["name"]
        indoor = bool(re.search("馆|院|館|宫|庙|堂",name))
        theme = "自然" if re.search("公园|公園|风景区|葡萄沟",name) else (
            "摄影" if re.search("塔|桥|橋|門|门|路口|外滩",name) else "文化")
        if "大熊猫" in name:
            theme, indoor = "休闲", False
        yield Place("wiki-"+str(site["id"]),name,"城市地标",theme,indoor,site["latitude"],
                    site["longitude"],90,None,(),None,"维基百科 · 城市精选",
                    "https://zh.wikipedia.org/?curid="+str(site["id"]),None)


_site_types = {
    "gallery": ("美术馆", "文化", True), "museum": ("博物馆", "文化", True),
    "theme_park": ("主题公园", "休闲", False), "zoo": ("动物园", "休闲", False),
    "aquarium": ("水族馆", "休闲", True), "viewpoint": ("观景台", "摄影", False),
    "park": ("公园", "自然", False), "garden": ("花园", "自然", False),
    "beach": ("海滩", "自然", False), "castle": ("城堡", "文化", False),
    "fort": ("堡垒", "文化", False), "archaeological_site": ("遗址", "文化", False),
}


def _visitor_type(row):
    name = row["name"]
    kind = row.get("tag", "").partition(":")[2] or row.get("tourism")
    if re.search(r"售票|入口|出口|停车|检票|卫生间|游客中心|服务中心|酒店|旅行社|购物|商店|超市|便利店|"
                 r"管理处|公交站|地铁站|派出所|小区|幼儿园|餐厅|烧烤店|^观景平?台$|^夜市$|"
                 r"\b(parking|ticket office|entrance|hotel|restaurant|visitor cent(?:er|re))\b", name, re.I):
        return None
    if kind in ("marketplace", "attraction","food_court"):
        if re.search(r"(夜市|夜市街|night market)$", name, re.I):
            return ("夜市", "文化", False)
        if kind == "marketplace":
            return None
        if re.search("步行街$|历史街区$|老街$", name):
            return ("步行街", "文化", False)
        if re.search("公园$|植物园$|森林$|湿地$|瀑布$|风景区$", name):
            return ("风景区", "自然", False)
        if re.search("观景台$|观景平台$", name):
            return _site_types["viewpoint"]
    if kind == "garden" and not re.search(r"植物园|植物園|园林|botanic", name, re.I):
        return None
    return _site_types.get(kind, ("景点", "文化", False))


def local_pool(city, places, trip, *, extended=False):
    if not city.get("country_code"):
        return places
    extra = [*extra_places(city), *featured(city)]
    rows = visitor_sites(round(city["latitude"],5),round(city["longitude"],5),extended=extended or trip.days > 5)
    if city.get("timezone") and trip.pace!="慢游" and not any("夜市" in r["name"] for r in rows):
        from map_search import night_sites
        rows = (*rows,*night_sites(round(city["latitude"],4),round(city["longitude"],4),city["country_code"]))
    for row in rows:
        if not within_area(city,row["latitude"],row["longitude"],country=row["country_code"],province=row["province"]):
            continue
        site_type = _visitor_type(row)
        if not site_type:
            continue
        label, theme, indoor = site_type
        extra.append(Place(row["id"], row["name"],label,theme,indoor,row["latitude"],row["longitude"],
                           75,None,(),None,row["source"],row["source_url"],None))
    result = {}
    # Keep the requested spelling when different sources name the same site.
    for p in sorted([*extra,*places], key=lambda item: (item.name not in trip.must,not item.id.startswith("amap-"))):
        if p.name.endswith(("文化墙","壁画")) and p.theme=="自然":
            p=replace(p,theme="文化",category="公共艺术")
        if infrastructure(p.name):
            continue
        if p.name not in trip.must and re.search("市辖区$|古城区$|自治州$|行政区$|街道办事处$|区人民政府$",p.name):
            continue
        if p.latitude is not None and not within_area(city,p.latitude,p.longitude):
            continue
        # Identical placeholder meals represent independent days, not duplicate POIs.
        if p.id.startswith("meal-"):
            result[p.id] = p
            continue
        name = re.sub(r"[（(].*?[）)]|\s","",p.name).casefold()
        name = name.replace("驻新疆办事处", "驻疆办事处").replace("雅马里克山","雅玛里克山")
        if name.startswith(city["name"].removesuffix("市")):
            name = name.removeprefix(city["name"].removesuffix("市")).removeprefix("市") or name
        name = re.sub(r"(?<=山)(旅游风景区|森林公园)$|(?<=公园)[东南西北]园$", "", name)
        if name in result and p.name in trip.must and result[name].name != p.name:
            name = p.name
        if any(old.id==p.id or (p.name not in trip.must and p.latitude is not None
               and old.latitude is not None and _near_duplicate(p,old))
               for old in result.values()):
            continue
        result.setdefault(name,p)
    # Widen only after disallowed, duplicate and non-visitor sites have been removed.
    usable = sum(p.latitude is not None and p.theme != "美食"
                 and not any(x.casefold() in p.name.casefold() for x in getattr(trip,"avoid",()))
                 for p in result.values())
    if trip.days <= 5 and usable < trip.days * 2 and not extended:
        return local_pool(city, tuple(result.values()), trip, extended=True)
    return tuple(result.values())


def _near_duplicate(a, b):
    km = distance(vars(a), vars(b))
    if km < .045:
        return True
    if km > .5:
        return False
    # A scenic area's map pin and its gate often have distinct IDs.
    def stem(name):
        return re.sub(r"(?:风景名胜区|风景区|景区|[东南西北正]门)$", "", name)
    root = stem(a.name)
    return len(root) >= 3 and root == stem(b.name)


@lru_cache(maxsize=1024)
def profile(name, category):
    for pattern, minutes, note in [
        ("铁塔|鐵塔|晴空塔|凯旋门|歌劇院",75,"先从对面街道看建筑全貌，再绕到侧面看细节，入内另核实预约时段。"),
        ("动物园|水族馆|海洋馆|主题公园|熊猫基地",165,"先看当天的活动时刻，选两个重点区域，中途留时间休息。"),
        ("博物馆|博物院|美术馆|展览馆|美術館|博物館|科技馆",120,"先看常设展，再选一个感兴趣的专题展，入馆前确认预约和最后入场时间。"),
        ("古城|古镇|老街|古村|步行街|街区|巷子|巴扎|民街",105,"从主街走到支巷，留时间看看老建筑和沿街小店。"),
        ("风景区|風景區|森林公园",130,"从入口挑选一条环线，留出观景和原路返回的时间。"),
        ("观景|观光台|灯塔|觀景|日落",40,"到开放的观景平台找全景视角，换个方向拍近景，光线不佳时可缩短停留。"),
        ("寺|教堂|神社|宫殿|王宫|故宫",90,"先看主体建筑，再沿开放庭院参观，留意现场拍摄限制。"),
        ("花园|公园|植物园|公園|花園|湖畔",80,"挑一段环线散步，找一处能坐下的地方看景，顺着下一站的方向离开。"),
        ("广场|大桥|橋|地标|廣場|雕像",35,"从广场或桥边看周围街景，拍照后步行到下一处街口。"),
        ("故居|纪念馆|书店|旧址",60,"先看人物和年代介绍，再挑几件展品细看。"),
        ("雪山|山峰|冰川",150,"先确认开放的游览入口和接驳方式，只走开放的观景路线。"),
        ("湖|海滩|湿地|瀑布|洱海",105,"从开放的岸边步道出发，在观景处停留拍照，按体力原路折返。"),
    ]:
        if re.search(pattern, name+" "+category):
            return minutes, note
    return 70, "先看现场导览图，选一条开放的短线，留出拍照和返回出口的时间。"


def _shortlist(ranked, trip, limit):
    """Keep must-sees and leading picks, then reserve room for other themes."""
    selected = ranked[:limit]
    if len(ranked) <= limit:
        return selected
    seen = {p.theme for p in selected}
    for p in ranked[limit:]:
        if p.theme in seen or (trip.themes and p.theme not in trip.themes):
            continue
        for i in range(limit-1, -1, -1):
            old = selected[i]
            if old.name not in trip.must and sum(x.theme == old.theme for x in selected) > 1:
                selected[i] = p
                seen.add(p.theme)
                break
    return selected


@lru_cache(maxsize=4096)
def focus(name,category,theme):
    """Match what visitors see, including landmarks tagged only as generic attractions."""
    text = name+" "+category
    if re.search("民俗|非遗|民间|手工|刺绣|工艺|壁画|巴扎|民街|茶马|茶馆|会馆|民居|民族|传统村落",text):
        return "文化",44,"体验当地民俗与传统生活"
    if re.search("历史|歷史|石窟|古迹|遗址|旧址|纪念馆|故居|古建|古城|古镇|古村|古街|老街|城墙|故城|宫殿|王宫|故宫|古塔|寺庙|宗教|教堂|神社|祠堂|书院|城堡|堡垒|文物|historical|heritage|temple|castle",text,re.I) or name.endswith(("寺","庙","祠","陵")):
        return "文化",43,"了解当地历史与建筑"
    if re.search("科技馆|科学技术馆|科学馆|图书馆|水上乐园|主题公园|儿童公园|游乐园|动物园|水族馆|体育公园",text):
        return "",0,""
    if re.search("博物馆|博物院|美术馆|美術館|博物館|艺术馆|museum|gallery",text,re.I):
        return "文化",30,"参观展览与馆藏"
    if re.search("雪山|草原|峡谷|溪谷|冰川|海滩|海岸|沙滩|瀑布|湿地|湖泊|湖畔|山景|森林|国家公园|自然保护区|洱海|风景区|海岛|风景名胜|植物园|湖景|海景|山水|山谷|waterfall|national park|beach|lake",text,re.I) or name.endswith("湖"):
        return "自然",43,"欣赏当地自然风光"
    if re.search("公园|花园|公園|观景台|滨江|滨河|步道|garden|park",text,re.I):
        return "自然",24,"户外漫步与观景"
    if theme=="自然":
        return "自然",16,"户外游览"
    return "",0,""


def theme_weight(p,trip):
    if p.theme=="美食":
        return 0
    tag,weight,_ = focus(p.name,p.category,p.theme)
    photo = photo_weight(p) if "摄影" in trip.themes else 0
    if tag and tag in trip.themes:
        if tag=="文化" and re.search("市博物|省博物|自治区博物|州博物|历史博物|地方史",p.name):
            return weight+18
        return weight + photo//2
    return photo


def prepare(city, places, trip):
    places = tuple(p if p.theme=="美食" else replace(p, minutes=round(
        (p.minutes if p.id.startswith("highlight-") else profile(p.name,p.category)[0])
        * {"慢游":1.2,"适中":1,"充实":.85}[trip.pace]/5)*5) for p in places)
    remote = [Place(**r["place"]) for r in city.get("excursions",[]) if r["auto"]]
    candidates = [p for p in places if p.theme!="美食" and not p.id.startswith("idea-")]
    candidates.sort(key=lambda p:(p.name not in trip.must, not activity(p.name), not p.id.startswith("wiki-")))
    if city.get("country_code"):
        ranked = sorted(remote+candidates, key=lambda p: (p.name not in trip.must,-theme_weight(p,trip)))
        city["interest"] = signals(tuple(_shortlist(ranked, trip, 40)))
    for r in city.get("excursions",[]):
        r["priority"] = city.get("interest",{}).get(r["place"]["id"],{}).get("score",0)
        if r["place"]["id"] in {p.id for p in remote} and r["place"]["category"] != "观景台":
            r["priority"] += 20
    return places


def ordinary_park(p):
    """A generic green space has a smaller theme signal than a scenic destination."""
    return (bool(re.search("公园|公園|花园|花園|park$", p.name, re.I))
            and not re.search("国家|森林|湿地|地质|遗址|植物|风景|海滨|national", p.name, re.I))


def landmark_weight(p, city):
    """Evidence of destination-specific interest, independent of travel mode."""
    if p.latitude is None or p.id.startswith(("idea-", "meal-", "flex-")):
        return 0
    local = city["name"].removesuffix("市")
    buzz = city.get("interest",{}).get(p.id,{}).get("score",0)
    if p.name in (local+"市博物馆", local+"博物馆", local+"博物院"):
        return 33
    if ordinary_park(p) and buzz < 12:
        return 0
    if re.search(r"石窟$|国家公园$|世界遗产$|国家级自然保护区$",p.name) and (activity(p.name) or buzz):
        return 40
    if p.source == "维基百科 · 城市精选" or buzz >= 12:
        return 20
    if activity(p.name) and re.search("古建|古城|古迹|遗址|风景区|博物馆", p.category):
        return 14
    return 0


def appeal(p, city):
    if p.theme=="美食":
        return 0 if p.id.startswith("meal-") else 6
    if p.id.startswith("idea-") and city.get("template"):
        return -120
    score = city.get("interest",{}).get(p.id,{}).get("score",0)
    if p.source=="维基百科 · 城市精选":
        score += 17
    if activity(p.name):
        score += 8 if ordinary_park(p) else 20
    if ordinary_park(p):
        score -= 10
    if re.search("站前广场|站前廣場|社区公园|街心公园|口袋公园|工业园区",p.name):
        score -= 22
    if re.search("博物馆|古城|古镇|美术馆|历史街区|国家公园|故宫",p.name):
        score += 7
    if p.latitude is None:
        score -= 6
    if p.category in ("雪山","山峰","冰川") and not activity(p.name):
        score -= 25
    return score


def connections(city, pool, trip):
    if not city.get("country_code"):
        return {}
    ranked = sorted((p for p in pool if p.latitude is not None and p.theme!="美食"),
                    key=lambda p:(p.name not in trip.must,-appeal(p,city)-theme_weight(p,trip),distance(city,vars(p))))
    return road_matrix(_shortlist(ranked, trip, 12))


def transfer(origin, dest, roads):
    leg = travel(origin,dest)
    minutes = roads.get((origin.id,dest.id))
    if minutes and leg["mode"]!="步行":
        leg.update(minutes=minutes+10, mode="驾车",source=f"{getattr(roads,'provider','OSRM')} 驾车时间含 10 分钟上下车余量，不含实时路况。")
    return leg


def annotate(item, city):
    p = item["place"]
    label = city.get("interest",{}).get(p["id"],{}).get("label","")
    item["interest"] = label
    item["activity"] = activity(p["name"]) or profile(p["name"],p["category"])[1]
    if city.get("template") and p["id"].startswith("idea-"):
        item["activity"] = "附近没有查到足够的可核实地点，这段时间可休息或延长上一站。"
        item["flexible"] = True
