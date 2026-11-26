"""Tiny SQLite layer. JSON fields are stored as text."""
import json
import sqlite3
import threading
import time
import uuid

from .config import DB_PATH

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS productions (
    id TEXT PRIMARY KEY,
    created REAL,
    updated REAL,
    title TEXT,
    status TEXT,          -- draft | scripted | queued | rendering | review | approved | failed
    brief TEXT,
    script TEXT,
    video TEXT,
    srt TEXT,
    thumb TEXT,
    duration REAL,
    progress INTEGER DEFAULT 0,
    message TEXT,
    schedule_id TEXT
);
CREATE TABLE IF NOT EXISTS schedules (
    id TEXT PRIMARY KEY,
    name TEXT,
    hour INTEGER,
    minute INTEGER,
    days TEXT,            -- e.g. "mon,tue,wed,thu,fri,sat,sun"
    brief TEXT,
    rss_url TEXT,
    auto_approve INTEGER DEFAULT 0,
    enabled INTEGER DEFAULT 1,
    last_run REAL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS agent_runs (
    id TEXT PRIMARY KEY,
    created REAL,
    updated REAL,
    production_id TEXT,
    goal TEXT,
    auto_render INTEGER DEFAULT 1,
    status TEXT,          -- queued | running | done | failed | stopped
    steps TEXT,           -- JSON list of {n, thought, tool, args, result}
    summary TEXT
);
"""

JSON_FIELDS = {"brief", "script", "steps"}


def _conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _lock, _conn() as c:
        c.executescript(SCHEMA)
        # Anything left mid-render from a crash goes back to scripted.
        c.execute("UPDATE productions SET status='scripted', message='Interrupted – render again' WHERE status IN ('queued','rendering')")
        c.execute("UPDATE agent_runs SET status='stopped', summary='Interrupted – the studio was restarted' WHERE status IN ('queued','running')")


def _row(r):
    if r is None:
        return None
    d = dict(r)
    for k in JSON_FIELDS:
        if k in d and d[k]:
            d[k] = json.loads(d[k])
    return d


def _enc(fields):
    return {k: (json.dumps(v, ensure_ascii=False) if k in JSON_FIELDS and v is not None else v) for k, v in fields.items()}


# ---------- productions ----------
def create_production(brief, schedule_id=None):
    pid = uuid.uuid4().hex[:12]
    now = time.time()
    with _lock, _conn() as c:
        c.execute(
            "INSERT INTO productions (id, created, updated, title, status, brief, schedule_id) VALUES (?,?,?,?,?,?,?)",
            (pid, now, now, brief.get("title") or "Untitled", "draft", json.dumps(brief, ensure_ascii=False), schedule_id),
        )
    return pid


def update_production(pid, **fields):
    fields["updated"] = time.time()
    f = _enc(fields)
    cols = ", ".join(f"{k}=?" for k in f)
    with _lock, _conn() as c:
        c.execute(f"UPDATE productions SET {cols} WHERE id=?", (*f.values(), pid))


def get_production(pid):
    with _lock, _conn() as c:
        return _row(c.execute("SELECT * FROM productions WHERE id=?", (pid,)).fetchone())


def list_productions(status=None):
    with _lock, _conn() as c:
        if status:
            rows = c.execute("SELECT * FROM productions WHERE status=? ORDER BY created DESC", (status,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM productions ORDER BY created DESC").fetchall()
    return [_row(r) for r in rows]


def delete_production(pid):
    with _lock, _conn() as c:
        c.execute("DELETE FROM productions WHERE id=?", (pid,))


# ---------- schedules ----------
def create_schedule(s):
    sid = uuid.uuid4().hex[:10]
    with _lock, _conn() as c:
        c.execute(
            "INSERT INTO schedules (id, name, hour, minute, days, brief, rss_url, auto_approve, enabled) VALUES (?,?,?,?,?,?,?,?,?)",
            (sid, s["name"], int(s["hour"]), int(s["minute"]), s.get("days") or "mon,tue,wed,thu,fri,sat,sun",
             json.dumps(s["brief"], ensure_ascii=False), s.get("rss_url") or "", int(bool(s.get("auto_approve"))), int(s.get("enabled", True))),
        )
    return sid


def list_schedules():
    with _lock, _conn() as c:
        return [_row(r) for r in c.execute("SELECT * FROM schedules ORDER BY hour, minute").fetchall()]


def get_schedule(sid):
    with _lock, _conn() as c:
        return _row(c.execute("SELECT * FROM schedules WHERE id=?", (sid,)).fetchone())


def update_schedule(sid, **fields):
    f = _enc(fields)
    cols = ", ".join(f"{k}=?" for k in f)
    with _lock, _conn() as c:
        c.execute(f"UPDATE schedules SET {cols} WHERE id=?", (*f.values(), sid))


def delete_schedule(sid):
    with _lock, _conn() as c:
        c.execute("DELETE FROM schedules WHERE id=?", (sid,))


# ---------- settings ----------
def get_settings():
    with _lock, _conn() as c:
        return {r["key"]: r["value"] for r in c.execute("SELECT * FROM settings").fetchall()}


def set_settings(values: dict):
    with _lock, _conn() as c:
        for k, v in values.items():
            c.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))


# ---------- agent runs ----------
def create_agent_run(production_id, goal, auto_render=True):
    rid = uuid.uuid4().hex[:12]
    now = time.time()
    with _lock, _conn() as c:
        c.execute("INSERT INTO agent_runs (id, created, updated, production_id, goal, auto_render, status, steps, summary) "
                  "VALUES (?,?,?,?,?,?,?,?,?)", (rid, now, now, production_id, goal, int(bool(auto_render)), "queued", "[]", ""))
    return rid


def update_agent_run(rid, **fields):
    fields["updated"] = time.time()
    f = _enc(fields)
    cols = ", ".join(f"{k}=?" for k in f)
    with _lock, _conn() as c:
        c.execute(f"UPDATE agent_runs SET {cols} WHERE id=?", (*f.values(), rid))


def get_agent_run(rid):
    with _lock, _conn() as c:
        return _row(c.execute("SELECT * FROM agent_runs WHERE id=?", (rid,)).fetchone())


def list_agent_runs(limit=30):
    with _lock, _conn() as c:
        return [_row(r) for r in c.execute("SELECT * FROM agent_runs ORDER BY created DESC LIMIT ?", (limit,)).fetchall()]
