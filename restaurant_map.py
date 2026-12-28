"""Named eating places from Photon/OSM, with no implied menu or business hours."""
from http.client import HTTPException
import time
from urllib.parse import urlencode

from boundaries import within_area
import amap_service
from lodging_map import _km, _location
from map_cache import hourly_cache
from map_details import map_fields
from map_search import _features, _lock
from places import fetch_json


_KINDS = {"restaurant":"餐馆", "fast_food":"快餐店", "food_court":"美食广场"}
_GENERIC = {"餐厅", "餐馆", "饭馆", "饭店", "小吃", "快餐", "食堂", "餐饮", *_KINDS.values(), *_KINDS}
_next_request = 0.0


@hourly_cache(96, fallback=tuple)
def _search(lat, lon):
    global _next_request
    params = dict(lat=lat, lon=lon, radius=8, limit=50,
                  osm_tag=["amenity:"+key for key in _KINDS])
    url = "https://photon.komoot.io/reverse?" + urlencode(params, doseq=True)
    wait = _next_request - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _next_request = time.monotonic() + 1
    results = []
    for feature in fetch_json(url, timeout=5)["features"]:
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties")
        if not isinstance(props, dict) or props.get("osm_key") != "amenity":
            continue
        kind = _KINDS.get(props.get("osm_value"))
        if kind:
            for row in _features([feature]):
                results.append({**row, "kind":kind,"opening_hours":props.get("opening_hours")})
    return tuple(results)


def restaurants(city: dict, anchors: list[dict]) -> list[dict]:
    """Two meal-area clusters at most, with a city fallback when no points exist."""
    origin = _location(city)
    if not origin:
        return []
    points = []
    for row in anchors:
        point = _location(row.get("place",row))
        if point and _km(origin,point) <= 150 and within_area(city,*point):
            points.append(point)
    def central(group):
        # Lunch usually has 15 minutes, about 740 metres after the detour allowance.
        return max(group, key=lambda p:sum(max(0, 1-_km(p,q)/1.2) for q in group))
    first = central(points) if points else origin
    centers = [first]
    outside = [p for p in points if _km(first,p) > 1.2]
    if outside:
        centers.append(central(outside))

    result = {}
    for center in centers:
        try:
            rows = amap_service.search(city,center,"food")
            if not rows:
                with _lock:
                    rows = _search(*center)
        except (OSError, ValueError, KeyError, AttributeError, HTTPException, TypeError):
            continue
        for row in rows:
            point = _location(row)
            if not point or _km(center,point)>8 or row["name"].casefold() in _GENERIC:
                continue
            if not within_area(city,*point,country=row["country_code"],province=row["province"]):
                continue
            evidence = map_fields(row)
            listing = {field:row.get(field) for field in
                       ("name","latitude","longitude","source","source_url","kind","opening_hours")}
            listing.update(evidence)
            if evidence.get("opening_note"):
                listing["opening_hours"] = evidence["opening_note"]
            result.setdefault(row["id"], listing)
    return sorted(result.values(),key=lambda row:min(_km(_location(row),p) for p in points or [origin]))
