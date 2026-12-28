"""Prefer AMap driving times on the mainland, then the configured OSRM table."""
from functools import lru_cache
from http.client import HTTPException
import math
import os
from threading import Lock
import time
from urllib.error import HTTPError

from places import Place, fetch_json
import amap_service

_lock = Lock()
_next_request = 0.0
_default = "https://router.project-osrm.org"


@lru_cache(maxsize=32)
def _table(endpoint, coordinates, hour):
    global _next_request
    wait = _next_request - time.monotonic()
    if wait > 1.1:
        return None
    if wait > 0:
        time.sleep(wait)
    _next_request = time.monotonic() + 1.05
    try:
        return fetch_json(f"{endpoint}/table/v1/driving/{coordinates}?generate_hints=false&annotations=duration,distance", timeout=6)
    except HTTPError as exc:
        if exc.code == 429:
            delay = exc.headers.get("Retry-After", "") if exc.headers else ""
            _next_request = time.monotonic() + max(60, int(delay) if delay.isdigit() else 60)
        raise


def road_matrix(points: list[Place]) -> dict[tuple[str, str], int]:
    """Input order sets priority. Missing pairs should use the planner's fallback."""
    chosen = points[:12]
    times = amap_service.driving(chosen, partial=True)
    if times and len(times)==len(chosen)*(len(chosen)-1):
        return times
    fallback = _osrm(points)
    if not times or not fallback:
        return times or fallback
    merged = MixedTimes(fallback)
    merged.update(times)
    merged.amap_pairs = frozenset(times)
    merged.distances = {k:v for k,v in getattr(fallback,"distances",{}).items() if k not in times}
    merged.distances.update(getattr(times,"distances",{}))
    return merged


class RoadTimes(dict):
    def __init__(self):
        super().__init__()
        self.distances = {}


class MixedTimes(dict):
    def provider_for(self, *pairs):
        return " / ".join(sorted({"高德地图" if pair in self.amap_pairs else "OSRM" for pair in pairs}))


def provider(times, *pairs):
    if isinstance(times, MixedTimes):
        return times.provider_for(*pairs)
    return getattr(times,"provider","OSRM")


def _osrm(points):
    endpoint = os.getenv("TRIPAGENT_OSRM_URL", _default).rstrip("/")
    if not endpoint:
        return {}
    coordinates = {}
    for point in points:
        lon, lat = point.longitude, point.latitude
        if lon is None or lat is None or not (-180 <= lon <= 180 and -90 <= lat <= 90):
            continue
        coordinates.setdefault(point.id, f"{lon:.5f},{lat:.5f}")
        if len(coordinates) == 12:
            break
    if len(coordinates) < 2:
        return {}

    try:
        with _lock:
            data = _table(endpoint, ";".join(coordinates.values()), int(time.monotonic() // 3600))
        if not data or data["code"] != "Ok":
            return {}
        sources, targets, times = data["sources"], data["destinations"], data["durations"]
        size = len(coordinates)
        if any(len(row) != size for row in [sources, targets, times, *times]):
            return {}
        result = RoadTimes()
        for i, start in enumerate(coordinates):
            for j, end in enumerate(coordinates):
                seconds = times[i][j]
                if i == j or not seconds or seconds < 0 or not math.isfinite(seconds):
                    continue
                if not (sources[i] and targets[j] and 0 <= sources[i]["distance"] <= 500
                        and 0 <= targets[j]["distance"] <= 500):
                    continue
                result[start, end] = math.ceil(seconds / 60)
                try:
                    meters = data["distances"][i][j]
                except (KeyError, TypeError, IndexError):
                    continue
                if type(meters) in (int, float) and 0 < meters < 100_000_000:
                    result.distances[start,end] = meters / 1000
        return result
    except (OSError, HTTPException, ValueError, KeyError, TypeError, IndexError, OverflowError):
        return {}
