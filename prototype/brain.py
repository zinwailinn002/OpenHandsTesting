"""The AI 'brain': watch the clips, tag shots, pick a template + style, write captions.

It sends small proxy copies of each clip (360p, 2 fps, timestamp burned in) to a
video-capable model through OpenRouter's OpenAI-compatible API, and writes a
project JSON that compose.py / render.py already understand.

    python3 brain.py assets/clips --note "Fine line floral, back piece" \\
        --model google/gemini-3.7-flash --out projects/ai_gemini.json

The API key is read from OPENROUTER_API_KEY. In a Claude cloud session the
network proxy injects the saved key, so any placeholder value works there.
"""
import argparse, base64, json, os, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
LIB = ROOT / "library"
API = "https://openrouter.ai/api/v1/chat/completions"
FONT = ROOT / "assets/fonts/NotoSansMyanmar-700.ttf"

ROLES = {
    "stencil": "purple stencil/outline on skin before or just as tattooing starts",
    "process": "needle work in progress (artist tattooing)",
    "reveal": "finished or near-finished tattoo shown clearly, no needle, ideally wiped clean",
    "before": "old tattoo / bare skin before a cover-up or rework",
    "healed": "the same tattoo after healing",
    "design": "the drawing/design on paper or a screen",
    "flash_sheet": "a whole flash sheet of designs",
    "flash_detail": "close-up of single designs on a flash sheet",
    "reaction": "the client's face reacting to the finished tattoo",
}


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return float(out.stdout.strip())


def proxy_video(src, dst, fps):
    """Small copy for the model: 640px wide, low fps, no audio, clip time burned in."""
    draw = (f"drawtext=fontfile={FONT}:text='%{{pts\\:flt}}':x=8:y=8:fontsize=26:"
            "fontcolor=yellow:box=1:boxcolor=black@0.6")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                    "-vf", f"fps={fps},scale=640:-2,{draw}", "-an",
                    "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", str(dst)], check=True)
    return dst


def proxy_frames(src, dst_dir, fps):
    """Frames for models (or keys) that can't take video: 512px JPEGs, clip time burned in."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    for old in dst_dir.glob("*.jpg"):
        old.unlink()
    draw = (f"drawtext=fontfile={FONT}:text='%{{eif\\:t\\:d}}s':x=6:y=6:fontsize=22:"
            "fontcolor=yellow:box=1:boxcolor=black@0.6")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                    "-vf", f"fps={fps},scale=512:-2,{draw}",
                    "-q:v", "5", str(dst_dir / "f%03d.jpg")], check=True)
    return sorted(dst_dir.glob("*.jpg"))


def library_summary():
    lines = ["TEMPLATES (story structure; each needs the listed shot roles):"]
    for f in sorted((LIB / "templates").glob("*.json")):
        t = json.loads(f.read_text())
        roles = set()
        for slot in t["slots"]:
            if not slot.get("optional"):
                roles.update(slot.get("split") or [slot["shot"]])
        lines.append(f"- {t['id']}: {t['name']} | needs: {', '.join(sorted(roles))} "
                     f"| best for: {', '.join(t.get('best_for', []))}")
    lines.append("STYLES (look + music):")
    for f in sorted((LIB / "styles").glob("*.json")):
        s = json.loads(f.read_text())
        lines.append(f"- {s['id']}: {s['name']} ({s['name_my']}), music {s['music']['style']}")
    return "\n".join(lines)


PROMPT = """You are the video editor's assistant for a tattoo artist in Myanmar. You will watch
raw clips from one tattoo session and prepare a short vertical (9:16) Reel/TikTok.

{media} Each has its clip time in seconds burned into the top-left corner (yellow). Use that
time for in/out points. Clips are 16:9 landscape; the edit will crop a 9:16 window out of
them, so you must say where the subject is.

ARTIST'S NOTE: {note}

CLIPS:
{clips}

SHOT ROLES:
{roles}

{library}

TASKS
1. Tag shots. For every useful continuous stretch of footage, give one shot:
   role, clip (exact file name), in, out (seconds, clip time),
   cx, cy = centre of the tattoo/needle action in the frame, 0..1 (x from left, y from top),
   zoom, quality 1-5 (sharpness, steadiness, how good it looks).
   THE CROP: the Reel shows only a vertical 9:16 window of each 16:9 clip. At zoom 1.0 that
   window is the full height and about 32% of the width, centred on cx. At zoom 1.3 it is
   77% of the height and 24% of the width; at 1.5, 67% and 21%. Imagine that window. If a
   phone, cup, bottle, paper towel roll, other person, window glare or messy table would be
   inside it, move cx/cy and raise zoom (up to 1.6) until it is out, keeping the tattoo in.
   Use zoom 1.0 when the window is already clean.
   Wide shots of the artist and studio are welcome as "process" shots: they give variety
   between close-ups. Tag every clip that has usable footage.
   For the single best "reveal" shot also give:
   - best_frame: the cleanest moment to freeze on, clip time. Look at every frame of that
     shot and choose one where NO glove, hand, tissue, needle or machine is inside the crop
     window and the tattoo is sharp. If every frame has one, choose the one where it is
     smallest and furthest from the tattoo.
   - hook_cx/hook_cy: where to centre a tight close-up for the opening hook (the most
     striking detail of the design).
   Skip shaky, blurry or blocked parts (e.g. the artist's hand or head covering the tattoo).
   Only use a role when it truly matches; not every session has every role.
2. Pick the template the footage can actually make (all its needed roles tagged) and the
   style that suits this tattoo best{avoid}.
3. Write on-screen captions. Rules: very short, casual Burmese (English words like "tattoo",
   "fine line", "booking" are fine), at most 2 lines each, at most ~18 characters per line,
   no emoji, no arrows or special symbols. Exactly three keys:
   hook: a question or tease that makes people keep watching to see the result (not a
         description), label: what it is (style/subject + "Fresh"), cta: booking.
   Write the captions in the voice of the style you picked.

Reply with JSON only, in this shape:
{{"clips": {{"<file>": "<one-line description>"}},
  "shots": [{{"role": "...", "clip": "...", "in": 0.0, "out": 0.0, "cx": 0.5, "cy": 0.5,
             "zoom": 1.0, "quality": 4, "why": "...",
             "best_frame": 0.0, "hook_cx": 0.5, "hook_cy": 0.5}}],
  "template": "<id>", "style": "<id>", "why": "<one sentence>",
  "texts": {{"hook": ["..."], "label": ["..."], "cta": ["..."]}}}}"""


def call(model, content, max_tokens=6000):
    key = os.environ.get("OPENROUTER_API_KEY", "proxy-injected")
    body = {"model": model, "max_tokens": max_tokens, "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "usage": {"include": True},
            "messages": [{"role": "user", "content": content}]}
    req = urllib.request.Request(API, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        "X-Title": "Tattoo Edit Prototype"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"API error {e.code}: {e.read().decode()[:500]}")
    resp["_seconds"] = round(time.time() - t0, 1)
    return resp


def parse_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    return json.loads(text)


def clean(result, durations):
    """Keep only shots that point at real clips with sane numbers."""
    shots = []
    for s in result.get("shots", []):
        clip = s.get("clip")
        if clip not in durations or s.get("role") not in ROLES:
            continue
        d = durations[clip]
        a, b = max(0.0, float(s["in"])), min(d, float(s["out"]))
        if b - a < 0.5:
            continue
        shot = {"role": s["role"], "clip": clip, "in": round(a, 2), "out": round(b, 2),
                "cx": round(min(max(float(s.get("cx", .5)), 0), 1), 3),
                "cy": round(min(max(float(s.get("cy", .5)), 0), 1), 3)}
        z = float(s.get("zoom", 1) or 1)
        if z > 1.02:
            shot["zoom"] = round(min(z, 1.8), 2)
        for k in ("best_frame", "hook_cx", "hook_cy"):
            if k in s and s[k] is not None:
                shot[k] = round(float(s[k]), 3)
        if "best_frame" in shot:
            shot["best_frame"] = min(max(shot["best_frame"], a), b - 0.05)
        shot["quality"] = s.get("quality")
        shot["why"] = s.get("why", "")
        shots.append(shot)
    # best reveal first: compose.py uses the first shot of a role for single-shot slots
    shots.sort(key=lambda s: (s["role"] != "reveal", -(s.get("quality") or 0)))
    return shots


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clips_dir")
    ap.add_argument("--note", default="", help="one line from the artist about this tattoo")
    ap.add_argument("--model", default="google/gemini-3.7-flash")
    ap.add_argument("--fps", type=float, default=None, help="default: 2 for video, 1 for frames")
    ap.add_argument("--media", choices=["frames", "video"], default="frames",
                    help="frames = JPEG stills (cheapest, any vision model); "
                         "video = clips (Gemini/Qwen/GLM; OpenRouter needs >= $1 balance on the key)")
    ap.add_argument("--avoid-styles", nargs="*", default=[],
                    help="styles already made for this footage; the AI picks another one")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    clips_dir = Path(args.clips_dir)
    clips = sorted(p for p in clips_dir.iterdir() if p.suffix.lower() in (".mp4", ".mov", ".m4v"))
    durations = {p.name: round(probe(p), 2) for p in clips}
    cache = ROOT / "out/proxies"
    cache.mkdir(parents=True, exist_ok=True)

    clip_list = "\n".join(f"- {n} ({d:.1f}s)" for n, d in durations.items())
    roles = "\n".join(f"- {k}: {v}" for k, v in ROLES.items())
    fps = args.fps or (2 if args.media == "video" else 1)
    media = ("You get each clip as a video." if args.media == "video" else
             f"You get each clip as stills sampled {fps:g} per second, in order.")
    content = [{"type": "text", "text": PROMPT.format(
        media=media, note=args.note or "(none)", clips=clip_list, roles=roles,
        avoid=(f" (but NOT {', '.join(args.avoid_styles)}: those were already made)"
               if args.avoid_styles else ""),
        library=library_summary())}]
    size = n = 0
    for p in clips:
        content.append({"type": "text", "text": f"CLIP: {p.name}"})
        if args.media == "video":
            files = [proxy_video(p, cache / f"{p.stem}.proxy.mp4", fps)]
        else:
            files = proxy_frames(p, cache / p.stem, fps)
        for f in files:
            data = f.read_bytes()
            size, n = size + len(data), n + 1
            if args.media == "video":
                content.append({"type": "video_url", "video_url": {
                    "url": "data:video/mp4;base64," + base64.b64encode(data).decode()}})
            else:
                content.append({"type": "image_url", "image_url": {
                    "url": "data:image/jpeg;base64," + base64.b64encode(data).decode()}})
    print(f"Sending {len(clips)} clips as {n} {args.media} files ({size/1e6:.1f} MB) "
          f"to {args.model} ...", file=sys.stderr)

    resp = call(args.model, content)
    msg = resp["choices"][0]["message"]["content"]
    result = parse_json(msg)
    usage = resp.get("usage", {})

    project = {
        "name": f"AI-tagged by {args.model}",
        "clips_dir": str(clips_dir),
        "notes": result.get("why", ""),
        "ai": {"model": args.model, "media": args.media, "template": result.get("template"), "style": result.get("style"),
               "why": result.get("why"), "clips": result.get("clips"),
               "usage": {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens", "cost")},
               "seconds": resp["_seconds"]},
        "shots": clean(result, durations),
        "texts": result.get("texts", {}),
    }
    Path(args.out).write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n")
    (Path(args.out).with_suffix(".raw.txt")).write_text(msg)
    print(f"tokens in {usage.get('prompt_tokens')} out {usage.get('completion_tokens')} "
          f"cost ${usage.get('cost')} time {resp['_seconds']}s -> {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
