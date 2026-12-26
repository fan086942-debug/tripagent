"""Join confirmed city stays. Transfer envelopes are estimates, not timetables."""
from copy import deepcopy
import amap_budget
from datetime import timedelta
from math import ceil
import re

from places import destination_location, load_destination
from planner import schedule
from scenic import distance
from visits import SITES


def _transfer(left, right, stop, people):
    km = distance(left, right)
    if km < 1:
        raise ValueError("两站定位到同一地点，请核对城市或合并停留天数。")
    if not left.get("country_code") or not right.get("country_code"):
        raise ValueError(f"无法确认「{left['name']}」和「{right['name']}」的国家或地区，请补充国家代码。")
    if left["country_code"] != right["country_code"]:
        raise ValueError(f"「{left['name']}」（{left['country_code']}）与「{right['name']}」（{right['country_code']}）"
                         "跨国家或地区。请核对同名城市，跨境旅行请分段规划。")
    if left.get("timezone") and right.get("timezone") and left["timezone"] != right["timezone"]:
        raise ValueError("暂不支持跨时区衔接，请按当地时间分段规划。")
    # Fixed minutes cover check-out, access and baggage. Variable allowances
    # use straight-line distance and deliberately conservative planning speeds.
    mode = stop.transport
    if mode == "智能推荐":
        mode = "大巴" if km < 95 else "高铁" if km < 670 and left.get("country_code") == "CN" else "飞机"
    fixed, speed, access, rate = {
        "自驾": (40, 55, 30, 1.1),
        "大巴": (75, 55, 25, .36),
        "高铁": (110, 165, 45, .55),
        "火车": (100, 75, 35, .29),
        "飞机": (210, 650, 400, .4),
    }[mode]
    minutes = ceil((fixed + km * 60 / speed) / 5) * 5
    cost = ceil((access + km * rate) / 10) * 10 * (ceil(people / 4) if mode == "自驾" else people)
    if minutes > 390:
        raise ValueError(f"{left['name']}到{right['name']}按{mode}估算无法在半日内抵达，请改选更快的交通方式或拆分长途行程。")
    start = min(450, 780 - minutes)
    return dict(from_city=left["name"], to_city=right["name"], mode=mode,
                start=start, end=start+minutes, minutes=minutes, cost=cost,
                estimated=True, km=round(km, 1))


def _musts(stops, names):
    result = [[] for _ in stops]
    candidates = None
    for name in names:
        parts = re.split(r"[:：]", name, maxsplit=1)
        if len(parts) == 2:
            owner, name = (s.strip() for s in parts)
            hits = [i for i,s in enumerate(stops) if s.city.removesuffix("市") == owner.removesuffix("市")]
        else:
            if candidates is None:
                candidates = []
                for stop in stops:
                    with amap_budget.city(stop.city):
                        city, pool = load_destination(stop.city)
                    known = {p.name for p in pool}
                    known.update(p["name"] for p in SITES.get(city["name"].removesuffix("市"), []))
                    candidates.append(known)
            hits = [i for i, pool in enumerate(candidates) if name in pool]
        if len(hits) != 1 or not name:
            raise ValueError(f"请用「城市：景点」指定「{name}」所在的游玩城市。")
        result[hits[0]].append(name)
    return result


def _shift(key, offset):
    day, suffix = key.split("-", 1)
    return f"{int(day)+offset}-{suffix}"


def _renumber(days, offset):
    for day in days:
        day["day"] += offset
        for item in day["items"]:
            item["key"] = _shift(item["key"], offset)


def _aggregate(segments, trip):
    amounts = ("food", "tickets", "local", "stay", "reserve", "nights")
    parts = [s["stay"]["allocation"] for s in segments]
    intercity = sum(s["transfer"]["cost"] for s in segments[1:])
    totals = {k: sum(p[k] for p in parts) for k in amounts}
    warnings = ["城际费用与时间按直线距离和接驳余量估算，需核对实际线路、班次及票价。"]
    if trip.fare is None:
        warnings.append("首程与最终返程另计，城际交通已预留。")
    for segment in segments:
        for warning in segment["stay"]["allocation"]["warnings"]:
            warnings.append(f"{segment['city']['name']} · {warning}")
    totals.update(rooms=trip.rooms, per_room=totals["stay"] // (trip.rooms * totals["nights"]),
                  fare=(trip.fare or 0)+intercity, intercity=intercity, warnings=warnings)
    return dict(allocation=totals, options=[], selected=0, incoming=trip.arrival, outgoing=trip.departure)


def schedule_multi(trip, progress, base=None, revision=None):
    with amap_budget.trip():
        return _schedule_multi(trip, progress, base, revision)


def _schedule_multi(trip, progress, base, revision):
    stops = trip.stops
    if len(stops)<2 or sum(s.days for s in stops) != trip.days:
        raise ValueError("各城市的停留天数之和应等于旅行总天数。")
    if revision:
        if not base or not base.get("segments") or not 1 <= revision.day <= trip.days:
            raise ValueError("无法定位要调整的城市或日期，请重新打开行程。")
        from revision_intent import validate_request, preview_meal
        intent = validate_request(revision.text,base,revision.day,revision.locks)
        if intent.get("pick"):
            return preview_meal(base,revision,intent)
        valid = {i["key"] for d in base["days"] for i in d["items"]}
        if set(revision.locks) - valid:
            raise ValueError("锁定的活动已失效，请重新打开行程。")
        transfers = [s.get("transfer") for s in base["segments"]]
        musts = [c["must"] for c in base["catalog"]]
    else:
        progress("正在核对城市位置与城际交通")
        points = []
        for stop in stops:
            progress(f"正在定位 · {stop.city}")
            try:
                with amap_budget.city(stop.city):
                    points.append(destination_location(stop.city))
            except ValueError as exc:
                if stop.city in str(exc):
                    raise
                raise ValueError(f"{stop.city} · {exc}") from exc
        transfers = [None] + [_transfer(points[i-1], points[i], s, trip.travelers)
                              for i,s in enumerate(stops) if i]
        musts = _musts(stops, trip.must)
    funds = trip.budget - (trip.fare or 0) - sum(t["cost"] for t in transfers[1:])
    if funds < trip.days:
        raise ValueError("扣除首尾交通及城际交通预留后，预算不足以安排当地游览与住宿。")
    days, segments, catalogs, changes = [], [], [], []
    for i, stop in enumerate(stops):
        offset = len(days)
        end = offset + stop.days
        if revision and not offset < revision.day <= end:
            days.extend(deepcopy(base["days"][offset:end]))
            segments.append(deepcopy(base["segments"][i]))
            catalogs.append(deepcopy(base["catalog"][i]))
            continue
        old = edit = None
        if revision:
            segment = base["segments"][i]
            prior = deepcopy(base["days"][offset:end])
            _renumber(prior, -offset)
            old = dict(city=deepcopy(segment["city"]), days=prior, stay_plan=deepcopy(segment["stay"]),
                       catalog=base["catalog"][i]["places"])
            keys = {_shift(k, -offset) for k in revision.locks if offset < int(k.split("-")[0]) <= end}
            edit = revision.model_copy(update={"day":revision.day-offset, "locks":sorted(keys)})
        transfer = transfers[i]
        outgoing = transfers[i+1] if i+1 < len(stops) else None
        budget = funds*end//trip.days - funds*offset//trip.days
        local = trip.model_copy(update=dict(destination=stop.city, days=stop.days, stops=[],
                        start=trip.start + timedelta(days=offset), budget=budget, fare=None,
                        arrival=transfer["mode"] if transfer else trip.arrival,
                        departure=outgoing["mode"] if outgoing else trip.departure,
                        must=musts[i]))
        def report(message):
            progress(f"第 {i+1}/{len(stops)} 站 · {stop.city} · {message}")
        try:
            plan = schedule(local, report, old, edit, arrival_minute=transfer["end"] if transfer else 0,
                            overnight_before_transfer=bool(outgoing),
                            other_cities=() if revision else points[:i] + points[i+1:])
        except ValueError as exc:
            raise ValueError(f"{stop.city} · {exc}") from exc
        if transfer and plan["days"][0]["items"][0]["start"] < transfer["end"]:
            raise ValueError(f"{stop.city}首站与抵达时间冲突，请核对交通方式。")
        _renumber(plan["days"], offset)
        for change in plan["changes"]:
            changes.append(dict(change, key=_shift(change["key"],offset)))
        days.extend(plan["days"])
        stay = plan["stay_plan"]
        stay["allocation"]["warnings"] = [w for w in stay["allocation"]["warnings"] if not w.startswith("往返大交通")]
        segment = dict(city=plan["city"], start_day=offset+1, days=stop.days, budget=budget,
                       stay=stay, alternatives=plan["alternatives"], mode=plan["mode"])
        if transfer:
            segment["transfer"] = transfer
        segments.append(segment)
        catalogs.append(dict(places=plan["catalog"],must=musts[i]))
    progress("正在核对全程预算与住宿衔接")
    return dict(city=segments[0]["city"], days=days, segments=segments, catalog=catalogs,
                mode=segments[0]["mode"], stay_plan=_aggregate(segments, trip),
                alternatives=[], cost=None, changes=changes, locks=revision.locks if revision else [],
                day=revision.day if revision else 1)
