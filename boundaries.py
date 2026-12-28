"""Coarse WGS84 candidate screening, not a legal boundary or a route guarantee.

Derived from Natural Earth 1:10m public domain polygons, version 5.1.1,
source ZIP timestamps 2022-05-08, downloaded 2026-12-17.
https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_1_states_provinces.zip
https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip
https://www.naturalearthdata.com/about/terms-of-use/

ne_*.json.gz stores [name, flat ring of lon/lat pairs scaled by 100000].
Admin 1 uses abbreviated Chinese labels. Admin 0 uses ISO_A2_EH, skipping
unassigned polygons. Small islands, coastlines and recent changes may be
missing. Use the provider's administrative labels as an additional check.
"""
from array import array
from functools import lru_cache
import gzip
import json
from pathlib import Path


SCALE = 100000
SPECIAL = {"HK": "香港", "MO": "澳门", "TW": "台湾"}


@lru_cache(maxsize=2)
def _rings(layer):
    bands = {}
    with gzip.open(Path(__file__).with_name(f"ne_{layer}.json.gz"), "rt") as stream:
        for code, flat in json.load(stream):
            xs, ys = array("i", flat[::2]), array("i", flat[1::2])
            south, north = min(ys), max(ys)
            ring = (code, min(xs), south, max(xs), north, xs, ys)
            for band in range(south // SCALE, north // SCALE + 1):
                bands.setdefault(band, []).append(ring)
    return bands


def _contains(xs, ys, x, y):
    inside = False
    for i, yi in enumerate(ys):
        if (yi > y) != (ys[i-1] > y):
            cross = xs[i] + (xs[i-1] - xs[i]) * (y - yi) / (ys[i-1] - yi)
            if x < cross:
                inside = not inside
    return inside


@lru_cache(maxsize=8192)
def _locate(layer, lat, lon):
    if not (isinstance(lat, (float, int)) and isinstance(lon, (float, int))
            and -90 <= lat <= 90 and -180 <= lon <= 180):
        return ""
    x, y = lon*SCALE, lat*SCALE
    matches = set()
    for code, west, south, east, north, xs, ys in _rings(layer).get(y // SCALE, []):
        if west <= x <= east and south <= y <= north and _contains(xs, ys, x, y):
            # Toggle all rings for each region to subtract holes.
            matches.symmetric_difference_update((code,))
    return matches.pop() if len(matches) == 1 else ""


def country_at(lat, lon):
    return _locate("countries", lat, lon)


def province_at(lat, lon):
    region = _locate("provinces", lat, lon)
    return region or SPECIAL.get(country_at(lat, lon), "")


@lru_cache(maxsize=256)
def _coastal_origin(lat, lon, province):
    """Corroborate a geocoder's mainland origin in a gap in the coarse coastline.

    Never extrapolate candidate coordinates. Require nearby land on more than
    one side and reject any conflicting polygon, including a different country.
    """
    if not province or country_at(lat, lon) or not isinstance(lat, (int,float)) or not isinstance(lon, (int,float)):
        return ""
    directions = set()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if not (dx or dy):
                continue
            for step in (.01, .02):
                x, y = lat + dx*step, lon + dy*step
                code = country_at(x,y)
                if not code:
                    continue
                if code != "CN" or province_at(x,y) != province:
                    return ""
                directions.add((dx,dy))
    return province if any((-dx,-dy) in directions for dx,dy in directions) else ""


def coastal_center(city):
    """Only corroborate a CN geocoder origin, never a candidate or secondary anchor."""
    if city.get("country_code") != "CN":
        return ""
    lat, lon = city.get("latitude"), city.get("longitude")
    label = city.get("province")
    if not isinstance(label, str) or not isinstance(lat, (float,int)) or not isinstance(lon, (float,int)):
        return ""
    label = label.removesuffix("省").removesuffix("市")
    if not label or country_at(lat, lon) or province_at(lat, lon) not in ("", label):
        return ""
    return _coastal_origin(lat, lon, label)


def within_area(city, lat, lon, *, country="", province=""):
    """Reject uncertain coordinates and conflicting online administrative labels."""
    origin = city["latitude"], city["longitude"]
    code = city.get("country_code") or country_at(*origin)
    if not code or (country and code != country) or country_at(lat, lon) != code:
        return False
    if code != "CN":
        return True
    area = province_at(*origin)
    if not area and city.get("country_code") == "CN":
        area = coastal_center(city)
    if not area or province_at(lat, lon) != area:
        return False
    for label in (city.get("province"), province):
        if label and any("一" <= c <= "鿿" for c in label) and area not in label:
            return False
    return True
