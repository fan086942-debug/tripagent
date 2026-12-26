"""Local search leads. Only a linked page with a verified location can produce a map row."""
import math
import re

from international import ALIASES, CITIES
from map_cache import hourly_cache
from places import CITY_GUIDES

# Editorial title hints for a batched, exact lookup. No presumed coordinates,
# importance, opening hours or equivalence between similarly named places.
LEADS = {
    "昆明": "滇池|翠湖公园|云南省博物馆|西山森林公园",
    "苏州": "拙政园|留园|网师园|狮子林|沧浪亭|环秀山庄|艺圃|耦园|退思园",
    "北京": "故宫博物院|紫禁城|天坛|颐和园|圆明园|北海公园|景山公园|雍和宫|恭王府|北京鼓楼和钟楼",
    "西安": "大雁塔|小雁塔|西安城墙|西安碑林|陕西历史博物馆|大明宫|兴庆宫",
    "南京": "明孝陵|南京城墙|鸡鸣寺|南京博物院|瞻园|总统府 (南京)",
    "武汉": "黄鹤楼|归元寺|晴川阁|湖北省博物馆|武汉长江大桥",
    "广州": "陈家祠|镇海楼 (广州)|六榕寺|光孝寺 (广州)|沙面岛|越秀公园",
    "南昌": "滕王阁|绳金塔|江西省博物馆|八一广场",
    "洛阳": "龙门石窟|白马寺|洛阳博物馆|隋唐洛阳城",
    "大同": "云冈石窟|善化寺|华严寺 (大同)|大同古城墙",
    "维也纳": "美泉宫|霍夫堡皇宫|维也纳国家歌剧院|维也纳艺术史博物馆|维也纳自然史博物馆|维也纳市政厅|维也纳分离派展览馆",
    "伦敦": "威斯敏斯特宫|威斯敏斯特教堂|伦敦塔|大英博物馆|国家美术馆 (伦敦)|泰特现代艺术馆",
    "首尔": "景福宫|昌德宫|宗庙 (首尔)|德寿宫|国立中央博物馆|昌庆宫",
    "圣彼得堡": "冬宫|彼得保罗要塞|俄罗斯博物馆|喀山主教座堂 (圣彼得堡)|圣以撒主教座堂",
    "柏林": "博物馆岛|勃兰登堡门|柏林大教堂|柏林新博物馆|柏林旧博物馆",
    "布拉格": "布拉格城堡|查理大桥|老城广场 (布拉格)|圣维特主教座堂",
    "马德里": "普拉多博物馆|马德里王宫|丽池公园|马约尔广场 (马德里)",
    "巴塞罗那": "圣家堂|米拉之家|巴特略之家|桂尔公园|加泰罗尼亚音乐宫",
    "莫斯科": "莫斯科克里姆林宫|红场|特列季亚科夫画廊|普希金造型艺术博物馆",
    "曼谷": "曼谷大皇宫|玉佛寺 (曼谷)|卧佛寺 (曼谷)|曼谷国家博物馆",
    "新加坡": "新加坡植物园|新加坡国家博物馆|滨海湾花园|新加坡国家美术馆",
    "悉尼": "悉尼歌剧院|悉尼海港大桥|新南威尔士美术馆|澳大利亚博物馆",
    "纽约": "大都会艺术博物馆|现代艺术博物馆|中央公园|布鲁克林大桥|自由女神像",
    "大阪": "大阪城|大阪历史博物馆|四天王寺|住吉大社|国立国际美术馆",
}


# Exact lookup spellings, not static POIs. Keep the title reference separate
# from the actual map provider and its URL when a coordinate is returned.
_MAP_TERMS = {"景福宫": "경복궁", "颐和园": "颐和园", "艺圃": "艺圃", "滇池": "滇池"}


def map_hint(titles):
    from urllib.parse import quote
    for title in titles:
        if title in _MAP_TERMS:
            return dict(title=title, term=_MAP_TERMS[title],
                        reference="https://zh.wikipedia.org/wiki/" + quote(title))


def local_titles(city):
    name = city["name"].removesuffix("市")
    name = ALIASES.get(name.casefold(), name)
    if name not in CITY_GUIDES and name not in LEADS:
        return ()
    if city.get("country_code") != CITIES.get(name, ("CN",))[0]:
        return ()
    titles = CITY_GUIDES[name][2] if name in CITY_GUIDES else LEADS[name]
    return tuple(titles.split("|"))


def pending(city, places, trip):
    titles = local_titles(city)
    known = {p.name for p in places if p.latitude is not None}
    terms = dict.fromkeys(re.sub(r"(周边|沿岸|河畔)$", "", t) for t in titles)
    return tuple(sorted((t for t in terms if t not in known and not any(x in t for x in trip.avoid)),
                        key=lambda t: t not in trip.must))[:20]


@hourly_cache(128)
def resolve_cached(titles, language="zh"):
    from discovery import _wiki_json
    if not titles:
        return ()
    response = _wiki_json(language, dict(action="query",titles="|".join(titles),redirects=1,
        converttitles=1, prop="coordinates|pageprops|langlinks", coprimary="primary",
        lllang="en",lllimit=50, format="json"))
    if "error" in response:
        raise ValueError("landmark lookup unavailable")
    query = response.get("query", {})
    links = {p["from"]:p["to"] for group in ("normalized","converted","redirects")
             for p in query.get(group,[]) if "from" in p and "to" in p and "tofragment" not in p}
    requested = {}
    for title in titles:
        key = title
        for _ in range(4):
            if key not in links:
                break
            key = links[key]
        requested.setdefault(key,[]).append(title)
    hits = []
    for page in query.get("pages",{}).values():
        name = page.get("title")
        if (name not in requested or "disambiguation" in page.get("pageprops",{})
                or page.get("ns",0) != 0 or not page.get("coordinates") or not page.get("pageid")):
            continue
        point = page["coordinates"][0]
        lat,lon = point.get("lat"),point.get("lon")
        if (point.get("globe","earth")!="earth" or
                not all(type(v) in (int,float) and math.isfinite(v) for v in (lat,lon))
                or abs(lat)>90 or abs(lon)>180):
            continue
        aliases = [*requested[name],*(l["*"] for l in page.get("langlinks",[]) if l.get("*"))]
        tag = "tourism:museum" if re.search("博物|美术|美術",name) else (
            "leisure:park" if re.search("公园|公園|植物园|植物園",name) else "tourism:attraction")
        pid = str(page["pageid"])
        hits.append(dict(id=("wiki-" if language=="zh" else "wiki-"+language+"-")+pid,name=requested[name][0],aliases=tuple(dict.fromkeys([name,*aliases])),
                         tag=tag,latitude=lat,longitude=lon,country_code="",province="",
                         source="维基百科 · 地标坐标",source_url=f"https://{language}.wikipedia.org/?curid="+pid))
    return tuple(hits)
