"""Named accommodation features, never a quote or availability check."""
from http.client import HTTPException
from math import asin, cos, radians, sin, sqrt
from urllib.parse import urlencode

from boundaries import within_area
import amap_service
from map_cache import hourly_cache
from map_search import _features, _lock
from places import fetch_json


KINDS = {"hotel":"酒店", "guest_house":"民宿", "hostel":"青旅", "apartment":"公寓",
         "motel":"汽车旅馆", "chalet":"度假木屋", "resort":"度假酒店", "inn":"旅馆"}


def _location(row):
    try:
        lat, lon = float(row["latitude"]), float(row["longitude"])
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return round(lat, 5), round(lon, 5)
    except (KeyError, ValueError, TypeError):
        pass
    return None


def _km(a, b):
    lat, lon = map(radians, a)
    y, x = map(radians, b)
    h = sin((lat-y)/2)**2 + cos(lat)*cos(y)*sin((lon-x)/2)**2
    return 12742 * asin(sqrt(min(1,h)))


@hourly_cache(96, fallback=tuple)
def _search(lat, lon):
    params = dict(lat=lat, lon=lon, radius=12, limit=50,
                  osm_tag=["tourism:"+key for key in KINDS])
    url = "https://photon.komoot.io/reverse?" + urlencode(params, doseq=True)
    rows = fetch_json(url, timeout=5)["features"]
    return tuple(_features(rows))


def hotels(city: dict, anchors: list[dict]) -> list[dict]:
    """One lookup at the base plus at most one inside a distant activity cluster."""
    origin = _location(city)
    if not origin:
        return []
    points = []
    for row in anchors:
        point = _location(row.get("place", row))
        if point and _km(origin,point) <= 150 and within_area(city,*point):
            points.append(point)
    centers = [origin]
    far = [p for p in points if _km(origin,p) >= 9]
    if far:
        centers.append(max(far, key=lambda p: sum(_km(p,q) < 8 for q in far)))
    unique = {}
    for center in centers:
        try:
            rows = amap_service.search(city,center,"hotel")
            if not rows:
                with _lock:
                    rows = _search(*center)
        except (OSError, ValueError, KeyError, AttributeError, HTTPException, TypeError):
            break
        for row in rows:
            point = _location(row)
            tag = row["tourism"]
            if not point or tag not in KINDS or _km(center, point) > 12:
                continue
            if not within_area(city,*point,country=row.get("country_code"),province=row.get("province")):
                continue
            name = row["name"]
            if name.casefold() in {*KINDS, *KINDS.values(), "宾馆", "旅店", "客栈", "住宿"}:
                continue
            kind = "度假酒店" if tag == "hotel" and "度假酒店" in name else KINDS[tag]
            unique.setdefault(row["id"], dict(name=name, latitude=point[0], longitude=point[1],
                              kind=kind, source=row["source"], source_url=row["source_url"]))
    return sorted(unique.values(), key=lambda r: min(_km(_location(r),p) for p in (points or [origin])))
