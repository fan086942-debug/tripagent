"""Planning allowances only. Road estimates never establish rail service."""
from math import ceil


def preference(trip):
    if trip.mobility != "智能推荐":
        return trip.mobility
    if "自驾" in (trip.arrival, trip.departure):
        return "自驾"
    return "智能推荐"


def local_leg(leg, trip):
    """Adapt a visit transfer without modifying cached route data."""
    if leg["mode"] in ("步行", "交通待定", "附近午餐"):
        return dict(leg)
    mode = preference(trip)
    if mode == "智能推荐":
        # Avoid adding a long walk to a stop for groups or limited mobility.
        transit = trip.travelers <= 2 and trip.walk_limit is None and (leg["distance"] or 0) >= 5
        mode = "公共交通" if transit else "打车"
    result = dict(leg, mode=mode)
    if mode == "公共交通":
        result.update(minutes=ceil((leg["minutes"]*1.25 + 15)/5)*5, mode="地铁 / 公交待查",
                      walk_km=.7, estimated=False,
                      source="按道路时间增加候车、换乘余量，预留步行约 0.7 公里。线路、班次和票价待查。")
    elif mode == "自驾":
        result.update(minutes=leg["minutes"]+10, walk_km=.35,
                      source=leg["source"]+"，另留 10 分钟停车步行，请核对车位和限行。")
    else:
        result["source"] += "，打车需核对叫车时间和费用。"
    return result


def outing_transport(trip, km, out, back, routed):
    """Reserve door-to-door time for a same-day return, separately by direction."""
    mode = preference(trip)
    basis = "OSRM 驾车估算" if routed else "按直线距离粗估道路时间"
    if mode == "公共交通":
        def allowance(minutes):
            return ceil((minutes*1.2+30)/5)*5
        hint = "可查高铁或城际班车及车站接驳。" if km >= 60 else "可查公交或景区直通车。"
        return dict(transport="公共交通待查", out=allowance(out), back=allowance(back),
                    transport_note=hint+f"基于道路时间另留候车与换乘余量，未接入实时班次，请核实去程和末班车。")
    if mode == "自驾":
        def driving(minutes):
            return minutes+15+(15 if minutes >= 100 else 0)
        return dict(transport="自驾", out=driving(out), back=driving(back),
                    transport_note=basis+"，单程留 15 分钟停车和步行，车程达到 100 分钟另留 15 分钟休息。请核对停车、限行和油费。")
    if mode == "打车":
        return dict(transport="打车", out=out+10, back=back+20,
                    transport_note=basis+"，去程留 10 分钟叫车，回程留 20 分钟。请先确认返程可叫车及费用。")
    return dict(transport="公路往返", out=out, back=back,
                transport_note=basis+"，未含实时路况。"+("可另查高铁与两端接驳，需核实班次。" if km>=60 else "可提前确认打车或景区接驳。"))
