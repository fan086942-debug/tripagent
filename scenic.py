"""City-based discovery and conservative day-trip selection."""
import json
from math import radians, sin, cos, asin, sqrt, ceil
from dataclasses import replace
from pathlib import Path

from map_search import regional_search, search_places
from places import Place, landmark_kind, infrastructure
from routing import road_matrix, provider
import amap_service
from boundaries import within_area
from mobility import outing_transport
from photography import subject
from site_rules import non_visit, unavailable, support_only

CATALOG = json.loads(Path(__file__).with_name("nature_catalog.json").read_text(encoding="utf-8"))


def distance(city, row):
    a, b = radians(city["latitude"]), radians(row["latitude"])
    h = sin((a-b)/2)**2 + cos(a)*cos(b)*sin(radians(city["longitude"]-row["longitude"])/2)**2
    return 12742 * asin(sqrt(min(1, h)))


def discover(city, places, trip):
    from discovery import local_radius
    from map_details import map_fields
    if "latitude" not in city:
        return ()
    province = city.get("province") or ""
    regional = regional_search(city["latitude"], city["longitude"], province)
    rows = [row for row in CATALOG if row["province"] in province or distance(city, row) <= 180 or row["name"] in trip.must]
    curated = {row["name"] for row in rows}
    rows.extend(city.pop("_nearby_leads",{}).values())
    rows.extend(regional)
    known = {p.name for p in places if p.latitude is not None and p.longitude is not None}
    for name in dict.fromkeys(trip.must):
        if non_visit(name) and name not in known:
            if unavailable(name):
                raise ValueError(f"「{name}」标注为未开放，请核实开放状态或改选其他地点。")
            raise ValueError(f"「{name}」是配套设施，请改填要参观的地点全名。")
        if name in known or any(row["name"] == name for row in rows):
            continue
        try:
            matches = amap_service.search(city,(city["latitude"],city["longitude"]),"sights",name)
            if not any(row["name"]==name for row in matches):
                matches = search_places(name)
        except (ValueError, OSError):
            continue
        exact = [row for row in matches if row["name"] == name and within_area(city, row["latitude"], row["longitude"],
                 country=row.get("country_code"), province=row.get("province"))]
        if exact:
            rows.append(min(exact, key=lambda r: distance(city, r)))
    candidates = {}
    for row in rows:
        name = row["name"]
        if (non_visit(name) or infrastructure(name) or name in candidates or name in known
                or (name not in trip.must and support_only(name)) or any(s in name for s in trip.avoid)):
            continue
        if not within_area(city, row["latitude"], row["longitude"], country=row.get("country_code"),
                           province=row.get("province")):
            if name in trip.must:
                raise ValueError(f"「{name}」超出目的地所在区域或边界不明确，无法确认适合在当地游览。请改选同一区域的景点。")
            continue
        km = distance(city, row)
        if km > 180:
            if name in trip.must:
                raise ValueError(f"「{name}」离{city['name']}直线约 {round(km)} 公里，不适合当日往返。请改用附近的城市出发。")
            continue
        kind = landmark_kind(name) or row.get("kind") or "景点"
        if km < 2 and name not in trip.must:
            continue
        candidates[name] = {**row, "kind":kind, "km":round(km, 1), "curated":name in curated}
    ordered = sorted(candidates.values(), key=lambda r: (r["name"] not in trip.must, not r["curated"],
                     r["kind"] != trip.landscape, r["km"]))[:max(11, len(trip.must), trip.days)]
    if not ordered:
        return ()
    center = Place("center",city["name"],"城市","",False,city["latitude"],city["longitude"],0,None,(),None,"GeoNames",None,None)
    points = [Place(f"out-{i}", r["name"],r["kind"],r.get("theme","自然"),r.get("indoor",False),r["latitude"],r["longitude"],
                    240,None,(),None,r["source"],r["source_url"],None,**map_fields(r)) for i,r in enumerate(ordered)]
    routes = road_matrix([center, *points])
    options = []
    local = []
    for row, point in zip(ordered, points):
        out = routes.get(("center",point.id))
        back = routes.get((point.id,"center"))
        routed = bool(out and back)
        if row.get("nearby_id") and not routed and point.name not in trip.must:
            continue
        if not routed:
            out = back = ceil(30 + row["km"] * 2)
        if row["km"] <= local_radius(city) and not row["curated"] and (max(out,back) < 25 or row["km"] < 5 or
                                   (row.get("tourism")=="viewpoint" and routed and max(out,back)<=50)):
            if row.get("tourism") in ("viewpoint","attraction") or point.name in trip.must:
                local.append(replace(point, minutes=55, category="观景台" if row.get("tourism")=="viewpoint" else point.category))
            continue
        travel = outing_transport(trip, row["km"], out, back, routed)
        if routed:
            travel["transport_note"]=travel["transport_note"].replace("OSRM",provider(routes,("center",point.id),(point.id,"center")))
        # Expand the radius only where the two road directions are available.
        # A short outbound drive alone cannot justify an exhausting return.
        limit = 110 if trip.pace == "慢游" else (180 if routed else 150)
        total = 200 if trip.pace == "慢游" else (320 if routed else 300)
        if max(travel["out"],travel["back"]) > limit or travel["out"]+travel["back"] > total:
            if point.name in trip.must:
                raise ValueError(f"「{point.name}」往返时间过长，建议改用附近城市出发或核实其他交通方案。")
            continue
        # Unknown peaks may be geographic records only. Never auto-schedule them.
        auto = row["curated"] or (routed and out >= 25 and row.get("tourism")=="attraction")
        options.append(dict(place=point.snapshot(), km=row["km"], routed=routed, auto=auto, **travel))
    city["excursions"] = options
    return tuple(local)


def choose_days(city, trip, base, revision):
    options = city.get("excursions", [])
    if not options:
        return {}
    if base:
        return {d["day"]:d["outing"] for d in base["days"] if d.get("outing")
                and (d["day"] != revision.day or d["outing"]["place"]["name"] in trip.must
                     or d["items"][0]["key"] in revision.locks)}
    required = [r for r in options if r["place"]["name"] in trip.must]
    local = set(trip.must) - {r["place"]["name"] for r in required}
    slots = 3 if trip.pace == "充实" else 2
    available = trip.days - ceil(len(local)/slots)
    if len(required) > available:
        raise ValueError("周边景点需要预留整天，当前天数不足以安排全部必去地点。")
    chosen = list(required)
    nature = "自然" in trip.themes or ("摄影" in trip.themes and "文化" not in trip.themes)
    if available > len(chosen) and (nature or (not trip.themes and trip.days >= 2)):
        # Keep remote trips available on request without spending a local day
        # travelling to a different region solely on a broad nature preference.
        eligible = [r for r in options if r["auto"] and r not in chosen and r["km"] <= 120
                    and (not trip.themes or r["place"].get("theme","自然") in trip.themes
                         or "摄影" in trip.themes)]
        def outing_rank(r):
            p = r["place"]
            photo = subject(p["name"],p["category"],False) if "摄影" in trip.themes else None
            return ((r["out"]+r["back"])/15-r.get("priority",0)-(photo[0] if photo else 0),r["km"])
        eligible.sort(key=outing_rank)
        if trip.landscape and "自然" in trip.themes:
            eligible.sort(key=lambda r: r["place"]["category"] != trip.landscape)
        slots = min(available, max(1, trip.days//2 if not nature else (trip.days+1)//2))
        if "文化" in trip.themes:
            slots = min(slots,trip.days//2)
        for r in eligible:
            if len(chosen) >= slots:
                break
            if r["out"]+r["back"]>240 and sum(c["out"]+c["back"]>240 for c in chosen)>=max(1,trip.days//3):
                continue
            if not any(distance(old["place"], r["place"]) < 5 for old in chosen):
                chosen.append(r)
    if chosen and (trip.days > 5 or (trip.days >= 3 and any(r["out"]+r["back"]>240 for r in chosen))):
        # Leave a city day for departure when possible and spread long transfers.
        dates = [max(1, round(i * (trip.days + 1) / (len(chosen) + 1)))
                 for i in range(1, len(chosen)+1)]
        return dict(zip(dates, chosen))
    return dict(zip(range(trip.days-len(chosen)+1, trip.days+1), chosen))


def outing_item(day, option, slow):
    travel = option["out"]
    start = max(450, (615 if slow else 570) - travel) + travel
    duration = {"雪山":285, "湖泊":225, "观景台":105, "草原":210, "瀑布":150}.get(option["place"]["category"], 240)
    return {"key":f"{day}-0", "period":"morning", "start":start, "end":start+duration+60,
            "place":dict(option["place"], minutes=duration), "leg":None,
            "reason":"周边游，已给午餐和往返留出时间。"}
