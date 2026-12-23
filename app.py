import json
import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Query
from covers import covers
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from intelligence import extract
from matching import matches, similar, LANDMARKS
from planner import schedule
from schemas import Prompt, Revision, TripInput

ROOT = Path(__file__).resolve().parent
REGIONS = json.loads((ROOT / "regions.json").read_text(encoding="utf-8"))
DB = Path(os.getenv("TRIPAGENT_DB", ROOT / "data/trips.sqlite3"))


@contextmanager
def connection():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app):
    DB.parent.mkdir(parents=True, exist_ok=True)
    with connection() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS trips(id TEXT PRIMARY KEY, settings TEXT, active TEXT);
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, trip TEXT, status TEXT, message TEXT, revision TEXT);
            CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY, trip TEXT, base TEXT, plan TEXT);
            CREATE INDEX IF NOT EXISTS job_trip ON jobs(trip);
            CREATE INDEX IF NOT EXISTS version_trip ON versions(trip);
        """)
        db.execute("UPDATE jobs SET status='failed',message='上次任务被中断，可以重试' WHERE status='running'")
    yield


app = FastAPI(title="TripAgent", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def local_requests(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method in {"POST", "DELETE"} and origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail": "请在本机应用中操作"}, status_code=403)
    return await call_next(request)


def one(db, sql, *args):
    row = db.execute(sql, args).fetchone()
    if not row:
        raise HTTPException(404, "记录不存在")
    return dict(row)


@app.get("/api/health")
def health():
    return {"service": "TripAgent", "model": bool(os.getenv("TRIPAGENT_MODEL_URL") and os.getenv("TRIPAGENT_MODEL"))}


@app.post("/api/intake")
def intake(prompt: Prompt):
    return extract(prompt.text, prompt.destination)


@app.get("/api/matches")
def location_matches(q: str, landmark: bool=False):
    if not 2 <= len(q.strip()) <= 100:
        return []
    if landmark:
        return similar(q.strip(), {row["name"] for row in LANDMARKS})
    return matches(q)


@app.post("/api/trips", status_code=201)
def create(settings: TripInput):
    region = settings.destination.removesuffix("省").removesuffix("维吾尔自治区").removesuffix("自治区")
    if region in REGIONS:
        raise HTTPException(422, f"请选择{region}的一座城市，例如{'、'.join(REGIONS[region])}。")
    tid = uuid4().hex
    with connection() as db:
        db.execute("INSERT INTO trips VALUES(?,?,NULL)", (tid, settings.model_dump_json()))
    return {"id": tid}


@app.get("/api/trips")
def history():
    with connection() as db:
        return [{"id": row["id"], "settings": json.loads(row["settings"]), "active": row["active"]}
                for row in db.execute("SELECT * FROM trips ORDER BY rowid DESC")]


@app.delete("/api/trips/{tid}")
def delete_trip(tid: str):
    with connection() as db:
        one(db, "SELECT id FROM trips WHERE id=?", tid)
        if db.execute("SELECT 1 FROM jobs WHERE trip=? AND status='running'", (tid,)).fetchone():
            raise HTTPException(409, "行程正在生成，请先取消任务或等待完成。")
        db.execute("DELETE FROM versions WHERE trip=?", (tid,))
        db.execute("DELETE FROM jobs WHERE trip=?", (tid,))
        db.execute("DELETE FROM trips WHERE id=?", (tid,))
    return {"deleted": tid}


@app.get("/api/trips/{tid}")
def read(tid: str):
    with connection() as db:
        trip = one(db, "SELECT * FROM trips WHERE id=?", tid)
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
def select_stay(tid: str, vid: str, index: int):
    with connection() as db:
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
    def progress(message):
        with connection() as db:
            if not db.execute("UPDATE jobs SET message=? WHERE id=? AND status='running'", (message, jid)).rowcount:
                raise Cancelled()

    try:
        plan = schedule(settings, progress, base, revision)
        with connection() as db:
            if db.execute("UPDATE jobs SET status='done',message='草稿已生成' WHERE id=? AND status='running'", (jid,)).rowcount:
                db.execute("INSERT INTO versions VALUES(?,?,?,?)",
                           (jid, tid, revision.base_version if revision else None, json.dumps(plan, ensure_ascii=False)))
    except Cancelled:
        return
    except Exception as exc:
        message = str(exc) if type(exc) is ValueError else "地点服务暂时不可用，请稍后重试。"
        with connection() as db:
            db.execute("UPDATE jobs SET status='failed',message=? WHERE id=? AND status='running'", (message, jid))


def enqueue(tid, tasks, revision=None):
    jid = uuid4().hex
    with connection() as db:
        trip = one(db, "SELECT * FROM trips WHERE id=?", tid)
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
        db.execute("INSERT INTO jobs VALUES(?,?,'running','准备规划',?)",
                   (jid, tid, revision.model_dump_json() if revision else None))
    tasks.add_task(run_job, jid, tid, settings, base, revision)
    return {"id": jid}


@app.post("/api/trips/{tid}/generate", status_code=202)
def generate(tid: str, tasks: BackgroundTasks):
    return enqueue(tid, tasks)


@app.post("/api/trips/{tid}/revise", status_code=202)
def revise(tid: str, change: Revision, tasks: BackgroundTasks):
    return enqueue(tid, tasks, change)


@app.get("/api/jobs/{jid}")
def job_state(jid: str):
    with connection() as db:
        return one(db, "SELECT * FROM jobs WHERE id=?", jid)


@app.post("/api/jobs/{jid}/cancel")
def cancel(jid: str):
    with connection() as db:
        db.execute("UPDATE jobs SET status='cancelled',message='已取消' WHERE id=? AND status='running'", (jid,))
        return one(db, "SELECT * FROM jobs WHERE id=?", jid)


@app.post("/api/trips/{tid}/versions/{vid}/activate")
def activate(tid: str, vid: str):
    with connection() as db:
        version = one(db, "SELECT * FROM versions WHERE trip=? AND id=?", tid, vid)
        current = one(db, "SELECT active FROM trips WHERE id=?", tid)["active"]
        if current != vid and current != version["base"]:
            raise HTTPException(409, "旧草稿已过期。请重新打开当前行程。")
        db.execute("UPDATE trips SET active=? WHERE id=?", (vid, tid))
    return {"active": vid}


@app.get("/api/destination")
def preview_location(q: str = Query(min_length=2, max_length=100)):
    from places import destination_location
    try:
        return destination_location(q.strip())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(503, "暂时无法定位目的地") from exc


@app.get("/api/covers")
def destination_covers(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                       month: int = Query(ge=1, le=12), country: str = Query("", max_length=2)):
    photos = covers(lat, lon, month, country)
    return JSONResponse(photos, headers={"Cache-Control": "private, max-age=3600" if photos else "no-store"})


app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True, check_dir=False))

