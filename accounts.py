"""Admin-provisioned accounts and bounded in-process sessions for a single server."""
from collections import deque
from getpass import getpass
from hashlib import scrypt
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import secrets
from threading import Lock, Semaphore
from time import monotonic

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, SecretStr

router = APIRouter()
COOKIE = "tripagent_session"
TTL = 8*3600
NAME = re.compile(r"[\w.-]{1,64}")
_hash_slot = Semaphore(2)


def password_hash(password, salt):
    return scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**17, r=8, p=1,
                  maxmem=256*1024*1024, dklen=32).hex()


def provision(path, username, password):
    if not NAME.fullmatch(username) or not 12 <= len(password) <= 256:
        raise ValueError("账号限 1 到 64 个字母、汉字、数字、下划线、点或短横线，密码长度 12 到 256。")
    accounts = json.loads(path.read_text("utf-8")) if path.exists() else {}
    salt = secrets.token_hex(16)
    if username in accounts:
        raise ValueError("账号已存在。")
    accounts[username] = {"salt":salt,"hash":password_hash(password,salt)}
    path.parent.mkdir(exist_ok=True,parents=True)
    temp = path.with_name(path.name+".new")
    with temp.open("x",encoding="utf-8") as f:
        temp.chmod(0o600)
        json.dump(accounts,f)
    temp.replace(path)


class Access:
    def __init__(self):
        filename = os.getenv("TRIPAGENT_ACCOUNTS")
        self.public = os.getenv("TRIPAGENT_PUBLIC","0")=="1"
        self.hosts = {"localhost","127.0.0.1","::1"}
        custom = {h.strip().lower() for h in os.getenv("TRIPAGENT_HOSTS","").split(",") if h.strip()}
        if self.public and not custom or custom and not self.public:
            raise RuntimeError("公开服务需同时设置 TRIPAGENT_PUBLIC=1 和 TRIPAGENT_HOSTS。")
        if self.public and not filename:
            raise RuntimeError("公开服务必须配置 TRIPAGENT_ACCOUNTS。")
        if self.public:
            self.hosts = custom
        self.accounts = json.loads(Path(filename).read_text("utf-8")) if filename else {}
        if filename and (not self.accounts or not isinstance(self.accounts,dict)
                         or not all(NAME.fullmatch(name) and isinstance(row,dict)
                                    and re.fullmatch("[a-f0-9]{32}",row.get("salt",""))
                                    and re.fullmatch("[a-f0-9]{64}",row.get("hash",""))
                                    for name,row in self.accounts.items())):
            raise RuntimeError("账号文件无效或为空。")
        self.sessions = {}
        self.buckets = {}
        self.lock = Lock()

    def allow(self,key,limit):
        now = monotonic()
        with self.lock:
            if len(self.buckets)>=4096 and key not in self.buckets:
                self.buckets = {k:q for k,q in self.buckets.items() if q[-1]>now-60}
                if len(self.buckets)>=4096:
                    return False
            times = self.buckets.setdefault(key,deque())
            while times and times[0]<=now-60:
                times.popleft()
            if len(times)>=limit:
                return False
            times.append(now)
            return True

    def lookup(self,token):
        with self.lock:
            user,expires = self.sessions.get(token,(None,0))
            if expires>monotonic():
                return user
            self.sessions.pop(token,None)
            return None

    def issue(self,username,old):
        with self.lock:
            now = monotonic()
            self.sessions = {token:row for token,row in self.sessions.items()
                             if row[1]>now and token!=old}
            if len(self.sessions)>=4096:
                raise HTTPException(503,"当前登录人数较多，请稍后重试。")
            token = secrets.token_urlsafe(32)
            self.sessions[token] = (username,now+TTL)
            return token


def loopback(host):
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


async def authorize(request,call_next):
    access = request.app.state.access
    peer = request.client.host if request.client else ""
    if request.url.hostname not in access.hosts:
        return JSONResponse({"detail":"未授权的访问域名"},400)
    if access.public:
        if request.url.scheme!="https":
            return JSONResponse({"detail":"请使用 HTTPS"},403)
    elif not loopback(peer):
        return JSONResponse({"detail":"仅允许本机访问"},403)
    origin = request.headers.get("origin")
    if request.method not in {"GET","HEAD","OPTIONS"} and origin and origin!=str(request.base_url).rstrip("/"):
        return JSONResponse({"detail":"请在同一站点内操作"},403)
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)
    token = request.cookies.get(COOKIE)
    user = access.lookup(token) if access.accounts else None
    request.state.owner = user or ""
    if access.accounts and not user and path not in ("/api/session","/api/health"):
        return JSONResponse({"detail":"请先登录"},401)
    principal = user or peer
    if path=="/api/session" and request.method=="POST":
        key,limit = ("login",peer),10
    elif path.endswith(("/generate","/revise")):
        key,limit = ("planning",principal),12
    elif request.method!="GET":
        key,limit = ("write",principal),60
    elif path.startswith("/api/jobs/"):
        key,limit = ("poll",principal),360
    else:
        key,limit = ("read",principal),180
    if not access.allow(key,limit):
        return JSONResponse({"detail":"请求过于频繁，请稍后重试。"},429,headers={"Retry-After":"60"})
    response = await call_next(request)
    if access.accounts or path.startswith(("/api/trips","/api/jobs","/api/session")):
        response.headers["Cache-Control"] = "no-store"
    return response


class Login(BaseModel):
    username: str
    password: SecretStr


@router.get("/api/session")
def session(request: Request):
    return {"required":bool(request.app.state.access.accounts),"user":request.state.owner or None}


@router.post("/api/session")
def login(body: Login,request: Request,response: Response):
    access = request.app.state.access
    if not access.accounts:
        raise HTTPException(409,"本机模式未启用账号。")
    record = access.accounts.get(body.username)
    sample = record or next(iter(access.accounts.values()))
    password = body.password.get_secret_value()
    if not _hash_slot.acquire(blocking=False):
        raise HTTPException(429,"正在处理其他登录请求，请稍后重试。")
    try:
        candidate = password_hash(password[:257],sample["salt"])
    finally:
        _hash_slot.release()
    if not secrets.compare_digest(candidate,sample["hash"]) or not record:
        raise HTTPException(401,"账号或密码错误。")
    token = access.issue(body.username,request.cookies.get(COOKIE))
    response.set_cookie(COOKIE,token,max_age=TTL,httponly=True,samesite="strict",secure=access.public)
    return {"required":True,"user":body.username}


@router.delete("/api/session")
def logout(request: Request,response: Response):
    access = request.app.state.access
    with access.lock:
        access.sessions.pop(request.cookies.get(COOKIE),None)
    response.delete_cookie(COOKIE,httponly=True,samesite="strict",secure=access.public)
    return {"required":bool(access.accounts),"user":None}


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser(description="添加 TripAgent 账号")
    parser.add_argument("path",type=Path)
    parser.add_argument("username")
    args = parser.parse_args()
    password = getpass("Password: ")
    if password!=getpass("Confirm password: "):
        parser.error("两次密码输入不一致。")
    provision(args.path,args.username,password)
