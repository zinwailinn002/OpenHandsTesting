"""The editor's desk: how the owner's Claude Code works through uploaded jobs.

    python3 -m app.editor list                     # jobs waiting for an edit
    python3 -m app.editor sheets JOB               # contact sheets of every clip, to look at
    python3 -m app.editor render JOB [--replace]   # project.json -> video (client can't see it yet)
    python3 -m app.editor publish JOB              # checked and good: show it to the client

Run by hand (by the owner, or by Claude when the owner asks). It never starts Claude.
"""
import argparse
import json
import subprocess
import sys

from . import store, worker

W = 200   # tile width on the sheets


def sheet(video, dst, times_per_s):
    vf = (f"fps={times_per_s},scale={W}:-2,"
          "drawtext=text='%{pts\\:flt}':x=4:y=4:fontsize=18:fontcolor=yellow:box=1:boxcolor=black@0.7,"
          "tile=8x5")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video), "-vf", vf,
                    "-frames:v", "1", str(dst)], check=True)


def duration(video):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                 "csv=p=0", str(video)], check=True, capture_output=True, text=True).stdout)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("cmd", choices=["list", "sheets", "render", "publish"])
    ap.add_argument("job", nargs="?")
    ap.add_argument("--replace", action="store_true", help="redo the last unpublished version")
    a = ap.parse_args()

    if a.cmd == "list":
        jobs = [j for j in store.all_jobs() if j["status"] in ("waiting", "editing", "review")]
        for j in reversed(jobs):
            n = len(list((store.job_dir(j["id"]) / "clips").iterdir()))
            print(f"{j['id']}  {j['status']:<8} {j['user']:<14} {n} clips  note: {j['note']!r}")
        print(f"{len(jobs)} job(s)")
        return

    job = store.load_job(a.job or "")
    if not job:
        sys.exit("No such job (see: python3 -m app.editor list)")
    d = store.job_dir(job["id"])

    if a.cmd == "sheets":
        (d / "sheets").mkdir(exist_ok=True)
        for v in sorted((d / "clips").iterdir()):
            dur = duration(v)
            out = d / "sheets" / f"{v.stem}.jpg"
            sheet(v, out, min(2.0, round(39 / max(dur, 1), 3)))   # up to 40 tiles cover the clip
            print(f"{v.name}  {dur:.1f}s  -> {out}")
        job["status"] = "editing"
        store.save_job(job)
        print(f"Now write {d / 'project.json'}")

    elif a.cmd == "render":
        pj = d / "project.json"
        if not pj.exists():
            sys.exit(f"Write {pj} first")
        project = json.loads(pj.read_text())
        project["clips_dir"] = str(d / "clips")
        missing = {s["clip"] for s in project["shots"] if not (d / "clips" / s["clip"]).exists()}
        if missing:
            sys.exit(f"Clips that don't exist: {', '.join(sorted(missing))}")
        pj.write_text(json.dumps(project, ensure_ascii=False, indent=1) + "\n")
        ai = project.get("ai", {})
        if a.replace and job["versions"] and not job["versions"][-1].get("published", True):
            job["versions"].pop()
        job["status"] = "editing"
        worker.render_version(job, project, ai.get("template"), ai.get("style"))
        v = job["versions"][-1]
        v["published"] = False
        job.update(status="review", why=ai.get("why", ""), error=None)
        store.save_job(job)
        mp4 = d / f"v{v['n']}.mp4"
        check = d / "sheets" / f"v{v['n']}_check.jpg"
        check.parent.mkdir(exist_ok=True)
        sheet(mp4, check, min(2.0, round(39 / v["duration"], 3)))
        print(f"video: {mp4} ({v['duration']}s, {v['template']} x {v['style']}, {v['music']})\n"
              f"look at: {check}\nthen publish, or fix project.json and render --replace")

    elif a.cmd == "publish":
        if not job["versions"]:
            sys.exit("Nothing rendered yet")
        for v in job["versions"]:
            v["published"] = True
        job["status"] = "done"
        store.save_job(job)
        print(f"{job['user']} can see it now")


if __name__ == "__main__":
    main()
