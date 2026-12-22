"""Background worker: one job at a time (rendering uses every CPU core).

A job goes: clips uploaded -> the AI brain watches them and writes a project (shots,
crops, template, style, captions) -> compose + render -> a copy without music.
"Remake" renders the same project again with another template/style (no AI call).

Engines (env TATTOO_ENGINE):
  editor  default, no API key: an upload waits until the owner asks their own Claude Code
          to edit it (app/editor.py + the tattoo-editor skill). Nothing here starts Claude:
          a Claude subscription is for its owner, so the owner gives every instruction.
  gemini  brain.py through OpenRouter (needs OPENROUTER_API_KEY), automatic, pay per video
  demo    no AI: uses projects/claude_ritual.json, for testing the app itself
"""
import json
import os
import queue
import random
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from . import store

ROOT = store.ROOT
PY = sys.executable
_q = queue.Queue()


def engine():
    return os.environ.get("TATTOO_ENGINE", "editor")


def log(job, msg):
    job["log"].append([round(time.time()), msg])
    store.save_job(job)


def run(cmd, job, label):
    log(job, label)
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if p.returncode:
        tail = (p.stderr or p.stdout)[-1500:]
        raise RuntimeError(f"{label} failed:\n{tail}")
    return p


def think(job):
    """The AI brain watches the clips and writes the project."""
    d = store.job_dir(job["id"])
    proj = d / "project.json"
    if engine() == "demo":
        p = json.loads((ROOT / "projects" / "claude_ritual.json").read_text())
        p["clips_dir"] = str(ROOT / p.get("clips_dir", "assets"))
        p.setdefault("ai", {})["why"] = ("Demo mode (no AI key set): a ready-made lotus edit "
                                         "instead of your clips.")
        proj.write_text(json.dumps(p, indent=1))
        return p
    run([PY, "brain.py", str(d / "clips"), "--note", job["note"] or "", "--media", "frames",
         "--grid", "2x2", "--out", str(proj)], job, "AI is watching the clips")
    p = json.loads(proj.read_text())
    job["cost"] = round(job["cost"] + float((p.get("ai", {}).get("usage") or {}).get("cost") or 0), 4)
    return p


def render_version(job, project, tpl=None, sty=None):
    """Render one version. tpl/sty None = choose (avoiding this job's earlier styles)."""
    sys.path.insert(0, str(ROOT))
    import compose
    import make

    d = store.job_dir(job["id"])
    if not (tpl and sty):
        history = [{"project": job["id"], "template": v["template"], "style": v["style"]}
                   for v in job["versions"]]
        tpl, sty, _ = make.choose(project, job["id"], random.Random(), history)
        if not tpl:
            raise RuntimeError("The clips can't make any video yet (no finished tattoo found?)")
    n = len(job["versions"]) + 1
    mp4 = d / f"v{n}.mp4"
    t, s = compose.load("templates", tpl), compose.load("styles", sty)
    run([PY, "compose.py", "--project", str(d / "project.json"), "-t", tpl, "-s", sty,
         "--plan-out", str(d / f"v{n}.plan.json"), "--render", str(mp4)],
        job, f"Editing: {t['name']} x {s['name']}")
    silent = d / f"v{n}_nomusic.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-c:v", "copy", "-an",
                    "-movflags", "+faststart", str(silent)], check=True)
    plan = json.loads((d / f"v{n}.plan.json").read_text())
    job["versions"].append({
        "n": n, "template": tpl, "style": sty, "template_my": t["name_my"], "style_my": s["name_my"],
        "music": plan["music"].get("track") or "generated beat",
        "duration": plan["duration"], "created": time.time()})


def process(job_id, action):
    job = store.load_job(job_id)
    try:
        job["status"] = "working"
        store.save_job(job)
        d = store.job_dir(job_id)
        if action == "new":
            project = think(job)
            ai = project.get("ai", {})
            job["why"] = ai.get("why") or project.get("notes", "")
            tpl, sty = ai.get("template"), ai.get("style")
            try:
                render_version(job, project, tpl, sty)
            except RuntimeError as e:
                # The AI's pick didn't fit the footage: let the rules choose instead.
                log(job, f"AI pick {tpl} x {sty} didn't work, choosing another ({str(e)[:80]})")
                render_version(job, project)
        else:   # remake
            project = json.loads((d / "project.json").read_text())
            render_version(job, project)
        job["status"] = "done"
    except Exception as e:  # noqa: BLE001 - shown to the user, full trace in the log
        job["status"] = "error"
        job["error"] = str(e)[-600:]
        job["trace"] = traceback.format_exc()[-3000:]
    store.save_job(job)


def _loop():
    while True:
        job_id, action = _q.get()
        try:
            process(job_id, action)
        finally:
            _q.task_done()


def submit(job_id, action="new"):
    job = store.load_job(job_id)
    if action == "new" and engine() == "editor":
        job["status"] = "waiting"     # for the owner and their Claude, see app/editor.py
        store.save_job(job)
        return
    job["status"] = "queued"
    store.save_job(job)
    _q.put((job_id, action))


def queue_position(job_id):
    ids = [j for j, _ in list(_q.queue)]
    return ids.index(job_id) + 1 if job_id in ids else 0


def start():
    # Jobs interrupted by a restart are picked up again.
    for j in reversed(store.all_jobs()):
        if j["status"] in ("queued", "working"):
            submit(j["id"], "new" if not j["versions"] else "remake")
    threading.Thread(target=_loop, daemon=True).start()
