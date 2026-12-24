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


def is_locality(name: str) -> bool:
    return name.strip() not in ("新乡", "萍乡", "桐乡", "凭祥", "景德镇") and bool(
        re.fullmatch(r".{1,98}(?:乡|镇|村|寨|县|街道)", name.strip()))


def _label(text):
    return re.split(r"(?<=[一-鿿])\s+(?=[\u0600-\u06ff\u1800-\u18af\u0f00-\u0fff])", text.strip())[0]


@hourly_cache(maxsize=96)
def _query(term):
    from places import fetch_json
    params = urlencode({"q":term, "limit":50})
    return fetch_json("https://photon.komoot.io/api/?" + params, timeout=6)["features"]


def _matches(prefix, labels):
    # Photon may omit '市' or one of the intermediate administrative levels.
    parts = {""}
    for label in labels:
        parts.update(x + suffix for x in tuple(parts) for suffix in (label, _subdivision.sub("", label)))
    return prefix in parts


def _parse(row, requested):
    data = row["properties"]
    name = _label(data["name"])
    if not name or not requested.endswith(name) or data.get("countrycode") != "CN":
        return
    key, value = data["osm_key"], data["osm_value"]
    if not ((key == "place" and value in {"town", "village", "hamlet", "city", "suburb",
                                           "neighbourhood", "locality", "county", "quarter"})
            or (key == "boundary" and value == "administrative")
            or (key == "tourism" and value == "attraction" and name.endswith(("寨", "村")))):
        return
    state = _label(data.get("state", ""))
    if not state:
        return
    labels = [_label(data[k]) for k in ("county", "city", "district", "locality") if data.get(k)]
    parents = list(dict.fromkeys(s for s in labels if s and s not in (name, state)))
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


def locality_candidates(name: str) -> list[dict]:
    if not is_locality(name):
        return []
    requested = re.sub(r"[\s·，,]+", "", name).removeprefix("中国")
    short = re.sub(rf"^(?:{_PROVINCES})(?=.{{3,}}$)", "", requested)
    short = re.sub(r"^.*(?:自治区|自治州|省|市|县|区|镇|乡|街道)(?=.{2,}$)", "", short)
    terms = [short]
    if short == requested and len(short) >= 5:
        # Informal prefixes like 丽江白沙镇 don't include the administrative suffix.
        terms.append(short[2:])
    elif short != requested:
        terms.append(short[2:] if len(short) >= 5 else requested)
    terms.append(requested)
    for term in dict.fromkeys(terms):
        try:
            with _lock:
                rows = _query(term)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        hits = {}
        for row in rows:
            try:
                match = _parse(row, requested)
            except (KeyError, ValueError, TypeError, AttributeError):
                continue
            if match:
                hits.setdefault(match["qualified_name"], match)
        if hits:
            return list(hits.values())
    return []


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


def resolve_locality(name: str) -> dict | None:
    results = locality_candidates(name)
    return results[0] if len(results) == 1 else None
