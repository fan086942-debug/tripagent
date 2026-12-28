"""Server-side AMap Web Service adapter. The planner always uses WGS84."""
import json
import logging
import math
import os
import re
import time
import sqlite3
import socket
import ssl
from datetime import datetime, timedelta, timezone
from contextlib import closing, contextmanager
from collections import OrderedDict
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from threading import Lock
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import amap_budget
import amap_disk
from place_photos import remember_poi
from map_cache import LocalDenial, SingleFlight, provider_lock, record_event, report_failure, stage
from boundaries import coastal_center, country_at, province_at, within_area
from site_rules import VENUE, folded, non_visit

log = logging.getLogger("tripagent.amap")
KEY_FILE = Path(__file__).with_name("data") / "amap.key"
_lock = Lock()
_blocked = {}
_last = 0.


QUOTA_DB = KEY_FILE.with_name("amap-usage.sqlite3")


def _today():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def _daily_limit():
    return max(0, int(os.getenv("TRIPAGENT_AMAP_DAILY_LIMIT", "50")))


def _pace(db):
    """Serialize starts across processes using only the shared ledger clock."""
    global _last
    qps = max(1, min(3, int(os.getenv("TRIPAGENT_AMAP_QPS", "3"))))
    # Leave headroom for process scheduling after the pacing clock advances.
    interval = max(.35, 1 / qps) + .15
    db.execute("CREATE TABLE IF NOT EXISTS pace(id INTEGER PRIMARY KEY, stamp REAL NOT NULL)")
    row = db.execute("SELECT stamp FROM pace WHERE id=1").fetchone()
    # A backwards wall-clock adjustment may add one interval, never an unbounded wait.
    elapsed = min(time.monotonic() - _last, time.time() - row[0] if row else interval)
    if elapsed < interval:
        time.sleep(interval - max(0, elapsed))
    db.execute("INSERT OR REPLACE INTO pace VALUES(1,?)", (time.time(),))
    _last = time.monotonic()


@contextmanager
def _ledger():
    QUOTA_DB.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(QUOTA_DB, timeout=1)) as db, db:
        # Preserve totals from before the per-endpoint ledger was introduced.
        db.execute("CREATE TABLE IF NOT EXISTS usage(day TEXT PRIMARY KEY, calls INTEGER NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS endpoints(
            day TEXT, path TEXT, calls INTEGER NOT NULL DEFAULT 0, exhausted INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(day, path))""")
        yield db


def _month_usage(db, day):
    """Reconstruct local month-to-date spend, including pre-endpoint ledgers."""
    month = day[:7]
    totals, endpoints, known = {}, {}, {}
    if db is not None:
        bounds = (month+"-01", month+"-31")
        totals = dict(db.execute("SELECT day,calls FROM usage WHERE day BETWEEN ? AND ?", bounds))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='endpoints'").fetchone():
            for date, path, calls in db.execute(
                    "SELECT day,path,calls FROM endpoints WHERE day BETWEEN ? AND ?", bounds):
                if not isinstance(calls, int) or calls < 0:
                    raise ValueError("invalid endpoint count")
                endpoints[path] = endpoints.get(path, 0) + calls
                known[date] = known.get(date, 0) + calls
    # Missing history cannot safely be assigned to one bucket. Count it
    # once in total attempts, but reserve capacity in both service budgets.
    unattributed = sum(max(0, n - known.get(d, 0)) for d, n in totals.items())
    grouped = {"search": 0, "lbs": 0, "unknown": unattributed}
    for path, calls in endpoints.items():
        grouped[amap_budget.service_group(path)] += calls
    limits = amap_budget.monthly_limits()
    remaining = {key: max(0, limit-grouped[key]-grouped["unknown"]) for key, limit in limits.items()}
    return dict(month=month, scope="local_ledger", attempts=sum(grouped.values()), endpoints=endpoints,
                service_attempts=grouped, limits=limits, remaining=remaining)


def usage_month():
    """Local budget only. The provider and other installations may have additional usage."""
    day = _today()
    if not QUOTA_DB.exists():
        return _month_usage(None, day)
    with closing(sqlite3.connect(QUOTA_DB.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        return _month_usage(db, day)


def _reserve(path="other", *, pace=False, on_error=None):
    """Debit before sending. Counters survive restarts, failed requests and multiple workers."""
    try:
        limit = _daily_limit()
        if path == "v3/distance":
            limit -= amap_budget.hospitality_reserve()
        if limit <= 0:
            return False
        with _ledger() as db:
            db.execute("BEGIN IMMEDIATE")
            day = _today()
            remaining = _month_usage(db, day)["remaining"]
            if remaining.get(amap_budget.service_group(path), min(remaining.values())) <= 0:
                return False
            if db.execute("SELECT 1 FROM endpoints WHERE day=? AND path=? AND exhausted=1",
                          (day, path)).fetchone():
                return False
            preview = amap_budget.is_preview()
            if preview:
                cap = int(os.getenv("TRIPAGENT_AMAP_PREVIEW_LIMIT", "5"))
                db.execute("CREATE TABLE IF NOT EXISTS previews(day TEXT PRIMARY KEY, calls INTEGER NOT NULL)")
                row = db.execute("SELECT calls FROM previews WHERE day=?", (day,)).fetchone()
                if (row[0] if row else 0) >= cap:
                    return False
            result = db.execute(
                "INSERT INTO usage VALUES (?, 1) ON CONFLICT(day) DO UPDATE "
                "SET calls=calls+1 WHERE calls < ?", (day, limit))
            if not result.rowcount:
                return False
            db.execute("INSERT INTO endpoints(day,path,calls) VALUES(?,?,1) "
                       "ON CONFLICT(day,path) DO UPDATE SET calls=calls+1", (day, path))
            if preview:
                db.execute("INSERT INTO previews VALUES(?,1) ON CONFLICT(day) DO UPDATE SET calls=calls+1",
                           (day,))
        # Durable quota commits can be slow. Only start the shared dispatch
        # clock after that commit, without holding a write lock on the ledger.
        if pace:
            clock = QUOTA_DB.with_suffix(".pace.sqlite3")
            with closing(sqlite3.connect(clock,timeout=2)) as gate, gate:
                # Ephemeral scheduling state, never the durable quota database.
                gate.execute("PRAGMA synchronous=OFF")
                gate.execute("BEGIN IMMEDIATE")
                _pace(gate)
            if day != _today():
                return False
        return True
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        log.warning("AMap budget unavailable, skipping request")
        if on_error:
            on_error()
        return False


def _exhausted(path):
    try:
        with _ledger() as db:
            db.execute("INSERT INTO endpoints(day,path,exhausted) VALUES(?,?,1) "
                       "ON CONFLICT(day,path) DO UPDATE SET exhausted=1", (_today(), path))
    except (sqlite3.Error, OSError):
        log.warning("AMap daily cooldown unavailable")


def usage_today():
    if not QUOTA_DB.exists():
        return dict(attempts=0, endpoints={}, exhausted=[])
    # A matrix preflight must not write to or migrate the ledger.
    with closing(sqlite3.connect(QUOTA_DB.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        day = _today()
        db.execute("BEGIN")
        total = db.execute("SELECT calls FROM usage WHERE day=?", (day,)).fetchone()
        rows = []
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='endpoints'").fetchone():
            rows = db.execute("SELECT path,calls,exhausted FROM endpoints WHERE day=?", (day,)).fetchall()
        report = dict(attempts=total[0] if total else 0,
                      endpoints={p: n for p, n, _ in rows},
                      exhausted=[p for p, _, exhausted in rows if exhausted])
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='previews'").fetchone():
            preview = db.execute("SELECT calls FROM previews WHERE day=?", (day,)).fetchone()
            report["previews"] = preview[0] if preview else 0
        return report


def can_afford(n):
    """Matrix preflight. n includes hospitality slots for the shared limits only."""
    path = "v3/distance"
    token = key()
    if not token or n <= 0 or n > amap_budget.remaining():
        return False
    identity = sha256(token.encode()).digest()
    with _lock:
        if _cooling(identity, path):
            return False
    try:
        usage = usage_today()
        distances = max(1, n - amap_budget.hospitality_reserve())
        return (path not in usage["exhausted"] and usage["attempts"] + n <= _daily_limit()
                and distances <= usage_month()["remaining"]["lbs"])
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        return False


def key():
    if os.getenv("TRIPAGENT_AMAP_DISABLED") == "1":
        return ""
    value = os.getenv("TRIPAGENT_AMAP_KEY", "").strip()
    if value:
        return value
    try:
        return KEY_FILE.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        return ""


def mainland(city):
    return city.get("country_code") == "CN" and (
        country_at(city.get("latitude"), city.get("longitude")) == "CN" or bool(coastal_center(city)))


def _searchable(city, center):
    if city.get("country_code") != "CN":
        stage("amap_outside")
        return False
    if not mainland(city) or not (within_area(city, *center) or
        (tuple(center) == (city["latitude"], city["longitude"]) and coastal_center(city))):
        stage("amap_scope_rejected")
        return False
    if not key():
        stage("amap_disabled")
        return False
    return True


class _ResponseCache:
    """Bounded, process-local only. The ledger never holds queries, keys or responses."""
    def __init__(self):
        self.rows = OrderedDict()
        self.routes = OrderedDict()
        self.lock = Lock()
        self.flights = SingleFlight()

    def cache_clear(self):
        with self.lock:
            self.rows.clear()
            self.routes.clear()

    def fetch(self, identity, path, query):
        cache_key = identity, path, sha256(query.encode()).digest()
        rows = self.routes if path == "v3/distance" else self.rows
        capacity = 96 if rows is self.routes else 288

        def load():
            with self.lock:
                entry = rows.get(cache_key)
                if entry and time.monotonic() < entry[0]:
                    rows.move_to_end(cache_key)
                    amap_budget.record(path, "cache_hit" if entry[1] else "negative_hit")
                    record_event("cache_hit" if entry[1] else "backoff")
                    return entry[1]
            saved = amap_disk.access(QUOTA_DB.parent,cache_key)
            if saved:
                result, ttl = saved
                amap_budget.record(path,"disk_cache_hit")
                record_event("cache_hit")
            else:
                result, ttl = _send(identity, path, query)
                if result and ttl==86400:
                    amap_disk.access(QUOTA_DB.parent,cache_key,result)
            if ttl:
                with self.lock:
                    rows[cache_key] = time.monotonic() + ttl, result
                    rows.move_to_end(cache_key)
                    if len(rows) > capacity:
                        rows.popitem(last=False)
            return result

        try:
            data, shared = self.flights.run((cache_key, amap_budget.request_scope()), load)
        except LocalDenial:
            record_event("quota")
            return {}
        if shared:
            amap_budget.record(path, "shared_wait")
            if data:
                # Retain the original aggregate metric for all successful free reads.
                amap_budget.record(path, "cache_hit")
        return data


_cached = _ResponseCache()


def _request(path, **params):
    token = key()
    if not token:
        amap_budget.record(path, "disabled")
        return {}
    data = _cached.fetch(sha256(token.encode()).digest(), path, urlencode(sorted(params.items())))
    # Even a valid zero-result response contains a status. Empty objects
    # here mean a provider rejection, transport failure or local quota.
    if not data:
        report_failure("amap." + path)
    return data


def _cooling(identity, path):
    return max(_blocked.get(identity, 0), _blocked.get((identity, path), 0)) > time.monotonic()


def _error_category(exc):
    # URL-bearing exception strings must never reach logs.
    if isinstance(exc, HTTPError):
        return "http_" + str(exc.code) if isinstance(exc.code, int) else "http"
    cause = exc.reason if isinstance(exc, URLError) else exc
    if isinstance(cause, socket.gaierror):
        return "dns"
    if isinstance(cause, ssl.SSLError):
        return "tls"
    if isinstance(cause, TimeoutError):
        return "timeout"
    if isinstance(cause, ValueError):
        return "invalid_response"
    return "transport_error"


def _send(identity, path, query):
    with provider_lock(_lock):
        if _cooling(identity, path):
            amap_budget.record(path, "cooldown")
            record_event("backoff")
            return {}, 0
        token = key()
        if not token or sha256(token.encode()).digest() != identity:
            amap_budget.record(path, "disabled")
            record_event("provider_error")
            return {}, 0
        checked_day = False
        ledger_error = False

        def unavailable():
            nonlocal ledger_error
            ledger_error = True

        def reserve_day(route):
            nonlocal checked_day
            checked_day = True
            return _reserve(route, pace=True, on_error=unavailable)

        if not amap_budget.reserve(path, reserve_day):
            if not checked_day:
                # A trip/city cap must not spill over to another user's budget.
                raise LocalDenial()
            record_event("provider_error" if ledger_error else "quota")
            return {}, 0
    url = "https://restapi.amap.com/" + path + "?" + query + "&" + urlencode({"key": token})
    try:
        stage("amap_sent")
        with urlopen(url, timeout=3) as response:
            data = json.loads(response.read(1500000))
    except (OSError, ValueError, HTTPException) as exc:
        category = _error_category(exc)
        if (category in {"timeout", "transport_error", "http_502", "http_503", "http_504"}
                and path in {"v5/place/around","v5/place/text"} and amap_budget.may_recover()):
            # Retry under the same single-flight owner, with a second atomic debit.
            # A rejected request, valid zero, or a retry itself cannot recurse.
            amap_budget.record(path, category)
            stage("amap_retry")
            with amap_budget.discovery_channel("recovery"):
                data, ttl = _send(identity, path, query)
            if data:
                stage("amap_recovered")
                data = dict(data, _recovered=True)
            return data, ttl
        with _lock:
            _blocked[identity, path] = time.monotonic() + 20
        # HTTPError strings may contain a URL with the private key.
        log.warning("AMap request unavailable endpoint=%s cause=%s", path, category)
        amap_budget.record(path, category)
        record_event("upstream_timeout" if category == "timeout" else "provider_error")
        return {}, 0
    if isinstance(data, dict) and str(data.get("status")) == "1":
        return data, 600 if path == "v3/distance" else 86400
    code = str(data.get("infocode", "")) if isinstance(data, dict) else ""
    code = code if re.fullmatch(r"[0-9]{5}", code) else "invalid"
    log.warning("AMap rejected endpoint=%s code=%s", path, code)
    amap_budget.record(path, "rejected_" + code)
    record_event("quota" if code in {"10003", "10021"} else "provider_error")
    with _lock:
        if code == "10003":
            _exhausted(path)
        elif code == "10021":
            _blocked[identity, path] = time.monotonic() + 2
        elif code in {"10001","10004","10005","10006","10007","10009","10010","10044"}:
            _blocked[identity] = time.monotonic() + 60
        else:
            return {}, 60  # Only this exact request was rejected.
    return {}, 0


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
    if not _searchable(city, center):
        return ()
    types,radius={"sights":("110000|140100|140200|140300",30000),
                  "hotel":("100000",12000),"food":("050100|050200|050300|050800",8000)}[group]
    params=dict(location=_position(*center),page_size=25)
    if group in ("sights","food"):
        params.update(show_fields="business,photos" if group=="sights" else "business")
    if keyword:
        params.update(keywords=keyword,region=city["name"],city_limit="true")
        data=_request("v5/place/text",**params)
    else:
        params.update(types=types,radius=radius,sortrule="distance" if group=="food" else "weight")
        data=_request("v5/place/around",**params)
    return _pois(city, data, group, requested=keyword)


def discover(city, center, keyword, radius_km):
    """Search one keyword around a WGS84 centre. v5 accepts up to 50,000 m."""
    term = " ".join(keyword.split())
    if (not term or "|" in term or len(term)>80 or not 0 < radius_km <= 50
            or not _searchable(city, center)):
        return ()
    data = _request("v5/place/around", location=_position(*center), keywords=term, show_fields="business,photos",
                    page_size=25, radius=math.ceil(radius_km*1000), sortrule="weight")
    return _discover_rows(city, center, data, radius_km, "base")


def supplemental(city, channel, term, radius_km):
    center = city["latitude"], city["longitude"]
    if (channel not in {"grade","type","seed"} or not 0 < radius_km <= 50
            or not _searchable(city,center) or amap_budget.expansion_mode()=="base"):
        return ()
    if channel != "grade" and (not term or len(term)>80 or "|" in term):
        return ()
    params = dict(location=_position(*center), page_size=25, show_fields="business,photos")
    if channel == "seed":
        params.update(region=city.get("adcode") or city["name"], city_limit="true", keywords=term)
        path = "v5/place/text"
    else:
        params.update(radius=math.ceil(radius_km*1000), sortrule="weight")
        if channel == "grade":
            params.update(types="110201|110202|110203")
        else:
            params.update(keywords=term)
        path = "v5/place/around"
    with amap_budget.discovery_channel(channel):
        data = _request(path, **params)
    return _discover_rows(city, center, data, radius_km, channel, term if channel=="seed" else "")


def _discover_rows(city, center, data, radius_km, channel, requested=""):
    from scenic import distance
    origin = dict(latitude=center[0], longitude=center[1])
    if not isinstance(data.get("pois"), list):
        stage("amap_failed")
        if data:
            record_event("provider_error")
        return ()
    stage("amap_raw", len(data["pois"]))
    eligible = _pois(city, data, "sights", requested=requested)
    stage("amap_filtered", len(data["pois"])-len(eligible))
    hits = []
    for row in eligible:
        if distance(origin, row)>radius_km:
            stage("amap_radius_rejected")
            continue
        if requested and folded(row["name"]) != folded(requested):
            stage("amap_seed_mismatch")
            continue
        hits.append(dict(row, tag="tourism:"+row["tourism"],
                         retrieval_channel="recovery" if data.get("_recovered") else channel))
    stage("amap_returned", len(hits))
    return tuple(hits)


_NON_VISIT = re.compile(r"住宿服务|餐饮服务|购物服务|交通设施服务|商务住宅|生活服务|公司企业|医疗保健服务")


def _business(raw):
    """Advisory evidence only. Neither averages nor opening text imply a ticket price."""
    result = {}
    if not isinstance(raw, dict):
        return result
    for field in ("keytag","opentime_week"):
        value = raw.get(field)
        if isinstance(value,str) and value.strip() and len(value)<=1024:
            result[field] = value.strip()
    try:
        rating = float(str(raw.get("rating")))
        if 0 < rating <= 5:
            result["rating"] = rating
    except ValueError:
        pass
    return result


def _pois(city, data, group, *, requested=""):
    result=[]
    for row in _rows(data,"pois"):
        business = _business(row.get("business"))
        if group=="sights":
            for field in ("keytag","opentime_week","rating"):
                if isinstance(row.get("business"),dict) and field in row["business"]:
                    stage("amap_raw_"+field)
                if field in business:
                    stage("amap_parsed_"+field)
        point=_point(row)
        name=row.get("name")
        if not point:
            stage("amap_unverified_point")
        if not point or not isinstance(name,str) or not name.strip() or not isinstance(row.get("id"),str):
            continue
        if re.search("停车场|售票处|检票口|出入口|游客中心|已关闭|暂停营业|卫生间|服务中心|管理处|专用通道",name):
            stage("amap_non_visit")
            continue
        state=row.get("pname") or ""
        if not isinstance(state,str) or not within_area(city,*point,province=state):
            stage("amap_area_rejected")
            continue
        category=folded(str(row.get("type","")))
        if group == "sights":
            # A hotel can house a museum, while a museum-branded hotel is lodging.
            title = folded(name)
            if non_visit(title) or title.endswith("门店") or re.search(
                    r"(?:金库[壹贰叁肆伍陆柒捌玖拾\d]+|会议室|厨房|客房|磁浮站|磁悬浮站|站\((?:磁浮|磁悬浮)\))$",title):
                stage("amap_non_visit")
                continue
            venue = VENUE.search(title) or VENUE.search(category)
            if _NON_VISIT.search(category):
                explicit = folded(requested) == title and re.search(
                    r"(?:古街|古镇|历史街区|会馆|园林|大巴扎|夜市|遗址|寺|宫|塔|阁|桥)$",title)
                if not venue and not explicit:
                    stage("amap_category_rejected")
                    continue
        if group=="hotel":
            kind="hostel" if re.search("青旅|青年旅",name) else "guest_house" if re.search("民宿|客栈",name) else "hotel"
        elif group=="food":
            kind="restaurant"
        else:
            kind="museum" if venue else "park" if re.search("公园|森林|湿地|自然保护区",category+title) else "attraction"
        result.append(dict(id="amap-"+row["id"],name=name.strip(),country_code="CN",province=state,
                           business=business,retrieval_channel="base",
                           latitude=point[0],longitude=point[1],tourism=kind,
                           kind="快餐店" if "快餐" in category else "餐馆" if group=="food" else "景点",
                           opening_hours=None,source="高德地图",source_url="https://uri.amap.com/marker?"+
                           urlencode({"position":row["location"],"name":name,"src":"TripAgent"})))
        if group == "sights":
            remember_poi(result[-1], row.get("photos"))
    return tuple(result)


class DrivingTimes(dict):
    provider="高德地图"


def driving(points, *, partial=False):
    from amap_matrix import driving as matrix
    return matrix(points, partial=partial)
