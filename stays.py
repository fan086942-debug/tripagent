"""Rank one base for the trip. No nightly rate is inferred from a map pin."""
from urllib.parse import urlencode

from boundaries import within_area
from lodging_map import hotels
from map_cache import hourly_cache
from places import fetch_json
from scenic import distance
from stay_budget import allocate

HUBS = {"飞机":("aeroway:aerodrome","机场"),"火车":("railway:station","火车站"),"大巴":("amenity:bus_station","客运站")}
HUBS["高铁"] = ("railway:station","高铁停靠站")


@hourly_cache(64)
def terminals(lat,lon,types):
    params = dict(lat=lat,lon=lon,radius=50,limit=50,osm_tag=list(types))
    try:
        data=fetch_json("https://photon.komoot.io/reverse?"+urlencode(params,doseq=True),timeout=4)
        hits=[]
        for feature in data["features"]:
            p=feature["properties"]
            name=p.get("name","")
            if not name or p.get("station")=="subway" or "地铁" in name:
                continue
            x,y=feature["geometry"]["coordinates"]
            hits.append(dict(name=name,latitude=y,longitude=x,tag=f'{p.get("osm_key")}:{p.get("osm_value")}'))
        return hits
    except (OSError,KeyError,ValueError,TypeError):
        return []


def endpoints(city,days):
    def stop(day,first):
        if day.get("outing"):
            return dict(city, name=city["name"]+"出发点")
        for item in (day["items"] if first else reversed(day["items"])):
            p=item["place"]
            if p["latitude"] is not None and p["theme"]!="美食":
                return p
        return city
    return [(stop(day,False),stop(days[i+1],True)) for i,day in enumerate(days[:-1])]


def guidance(mode, hub):
    if mode=="自驾":
        return "自驾，订前核对停车位和夜间进出"
    if mode in HUBS:
        return mode+" · "+(hub["name"]+"方向，需确认实际站点" if hub else "请核对"+HUBS[mode][1]+"接送和班次")
    return "当地出发" if mode=="当地出发" else "待定"


def plan_stay(city,days,trip,base=None):
    limits=allocate(trip,days)
    info=dict(allocation=limits, options=[], selected=0, incoming=trip.arrival, outgoing=trip.departure)
    if not limits["nights"] or trip.stay=="已安排" or not city.get("country_code"):
        return info
    pairs=endpoints(city,days)
    anchors=[p for pair in pairs for p in pair]
    modes=(trip.arrival,trip.departure)
    tags=tuple(sorted({HUBS[m][0] for m in modes if m in HUBS}))
    hubs=terminals(city["latitude"],city["longitude"],tags) if tags else []
    hubs=[h for h in hubs if within_area(city,h["latitude"],h["longitude"])]
    connections=[]
    for mode in modes:
        candidates=[h for h in hubs if mode in HUBS and h["tag"]==HUBS[mode][0]]
        connections.append(min(candidates,key=lambda h:distance(city,h),default=None))
    info.update(incoming=guidance(trip.arrival,connections[0]),outgoing=guidance(trip.departure,connections[1]))
    cap=limits["per_room"]
    target=trip.stay
    if target=="智能推荐":
        target="经济酒店" if cap<300 else "舒适酒店"
    info["target"]=target
    options=[h for h in hotels(city,anchors) if not any(word in h["name"] for word in trip.avoid)]
    # Location-only fallback for sparse map coverage or an unmatched preference.
    kinds={"经济酒店":{"酒店","经济酒店"},"舒适酒店":{"酒店","舒适酒店"}}
    wanted=kinds.get(target,{target})
    query=city["name"]+" "+target
    url="https://www.google.com/maps/search/?"+urlencode({"api":1,"query":query})
    if not any(h["kind"] in wanted for h in options):
        info["search"]=url
    if not options:
        options.append(dict(name=city["name"]+"中心周边",latitude=city["latitude"],longitude=city["longitude"],
                            kind=target,source_url=url,area_only=True))
    def rank(h):
        # Average last-stop / first-stop distance, plus arrival and departure access.
        km=sum(distance(h,a) for a in anchors)/len(anchors)
        score=km*(1.5 if trip.walk_limit is not None else .8 if trip.mobility=="自驾" or "自驾" in modes else 1)
        for mode,hub in zip(modes,connections):
            if hub:
                score+=distance(h,hub)*.35/len(pairs)
            elif mode in HUBS:
                score+=distance(city,h)*.16
        if h["kind"] not in wanted:
            score+=5
        if cap<300 and h["kind"]=="度假酒店":
            score+=6
        return score
    previous=(base or {}).get("stay_plan") or {}
    old=previous.get("options") or []
    favorite=old[previous["selected"]]["name"] if old and previous.get("manual") else None
    if favorite and not any(h["name"]==favorite for h in options):
        options.append(old[previous["selected"]])
    for h in sorted(options,key=lambda h:(h["name"]!=favorite,rank(h))):
        if any(opt["name"]==h["name"] for opt in info["options"]):
            continue
        links=[dict(last=a["name"],next=b["name"],back=round(distance(h,a),1),out=round(distance(h,b),1))
               for a,b in pairs]
        info["options"].append(dict(h,links=links,matched=h["kind"] in wanted))
        if len(info["options"])==4:
            break
    info["manual"]=bool(favorite)
    return info
