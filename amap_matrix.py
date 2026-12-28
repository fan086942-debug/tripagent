"""Short-lived directed travel times shared by local and excursion planning."""
from collections import OrderedDict
from hashlib import sha256
from math import ceil
from threading import Lock
from time import monotonic

import amap_budget
import amap_service as service


_pairs = OrderedDict()
_lock = Lock()
_TTL = 600
_CAPACITY = 4096
_PATH = "v3/distance"


def _read(identity, coordinates):
    hits = {}
    now = monotonic()
    with _lock:
        for end in coordinates:
            for start in coordinates:
                if start == end:
                    continue
                key = (identity, start, end)
                if key in _pairs:
                    expires, minutes = _pairs[key]
                    if expires <= now:
                        del _pairs[key]
                    else:
                        hits[start,end] = minutes
                        _pairs.move_to_end(key)
    return hits


def _query(start_points, end):
    data = service._request(_PATH, origins="|".join(start_points), destination=end, type=1)
    valid = {}
    for row in service._rows(data, "results"):
        try:
            i, seconds = int(row["origin_id"]), int(row["duration"])
            if (1 <= i <= len(start_points) and seconds > 0
                    and str(row.get("code","0")) == "0" and not row.get("info")):
                meters = str(row.get("distance", ""))
                km = int(meters)/1000 if meters.isascii() and meters.isdigit() and len(meters)<=8 and int(meters)>0 else None
                valid[start_points[i-1],end] = (ceil(seconds/60), km)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return valid


def driving(points, remaining=None, *, partial=False):
    """Partial mode keeps valid directions and prioritizes earlier destinations."""
    token = service.key()
    if not token:
        return {}
    located = {p.id:p for p in points if p.latitude is not None and p.longitude is not None}
    if not 2 <= len(located) <= 12 or any(
            service.country_at(p.latitude,p.longitude) != "CN" for p in located.values()):
        return {}
    positions = {i:service._position(p.latitude,p.longitude) for i,p in located.items()}
    coords = list(dict.fromkeys(positions.values()))
    if len(coords) < 2:
        return {}
    identity = sha256(token.encode()).digest()
    times = _read(identity, coords)
    if times:
        amap_budget.record(_PATH, "route_cache_hit", amount=len(times))
    missing = {}
    for end in coords:
        starts = [start for start in coords if start != end and (start,end) not in times]
        if starts:
            missing[end] = starts

    # A preflight is advisory. The service still reserves each individual
    # request atomically in case another thread spent the budget in between.
    required = len(missing) + amap_budget.hospitality_reserve()
    if missing and ((remaining is not None and required > remaining)
                    or not service.can_afford(required)):
        if not partial:
            amap_budget.record(_PATH, "matrix_skipped")
            return {}
        reserve = amap_budget.hospitality_reserve()
        capacity = min(amap_budget.remaining(), remaining if remaining is not None else float("inf"))
        # Bound extra latency. Even one destination can supply many directed legs.
        allowed = next((n for n in (2,1) if n <= len(missing) and n+reserve <= capacity
                        and service.can_afford(n+reserve)),0)
        missing = dict(list(missing.items())[:allowed])
        amap_budget.record(_PATH, "matrix_partial" if allowed or times else "matrix_skipped")

    for end, starts in missing.items():
        valid = _query(starts, end)
        expires = monotonic() + _TTL
        with _lock:
            for (start, target), minutes in valid.items():
                key = (identity, start, target)
                _pairs[key] = (expires, minutes)
                _pairs.move_to_end(key)
            while len(_pairs) > _CAPACITY:
                _pairs.popitem(last=False)
        if len(valid) != len(starts):
            amap_budget.record(_PATH, "matrix_incomplete")
            if not partial:
                return {}
            times.update(valid)
            break
        times.update(valid)
    result = service.DrivingTimes()
    result.distances = {}
    for i, start in positions.items():
        for j, end in positions.items():
            if start == end or (start,end) not in times:
                continue
            value = times[start,end]
            minutes, km = value if isinstance(value, tuple) else (value,None)
            result[i,j] = minutes
            if km is not None:
                result.distances[i,j] = km
    return result
