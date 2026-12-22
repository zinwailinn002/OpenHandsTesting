"""Accounts, sessions and jobs, kept as small JSON files under prototype/data/.

One login per person (the admin creates them with `python3 -m app.users add NAME`),
passwords stored as salted scrypt hashes, sessions as random server-side tokens.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("TATTOO_DATA", ROOT / "data"))
JOBS = DATA / "jobs"
_lock = threading.RLock()


def _read(name, default):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def _write(name, obj):
    DATA.mkdir(parents=True, exist_ok=True)
    p = DATA / name
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    tmp.replace(p)


# ---------------------------------------------------------------- users ---

def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1).hex()


def add_user(name, password=None, admin=False, monthly_limit=30):
    password = password or secrets.token_urlsafe(9)
    salt = secrets.token_hex(16)
    with _lock:
        users = _read("users.json", {})
        users[name] = {"salt": salt, "hash": _hash(password, salt), "admin": admin,
                       "monthly_limit": monthly_limit, "created": time.time()}
        _write("users.json", users)
    return password


def remove_user(name):
    with _lock:
        users = _read("users.json", {})
        users.pop(name, None)
        _write("users.json", users)


def users():
    return _read("users.json", {})


def check_password(name, password):
    u = users().get(name)
    return bool(u) and hmac.compare_digest(u["hash"], _hash(password, u["salt"]))


def new_session(name):
    token = secrets.token_urlsafe(32)
    with _lock:
        s = _read("sessions.json", {})
        s[token] = {"user": name, "t": time.time()}
        _write("sessions.json", s)
    return token


def session_user(token):
    if not token:
        return None
    s = _read("sessions.json", {}).get(token)
    if not s or time.time() - s["t"] > 30 * 86400:
        return None
    return s["user"] if s["user"] in users() else None


def end_session(token):
    with _lock:
        s = _read("sessions.json", {})
        s.pop(token, None)
        _write("sessions.json", s)


# ----------------------------------------------------------------- jobs ---

def job_dir(job_id):
    return JOBS / job_id


def new_job(user, note):
    job_id = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
    d = job_dir(job_id)
    (d / "clips").mkdir(parents=True)
    job = {"id": job_id, "user": user, "note": note, "status": "uploading", "created": time.time(),
           "versions": [], "log": [], "cost": 0.0}
    save_job(job)
    return job


def save_job(job):
    with _lock:
        d = job_dir(job["id"])
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "job.tmp"
        tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1))
        tmp.replace(d / "job.json")


def load_job(job_id):
    if not job_id.replace("-", "").isalnum():
        return None
    p = job_dir(job_id) / "job.json"
    return json.loads(p.read_text()) if p.exists() else None


def all_jobs():
    if not JOBS.exists():
        return []
    out = [load_job(d.name) for d in JOBS.iterdir() if (d / "job.json").exists()]
    return sorted((j for j in out if j), key=lambda j: j["created"], reverse=True)


def videos_this_month(user):
    start = time.mktime(time.strptime(time.strftime("%Y-%m-01"), "%Y-%m-%d"))
    # An upload still waiting for its edit counts as one.
    return sum(max(1, len(j["versions"])) for j in all_jobs() if j["user"] == user and j["created"] >= start)
