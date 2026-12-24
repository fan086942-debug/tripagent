"""Server-side AMap Web Service adapter. The planner always uses WGS84."""
import json
import logging
import math
import os
import re
import time
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from threading import Lock
from urllib.parse import urlencode
from urllib.request import urlopen

from boundaries import country_at, province_at, within_area

log = logging.getLogger("tripagent.amap")
KEY_FILE = Path(__file__).with_name("data") / "amap.key"
_lock = Lock()
_blocked = {}
_last = 0.


def key():
    value = os.getenv("TRIPAGENT_AMAP_KEY", "").strip()
    if value:
        return value
    try:
        return KEY_FILE.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        return ""


def mainland(city):
    return city.get("country_code") == "CN" and country_at(city.get("latitude"), city.get("longitude")) == "CN"


def _request(path, **params):
    token = key()
    if not token:
        return {}
    identity = sha256(token.encode()).digest()
    try:
        return _cached(identity, path, urlencode(params), int(time.time()//600))
    except (OSError, ValueError, HTTPException, TimeoutError):
        # HTTPError strings may contain a URL with the private key.
        log.warning("AMap request unavailable endpoint=%s", path)
        return {}


@lru_cache(maxsize=384)
def _cached(identity, path, query, window):
    global _last
    with _lock:
        now = time.monotonic()
        if _blocked.get(identity,0)>now:
            raise ValueError("cooldown")
        if now-_last < .22:
            time.sleep(.22-(now-_last))
        _last = time.monotonic()
    url = "https://restapi.amap.com/"+path+"?"+query+"&"+urlencode({"key":key()})
    try:
        with urlopen(url, timeout=3) as response:
            data = json.loads(response.read(1500000))
    except (OSError, ValueError, HTTPException):
        _blocked[identity] = time.monotonic()+20
        raise
    if not isinstance(data,dict) or str(data.get("status"))!="1":
        code = str(data.get("infocode","")) if isinstance(data,dict) else ""
        log.warning("AMap rejected endpoint=%s code=%s", path, code if code.isdigit() else "invalid")
        if code in {"10001","10003","10004","10005","10006","10007","10009","10010","10021","10044"}:
            _blocked[identity] = time.monotonic()+60
        raise ValueError("service error")
    return data


def gcj(lat, lon):
    x,y=lon-105,lat-35
    def wave(v):
        return math.sin(math.pi*v)
    common=20*(wave(x*6)+wave(x*2))
    r=math.sqrt(abs(x))
    north=(-100+2*x+3*y+y*y/5+x*y/10+r/5
           +(common+20*wave(y)+40*wave(y/3)+160*wave(y/12)+320*wave(y/30))*2/3)
    east=(300+x+2*y+x*x/10+x*y/10+r/10
          +(common+20*wave(x)+40*wave(x/3)+150*wave(x/12)+300*wave(x/30))*2/3)
    rad=math.radians(lat)
    e2=.006693421622965943
    q=1-e2*math.sin(rad)**2
    scale=180*math.sqrt(q)/(6378245*math.pi)
    return lat+north*scale*q/(1-e2), lon+east*scale/math.cos(rad)


def _position(lat,lon):
    y,x=gcj(lat,lon)
    return f"{x:.6f},{y:.6f}"


def _point(row):
    try:
        x,y=map(float,row["location"].split(","))
        if not (73<x<136 and 3<y<54):
            return None
        lat,lon=y,x
        for _ in range(3):
            a,b=gcj(lat,lon)
            lat,lon=lat+y-a,lon+x-b
        if country_at(lat,lon)=="CN":
            return round(lat,6),round(lon,6)
    except (KeyError,ValueError,TypeError,AttributeError):
        return None


def _rows(data,field):
    rows=data.get(field)
    if isinstance(rows,list):
        yield from (r for r in rows if isinstance(r,dict))


def geocode(name,country=""):
    if country.casefold() not in ("","中国","cn","china","中国大陆") or not key():
        return None
    from matching import split_region, namesakes
    if not re.fullmatch(r"[\u3400-\u9fff·]{2,55}",name) or name.startswith(("香港","澳门","台湾")):
        return None
    province,term=split_region(name)
    choices=namesakes(name)
    parent=""
    if len(choices)>1:
        return None
    if choices:
        term=choices[0]["label"]
        province,_,parent=choices[0]["area"].partition(" · ")
    result=_request("v3/geocode/geo",address=name)
    valid=[]
    for row in _rows(result,"geocodes"):
        point=_point(row)
        if not point:
            continue
        area=province_at(*point)
        state=row.get("province") or ""
        city=row.get("city") or state
        if not all(isinstance(v,str) for v in (state,city)) or not area or not state.startswith(area):
            continue
        if province and not state.startswith(province) or parent and city.removesuffix("市")!=parent.removesuffix("市"):
            continue
        level=row.get("level")
        label={"市":city,"区县":row.get("district"),"乡镇":row.get("township")}.get(str(level))
        if not isinstance(label,str) or not label:
            continue
        if term.removesuffix("市")!=label.removesuffix("市") and not (level in ("区县","乡镇") and term.endswith(label) and term.startswith(city.removesuffix("市"))):
            continue
        valid.append(dict(name=label, latitude=point[0],longitude=point[1],timezone="Asia/Shanghai",
                          country_code="CN",level="城市" if level=="市" else label[-1],
                          province=area,region=area+", 中国",source="高德地图",adcode=str(row.get("adcode") or "")))
    return valid[0] if len(valid)==1 else None


def search(city,center,group,keyword=""):
    if not key() or not mainland(city) or not within_area(city,*center):
        return ()
    types,radius={"sights":("110000|140100|140200|140300",30000),
                  "hotel":("100000",12000),"food":("050100|050200|050300|050800",8000)}[group]
    params=dict(location=_position(*center),page_size=25)
    if keyword:
        params.update(keywords=keyword,region=city["name"],city_limit="true")
        data=_request("v5/place/text",**params)
    else:
        params.update(types=types,radius=radius,sortrule="weight")
        data=_request("v5/place/around",**params)
    result=[]
    for row in _rows(data,"pois"):
        point=_point(row)
        name=row.get("name")
        if not point or not isinstance(name,str) or not name.strip() or not isinstance(row.get("id"),str):
            continue
        if re.search("停车场|售票处|检票口|出入口|游客中心|已关闭|暂停营业|卫生间|服务中心|管理处|专用通道",name):
            continue
        state=row.get("pname") or ""
        if not isinstance(state,str) or not within_area(city,*point,province=state):
            continue
        category=str(row.get("type",""))
        if group=="hotel":
            kind="hostel" if re.search("青旅|青年旅",name) else "guest_house" if re.search("民宿|客栈",name) else "hotel"
        elif group=="food":
            kind="restaurant"
        else:
            kind="museum" if re.search("博物馆|纪念馆|展览馆",category+name) else "park" if re.search("公园|森林|湿地|自然保护区",category+name) else "attraction"
        result.append(dict(id="amap-"+row["id"],name=name.strip(),country_code="CN",province=state,
                           latitude=point[0],longitude=point[1],tourism=kind,
                           kind="快餐店" if "快餐" in category else "餐馆" if group=="food" else "景点",
                           opening_hours=None,source="高德地图",source_url="https://uri.amap.com/marker?"+
                           urlencode({"position":row["location"],"name":name,"src":"TripAgent"})))
    return tuple(result)


class DrivingTimes(dict):
    provider="高德地图"


def driving(points):
    """One distance query per destination, capped at 12, no partial mixed-source matrix."""
    if not key():
        return {}
    located={p.id:p for p in points if p.latitude is not None and p.longitude is not None}
    if not 2<=len(located)<=12 or any(country_at(p.latitude,p.longitude)!="CN" for p in located.values()):
        return {}
    positions={i:_position(p.latitude,p.longitude) for i,p in located.items()}
    result=DrivingTimes()
    for target,coord in positions.items():
        origins=[i for i in positions if i!=target]
        data=_request("v3/distance",origins="|".join(positions[i] for i in origins),destination=coord,type=1)
        if not data or not isinstance(data.get("results"),list):
            return {}
        for row in _rows(data,"results"):
            try:
                i=int(row["origin_id"])
                seconds=int(row["duration"])
                if 1<=i<=len(origins) and seconds>0 and str(row.get("code","0"))=="0" and not row.get("info"):
                    result[origins[i-1],target]=math.ceil(seconds/60)
            except (KeyError,ValueError,TypeError):
                continue
    return result
