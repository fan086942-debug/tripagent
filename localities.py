"""Exact Chinese locality lookup. Preserve ambiguous hits for user selection."""
from map_cache import hourly_cache
import re
from threading import Lock
from urllib.parse import urlencode


_PROVINCES = (
    "北京|上海|天津|重庆|河北|山西|辽宁|吉林|黑龙江|江苏|浙江|安徽|福建|江西|山东|河南|湖北|湖南|"
    "广东|海南|四川|贵州|云南|陕西|甘肃|青海|内蒙古|广西|西藏|宁夏|新疆"
)
_lock = Lock()
_subdivision = re.compile(r"(?:维吾尔自治区|回族自治区|壮族自治区|自治区|自治州|自治县|省|市|县|区|镇|乡|街道)$")

# Settlement centres from © OpenStreetMap contributors (Photon, 2026-12-25).
# https://www.openstreetmap.org/copyright
# Photon may omit county labels, or use the doubled suffix 乌镇镇. Retain
# the complete administrative chain for matching, not just the displayed name.
# These rows supply geocoding only, never itinerary POIs or ranking signals.
_CENTRES = (
    (("广西壮族自治区","桂林市"),"阳朔县",("阳朔",),24.7815129,110.4920133,"node/2703829559"),
    (("浙江省","嘉兴市","桐乡市"),"乌镇",("乌镇镇",),30.7464875,120.4819022,"node/1828592333"),
    (("安徽省","黄山市","黟县"),"宏村",(),30.004784,117.9847312,"node/8431964966"),
    (("浙江省","嘉兴市","嘉善县"),"西塘镇",("西塘",),30.941703,120.8870808,"relation/18439179"),
    (("江苏省","苏州市","昆山市"),"周庄镇",("周庄",),31.1317907,120.8355975,"relation/7783377"),
)


def locality_centre(name):
    requested = re.sub(r"[\s·，,]+", "", name).removeprefix("中国")
    for labels, label, aliases, lat, lon, osm in _CENTRES:
        if any(requested.endswith(term) and _matches(requested[:-len(term)], labels)
               for term in (label, *aliases)):
            return dict(name=label, admin1=labels[0], country="中国", country_code="CN",
                        parent=" · ".join(labels[1:]), qualified_name="".join(labels)+label,
                        locality_level=label[-1], latitude=lat, longitude=lon,
                        source="© OpenStreetMap contributors · Photon",
                        source_url="https://www.openstreetmap.org/"+osm)


SCENIC_SUFFIXES = ("古城", "古镇", "古村", "古寨", "风景区", "风景名胜区", "旅游区", "景区")


def is_locality(name: str) -> bool:
    return bool(locality_centre(name)) or name.strip() not in ("新乡", "萍乡", "桐乡", "凭祥", "景德镇") and bool(
        re.fullmatch(r".{1,98}(?:乡|镇|村|寨|县|街道)", name.strip())
        or (len(name.strip()) >= 4 and name.strip().endswith(SCENIC_SUFFIXES)))


def _label(text):
    return re.split(r"(?<=[一-鿿])\s+(?=[\u0600-\u06ff\u1800-\u18af\u0f00-\u0fff])", text.strip())[0]


@hourly_cache(maxsize=96)
def _query(term):
    from places import fetch_json
    params = urlencode({"q":term, "limit":50})
    return fetch_json("https://photon.komoot.io/api/?" + params, timeout=6)["features"]


def _prefixes(labels):
    # Photon may omit '市' or one of the intermediate administrative levels.
    parts = {""}
    for label in labels:
        parts.update(x + suffix for x in tuple(parts) for suffix in (label, _subdivision.sub("", label)))
    return parts


def _matches(prefix, labels):
    return prefix in _prefixes(labels)


def locality_names():
    """Known settlement names with optional city/county qualifiers.

    Province is parsed by the route tokenizer so an explicit different
    province is preserved for lookup instead of silently substituting ours.
    """
    return {prefix + term
            for labels, label, aliases, *_ in _CENTRES
            for prefix in _prefixes(labels[1:])
            for term in (label, *aliases)}


def _parse(row, requested):
    data = row["properties"]
    name = _label(data["name"])
    if not name or not requested.endswith(name) or data.get("countrycode") != "CN":
        return
    key, value = data["osm_key"], data["osm_value"]
    if not ((key == "place" and value in {"town", "village", "hamlet", "city", "suburb",
                                           "neighbourhood", "locality", "county", "quarter"})
            or (key == "boundary" and value == "administrative")
            or (key == "tourism" and value == "attraction" and name.endswith(("寨", "村", *SCENIC_SUFFIXES)))):
        return
    state = _label(data.get("state", ""))
    if not state:
        return
    labels = [_label(data[k]) for k in ("county", "city", "district", "locality") if data.get(k)]
    parents = list(dict.fromkeys(s for s in labels if s and s not in (name, state)))
    # Photon sometimes puts a 县 in county before its enclosing prefecture in city.
    if len(parents) >= 2 and parents[0].endswith("县") and parents[1].endswith("市"):
        parents[0], parents[1] = parents[1], parents[0]
    if not _matches(requested[:-len(name)], [state, *parents]):
        return
    lon, lat = map(float, row["geometry"]["coordinates"])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return
    osm_type = {"N": "node", "W": "way", "R": "relation"}[data["osm_type"]]
    level = "街道" if name.endswith("街道") else "村寨" if name.endswith("寨") else name[-1]
    return dict(name=name, admin1=state, country="中国", country_code="CN", parent=" · ".join(parents),
                qualified_name=state+"".join(parents)+name, locality_level=level,
                latitude=lat, longitude=lon, source="© OpenStreetMap contributors · Photon",
                source_url=f"https://www.openstreetmap.org/{osm_type}/{int(data['osm_id'])}")


def baisha_anchor(name):
    """OSM place node, B6 Photon replay. A bare namesake is not sufficient."""
    requested = re.sub(r"[\s·，,]+", "", name).removeprefix("中国")
    if re.fullmatch(r"云南省?丽江市?(?:玉龙(?:纳西族自治县|县)?)?白沙镇", requested):
        return dict(name="白沙镇", admin1="云南省", parent="丽江市 · 玉龙纳西族自治县",
                    qualified_name="云南省丽江市玉龙纳西族自治县白沙镇", locality_level="镇",
                    country="中国", country_code="CN", latitude=26.9571939, longitude=100.2172013,
                    source="© OpenStreetMap contributors · Photon",
                    source_url="https://www.openstreetmap.org/node/1753861048")


def near_anchor(centre, point):
    from math import isfinite
    from scenic import distance
    return (all(isinstance(point.get(k), (float,int)) and isfinite(point[k])
                for k in ("latitude","longitude")) and distance(centre, point) <= 5)


def _tourism_centres(requested):
    """One exact POI lookup. The administrative parent is context, never the destination."""
    import amap_service as amap
    if not requested.endswith(("村","寨",*SCENIC_SUFFIXES)) or requested in SCENIC_SUFFIXES:
        return [], False
    if (not re.fullmatch(r"[\u3400-\u9fff]{2,80}",requested)
            or requested.startswith(("香港","澳门","台湾")) or not amap.key()):
        return [], False
    data = amap._request("v5/place/text", keywords=requested, page_size=25)
    if not data or not isinstance(data.get("pois"),list):
        return [], True
    hits = {}
    for row in amap._rows(data,"pois"):
        title = row.get("name")
        if not isinstance(title,str) or not re.fullmatch(r"(?:11|19)\d{4}",str(row.get("typecode",""))):
            continue
        # Keep the requested suffix. Never turn 松溪古镇 into 松溪 town or a nearby gate.
        names = [title, re.sub(r"(?:旅游景区|风景名胜区|风景区|景区)$","",title)]
        label = next((s for s in names if len(s)>=2 and requested.endswith(s)
                      and s.endswith(("村","寨",*SCENIC_SUFFIXES))),None)
        if not label or label in SCENIC_SUFFIXES or re.search("建设中|暂停开放|不对外开放",title):
            continue
        point = amap._point(row)
        state = row.get("pname")
        area = amap.province_at(*point) if point else None
        if not area or not isinstance(state,str) or not state.startswith(area):
            continue
        parents = list(dict.fromkeys(p for p in (row.get("cityname"),row.get("adname"))
                                    if isinstance(p,str) and p and p not in (state,label)))
        if not parents or not _matches(requested[:-len(label)], [state,*parents]):
            continue
        qualified = state+"".join(parents)+label
        centre = dict(name=label,admin1=state,parent=" · ".join(parents),
                        country="中国",country_code="CN",qualified_name=qualified,
                        locality_level=label[-1] if label.endswith(("镇","村","寨")) else "景区",
                        latitude=point[0],longitude=point[1],source="高德地图")
        # Same display label cannot disambiguate distant POIs inside a single county.
        if qualified in hits and not near_anchor(hits[qualified],centre):
            raise ValueError("同一区县有多个同名地点，请补充所在乡镇或更完整的景区名称。")
        hits.setdefault(qualified,centre)
    return list(hits.values()), False


def locality_candidates(name: str, *, strict=False) -> list[dict]:
    if not is_locality(name):
        return []
    requested = re.sub(r"[\s·，,]+", "", name).removeprefix("中国")
    centre = locality_centre(name)
    if centre and requested not in (centre["name"], centre["name"].removesuffix("镇").removesuffix("县")):
        return [centre]
    short = re.sub(rf"^(?:{_PROVINCES})(?=.{{3,}}$)", "", requested)
    short = re.sub(r"^.*(?:自治区|自治州|省|市|县|区|镇|乡|街道)(?=.{2,}$)", "", short)
    terms = [centre["name"] if centre else short]
    if not centre and len(short) >= 5:
        # Search for the settlement first; keep the entire input for _parse().
        # This also reuses the same cached response as the unqualified query.
        from matching import PREFECTURES
        prefix = max((s for s in PREFECTURES if short.startswith(s) and len(short)-len(s)>=3),
                     default="", key=len)
        if prefix:
            terms.insert(0, short[len(prefix):])
    if short == requested and len(short) >= 5:
        # Informal prefixes like 丽江白沙镇 don't include the administrative suffix.
        terms.append(short[2:])
    elif short != requested:
        terms.append(short[2:] if len(short) >= 5 else requested)
    terms.append(requested)
    fallback = baisha_anchor(name)
    unavailable = False
    if not centre and not fallback:
        mapped, unavailable = _tourism_centres(requested)
        if mapped:
            return mapped
    for term in dict.fromkeys(terms):
        try:
            with _lock:
                rows = _query(term)
        except (OSError, ValueError, KeyError, TypeError):
            unavailable = True
            if fallback:
                return [fallback]
            continue
        hits = {centre["qualified_name"]: centre} if centre else {}
        for row in rows:
            try:
                match = _parse(row, centre["name"] if centre else requested)
            except (KeyError, ValueError, TypeError, AttributeError):
                continue
            if match:
                if fallback and not near_anchor(fallback, match):
                    continue
                if centre and match["admin1"] == centre["admin1"] and (
                        match["parent"] == centre["parent"].split(" · ")[0] or
                        match["source_url"] == centre["source_url"]):
                    continue
                hits.setdefault(match["qualified_name"], match)
        if hits:
            return list(hits.values())
    if fallback:
        return [fallback]
    if strict and unavailable and not centre:
        raise ValueError("乡镇定位服务超时或暂时不可用，请补充省市、区县后重试。")
    return [centre] if centre else []


def administrative_location(province, parent, label):
    # Some municipalities only have a city field. Never trust a bare name
    # from a fuzzy search when a specific parent was chosen.
    try:
        with _lock:
            rows = _query(label)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    for row in rows:
        try:
            p = row["properties"]
            if p.get("countrycode") != "CN" or p.get("name") != label:
                continue
            if not (p.get("osm_key") == "place" and p.get("osm_value") in {"city","town","district","county","suburb"}
                    or p.get("osm_key") == "boundary" and p.get("osm_value") == "administrative"):
                continue
            state = p.get("state") or p.get("city") or ""
            if not state.startswith(province):
                continue
            if parent and not any(_subdivision.sub("",p.get(k) or "") == parent.removesuffix("市")
                                  for k in ("city","county","district")):
                continue
            lon,lat = map(float,row["geometry"]["coordinates"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            return dict(name=label,admin1=province,country="中国",country_code="CN",
                        parent=parent,locality_level=label[-1],latitude=lat,longitude=lon)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return None


def resolve_locality(name: str, *, strict=False) -> dict | None:
    centre = locality_centre(name)
    if centre:
        return centre
    results = locality_candidates(name, strict=strict)
    if strict and len(results) > 1:
        raise ValueError("找到多个同名地点，请选择对应的区县或乡镇。")
    return results[0] if len(results) == 1 else None
