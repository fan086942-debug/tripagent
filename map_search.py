"""On-demand WGS84 place search for the local TripAgent app."""
from map_cache import hourly_cache
import re
from threading import Lock
from urllib.parse import urlencode

from places import fetch_json, OSM_SOURCE
from boundaries import within_area


_lock = Lock()
_osm_types = {"N": "node", "W": "way", "R": "relation"}
_labels = {
    "peak": "山峰", "volcano": "火山", "lake": "湖泊", "water": "水域",
    "reservoir": "水库", "glacier": "冰川", "waterfall": "瀑布",
    "attraction": "景点", "viewpoint": "观景台", "park": "公园",
    "museum": "博物馆", "station": "车站", "stop": "站点",
    "hotel": "酒店", "restaurant": "餐厅", "beach": "海滩",
    "city": "城市", "town": "城镇", "village": "村落",
}


def _local_name(text):
    # Multilingual labels in Xinjiang often repeat the name in several scripts.
    localized = re.search(r"^[A-Za-z][^(（]+[(（]([一-鿿]{3,})[)）]$",text)
    if localized:
        return localized[1]
    text = re.split(r"(?<=[一-鿿])\s*[(（][\u0600-\u06ff]",text)[0]
    return re.split(r"(?<=[一-鿿])\s+(?=[\u0600-\u06ff\u1800-\u18af])", text.strip())[0]


def _features(rows):
    results = {}
    for row in rows:
        try:
            p = row["properties"]
            name = _local_name(p["name"])
            if not name or p.get("type") == "street" or p.get("osm_key") in {"highway", "railway"}:
                continue
            lon, lat = map(float, row["geometry"]["coordinates"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            pid = f'{_osm_types[p["osm_type"]]}/{int(p["osm_id"])}'
            labels = (_local_name(p[k]) for k in ("country", "state", "county", "city", "district") if p.get(k))
            area = " · ".join(dict.fromkeys(labels))
            kind = _labels.get(p.get("osm_value"), "地点")
            results[pid] = dict(id=pid, name=name, area=area or f"{lat:.4f}, {lon:.4f}",
                                country_code=(p.get("countrycode") or "").upper(), province=p.get("state",""),
                                tag=f'{p.get("osm_key")}:{p.get("osm_value")}',
                                latitude=lat, longitude=lon, kind=kind,
                                tourism=p.get("osm_value") if p.get("osm_key") == "tourism" else None,
                                source=OSM_SOURCE + " · Photon",
                                source_url="https://www.openstreetmap.org/" + pid)
        except (AttributeError, KeyError, ValueError, TypeError):
            continue
    return results.values()


def _photon(term):
    url = "https://photon.komoot.io/api/?" + urlencode({"q": term, "limit": 12})
    results = _features(fetch_json(url, timeout=6)["features"])
    return sorted(results, key=lambda r: r["name"].casefold() != term.casefold())[:6]


_core_tags = ("tourism:attraction", "tourism:museum", "tourism:gallery", "tourism:theme_park",
              "tourism:zoo", "tourism:aquarium", "historic:castle", "historic:fort")
_outdoor_tags = ("leisure:park", "tourism:viewpoint", "natural:beach", "leisure:garden",
                 "amenity:marketplace", "historic:archaeological_site")


@hourly_cache(128)
def _visitor_group(lat, lon, tags, radius):
    params = dict(lat=lat, lon=lon, radius=radius, limit=50, osm_tag=tags)
    url = "https://photon.komoot.io/reverse?" + urlencode(params, doseq=True)
    try:
        with _lock:
            return tuple(row for row in _features(fetch_json(url, timeout=3)["features"])
                         if row["tag"] in tags)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ()


def visitor_sites(lat, lon, extended=False):
    """Separate green spaces from urban attractions on long trips to avoid crowding."""
    if not extended:
        return _visitor_group(lat, lon, _core_tags + _outdoor_tags, 12)
    return (_visitor_group(lat, lon, _core_tags, 20)
            + _visitor_group(lat, lon, _outdoor_tags, 20))


@hourly_cache(64)
def night_sites(lat,lon,country):
    term = "夜市" if country in ("CN","HK","TW","MO") else "night market"
    params = dict(q=term,lat=lat,lon=lon,limit=15,bbox=f"{lon-.18},{lat-.14},{lon+.18},{lat+.14}")
    try:
        with _lock:
            rows = fetch_json("https://photon.komoot.io/api/?"+urlencode(params),timeout=3)["features"]
        return tuple(r for r in _features(rows) if re.search("(夜市|night market)$",r["name"],re.I)
                     and r["tag"] in ("amenity:marketplace","tourism:attraction","amenity:food_court"))
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return ()


@hourly_cache(maxsize=64)
def _regional(lat, lon):
    # Photon caps reverse results; separate peaks from viewpoints so urban
    # viewpoints don't crowd out more distant mountain ranges.
    results = []
    for tags in (["water", "tourism:viewpoint"], ["natural"]):
        params = dict(lat=lat, lon=lon, radius=50, limit=50, osm_tag=tags)
        try:
            data = fetch_json("https://photon.komoot.io/reverse?" + urlencode(params, doseq=True), timeout=5)
            results.extend(_features(data["features"]))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            if results:
                break
            raise
    return tuple(results)


def regional_search(latitude, longitude, province="") -> list[dict]:
    """Find nature candidates within 50 km. Neither access nor opening is implied."""
    try:
        with _lock:
            results = _regional(round(float(latitude), 5), round(float(longitude), 5))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    area = re.split(r"[,，·]", province or "")[0].strip().removesuffix("省")
    origin = dict(latitude=float(latitude), longitude=float(longitude), province=area)
    ranked = {}
    for row in results:
        name = row["name"]
        if re.search("水库|水塘|隧道|水电站|污水|矿区|蓄水|工地|停车场|售票|游客中心|^观景平台$|^观景台$", name):
            continue
        if row["kind"] not in {"山峰", "湖泊", "水域", "冰川", "瀑布", "火山", "海滩", "观景台"}:
            continue
        if row["kind"] == "水域" and not name.endswith(("湖", "海", "错", "海子")):
            continue
        if not within_area(origin, row["latitude"], row["longitude"],
                           country=row["country_code"], province=row["province"]):
            continue
        scenic = bool(re.search("雪山|冰川|瀑布|湖$|景区|国家公园|海子$|峡谷|风景区", name))
        score = 10 * scenic + 5 * bool(row["tourism"]) + 3 * (row["kind"] == "湖泊") + int(bool(area) and area in row["area"])
        ranked.setdefault(name, (score, row))
    return [dict(r) for _, r in sorted(ranked.values(), key=lambda pair: -pair[0])[:32]]


def _wiki(term):
    params = dict(action="query", format="json", titles=term, prop="coordinates|description",
                  redirects=1, converttitles=1)
    pages = fetch_json("https://zh.wikipedia.org/w/api.php?" + urlencode(params), timeout=5)["query"]["pages"]
    for page in pages.values():
        if page.get("ns") != 0 or not page.get("coordinates"):
            continue
        coord = page["coordinates"][0]
        lat, lon = float(coord["lat"]), float(coord["lon"])
        if coord.get("globe") != "earth" or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        pid = str(int(page["pageid"]))
        return [dict(id="wiki-" + pid, name=page["title"], area=page.get("description") or f"{lat:.4f}, {lon:.4f}",
                     latitude=lat, longitude=lon, source="维基百科 · 条目坐标", kind="地点",
                     source_url="https://zh.wikipedia.org/?curid=" + pid)]
    return []


@hourly_cache(maxsize=128)
def _search(term):
    failures = 0
    for provider in (_photon, _wiki):
        try:
            results = provider(term)
            if results:
                return tuple(results)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            failures += 1
    if failures:
        raise ValueError("地图服务暂时不可用，请稍后重试。")
    return ()


def search_places(query: str) -> list[dict]:
    term = " ".join(query.split())
    if not term or len(term) > 100 or "|" in term:
        return []
    with _lock:
        return [dict(row) for row in _search(term)]
