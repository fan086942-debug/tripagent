"""Read-only audit of TripAgent's final plan. No planner, providers or persistence.

Minutes are local to the day's ISO date. A next-day finish needs end_date or
an explicit minute >= 1440. Item prices are per person unless price_unit is
'group' or 'room'. Unknown evidence never certifies a constraint.
"""
from collections import defaultdict
from datetime import date, timedelta
from math import asin, cos, isfinite, radians, sin, sqrt
import re
import unicodedata


def _number(value):
    return type(value) in (float, int) and isfinite(value)


def _date(value):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _instant(item, key, day):
    point = item.get(key)
    stamp = _date(item.get(key + "_date", day))
    if not stamp or not _number(point):
        return None
    return stamp.toordinal() * 1440 + point


def _coordinates(point):
    lat, lon = point.get("latitude"), point.get("longitude")
    if lat is None or lon is None:
        return None
    if not (_number(lat) and _number(lon) and abs(lat) <= 90 and abs(lon) <= 180):
        return False
    return radians(lat), radians(lon)


def _km(left, right):
    a, b = left
    c, d = right
    h = sin((a-c)/2)**2 + cos(a)*cos(c)*sin((b-d)/2)**2
    return 12742 * asin(sqrt(min(h, 1)))


def _label(value):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", value).casefold())


def _identity_hint(a, b, aliases):
    # A shared district or a shared category alone is not evidence of identity.
    x, y = _label(a), _label(b)
    if not x or not y:
        return None
    if x == y or any(_label(s) == y for s in aliases if isinstance(s, str)):
        return "名称或来源别名匹配"
    kana = r"[ぁ-ヿ]"
    if bool(re.search(kana, x)) == bool(re.search(kana, y)):
        return None
    x, y = (s.replace("之", "の").replace("術", "术").replace("館", "馆") for s in (x, y))
    if len(x) >= 7 and len(y) >= 7 and x[:3] == y[:3] and x[-3:] == y[-3:]:
        return "跨文字名称首尾相似"
    return None


def _hours(p, weekday):
    """Recognise explicit windows and the supported subset of weekly OSM notes."""
    if weekday in (p.get("closed") or []):
        return []
    if p.get("opening"):
        pair = p["opening"]
        if not isinstance(pair, (tuple, list)) or len(pair) != 2 or not all(map(_number, pair)):
            return None
        a, b = pair
        return [(a, b)] if 0 <= a < b <= 1440 else None
    note = p.get("opening_note")
    if note == "24/7":
        return [(0, 1440)]
    if not note:
        return None
    week = "Mo Tu We Th Fr Sa Su".split()
    result = []
    for rule in note.split(";"):
        fields = rule.strip().split()
        if len(fields) not in (1, 2):
            return None
        applies = len(fields) == 1
        if not applies:
            for selector in fields[0].split(","):
                span = selector.split("-")
                if len(span) > 2 or not all(k in week for k in span):
                    return None
                start, end = week.index(span[0]), week.index(span[-1])
                applies |= (weekday-start) % 7 <= (end-start) % 7
        if not applies:
            continue
        if fields[-1] in {"off", "closed"}:
            result = []
            continue
        intervals = []
        for window in fields[-1].split(","):
            if not re.fullmatch(r"\d\d:[0-5]\d-\d\d:[0-5]\d", window):
                return None
            a, b = (int(t[:2])*60 + int(t[3:]) for t in window.split("-"))
            if not a < b <= 1440:
                return None
            intervals.append((a, b))
        result = intervals
    return result


def _state(valid):
    if valid is None:
        return "review"
    return "pass" if valid else "violation"


class _Audit:
    def __init__(self, trip):
        self.trip = trip
        self.city = {}
        self.day = None
        self.item = None
        self.rows = []
        self.by_root = defaultdict(list)
        self.names = set()
        self.nearby = defaultdict(list)
        self.visits = []
        self.low = self.high = trip.get("fare") or 0
        self.unknown = []

    def add(self, rule, state, actual, expected, evidence):
        self.rows.append(dict(rule=rule, status=state, city=self.city.get("name"),
                              day=self.day, item_id=self.item, actual=actual,
                              expected=expected, evidence=evidence))

    def price(self, obj, unit="person"):
        price = obj.get("price")
        if _number(price):
            price = [price, price]
        if (not isinstance(price, (tuple, list)) or len(price) != 2
                or not all(map(_number, price)) or not 0 <= price[0] <= price[1]):
            self.unknown.append(self.item)
            return
        multiplier = {"group": 1, "person": self.trip.get("travelers"),
                      "room": self.trip.get("rooms", 1)}.get(obj.get("price_unit", unit))
        if not multiplier:
            self.unknown.append(self.item)
            return
        self.low += multiplier * price[0]
        self.high += multiplier * price[1]

    def segment(self, segment):
        self.city = segment["city"]
        self.item = None
        trace = self.city.get("discovery") or {}
        issues = {k: trace[k] for k in ("skipped", "timed_out", "errors", "degraded",
                  "quota_exhausted", "fallback", "incomplete") if trace.get(k)}
        summary = self.city.get("retrieval") or {}
        complete = summary.get("complete", trace.get("retrieval_complete"))
        issues.update({k: v for k, v in summary.items() if k != "complete" and v})
        if not issues and complete is not True:
            issues["retrieval_complete"] = complete
        self.add("retrieval", "review" if issues else "pass", issues, {},
                 "缺少检索完成证据或存在跳过、降级、超时，只提示数据缺口")

    def visit(self, p, item, stamp):
        pid, name = p.get("id"), p.get("name") or ""
        self.add("source", _state(bool(pid and p.get("source"))), [pid, p.get("source")],
                 "地点 ID 和来源", "数据质量检查，不代表路线不可行")
        loc = _coordinates(p)
        self.add("coordinates", _state(None if loc is None else bool(loc)),
                 [p.get("latitude"), p.get("longitude")], "纬度 ±90、经度 ±180", "原始坐标")
        # Search radii and province hints are not traveller-imposed bounds.
        limit = self.trip.get("radius_km")
        if limit is not None:
            center = _coordinates(self.city)
            km = round(_km(center, loc), 3) if center and loc else None
            self.add("radius", _state(km <= limit if km is not None else None),
                     km, limit, "明确的城市中心直线半径，公里")
        windows = _hours(p, stamp.weekday()) if stamp else None
        valid = None
        if windows == []:
            valid = False
        elif windows and all(_number(item.get(k)) for k in ("start", "end")):
            if item.get("end_date", str(stamp)) == str(stamp) and item["end"] <= 1440:
                valid = any(a <= item["start"] and item["end"] <= b for a, b in windows)
            elif p.get("opening_note") == "24/7":
                valid = True
        self.add("hours", _state(valid), [item.get("start"), item.get("end")],
                 windows, "营业时段和闭馆日，未知不可视为开放")

        scope = (self.city.get("country_code"), self.city.get("name"))
        rel = (self.city.get("site_relations") or {}).get(pid, {})
        entity = p.get("entity_id") or pid
        root = p.get("entity_id") or rel.get("root") or pid
        key = scope, root
        peers = self.by_root[key]
        independent = rel.get("role") == "independent"
        if not entity or not name:
            state = "review"
        elif any(old == entity or day == self.day or not (independent or other)
                 for old, day, other in peers) or len(peers) >= 2:
            state = "violation"
        elif (scope, name) in self.names and not peers:
            state = "review"
        else:
            state = "pass"
        evidence = "实体 ID 优先于坐标；同名异 ID 需核实，独立子点允许跨日游览"
        if loc and name and entity and not independent:
            aliases = p.get("aliases") or rel.get("aliases") or ()
            if isinstance(aliases, str):
                aliases = (aliases,)
            # Only escalate a pass to review. Never merge stops or override a violation.
            if state == "pass":
                for old_loc, old_name, old_aliases, old_day in self.nearby[scope]:
                    meters = _km(old_loc, loc) * 1000
                    if meters > 50:
                        continue
                    hint = (_identity_hint(old_name, name, old_aliases)
                            or _identity_hint(name, old_name, aliases))
                    if hint:
                        state = "review"
                        evidence = (f"疑似异名重复：第{old_day}天「{old_name}」与「{name}」"
                                    f"相距约{meters:.0f}米，{hint}，需核实是否同一场馆")
                        break
            self.nearby[scope].append((loc, name, aliases, self.day))
        self.add("duplicate", state, [entity, root], "不重复占站", evidence)
        if entity:
            peers.append((entity, self.day, independent))
        self.names.add((scope, name))
        self.visits.append((scope[1], name, p.get("aliases") or rel.get("aliases") or []))

    def stay(self, day, home, finish):
        self.item = "stay"
        if not home or not home.get("confirmed"):
            self.add("stay", "review", None, "确认入住信息", "酒店推荐、预算分配均不等于预订")
            self.unknown.append(self.item)
            return
        self.price(home, "room")
        deadline = home.get("checkin_until")
        minutes = home.get("transfer_minutes")
        arrival = finish + minutes if finish is not None and _number(minutes) else None
        cutoff = _instant(home, "checkin_until", day.get("date")) if deadline is not None else None
        self.add("stay", _state(arrival <= cutoff if arrival is not None and cutoff is not None else None),
                 arrival, cutoff, "按绝对分钟比对到店时间和最晚入住时间")

    def transfer(self, segment, day, previous, previous_zone):
        item = segment.get("transfer") or {}
        self.item = "transfer"
        stamp = day.get("date")
        departure, arrival = (_instant(item, k, stamp) for k in ("start", "end"))
        same_zone = previous_zone and previous_zone == self.city.get("timezone")
        valid = None
        if same_zone and previous is not None and departure is not None and arrival is not None:
            valid = previous <= departure < arrival
            if _number(item.get("minutes")):
                valid &= arrival-departure >= item["minutes"]
        if item.get("estimated") or not same_zone:
            self.unknown.append(self.item)
            valid = None
        else:
            self.price({"price": item.get("cost")}, "group")
        self.add("intercity", _state(valid), [previous, departure, arrival],
                 "前日末站 ≤ 出发 < 到达", "绝对分钟；估算或时区证据不足需核实")
        return arrival if same_zone else None

    def audit_day(self, day, previous, estimated=False):
        stamp = _date(day.get("date"))
        start = _date(self.trip.get("start"))
        expected = start + timedelta(days=self.day-1) if start else None
        self.item = None
        self.add("calendar", _state(stamp == expected if stamp and expected else None),
                 str(stamp), str(expected), "旅行起始日期与连续天数")
        items = list(day.get("items") or [])
        if self.day > 1 and previous is None:
            self.add("continuity", "review", None, "上一日结束时间", "跨日衔接证据不足")
        self.add("schedule", _state(bool(items)), len(items), "至少一个时段", "日程完整性")
        if day.get("outing") and items:
            # The nested lunch is part of the excursion envelope. It must not
            # count again as an independent restaurant appointment.
            self.price(day.get("lunch") or {})
            outing = items[0]
            nested = [*day.get("segments", []), day.get("lunch") or {}]
            spans = [(i.get("start"), i.get("end")) for i in nested]
            valid = None
            if all(_number(v) for pair in spans for v in pair):
                spans.sort()
                valid = all(outing["start"] <= a < b <= outing["end"] for a, b in spans)
                valid &= all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
            self.add("outing", _state(valid), spans, "子行程与午餐在郊游内部且不重叠",
                     "独立餐厅另计占用时段")
        if day.get("dinner"):
            items.append(dict(day["dinner"], period="dinner"))
        evening = day.get("evening") or {}
        if evening.get("place"):
            items.append(dict(evening, period="evening"))
        walked, missing, count = 0, False, 0
        for index, item in enumerate(items):
            p = item.get("place") or {}
            pid = p.get("id") or ""
            period = item.get("period")
            self.item = pid or item.get("key") or period
            arrival, finish = (_instant(item, key, stamp) for key in ("start", "end"))
            valid = None
            if arrival is not None and finish is not None:
                valid = arrival < finish and 0 <= item["start"] < 1440
                if previous is not None:
                    valid &= previous <= arrival
            state = _state(valid)
            if estimated and not index and valid is not None and arrival < finish and 0 <= item["start"] < 1440:
                state = "review"
            self.add("timeline", state, [previous, arrival, finish],
                     "前段结束 ≤ 开始 < 结束", "含独立餐饮、夜游和上一日，按绝对分钟")
            leg = item.get("leg") or {}
            if index or leg:
                minutes = leg.get("minutes", item.get("walk"))
                available = arrival-previous if arrival is not None and previous is not None else None
                fits = None
                if _number(minutes) and available is not None and not leg.get("estimated"):
                    fits = 0 <= minutes <= available
                self.add("connection", _state(fits), available, minutes,
                         "可用分钟与所需转场分钟，缺路网或仅估算不强判")
                if _number(leg.get("walk_km")) and leg["walk_km"] >= 0:
                    walked += leg["walk_km"]
                else:
                    missing = True
                if leg and not leg.get("estimated"):
                    self.price(leg)
                else:
                    self.unknown.append(self.item)
            previous = finish
            if not index and day.get("outing"):
                previous = _instant(day, "return_at", stamp) or finish
            if item.get("flexible") or pid.startswith(("flex-", "idea-")):
                self.add("placeholder", "na", pid, None, "占位活动不计为推荐地点")
                continue
            self.price(p or item)
            if period in ("dinner", "lunch") and (not p or pid.startswith("meal-")):
                self.add("meal", "review", pid, "可核实餐馆", "餐饮时段不等于餐馆已确认")
                continue
            if item.get("continuation"):
                self.add("continuation", "na", pid, None, "晚餐后留在原街区，非重复游览")
                continue
            self.visit(p, item, stamp)
            if period not in ("lunch", "dinner"):
                count += 1
        self.item = None
        limit = self.trip.get("walk_limit")
        measured = max(walked, day.get("walk") or 0)
        explicit = limit is not None and self.trip.get("walk_limit_source") != "default"
        state = "na" if limit is None else "pass"
        if limit is not None and measured > limit + 1e-8:
            state = "violation" if explicit else "review"
        elif limit is not None and missing:
            state = "review"
        self.add("walk", state, measured, limit, "明确日步行上限为硬约束，默认值仅提示")
        cap = {"慢游": 2, "适中": 3, "充实": 4}.get(self.trip.get("pace"), 3)
        self.add("pace", "review" if count > cap else "pass", count, cap, "站次偏多仅提示疲劳")
        return previous

    def requirements(self):
        for key in ("must", "avoid"):
            for word in self.trip.get(key, []):
                fields = re.split("[:：]", word, maxsplit=1)
                owner = fields[0].strip().removesuffix("市") if len(fields) == 2 else None
                label = fields[-1].strip().casefold()
                found = []
                for city, name, aliases in self.visits:
                    if owner and owner != (city or "").removesuffix("市"):
                        continue
                    for title in (name, *aliases):
                        if (label in title.casefold() if key == "avoid" else label == title.casefold()):
                            found.append(city)
                            break
                state = _state(bool(found) == (key == "must"))
                if not label or (not owner and len(set(found)) > 1) or word in self.trip.get("unresolved", []):
                    state = "review"
                self.add(key, state, found, word, "已确认地点按城市和名称核对，出发地不计入")

    def finish(self, plan, baseline, locks, id_map):
        self.item = self.day = None
        self.city = {}
        self.requirements()
        def keyed(obj):
            return {i["key"]: (i["place"].get("id"), d.get("date"), i["start"], i["end"])
                    for d in (obj or {}).get("days", []) for i in d.get("items", []) if i.get("key")}
        if locks:
            old, new = keyed(baseline), keyed(plan)
            for key in locks:
                self.item = key
                prior, current = old.get(key), new.get(key)
                ok = None
                if prior:
                    pid = id_map.get(prior[0], prior[0])
                    if pid and (prior[0] in id_map or any(row[0] == pid for row in new.values())):
                        ok = current == (pid, *prior[1:])
                self.add("locked", _state(ok), current, prior,
                         "锁定项的身份、日期和时间；旧 ID 消失且缺合并映射需核实")
        self.item = None
        budget = self.trip.get("budget")
        state = "review"
        if budget is not None:
            if self.low > budget:
                state = "violation"
            elif self.high <= budget and not self.unknown:
                state = "pass"
        self.add("budget", state, dict(low=self.low, high=self.high, unknown=self.unknown),
                 budget, "已知必付区间累加；餐宿建议额不算实价，首尾交通未指定时另计")


def validate_plan(plan, trip, *, baseline=None, locks=(), id_map=None):
    """Return detailed findings; accept a TripInput or its serialized mapping."""
    if hasattr(trip, "model_dump"):
        trip = trip.model_dump(mode="json")
    audit = _Audit(trip)
    days = plan.get("days") or []
    expected = trip.get("days")
    audit.add("days", _state(len(days) == expected if expected else None),
              len(days), expected, "总天数")
    segments = plan.get("segments") or [dict(city=plan.get("city", {}), start_day=1,
                                             stay=plan.get("stay_plan", {}))]
    starts = {s["start_day"]: s for s in segments}
    previous = zone = None
    segment = segments[0]
    for number, day in enumerate(days, 1):
        audit.day = number
        transfer = None
        if number in starts:
            segment = starts[number]
            audit.segment(segment)
            if number > 1:
                transfer = segment.get("transfer") or {}
                previous = audit.transfer(segment, day, previous, zone)
            zone = audit.city.get("timezone")
        previous = audit.audit_day(day, previous, bool(transfer and transfer.get("estimated")))
        if number < len(days):
            stay = segment.get("stay") or {}
            options = stay.get("options") or []
            selected = stay.get("selected", 0)
            home = options[selected] if isinstance(selected, int) and 0 <= selected < len(options) else None
            audit.stay(day, day.get("hotel") or home, previous)
    audit.finish(plan, baseline, locks or plan.get("locks") or (), id_map or {})
    return audit.rows
