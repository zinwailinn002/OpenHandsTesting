"""Tattoo Reels web app: phone-friendly upload -> AI edit -> download.

    cd prototype
    python3 -m app.users add admin --admin          # first login
    uvicorn app.server:app --host 127.0.0.1 --port 8000

Put it behind HTTPS (e.g. Caddy) before opening it to the internet, with TATTOO_HTTPS=1.
"""
import html
import json
import os
import time
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from . import store, worker

VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi")
MAX_FILES, MAX_BYTES = 12, 1500 * 1024 * 1024
COOKIE = "tr_session"

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.on_event("startup")
def _start():
    worker.start()


def user_of(request):
    return store.session_user(request.cookies.get(COOKIE))


def need_user(request):
    u = user_of(request)
    if not u:
        raise HTTPException(401)
    return u


def is_admin(name):
    return store.users().get(name, {}).get("admin", False)


def own_job(request, job_id):
    u = need_user(request)
    job = store.load_job(job_id)
    if not job or (job["user"] != u and not is_admin(u)):
        raise HTTPException(404)
    return u, job


# ------------------------------------------------------------------ html ---

CSS = """
:root{--bg:#0d0d0f;--card:#18181c;--line:#2a2a30;--txt:#f2f2f2;--dim:#9a9aa3;--acc:#e8b04a;--err:#ff6b6b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);
font:16px/1.5 system-ui,-apple-system,"Noto Sans Myanmar","Myanmar Text",sans-serif}
.wrap{max-width:560px;margin:0 auto;padding:18px}
h1{font-size:22px;margin:6px 0 18px;letter-spacing:.5px}h1 b{color:var(--acc)}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;margin:12px 0}
.btn{display:block;width:100%;padding:15px;border:0;border-radius:12px;background:var(--acc);
color:#111;font-weight:700;font-size:17px;text-align:center;text-decoration:none;cursor:pointer;margin:10px 0}
.btn.ghost{background:transparent;color:var(--txt);border:1px solid var(--line)}
input,textarea{width:100%;padding:13px;border-radius:10px;border:1px solid var(--line);
background:#0f0f12;color:var(--txt);font-size:16px;margin:6px 0 12px}
label{color:var(--dim);font-size:14px}.dim{color:var(--dim);font-size:14px}
.row{display:flex;justify-content:space-between;align-items:center;gap:10px}
a{color:var(--acc)}video{width:100%;border-radius:12px;background:#000;margin-top:6px}
.bar{height:8px;background:#26262c;border-radius:8px;overflow:hidden}.bar i{display:block;height:100%;
width:0;background:var(--acc);transition:width .3s}.err{color:var(--err)}
.pill{display:inline-block;padding:2px 10px;border-radius:20px;background:#26262c;font-size:13px}
table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:6px;border-bottom:1px solid var(--line);text-align:left}
"""

STATUS_MY = {"uploading": "Upload လုပ်နေတယ်", "queued": "တန်းစီနေတယ်",
             "waiting": "Editor ကို စောင့်နေတယ်", "editing": "Edit လုပ်နေတယ်", "review": "နောက်ဆုံး စစ်ဆေးနေတယ်", "working": "Edit လုပ်နေတယ်",
             "done": "ပြီးပါပြီ", "error": "အမှားတစ်ခု ဖြစ်သွားတယ်"}


def page(title, body, user=None):
    nav = ""
    if user:
        nav = (f'<div class="row dim"><span>{html.escape(user)}</span><span>'
               + ('<a href="/admin">Admin</a> · ' if is_admin(user) else "")
               + '<a href="/logout">ထွက်မယ်</a></span></div>')
    return HTMLResponse(f"""<!doctype html><html lang="my"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>
<style>{CSS}</style></head><body><div class="wrap">{nav}<h1>Tattoo <b>Reels</b></h1>{body}</div></body></html>""")


@app.exception_handler(401)
def _logged_out(request: Request, exc):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Login ပြန်ဝင်ပါ"}, 401)
    return RedirectResponse("/login", 303)


@app.get("/login")
def login_form(error: str = ""):
    msg = '<p class="err">နာမည် ဒါမှမဟုတ် password မှားနေတယ်</p>' if error else ""
    return page("Login", f"""<form class="card" method="post" action="/login">{msg}
<label>နာမည်</label><input name="name" autocomplete="username" required>
<label>Password</label><input name="password" type="password" autocomplete="current-password" required>
<button class="btn">ဝင်မယ်</button></form>""")


@app.post("/login")
def login(name: str = Form(...), password: str = Form(...)):
    time.sleep(0.4)   # slows down password guessing
    if not store.check_password(name, password):
        return RedirectResponse("/login?error=1", 303)
    r = RedirectResponse("/", 303)
    r.set_cookie(COOKIE, store.new_session(name), max_age=30 * 86400, httponly=True, samesite="lax",
                 secure=os.environ.get("TATTOO_HTTPS") == "1")
    return r


@app.get("/logout")
def logout(request: Request):
    store.end_session(request.cookies.get(COOKIE))
    r = RedirectResponse("/login", 303)
    r.delete_cookie(COOKIE)
    return r


@app.get("/")
def home(request: Request):
    u = user_of(request)
    if not u:
        return RedirectResponse("/login", 303)
    jobs = [j for j in store.all_jobs() if j["user"] == u]
    lim = store.users()[u]["monthly_limit"]
    used = store.videos_this_month(u)
    items = "".join(
        f'<a class="card row" style="text-decoration:none;color:inherit" href="/jobs/{j["id"]}">'
        f'<span>{time.strftime("%d %b %H:%M", time.localtime(j["created"]))}<br>'
        f'<span class="dim">{html.escape(j["note"][:40] or "-")}</span></span>'
        f'<span class="pill">{STATUS_MY.get(j["status"], j["status"])}</span></a>' for j in jobs)
    return page("Tattoo Reels", f"""<a class="btn" href="/new">+ Video အသစ်လုပ်မယ်</a>
<p class="dim">ဒီလ video {used} / {lim}</p>{items or '<p class="dim">Video မရှိသေးဘူး</p>'}""", u)


@app.get("/new")
def new_form(request: Request):
    u = user_of(request)
    if not u:
        return RedirectResponse("/login", 303)
    return page("Video အသစ်", """<div class="card">
<p><b>1.</b> ထိုးနေတဲ့ clip၊ ပြီးသွားတဲ့ tattoo ကို ရှင်းရှင်းပြတဲ့ clip (လက်မပါ) တွေ ရွေးပါ။
ဖုန်းထဲက video အများကြီး တစ်ခါတည်း ရွေးလို့ရတယ်။</p>
<input id="files" type="file" accept="video/*" multiple>
<p><b>2.</b> Tattoo အကြောင်း တစ်ကြောင်း (မထည့်လည်း ရ)</p>
<input id="note" placeholder="ဥပမာ: Lotus mandala, back piece, blackwork">
<button class="btn" id="go">Video လုပ်ခိုင်းမယ်</button>
<div class="bar"><i id="bar"></i></div><p class="dim" id="msg"></p></div>
<p class="dim">Tip: tattoo ပြီးတဲ့အခါ ဖုန်းကို tattoo နဲ့ နီးနီးထားပြီး ၃–၅ စက္ကန့် ငြိမ်ငြိမ်လေး ရိုက်ထားပါ။
AI က အဲ့ဒါကို reveal အဖြစ် သုံးတယ်။</p>
<script>
go.onclick=()=>{const f=files.files;if(!f.length){msg.textContent='Video ရွေးပါဦး';return}
const fd=new FormData();for(const x of f)fd.append('files',x);fd.append('note',note.value);
const x=new XMLHttpRequest();x.open('POST','/api/jobs');go.disabled=true;
x.upload.onprogress=e=>{bar.style.width=(100*e.loaded/e.total)+'%';msg.textContent='Upload '+Math.round(100*e.loaded/e.total)+'%'};
x.onload=()=>{if(x.status==200){location='/jobs/'+JSON.parse(x.responseText).id}
else{go.disabled=false;let d=x.responseText;try{d=JSON.parse(d).detail}catch(e){}msg.textContent='မအောင်မြင်ဘူး: '+d}};
x.onerror=()=>{go.disabled=false;msg.textContent='Internet ပြတ်သွားတယ်၊ ထပ်ကြိုးစားပါ'};x.send(fd)}
</script>""", u)


@app.post("/api/jobs")
async def create_job(request: Request, files: list[UploadFile] = File(...), note: str = Form("")):
    u = need_user(request)
    if store.videos_this_month(u) >= store.users()[u]["monthly_limit"]:
        raise HTTPException(429, "ဒီလအတွက် video limit ပြည့်သွားပြီ")
    vids = [f for f in files if Path(f.filename or "").suffix.lower() in VIDEO_EXT]
    if not vids or len(vids) > MAX_FILES:
        raise HTTPException(400, f"Video file 1–{MAX_FILES} ခု ရွေးပါ")
    job = store.new_job(u, note[:200])
    clips, total = store.job_dir(job["id"]) / "clips", 0
    for i, f in enumerate(vids, 1):
        dst = clips / f"clip{i:02d}{Path(f.filename).suffix.lower()}"
        with dst.open("wb") as out:
            while chunk := await f.read(1 << 20):
                total += len(chunk)
                if total > MAX_BYTES:
                    job.update(status="error", error="File တွေ အရမ်းကြီးတယ်")
                    store.save_job(job)
                    raise HTTPException(413, "File တွေ အရမ်းကြီးတယ် (1.5GB အထိ)")
                out.write(chunk)
    worker.submit(job["id"], "new")
    return {"id": job["id"]}


@app.get("/api/jobs/{job_id}")
def job_status(request: Request, job_id: str):
    u, job = own_job(request, job_id)
    out = {k: job.get(k) for k in ("id", "status", "why", "versions", "error")}
    if job["status"] in ("editing", "review") and not is_admin(u):
        # Not checked yet: the client only sees what has been published.
        out["versions"] = [v for v in job["versions"] if v.get("published", True)]
    out["status_my"] = STATUS_MY.get(job["status"], job["status"])
    out["step"] = job["log"][-1][1] if job["log"] else ""
    out["queue"] = worker.queue_position(job_id)
    return JSONResponse(out)


@app.post("/api/jobs/{job_id}/remake")
def remake(request: Request, job_id: str):
    u, job = own_job(request, job_id)
    if job["status"] not in ("done", "error") or not job["versions"]:
        raise HTTPException(409, "ပြီးအောင် စောင့်ပါဦး")
    if store.videos_this_month(u) >= store.users()[u]["monthly_limit"]:
        raise HTTPException(429, "ဒီလအတွက် video limit ပြည့်သွားပြီ")
    worker.submit(job_id, "remake")
    return {"ok": True}


@app.get("/media/{job_id}/{name}")
def media(request: Request, job_id: str, name: str):
    u, job = own_job(request, job_id)
    hidden = {str(v["n"]) for v in job["versions"] if not v.get("published", True)}
    if name[1:].split(".")[0].split("_")[0] in hidden and not is_admin(u):
        raise HTTPException(404)
    if "/" in name or not name.endswith(".mp4") or not name.startswith("v"):
        raise HTTPException(404)
    p = store.job_dir(job_id) / name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="video/mp4", filename=f"tattoo-{job_id}-{name}")


@app.get("/jobs/{job_id}")
def job_page(request: Request, job_id: str):
    u, job = own_job(request, job_id)
    return page("Video", f"""<a href="/">← နောက်သို့</a>
<div class="card"><div class="row"><b id="st"></b><span class="dim" id="q"></span></div>
<p class="dim" id="step"></p><p id="why"></p><p class="err" id="err"></p></div>
<div id="vers"></div>
<button class="btn ghost" id="again" style="display:none">တခြား style နဲ့ ထပ်လုပ်မယ်</button>
<script>
const id={json.dumps(job_id)};
function esc(s){{return (s||'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]))}}
async function tick(){{const r=await fetch('/api/jobs/'+id);if(!r.ok)return;const j=await r.json();
st.textContent=j.status_my;step.textContent=(j.status=='working')?j.step+' …':'';
q.textContent=j.queue>1?('တန်းစီ #'+j.queue):'';
why.innerHTML=j.why?('<span class="dim">AI ရဲ့ အကြံ:</span> '+esc(j.why)):'';
err.textContent=j.status=='error'?j.error:'';
vers.innerHTML=(j.versions||[]).slice().reverse().map(v=>`<div class="card">
<div class="row"><b>#${{v.n}} ${{esc(v.template_my)}}</b><span class="pill">${{esc(v.style_my)}}</span></div>
<video controls playsinline preload="metadata" src="/media/${{id}}/v${{v.n}}.mp4"></video>
<p class="dim">${{v.duration}}s · music: ${{esc(v.music.split('/').slice(-2,-1)[0]||v.music)}}</p>
<a class="btn" href="/media/${{id}}/v${{v.n}}.mp4" download>Download (music ပါ)</a>
<a class="btn ghost" href="/media/${{id}}/v${{v.n}}_nomusic.mp4" download>Download (music မပါ – app ထဲမှာ sound ထည့်ရန်)</a></div>`).join('');
again.style.display=(j.status=='done'||j.status=='error')&&j.versions.length?'block':'none';
if(j.status!='done'&&j.status!='error')setTimeout(tick,(j.status=='queued'||j.status=='working')?3000:20000)}}
again.onclick=async()=>{{const r=await fetch('/api/jobs/'+id+'/remake',{{method:'POST'}});
if(r.ok){{again.style.display='none';tick()}}else alert((await r.json()).detail)}};
tick();
</script>""", u)


@app.get("/admin")
def admin(request: Request):
    u = need_user(request)
    if not is_admin(u):
        raise HTTPException(403)
    users = store.users()
    jobs = store.all_jobs()
    rows = "".join(f"<tr><td>{html.escape(n)}{' (admin)' if x['admin'] else ''}</td>"
                   f"<td>{store.videos_this_month(n)}/{x['monthly_limit']}</td>"
                   f"<td>${sum(j['cost'] for j in jobs if j['user'] == n):.2f}</td></tr>"
                   for n, x in users.items())
    recent = "".join(f'<tr><td><a href="/jobs/{j["id"]}">{j["id"][:15]}</a></td><td>{html.escape(j["user"])}</td>'
                     f'<td>{j["status"]}</td><td>{len(j["versions"])}</td></tr>' for j in jobs[:30])
    return page("Admin", f"""<div class="card"><b>AI engine:</b> {worker.engine()}
<p class="dim">Login အသစ်: server ပေါ်မှာ <code>python3 -m app.users add NAME</code></p></div>
<div class="card"><table><tr><th>User</th><th>ဒီလ</th><th>AI cost</th></tr>{rows}</table></div>
<div class="card"><table><tr><th>Job</th><th>User</th><th>Status</th><th>Videos</th></tr>{recent}</table></div>""", u)
