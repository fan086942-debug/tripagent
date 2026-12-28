import json
import os
import logging
from urllib.error import URLError
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Query
from covers import covers
from photo_sources import additional_photos
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from accounts import Access, authorize, router as account_routes

import amap_service
import amap_budget
from route_intake import route_intake
from international import CountryConflict
from matching import matches, similar, LANDMARKS
from intelligence import travel_today
from revision_intent import Clarification, validate_request
from planner import schedule
import search_queue
from schemas import Prompt, Revision, TripInput

logger = logging.getLogger("tripagent.jobs")
ROOT = Path(__file__).resolve().parent
REGIONS = json.loads((ROOT / "regions.json").read_text(encoding="utf-8"))
DB = Path(os.getenv("TRIPAGENT_DB", ROOT / "data/trips.sqlite3"))


@contextmanager
def connection(*,write=False):
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            if not write:
                db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app):
    app.state.access = Access()
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB,timeout=10)
    try:
        if db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower()!="wal":
            raise RuntimeError("数据库无法启用 WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS trips(id TEXT PRIMARY KEY, settings TEXT, active TEXT);
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, trip TEXT, status TEXT, message TEXT, revision TEXT);
            CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY, trip TEXT, base TEXT, plan TEXT);
            CREATE INDEX IF NOT EXISTS job_trip ON jobs(trip);
            CREATE INDEX IF NOT EXISTS version_trip ON versions(trip);
        """)
    finally:
        db.close()
    with connection(write=True) as db:
        if "owner" not in {row["name"] for row in db.execute("PRAGMA table_info(trips)")}:
            db.execute("ALTER TABLE trips ADD COLUMN owner TEXT NOT NULL DEFAULT ''")
        db.execute("CREATE INDEX IF NOT EXISTS trip_owner ON trips(owner)")
        db.execute("UPDATE jobs SET status='failed',message='上次任务被中断，可以重试' WHERE status='running'")
    yield


app = FastAPI(title="TripAgent", lifespan=lifespan)
app.middleware("http")(authorize)
app.include_router(account_routes)


def one(db, sql, *args):
    row = db.execute(sql, args).fetchone()
    if not row:
        raise HTTPException(404, "记录不存在")
    return dict(row)


def owned_trip(db,tid,owner):
    return one(db,"SELECT id,settings,active FROM trips WHERE id=? AND owner=?",tid,owner)


def owned_job(db,jid,owner):
    return one(db,"SELECT jobs.* FROM jobs JOIN trips ON trips.id=jobs.trip "
                   "WHERE jobs.id=? AND trips.owner=?",jid,owner)


@app.get("/api/health")
def health():
    return {"service": "TripAgent", "amap_configured": bool(amap_service.key()), "model": bool(os.getenv("TRIPAGENT_MODEL_URL") and os.getenv("TRIPAGENT_MODEL"))}


@app.post("/api/intake")
def intake(prompt: Prompt):
    try:
        result = route_intake(prompt.text, prompt.destination)
    except CountryConflict as exc:
        raise HTTPException(422, str(exc)) from exc
    check_start(result["fields"].get("start"))
    return result


def check_start(start):
    if start and str(start) < travel_today().isoformat():
        raise HTTPException(422, "出发日期已过，请选择今天或以后的日期（北京时间）。")


@app.get("/api/matches")
def location_matches(q: str, landmark: bool=False):
    if not 2 <= len(q.strip()) <= 100:
        return []
    if landmark:
        return similar(q.strip(), {row["name"] for row in LANDMARKS})
    try:
        with amap_budget.preview(q.strip()):
            return matches(q)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/trips", status_code=201)
def create(request: Request, settings: TripInput):
    check_start(settings.start)
    region = settings.destination.removesuffix("省").removesuffix("维吾尔自治区").removesuffix("自治区")
    if region in REGIONS:
        raise HTTPException(422, f"请选择{region}的一座城市，例如{'、'.join(REGIONS[region])}。")
    for stop in settings.stops:
        if stop.city.removesuffix("省").removesuffix("自治区") in REGIONS:
            raise HTTPException(422, f"请把{stop.city}细化为具体城市。")
    tid = uuid4().hex
    with connection(write=True) as db:
        db.execute("INSERT INTO trips(id,settings,owner) VALUES(?,?,?)",
                   (tid, settings.model_dump_json(),request.state.owner))
    return {"id": tid}


@app.get("/api/trips")
def history(request: Request):
    with connection() as db:
        return [{"id": row["id"], "settings": json.loads(row["settings"]), "active": row["active"]}
                for row in db.execute("SELECT * FROM trips WHERE owner=? ORDER BY rowid DESC",(request.state.owner,))]


@app.delete("/api/trips/{tid}")
def delete_trip(request: Request, tid: str):
    with connection(write=True) as db:
        owned_trip(db,tid,request.state.owner)
        if db.execute("SELECT 1 FROM jobs WHERE trip=? AND status='running'", (tid,)).fetchone():
            raise HTTPException(409, "行程正在生成，请先取消任务或等待完成。")
        db.execute("DELETE FROM versions WHERE trip=?", (tid,))
        db.execute("DELETE FROM jobs WHERE trip=?", (tid,))
        db.execute("DELETE FROM trips WHERE id=?", (tid,))
    return {"deleted": tid}


@app.get("/api/trips/{tid}")
def read(request: Request, tid: str):
    with connection() as db:
        trip = owned_trip(db,tid,request.state.owner)
        trip["settings"] = json.loads(trip["settings"])
        trip["versions"] = []
        for row in db.execute("SELECT * FROM versions WHERE trip=? ORDER BY rowid DESC", (tid,)):
            plan = json.loads(row["plan"])
            plan.pop("catalog")
            trip["versions"].append({"id": row["id"], "base": row["base"], **plan})
        job = db.execute("SELECT * FROM jobs WHERE trip=? ORDER BY rowid DESC LIMIT 1", (tid,)).fetchone()
        trip["job"] = dict(job) if job else None
    return trip


@app.post("/api/trips/{tid}/versions/{vid}/stay/{index}")
def select_stay(request: Request, tid: str, vid: str, index: int):
    with connection(write=True) as db:
        owned_trip(db,tid,request.state.owner)
        row=one(db,"SELECT plan FROM versions WHERE trip=? AND id=?",tid,vid)
        plan=json.loads(row["plan"])
        stay=plan.get("stay_plan")
        if not stay or not 0 <= index < len(stay["options"]):
            raise HTTPException(422,"住宿选项已失效，请重新打开行程。")
        stay.update(selected=index,manual=True)
        db.execute("UPDATE versions SET plan=? WHERE id=? AND trip=?",
                   (json.dumps(plan,ensure_ascii=False),vid,tid))
    return {"selected":index}


class Cancelled(Exception):
    pass


def run_job(jid, tid, settings, base, revision):
    with search_queue.job_window(jid):
        _run_job(jid, tid, settings, base, revision)


def _run_job(jid, tid, settings, base, revision):
    stage = "准备规划"

    def progress(message):
        nonlocal stage
        stage = message
        with connection(write=True) as db:
            if not db.execute("UPDATE jobs SET message=? WHERE id=? AND status='running'", (message, jid)).rowcount:
                raise Cancelled()

    try:
        if settings.stops:
            from multi_schedule import schedule_multi
            plan = schedule_multi(settings, progress, base, revision)
        else:
            plan = schedule(settings, progress, base, revision)
        with connection(write=True) as db:
            if db.execute("UPDATE jobs SET status='done',message='草稿已生成' WHERE id=? AND status='running'", (jid,)).rowcount:
                db.execute("INSERT INTO versions VALUES(?,?,?,?)",
                           (jid, tid, revision.base_version if revision else None, json.dumps(plan, ensure_ascii=False)))
    except (Cancelled, search_queue.CancelledError):
        return
    except Exception as exc:
        if type(exc) is ValueError or isinstance(exc, Clarification):
            message = str(exc)
            logger.warning("Planning rejected job=%s stage=%s reason=%s",jid,stage,message)
        else:
            logger.exception("Planning failed job=%s stage=%s",jid,stage)
            if isinstance(exc,TimeoutError) or isinstance(getattr(exc,"reason",None),TimeoutError):
                message = "外部服务响应超时，请稍后重试。"
            elif isinstance(exc,(URLError,ConnectionError)):
                message = "无法连接外部服务，请检查网络后重试。"
            elif isinstance(exc,sqlite3.Error):
                message = "行程数据读写失败，请稍后重试。"
            elif isinstance(exc,json.JSONDecodeError):
                message = "收到的数据格式异常，暂时无法完成规划。"
            else:
                message = "行程生成发生内部错误，请稍后重试。"
            message += f"（任务 {jid[:8]}）"
        with connection(write=True) as db:
            db.execute("UPDATE jobs SET status='failed',message=? WHERE id=? AND status='running'", (message, jid))


def enqueue(tid, tasks, owner, revision=None):
    jid = uuid4().hex
    with connection(write=True) as db:
        trip = owned_trip(db,tid,owner)
        if db.execute("SELECT 1 FROM jobs WHERE trip=? AND status='running'", (tid,)).fetchone():
            raise HTTPException(409, "已有任务在进行，请等待或取消。")
        base = None
        if revision:
            if trip["active"] != revision.base_version:
                raise HTTPException(409, "行程版本已变化，请重新打开后调整。")
            base = json.loads(one(db, "SELECT plan FROM versions WHERE trip=? AND id=?", tid, trip["active"])["plan"])
            if base["city"].get("demo"):
                raise HTTPException(409, "历史虚构行程仅供查看，请选择真实目的地创建新行程。")
        elif trip["active"]:
            raise HTTPException(409, "已有保存版本，请使用调整行程。")
        saved = json.loads(trip["settings"])
        saved["themes"] = [t for t in saved.get("themes",[]) if t!="亲子"]
        settings = TripInput.model_validate(saved)
        check_start(settings.start)
        if revision:
            try:
                validate_request(revision.text, base, revision.day, revision.locks)
            except Clarification as question:
                return JSONResponse({"code":"clarification", "detail":str(question)}, status_code=422)
        db.execute("INSERT INTO jobs VALUES(?,?,'running','准备规划',?)",
                   (jid, tid, revision.model_dump_json() if revision else None))
    tasks.add_task(run_job, jid, tid, settings, base, revision)
    return {"id": jid}


@app.post("/api/trips/{tid}/generate", status_code=202)
def generate(request: Request, tid: str, tasks: BackgroundTasks):
    return enqueue(tid, tasks, request.state.owner)


@app.post("/api/trips/{tid}/revise", status_code=202)
def revise(request: Request, tid: str, change: Revision, tasks: BackgroundTasks):
    return enqueue(tid, tasks, request.state.owner, change)


@app.get("/api/jobs/{jid}")
def job_state(request: Request, jid: str):
    with connection() as db:
        return owned_job(db,jid,request.state.owner)


@app.post("/api/jobs/{jid}/cancel")
def cancel(request: Request, jid: str):
    with connection(write=True) as db:
        owned_job(db,jid,request.state.owner)
        if db.execute("UPDATE jobs SET status='cancelled',message='已取消' WHERE id=? AND status='running'", (jid,)).rowcount:
            search_queue.cancel_job(jid)
        return owned_job(db,jid,request.state.owner)


@app.post("/api/trips/{tid}/versions/{vid}/activate")
def activate(request: Request, tid: str, vid: str):
    with connection(write=True) as db:
        current = owned_trip(db,tid,request.state.owner)["active"]
        version = one(db, "SELECT * FROM versions WHERE trip=? AND id=?", tid, vid)
        if current != vid and current != version["base"]:
            raise HTTPException(409, "旧草稿已过期。请重新打开当前行程。")
        db.execute("UPDATE trips SET active=? WHERE id=?", (vid, tid))
    return {"active": vid}


@app.get("/api/destination")
def preview_location(q: str = Query(min_length=2, max_length=100)):
    from places import destination_location
    try:
        with amap_budget.preview(q.strip()):
            return destination_location(q.strip())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(503, "暂时无法定位目的地") from exc


@app.get("/api/place-photos")
def first_stop_photos(name: str = Query(min_length=1, max_length=160), id: str = Query(max_length=160),
                      lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                      country: str = Query("", max_length=2)):
    from place_photos import place_photos
    photos = place_photos(name.strip(), id, lat, lon, country)
    return JSONResponse(photos, headers={"Cache-Control": "private, max-age=3600" if photos else "no-store"})


@app.get("/api/covers")
def destination_covers(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                       month: int = Query(ge=1, le=12), country: str = Query("", max_length=2)):
    photos = covers(lat, lon, month, country, secondary=additional_photos)
    return JSONResponse(photos, headers={"Cache-Control": "private, max-age=3600" if photos else "no-store"})


app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True, check_dir=False))
