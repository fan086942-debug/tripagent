"""Opt-in, bounded cache for successful place searches. No query or key stored."""
from contextlib import closing
from hashlib import sha256
import json
import os
import sqlite3
import time


def access(folder, cache_key, value=None):
    # Operator must first check the account's storage terms.
    if os.getenv("TRIPAGENT_AMAP_DISK_CACHE") != "1":
        return None
    identity, path, query_hash = cache_key
    if path not in ("v5/place/around", "v5/place/text"):
        return None
    digest = sha256(identity + path.encode() + query_hash).digest()
    now = time.time()
    try:
        folder.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(folder/"amap-places.sqlite3",timeout=.15)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS entries(id BLOB PRIMARY KEY, expires REAL, data TEXT)")
            db.execute("DELETE FROM entries WHERE expires<=? OR expires>?", (now,now+86400))
            if value is None:
                row = db.execute("SELECT data,expires FROM entries WHERE id=?", (digest,)).fetchone()
                if row:
                    data = json.loads(row[0])
                    if isinstance(data,dict) and isinstance(data.get("pois"),list) and data["pois"]:
                        return data, row[1]-now
            elif isinstance(value.get("pois"),list) and value["pois"]:
                # Persist only fields consumed by the map adapter.
                fields = ("id","name","location","pname","type")
                pois = [{k:p[k] for k in fields if k in p} for p in value["pois"] if isinstance(p,dict)]
                data = json.dumps(dict(status="1",pois=pois),ensure_ascii=False)
                db.execute("INSERT OR REPLACE INTO entries VALUES(?,?,?)",(digest,now+86400,data))
                db.execute("DELETE FROM entries WHERE id IN (SELECT id FROM entries ORDER BY expires DESC LIMIT -1 OFFSET 288)")
    except (sqlite3.Error,OSError,ValueError,TypeError):
        return None
