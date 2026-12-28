"""Replaceable destination and routing data. Only configured endpoints are called."""
from dataclasses import dataclass
from map_cache import hourly_cache
from map_details import map_fields
from schemas import MAX_DAYS
import json
import math
import os
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from boundaries import within_area, province_at
import amap_service
from international import international_city, lookup_city

OSM_SOURCE = "© OpenStreetMap contributors"
OSM_URL = "https://www.openstreetmap.org/copyright"


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    category: str
    theme: str
    indoor: bool
    latitude: float | None
    longitude: float | None
    minutes: int
    opening: tuple[int, int] | None
    closed: tuple[int, ...]
    price: tuple[int, int] | None
    source: str
    source_url: str | None
    updated: str | None
    opening_note: str | None = None
    hours_url: str | None = None
    keytag: str | None = None
    rating: float | None = None
    opentime_week: str | None = None
    retrieval_channel: str | None = None

    def snapshot(self):
        row = vars(self).copy()
        for key in ("keytag", "rating", "opentime_week", "retrieval_channel"):
            if row[key] is None:
                del row[key]
        return row


def fetch_json(url, data=None, timeout=12):
    request = Request(url, data=data, headers={"User-Agent": "TripAgent/0.1 Local Travel Planner"})
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read(2_000_000))


@hourly_cache(maxsize=32)
def find_city(destination, country=""):
    foreign = international_city(destination, country)
    if foreign:
        return lookup_city(*foreign, fetch_json)
    from matching import PREFECTURES, split_region, namesakes
    province, term = split_region(destination)
    parent = ""
    choices = namesakes(destination)
    if len(choices)==1:
        choice = choices[0]
        inferred, _, parent = choice["area"].partition(" · ")
        # For a city supplied without a province, permit a missing admin1,
        # but reject an explicit conflicting province. Qualified choices stay strict.
        if destination != choice["label"] or not destination.endswith("市"):
            province = inferred
        term = choice["label"]
    district = term.endswith("区") and len(term)>=3 and not term.endswith(("地区","自治区","特区"))
    names = [term]
    if district:
        names.append(term[:-1])
    elif re.fullmatch(r"[一-鿿]{2,}", term):
        short = term.removesuffix("市")
        names = [short+"市",short] if short in PREFECTURES or term.endswith("市") else [short, short+"市"]
    fallback = None
    best = ()
    for name in names:
        query = urlencode({"name": name, "count": 25 if country or province else 6, "language": "zh", "format": "json"})
        try:
            matches = fetch_json("https://geocoding-api.open-meteo.com/v1/search?" + query, timeout=7).get("results", [])
        except OSError:
            if name == names[-1]:
                raise
            continue
        for row in matches:
            if not str(row.get("feature_code", "")).startswith("PPL"):
                continue
            if country and country.casefold() not in (row.get("country", "").casefold(), row.get("country_code", "").casefold()):
                continue
            if province and (not row.get("admin1","").startswith(province) or row.get("country_code","CN")!="CN"):
                continue
            if len(choices)==1 and not province and row.get("admin1") and not row["admin1"].startswith(inferred):
                continue
            if parent and (row.get("admin2") or "").removesuffix("市") != parent.removesuffix("市"):
                continue
            if len(names) == 1:
                return row
            if row["name"] == "吐鲁番县" and "吐鲁番" in names:
                return {**row, "name": "吐鲁番"}
            # A district seat may appear before a prefecture. An explicit 区
            # must never silently resolve to the namesake prefecture.
            code = row["feature_code"]
            if district:
                if row["name"] == term or (row["name"] == term[:-1] and code=="PPLA3"):
                    return dict(row,name=term,locality_level="区",parent=row.get("admin2"))
                continue
            if province and row["name"] not in names:
                continue
            population = row.get("population") or 0
            city = code in ("PPLA","PPLA2","PPLC") or (code=="PPL" and population>=50000)
            score = (row["name"] in names,city,code=="PPLA3",population,row["name"].endswith("市"))
            if score > best:
                fallback,best = row,score
        if best and best[0] and best[1]:
            return fallback
    if fallback:
        return fallback
    # Some GeoNames entries have only a Latin name, e.g. Jingdezhen.
    short = term.removesuffix("市")
    if short in PREFECTURES and country.casefold() in ("","cn","china","中国","中国大陆"):
        from pypinyin import lazy_pinyin
        spelling = "".join(lazy_pinyin(short))
        query = urlencode(dict(name=spelling, language="zh", count=20, countryCode="CN"))
        rows = fetch_json("https://geocoding-api.open-meteo.com/v1/search?"+query,timeout=6).get("results",[])
        hits = []
        for row in rows:
            if row.get("country_code")!="CN" or row.get("feature_code") not in ("PPLA2","PPLA","PPLC"):
                continue
            if row.get("name","").casefold() not in (short,short+"市",spelling):
                continue
            area = province_at(row.get("latitude"),row.get("longitude"))
            if not area or (province and area!=province) or not row.get("admin1","").startswith(area):
                continue
            hits.append(row)
        if len(hits)==1:
            return dict(hits[0],name=short)
    if country:
        raise ValueError("未找到与指定国家匹配的城市。也可输入两字母国家代码，例如 Paris, FR。")
    raise ValueError(f"未能定位「{destination}」，请核对地名或补充所在省市。")


NATURE_PATTERNS = (
    ("雪山", r"雪山"), ("山峰", r"[山峰峯]"), ("湖泊", r"湖泊?|洱海|[纳納]木[错錯]|[错錯]"),
    ("瀑布", r"瀑布"), ("峡谷", r"[峡峽]谷|[峡峽]"), ("冰川", r"冰川|冰河"),
    ("草原", r"草原|牧场|牧場"), ("湿地", r"[湿濕]地"), ("海滩", r"海[滩灘]|沙[滩灘]"),
    ("海岛", r"[岛島]|群[岛島]"), ("沙漠", r"沙漠|沙丘"), ("温泉", r"[温溫]泉"),
    ("自然保护区", r"自然保[护護][区區]"), ("景区", r"[风風]景[区區]|景[区區]"),
    ("公园", r"公[园園]|花[园園]|植物[园園]"),
)


def infrastructure(name):
    return name in {"广场","景区","公园","风景区","绿地","观景点"} or bool(re.search("排涝站|排灌站|蓄水池|污水处理|排污站|泵站|变电站|垃圾中转|垃圾填埋", name))


def landmark_kind(name: str) -> str:
    """A suffix is a search hint, never proof of a place's location."""
    if not isinstance(name, str):
        return ""
    title = name.strip()
    if len(title) < 2 or title in {"黄山", "黃山", "舟山", "佛山", "唐山", "中山", "乐山",
                                  "眉山", "鞍山", "马鞍山", "昆山", "芜湖", "青岛", "秦皇岛", "威海"}:
        return ""
    for kind, pattern in NATURE_PATTERNS:
        if re.search(rf"(?:{pattern})$", title):
            return kind
    return ""


def lookup_landmark(name: str) -> Place | None:
    """Use a single exact page title. Never guess from a search result or a city centroid."""
    if not isinstance(name, str):
        return None
    name = name.strip()
    kind = landmark_kind(name)
    if not kind or len(name) > 100 or re.search(r"[|:#\x00-\x1f]", name):
        return None
    query = urlencode({"action": "query", "format": "json", "formatversion": 2, "titles": name,
                       "prop": "coordinates|pageprops", "ppprop": "disambiguation", "coprimary": "primary"})
    try:
        pages = fetch_json("https://zh.wikipedia.org/w/api.php?" + query, timeout=5)["query"]["pages"]
        if len(pages) != 1:
            return None
        page = pages[0]
        if (page["title"] != name or page["ns"] != 0 or "disambiguation" in page.get("pageprops", {})
                or any(key in page for key in ("missing", "invalid", "redirect"))):
            return None
        point, = page["coordinates"]
        lat, lon = float(point["lat"]), float(point["lon"])
        if point.get("globe", "earth") != "earth" or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None
        pid = str(int(page["pageid"]))
    except (OSError, KeyError, ValueError, TypeError, AttributeError, OverflowError):
        return None
    return Place("wiki-" + pid, name, kind, "自然", False, lat, lon, 120, None, (), None,
                 "维基百科 · 景点坐标，非游览入口", "https://zh.wikipedia.org/?curid=" + pid, None)


@hourly_cache(maxsize=16)
def osm_places(latitude, longitude):
    selectors = (
        '["tourism"~"museum|gallery|attraction|viewpoint|zoo|aquarium"]',
        '["leisure"~"park|garden"]',
        '["natural"~"^(peak|valley|beach|glacier|wetland|volcano)$"]',
        '["water"="lake"]',
        '["waterway"="waterfall"]',
        '["amenity"~"^restaurant$|^food_court$"]',
    )
    around = f"(around:4500,{float(latitude):.5f},{float(longitude):.5f})"
    query = "[out:json][timeout:14];"
    for selector in selectors:
        query += f'nwr{around}{selector}["name"];out center 38;'
    endpoint = os.getenv("TRIPAGENT_OVERPASS_URL", "https://overpass-api.de/api/interpreter")
    response = fetch_json(endpoint + "?" + urlencode({"data": query}), timeout=9)
    if response.get("remark"):
        raise ValueError("Overpass returned an incomplete response")
    rows = response["elements"]
    result = {}
    for row in rows:
        tags = row["tags"]
        location = row.get("center", row)
        category = tags.get("tourism") or tags.get("leisure") or tags.get("amenity")
        theme, label = {
            "museum": ("文化", "博物馆"), "gallery": ("文化", "展馆"),
            "viewpoint": ("摄影", "观景台"), "park": ("自然", "公园"), "garden": ("自然", "花园"),
            "restaurant": ("美食", "餐厅"), "food_court": ("美食", "美食广场"),
            "zoo": ("休闲", "动物园"), "aquarium": ("休闲", "水族馆"),
        }.get(category, ("文化", "景点"))
        name = tags.get("name:zh") or tags["name"]
        natural = {"peak": "山峰", "valley": "山谷", "beach": "海滩", "glacier": "冰川",
                   "wetland": "湿地", "volcano": "火山"}.get(tags.get("natural"))
        if tags.get("water") == "lake":
            natural = "湖泊"
        elif tags.get("waterway") == "waterfall":
            natural = "瀑布"
        if natural:
            theme, label = "自然", landmark_kind(name) or natural
        pid = f'{row["type"]}/{row["id"]}'
        place = Place(pid, name, label, theme, category in {"museum", "gallery", "aquarium", "restaurant", "food_court"},
                      location["lat"], location["lon"], 60 if theme == "美食" else 75,
                      None, (), None, OSM_SOURCE, f"https://www.openstreetmap.org/{pid}", None,
                      tags.get("opening_hours"))
        result.setdefault(name.casefold(), place)
    return tuple(result.values())


@hourly_cache(32, fallback=tuple, source="places.nearby.wiki")
def _nearby_wiki(latitude, longitude):
    query = urlencode({"action": "query", "list": "geosearch", "gscoord": f"{latitude}|{longitude}",
                       "gsradius": 9500, "gslimit": 450, "format": "json"})
    entries = fetch_json("https://zh.wikipedia.org/w/api.php?" + query, timeout=7)["query"]["geosearch"]
    types = [("文化", "博物馆|美术馆|艺术馆|展览馆|纪念馆|图书馆|美術館|博物館"),
             ("休闲", "动物园|水族馆|游乐园|科学馆|海洋馆|動物園|水族館"),
             ("文化", "古城|老街|古镇|古村|历史街区|故城|文庙|祠堂|古迹|城墙|遗址公园|旧址纪念馆|非遗|民俗|书院|会馆"),
             ("摄影", "广场|古城|城堡|观景台|步行街|大桥|灯塔|廣場|大橋"),
             ("文化", "教堂|修道院|神社|寺庙|故居|王宫|大寺|寺$|宮殿|宫殿")]
    result = []
    for entry in entries:
        name = entry["title"]
        if re.search("拆除|车站|地铁站|事件|事故|车厂|已拆|大火", name):
            continue
        if re.search("遗址|旧址",name) and not re.search("公园|纪念馆|博物馆|景区",name):
            continue
        kind = landmark_kind(name)
        if kind:
            pid = str(entry["pageid"])
            result.append(Place("wiki-" + pid, name, kind, "自然", False,
                                entry["lat"], entry["lon"], 90, None, (), None,
                                "维基百科 · 附近条目", "https://zh.wikipedia.org/?curid=" + pid, None))
            continue
        for theme, pattern in types:
            match = re.search(pattern, name)
            if match:
                pid = str(entry["pageid"])
                result.append(Place("wiki-" + pid, name, match[0], theme, theme == "文化" and pattern == types[0][1],
                                    entry["lat"], entry["lon"], 75, None, (), None, "维基百科 · 附近条目",
                                    "https://zh.wikipedia.org/?curid=" + pid, None))
                break
    return tuple(result[:80])


@hourly_cache(32, fallback=tuple, source="places.nearby.osm")
def _nearby_osm(latitude, longitude):
    return osm_places(latitude, longitude)


def nearby(latitude, longitude):
    # Cache each provider separately: a partial result must not suppress recovery.
    result = _nearby_wiki(latitude, longitude)
    if len(result) >= 6:
        return result
    by_name = {p.name: p for p in result}
    for place in _nearby_osm(latitude, longitude):
        by_name.setdefault(place.name, place)
    return tuple(by_name.values())


def _clear_nearby():
    _nearby_wiki.cache_clear()
    _nearby_osm.cache_clear()
    osm_places.cache_clear()


nearby.cache_clear = _clear_nearby


def destination_location(destination):
    from localities import baisha_anchor, near_anchor, is_locality, resolve_locality, SCENIC_SUFFIXES
    city_name, _, country = destination.replace("，", ",").partition(",")
    from matching import namesakes, PREFECTURES, split_region
    from localities import administrative_location
    foreign = international_city(city_name, country)
    local_name = city_name.strip()
    domestic = country.strip().casefold() in ("","中国","中国大陆","china","cn")
    scenic = domestic and local_name.endswith(SCENIC_SUFFIXES)
    located = None if foreign or scenic else amap_service.geocode(local_name, country.strip())
    anchor = baisha_anchor(destination)
    if located and (not anchor or near_anchor(anchor,located) and located["name"] == anchor["name"]):
        return located
    options = namesakes(destination)
    choice = options[0] if len(options)==1 else None
    if foreign:
        city = find_city(city_name.strip(), country.strip())
    elif choice and choice["label"].endswith(("区","县")):
        province, _, parent = choice["area"].partition(" · ")
        city = None
        if choice["label"].endswith("区"):
            try:
                city = find_city(choice["name"], country.strip())
            except (ValueError, OSError):
                pass
        if not city:
            city = administrative_location(province, parent, choice["label"])
        if not city:
            raise ValueError("暂未核实所选区县的地图位置，请换用所在城市或稍后重试。")
    elif domestic and is_locality(local_name) and split_region(local_name)[1] not in PREFECTURES:
        city = resolve_locality(local_name, strict=True)
        if not city:
            raise ValueError("未查到与该名称及行政区划匹配的地点，请补充所在省市或区县。")
    else:
        city = find_city(city_name.strip(), country.strip())
    return {"name": city["name"], "latitude":city["latitude"], "longitude":city["longitude"],
            "timezone":"Asia/Shanghai" if city.get("country_code")=="CN" else city.get("timezone"),
            "country_code":city.get("country_code",""), "level":city.get("locality_level","城市"),
            "province":city.get("admin1",""), "region": ", ".join(dict.fromkeys(x for x in
            (city.get("parent"), city.get("admin1"), city.get("country")) if x))}


def online_destination(destination):
    city = destination_location(destination)
    rows = amap_service.search(city,(city["latitude"],city["longitude"]),"sights")
    if rows:
        from visits import _visitor_type
        places=[]
        for row in rows:
            kind=_visitor_type(row)
            if kind:
                places.append(Place(row["id"],row["name"],*kind,row["latitude"],row["longitude"],
                                    75,None,(),None,row["source"],row["source_url"],None, **map_fields(row)))
        if len(places)>=6:
            return city,tuple(places)
        known={p.name for p in places}
        return city,tuple(places)+tuple(p for p in nearby(city["latitude"],city["longitude"]) if p.name not in known)
    return city, nearby(city["latitude"], city["longitude"])


def travel(origin, destination):
    if origin.latitude is None or destination.latitude is None:
        return {"mode": "交通待定", "minutes": 40, "distance": None, "walk_km": 0,
                "price": None, "source": "预留 40 分钟 · 实际路线待查", "estimated": False}
    lat1, lat2 = math.radians(origin.latitude), math.radians(destination.latitude)
    d_lon = math.radians(destination.longitude - origin.longitude)
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    km = round(12742 * math.asin(math.sqrt(min(a, 1))) * 1.35, 2)
    walk = km <= 1.6
    return {"mode": "步行" if walk else "市内交通", "minutes": max(5, math.ceil(km * 15)) if walk else math.ceil(15 + km * 4),
            "distance": km, "walk_km": km if walk else .25,
            "price": (0, 0) if walk else None,
            "source": "地点坐标距离估算 · 含绕行余量", "estimated": True}

# These are editorial suggestions only. No unverified prices, coordinates or opening times.
CITY_GUIDES = {
    "乌鲁木齐": ("新疆, 中国", ("Urumqi", "Ürümqi"), "新疆维吾尔自治区博物馆|乌鲁木齐市博物馆|新疆美术馆|新疆科技馆|新疆地质矿产博物馆|红山公园|新疆国际大巴扎|水磨沟公园|人民公园|南湖市民广场|二道桥|乌鲁木齐植物园|鲤鱼山公园|新疆民街|雅玛里克山森林公园"),
    "喀什": ("新疆, 中国", ("Kashgar", "Kashi"), "喀什地区博物馆|喀什古城展览馆|喀什古城|香妃园|盘橐城|东湖公园|艾提尕尔广场|高台民居|人民公园|克孜勒苏河畔|吾斯塘博依路|喀什大巴扎|喀什人民广场|九龙泉湿地公园|帽子巴扎"),
    "吐鲁番": ("新疆, 中国", ("Turpan", "Tulufan"), "吐鲁番博物馆|坎儿井博物馆|驼铃酒庄博物馆|苏公塔|交河故城|葡萄沟|高昌故城|交河驿·坎儿井源|吐鲁番市青年路葡萄长廊|火焰山景区|柏孜克里克千佛洞|坎儿井民俗园|阿斯塔那古墓群|艾丁湖|吐鲁番沙漠植物园"),
    "巴黎": ("法国", ("Paris",), "卢浮宫|奥赛博物馆|橘园美术馆|罗丹博物馆|蓬皮杜中心周边|杜乐丽花园|塞纳河畔|卢森堡公园|蒙马特街区|埃菲尔铁塔周边|凯旋门|玛黑区|皇家宫殿花园|西岱岛|圣马丁运河"),
    "东京": ("日本", ("Tokyo", "東京"), "东京国立博物馆|国立西洋美术馆|森美术馆|三鹰之森吉卜力美术馆|日本科学未来馆|上野公园|浅草寺|隅田川沿岸|代代木公园|明治神宫|银座街区|新宿御苑|涩谷路口|谷中银座|台场海滨公园"),
    "成都": ("中国", ("Chengdu",), "成都博物馆|四川博物院|成都自然博物馆|四川美术馆|成都美术馆|人民公园|宽窄巷子|锦里|浣花溪公园|望江楼公园|文殊院|杜甫草堂|武侯祠|东郊记忆|九眼桥"),
    "京都": ("日本", ("Kyoto",), "京都国立博物馆|京都国际漫画博物馆|京都铁道博物馆|京都水族馆|京都文化博物馆|鸭川沿岸|清水寺|伏见稻荷大社|岚山竹林|祇园|二条城|南禅寺|哲学之道|金阁寺|八坂神社"),
    "上海": ("中国", ("Shanghai",), "上海博物馆|上海自然博物馆|中华艺术宫|上海天文馆|上海当代艺术博物馆|外滩|苏州河沿岸|武康路|豫园|安福路|徐汇滨江|世纪公园|田子坊|愚园路|北外滩"),
    "罗马": ("意大利", ("Rome", "Roma"), "卡比托利欧博物馆|博尔盖塞美术馆|罗马国家博物馆|MAXXI 美术馆|巴贝里尼宫|古罗马广场|斗兽场|台伯河畔|西班牙广场|特雷维喷泉|万神殿|纳沃纳广场|博尔盖塞公园|特拉斯提弗列街区|人民广场"),
}


def load_destination(destination, minimum=6):
    guide = next((name for name, (_, aliases, _) in CITY_GUIDES.items()
                  if destination.removesuffix("市").casefold() in [s.casefold() for s in (name, *aliases)]), None)
    city, points = online_destination(destination)
    if "latitude" in city:
        points = tuple(p for p in points if within_area(city, p.latitude, p.longitude))
        # nearby() stops at the encyclopedia when it finds six sites. For longer
        # trips try actual mapped attractions before adding editorial suggestions.
        if 6 <= len(points) < minimum and all(p.id.startswith("wiki-") for p in points):
            mapped = _nearby_osm(city["latitude"], city["longitude"])
            seen = {p.name.casefold() for p in points}
            points += tuple(p for p in mapped if p.theme != "美食" and p.name.casefold() not in seen
                            and within_area(city, p.latitude, p.longitude))
    if len([p for p in points if p.theme != "美食"]) >= minimum:
        return city, points + meal_slots()
    if guide:
        region, _, names = CITY_GUIDES[guide]
        city.update(name=guide, region=region, guide=True)
    else:
        city["template"] = True
        names = "地方博物馆探索|城市艺术展览|本地手作体验|街区书店慢逛|城市文化空间探访|城市绿地散步|老街建筑漫步|街头摄影|探索当地市集|公园野餐|城市地标打卡|街巷采风|日落观景|户外休闲|社区漫游"
    source = "TripAgent · 城市灵感清单，需核实" if guide else "通用活动建议 · 具体地点待选择"
    choices = []
    for i, name in enumerate(names.split("|")):
        theme = "文化" if i < 5 else ("自然", "摄影", "文化", "休闲")[i % 4]
        indoor = i < 5
        if guide and region == "新疆, 中国":
            indoor = name.endswith("馆")
            theme = "自然" if re.search("公园|山景区|植物园|湖|湿地|河畔|葡萄沟", name) else "文化"
        choices.append(Place(f"idea-{i}", name, theme, theme, indoor, None, None, 80,
                             None, (), None, source, None, None))
    names_found = {p.name for p in points}
    return city, tuple(points) + tuple(p for p in choices if p.name not in names_found) + meal_slots()


def meal_slots():
    # Each day needs a distinct slot ID. These are generic meals near that day's
    # visits, not claims about a particular restaurant or menu.
    return tuple(Place(f"meal-{i}", f"附近午餐（{i+1}）", "午餐建议", "美食", True, None, None, 60, None, (), None,
                       "餐饮时段 · 餐厅待选择", None, None)
                 for i in range(MAX_DAYS))
