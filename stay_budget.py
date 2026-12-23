"""Group spending envelopes in whole yuan. Weights are preferences, not quotes."""


ROOM_WEIGHTS = {
    "智能推荐": 8, "经济酒店": 6, "舒适酒店": 10, "民宿": 8,
    "青旅": 4, "度假酒店": 14, "已安排": 0,
}


def _known(days, people):
    costs = {"tickets": 0, "food": 0, "local": 0}
    for day in days:
        for item in day.get("items", []):
            place = item["place"]
            food = item.get("period") in ("lunch", "dinner") or place.get("theme") == "美食"
            if place.get("price"):
                costs["food" if food else "tickets"] += people * place["price"][1]
            leg = item.get("leg") or {}
            if leg.get("price"):
                costs["local"] += people * leg["price"][1]
    return costs


def allocate(trip, days):
    """Reserve user-specified fares and known high-end costs before sharing the rest."""
    warnings = []
    people = trip.travelers
    rooms = trip.rooms
    nights = max(0, trip.days - 1)
    units = rooms * nights
    fare = min(trip.fare or 0, trip.budget)
    modes = {trip.arrival, trip.departure}
    if trip.fare is None and modes != {"当地出发"}:
        warnings.append("往返大交通另计，未从本次预算扣除。")
    elif trip.fare == 0 and modes - {"当地出发", "待定"}:
        warnings.append("已选往返方式但预留为零，请核实车票、机票或自驾费用。")
    if (trip.fare or 0) > trip.budget:
        warnings.append("往返预算已超过总额，请调整交通预算或提高总预算。")

    amounts = _known(days, people)
    committed = sum(amounts.values())
    available = trip.budget - fare
    if committed > available:
        warnings.append(f"扣除往返后，按已知费用上限还差 {committed-available} 元。请调整行程或增加预算。")
        # Avoid suggesting an overspend even when the plan cannot fit.
        amounts = {key: value * available // committed for key, value in amounts.items()}
    free = available - sum(amounts.values())
    person_days = people * trip.days
    transfers = int("飞机" in modes) + int("自驾" in modes)
    weights = {
        "food": person_days * (5 if "美食" in trip.themes else 3),
        "tickets": person_days * (3 if "文化" in trip.themes or trip.pace == "充实" else 2),
        "local": person_days + people * sum(bool(d.get("outing")) for d in days) + transfers * people,
        "reserve": person_days,
    }
    mobility = getattr(trip,"mobility","智能推荐")
    if mobility in ("自驾","打车") or mobility=="智能推荐" and "自驾" in modes:
        weights["local"] += trip.days * ((people+3)//4)
        warnings.append("当地交通已增加预留，请核对车费或租车、燃油和停车费用。")
    rest = sum(weights.values())
    room_weight = ROOM_WEIGHTS[trip.stay]
    per_room = free * room_weight // (rest + room_weight * units) if units else 0
    if room_weight and units and trip.nightly is not None:
        per_room = min(per_room, trip.nightly)
        if trip.nightly * units > free:
            warnings.append("按每晚填写的上限订满全部房间会超预算，请按较低的建议额度筛选。")
    stay = per_room * units
    free -= stay
    for key in amounts:
        amounts[key] += free * weights[key] // rest
    reserve = available - stay - sum(amounts.values())
    if (room_weight and units and not stay) or amounts["food"] < person_days:
        warnings.append("预留金额不足以分配给每人每天或每间每晚，请核实住宿和餐饮支出。")
    return dict(rooms=rooms, nights=nights, per_room=per_room, stay=stay, **amounts,
                fare=fare, reserve=reserve, warnings=warnings)
