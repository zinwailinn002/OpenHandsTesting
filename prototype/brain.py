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

VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".ogv", ".avi")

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


def grid_frames(frames, dst_dir, cols, rows):
    """Pack consecutive frames into cols x rows contact sheets. Vision models bill each
    image at a roughly fixed token count, so 4 frames per image is ~4x cheaper."""
    from PIL import Image
    n = cols * rows
    out = []
    for i in range(0, len(frames), n):
        tiles = [Image.open(f) for f in frames[i:i + n]]
        w, h = tiles[0].size
        sheet = Image.new("RGB", (w * cols + 4 * (cols - 1), h * rows + 4 * (rows - 1)), "white")
        for j, t in enumerate(tiles):
            sheet.paste(t, ((j % cols) * (w + 4), (j // cols) * (h + 4)))
        dst = dst_dir / f"grid{i // n:03d}.jpg"
        sheet.save(dst, quality=80)
        out.append(dst)
    return out


CAPTION_RULES = {
    "en": ("Short, punchy English. Each line is 1 to 3 words and lines are shown one at a "
           "time on the beat, so the hook works best as 2-3 lines that read as one phrase "
           "(e.g. \"EVERY\" / \"LINE\" / \"COUNTS\"). label: 1-2 lines. cta: line 1 is the "
           "call to action (2 words), line 2 the handle placeholder \"@YOURSTUDIO\". "
           "No emoji, no hashtags, no arrows or special symbols."),
    "my": ("Very short, casual Burmese (English words like \"tattoo\", \"fine line\", "
           "\"booking\" are fine), at most 2 lines each, at most ~18 characters per line, "
           "no emoji, no arrows or special symbols."),
}


def library_summary():
    lines = ["TEMPLATES (story structure; each needs the listed shot roles):"]
    for f in sorted((LIB / "templates").glob("*.json")):
        t = json.loads(f.read_text())
        roles = set()
        for slot in t["slots"]:
            if not slot.get("optional"):
                roles.update(slot.get("split") or ([slot["shot"]] if "shot" in slot else []))
        lines.append(f"- {t['id']}: {t['name']} | needs: {', '.join(sorted(roles))} "
                     f"| best for: {', '.join(t.get('best_for', []))}")
    lines.append("STYLES (look + music):")
    for f in sorted((LIB / "styles").glob("*.json")):
        s = json.loads(f.read_text())
        lines.append(f"- {s['id']}: {s['name']} ({s['name_my']}), music {s['music']['style']}")
    return "\n".join(lines)


PROMPT = """You are the video editor's assistant for a tattoo artist. You will watch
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
3. Write on-screen captions. {caption_rules}
   Exactly three keys:
   hook: a question or tease that makes people keep watching to see the result (not a
         description), label: what it is (style/subject + "fresh"), cta: booking.
   Write the captions in the voice of the style you picked.

Reply with JSON only, in this shape:
{{"clips": {{"<file>": "<one-line description>"}},
  "shots": [{{"role": "...", "clip": "...", "in": 0.0, "out": 0.0, "cx": 0.5, "cy": 0.5,
             "zoom": 1.0, "quality": 4, "why": "...",
             "best_frame": 0.0, "hook_cx": 0.5, "hook_cy": 0.5}}],
  "template": "<id>", "style": "<id>", "why": "<one sentence>",
  "texts": {{"hook": ["..."], "label": ["..."], "cta": ["..."]}}}}"""


def call(model, content, max_tokens=6000, reasoning=None):
    key = os.environ.get("OPENROUTER_API_KEY", "proxy-injected")
    body = {"model": model, "max_tokens": max_tokens, "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "usage": {"include": True},
            **({"reasoning": {"effort": reasoning}} if reasoning else {}),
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


REFINE_PROMPT = """These are single full frames (one per image, 16:9) from shots of a tattoo session
video. Ignore the small yellow time label in the corner. For EACH image, in order, give:
  cx, cy: centre of the tattoo / needle action, 0..1 (x from left, y from top)
  distractions: boxes [x0, y0, x1, y1] (0..1) around anything that would look messy in a
    Reel: phones, cups, bottles, paper towel rolls, wrappers, cables, bins, messy tables,
    bright windows. Not the tattoo, the client, the artist, gloves or the machine. [] if none.
{reveal}
Reply with JSON only:
{{"frames": [{{"image": 1, "cx": 0.5, "cy": 0.5, "distractions": [[0.1, 0.1, 0.2, 0.3]]{hands_json}}}]{reveal_json}}}"""

REVEAL_PART = """Images {a} to {b} are consecutive frames of the finished tattoo (the reveal), at the
times written below each. For each of those images also give
  hands: boxes [x0, y0, x1, y1] around every glove, hand, tissue, needle or machine ([] if none)
and once, for the whole reveal:
  hook_cx, hook_cy: centre of the most striking detail of the design."""

CROP_W = 9 / 16 * 9 / 16  # 9:16 window of a 16:9 frame, as a fraction of frame width


def view_box(cx, cy, z):
    """Part of the source frame the Reel shows for a shot (approximates render.window)."""
    w, h = CROP_W / z, 1 / z
    x0 = min(max(cx - w / 2, 0), 1 - w)
    y0 = min(max(cy - h / 2, 0), 1 - h)
    return x0, y0, x0 + w, y0 + h


def overlap(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def sane_boxes(boxes):
    """Drop malformed boxes; put corners in order."""
    out = []
    for b in boxes or []:
        try:
            x0, y0, x1, y1 = (float(v) for v in b)
        except (TypeError, ValueError):
            continue
        if not all(0 <= v <= 1 for v in (x0, y0, x1, y1)):
            continue
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        if x1 - x0 > 0.005 and y1 - y0 > 0.005:
            out.append([x0, y0, x1, y1])
    return out


def clean_crop(cx, cy, boxes, max_zoom=1.5):
    """Smallest zoom (and a small shift) that keeps every distraction box out of the
    window while keeping the tattoo centre well inside it."""
    best = None
    for zi in range(0, int((max_zoom - 1) / 0.05) + 1):
        z = 1 + zi * 0.05
        for dx in range(-12, 13, 2):
            for dy in range(-30, 31, 3):
                x, y = cx + dx / 100, cy + dy / 100
                v = view_box(x, y, z)
                w, h = v[2] - v[0], v[3] - v[1]
                # tattoo centre must sit in the middle half of the window
                if not (v[0] + .25 * w <= cx <= v[2] - .25 * w and v[1] + .25 * h <= cy <= v[3] - .25 * h):
                    continue
                junk = sum(overlap(v, b) for b in boxes) / (w * h)
                key = (round(junk, 2), z, abs(dx) + abs(dy))
                if best is None or key < best[0]:
                    best = (key, x, y, z)
        if best and best[0][0] <= 0.01:
            break
    if best is None:
        return cx, cy, 1.0, 0.0
    (junk, _, _), x, y, z = best
    return round(x, 3), round(y, 3), round(z, 2), junk


def refine(model, shots, frame_dir, fps, reasoning=None):
    """Second, cheap pass: one full frame per shot for position + clutter boxes,
    plus the reveal frames for the freeze frame. Code then picks a clean crop."""
    content, images = [], []
    for s in shots:
        idx = int(round(((s["in"] + s["out"]) / 2) * fps)) + 1
        images.append(frame_dir(s["clip"]) / f"f{idx:03d}.jpg")
    reveal = next((s for s in shots if s["role"] == "reveal"), None)
    rv = []
    if reveal:
        a = int(reveal["in"] * fps) + 1
        b = int(reveal["out"] * fps) + 1
        rv = [(i, (i - 1) / fps) for i in range(a, b + 1)
              if (frame_dir(reveal["clip"]) / f"f{i:03d}.jpg").exists()]
    first_rv = len(images) + 1
    images += [frame_dir(reveal["clip"]) / f"f{i:03d}.jpg" for i, _ in rv]
    part = (REVEAL_PART.format(a=first_rv, b=len(images)) if rv else "")
    content.append({"type": "text", "text": REFINE_PROMPT.format(
        reveal=part, hands_json=(', "hands": []' if rv else ""),
        reveal_json=(', "hook_cx": 0.5, "hook_cy": 0.5' if rv else ""))})
    for k, img in enumerate(images, 1):
        label = f"Image {k}"
        if k >= first_rv and rv:
            label += f" (reveal, time {rv[k - first_rv][1]:g}s)"
        content.append({"type": "text", "text": label})
        content.append({"type": "image_url", "image_url": {
            "url": "data:image/jpeg;base64," + base64.b64encode(img.read_bytes()).decode()}})
    resp = call(model, content, max_tokens=4000, reasoning=reasoning)
    res = parse_json(resp["choices"][0]["message"]["content"])
    frames = res.get("frames", [])
    for s, f in zip(shots, frames):
        boxes = sane_boxes(f.get("distractions"))
        cx, cy = float(f.get("cx", s["cx"])), float(f.get("cy", s["cy"]))
        s["subject"] = [round(cx, 3), round(cy, 3)]
        s["cx"], s["cy"], z, junk = clean_crop(cx, cy, boxes)
        s["clutter"] = round(junk, 3)
        s.pop("zoom", None)
        if z > 1.02:
            s["zoom"] = z
        s["distractions"] = boxes

    if reveal and rv:
        # Code, not the model, picks the freeze frame: the one whose hands/gloves cover the
        # least of what the Reel will actually show (a slightly wider box, for the push-in).
        x0, y0, x1, y1 = view_box(reveal["cx"], reveal["cy"], 1.0)
        pad = 0.04
        shown = (x0 - pad, y0, x1 + pad, y1)
        area = (shown[2] - shown[0]) * (shown[3] - shown[1])
        scored = []
        for (i, t), f in zip(rv, frames[len(shots):]):
            hands = sane_boxes(f.get("hands"))
            scored.append((sum(overlap(shown, b) for b in hands) / area, t))
        if scored:
            reveal["hands_by_frame"] = [[t, round(h, 3)] for h, t in scored]
            best = min(scored, key=lambda x: (round(x[0], 2), -x[1]))   # cleanest, then latest
            reveal["best_frame"] = min(max(best[1], reveal["in"]), reveal["out"] - 0.05)
            # play the reveal over the clean stretch around that frame
            clean = [t for h, t in scored if h <= max(0.01, best[0])]
            run = [best[1]]
            for t in sorted(clean):
                if t > run[-1] and t - run[-1] <= 1.01 / fps:
                    run.append(t)
            for t in sorted(clean, reverse=True):
                if t < run[0] and run[0] - t <= 1.01 / fps:
                    run.insert(0, t)
            if run[-1] - run[0] >= 1.0:
                reveal["in"], reveal["out"] = run[0], min(run[-1] + 0.5 / fps, reveal["out"])
        reveal["hook_cx"] = float(res.get("hook_cx", reveal["cx"]))
        reveal["hook_cy"] = float(res.get("hook_cy", reveal["cy"]))
    # Like a human editor: a process shot that can't be cropped clean is left out,
    # as long as enough clean process shots remain for the montage.
    dropped = []
    for s in sorted(shots, key=lambda s: -s.get("clutter", 0)):
        clean_process = [x for x in shots if x["role"] == "process" and x is not s]
        if s["role"] == "process" and s.get("clutter", 0) > 0.02 and len(clean_process) >= 3:
            shots.remove(s)
            dropped.append({"clip": s["clip"], "in": s["in"], "out": s["out"],
                            "reason": f"clutter {s['clutter']:.0%} of the frame even at max zoom"})
    return resp, len(images), dropped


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
    ap.add_argument("--grid", default="1x1",
                    help="frames only: pack COLSxROWS frames into one image, e.g. 2x2 (cheaper)")
    ap.add_argument("--reasoning", choices=["none", "low", "medium", "high"],
                    help="ask the model to think less/more (fewer output tokens = cheaper)")
    ap.add_argument("--media", choices=["frames", "video"], default="frames",
                    help="frames = JPEG stills (cheapest, any vision model); "
                         "video = clips (Gemini/Qwen/GLM; OpenRouter needs >= $1 balance on the key)")
    ap.add_argument("--lang", choices=sorted(CAPTION_RULES), default="en",
                    help="caption language (default English)")
    ap.add_argument("--avoid-styles", nargs="*", default=[],
                    help="styles already made for this footage; the AI picks another one")
    ap.add_argument("--refine-only", metavar="PROJECT",
                    help="re-run only the cheap second pass on an already-tagged project")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    clips_dir = Path(args.clips_dir)
    clips = sorted(p for p in clips_dir.iterdir() if p.suffix.lower() in VIDEO_EXT)
    if not clips:
        # Never ask the model about footage it can't see: it would make the whole thing up.
        sys.exit(f"No video files in {clips_dir} (looked for {', '.join(VIDEO_EXT)})")
    durations = {p.name: round(probe(p), 2) for p in clips}
    cache = ROOT / "out/proxies"
    cache.mkdir(parents=True, exist_ok=True)

    if args.refine_only:
        proj = json.loads(Path(args.refine_only).read_text())
        shots = proj["shots"]
        for sh in shots:   # restore what the first pass said before the last refine
            if "subject" in sh:
                sh["cx"], sh["cy"] = sh["subject"]
        fps = args.fps or 1
        r2, n2, dropped = refine(args.model, shots, lambda c: cache / Path(c).stem, fps,
                                 args.reasoning)
        proj["dropped"] = proj.get("dropped", []) + dropped
        proj["ai"]["refine_usage"] = {k: r2.get("usage", {}).get(k)
                                      for k in ("prompt_tokens", "completion_tokens", "cost")}
        Path(args.out).write_text(json.dumps(proj, ensure_ascii=False, indent=2) + "\n")
        print(f"refine: {n2} frames, cost ${r2.get('usage', {}).get('cost')} -> {args.out}",
              file=sys.stderr)
        return

    clip_list = "\n".join(f"- {n} ({d:.1f}s)" for n, d in durations.items())
    roles = "\n".join(f"- {k}: {v}" for k, v in ROLES.items())
    fps = args.fps or (2 if args.media == "video" else 1)
    media = ("You get each clip as a video." if args.media == "video" else
             f"You get each clip as stills sampled {fps:g} per second, in order.")
    cols, rows = (int(x) for x in args.grid.lower().split("x"))
    if args.media == "frames" and cols * rows > 1:
        media += (f" To save space, each image is a contact sheet of {cols * rows} consecutive"
                  f" frames ({cols} across, {rows} down, read left to right, top to bottom),"
                  " separated by thin white lines; every tile is one full frame with its own"
                  " time. cx/cy/hook_cx/hook_cy are always relative to ONE tile (one frame),"
                  " never to the whole sheet.")
    content = [{"type": "text", "text": PROMPT.format(
        media=media, note=args.note or "(none)", clips=clip_list, roles=roles,
        caption_rules=CAPTION_RULES[args.lang],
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
            if cols * rows > 1:
                files = grid_frames(files, cache / p.stem, cols, rows)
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

    resp = call(args.model, content, reasoning=args.reasoning)
    msg = resp["choices"][0]["message"]["content"]
    result = parse_json(msg)
    usage = dict(resp.get("usage", {}))
    shots = clean(result, durations)

    if args.media == "frames" and cols * rows > 1:
        # Positions read off contact sheets are unreliable: re-read them from full frames.
        r2, n2, dropped = refine(args.model, shots, lambda c: cache / Path(c).stem, fps,
                                 args.reasoning)
        for d in dropped:
            print(f"dropped {d['clip']} {d['in']}-{d['out']}: {d['reason']}", file=sys.stderr)
        u2 = r2.get("usage", {})
        print(f"refine: {n2} frames, tokens in {u2.get('prompt_tokens')} out "
              f"{u2.get('completion_tokens')} cost ${u2.get('cost')}", file=sys.stderr)
        for k in ("prompt_tokens", "completion_tokens", "cost"):
            usage[k] = round((usage.get(k) or 0) + (u2.get(k) or 0), 6)
        resp["_seconds"] = round(resp["_seconds"] + r2["_seconds"], 1)

    project = {
        "name": f"AI-tagged by {args.model}",
        "clips_dir": str(clips_dir),
        "notes": result.get("why", ""),
        "ai": {"model": args.model, "media": args.media, "template": result.get("template"), "style": result.get("style"),
               "why": result.get("why"), "clips": result.get("clips"),
               "grid": args.grid, "reasoning": args.reasoning,
               "usage": {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens", "cost",
                                                   "completion_tokens_details")},
               "seconds": resp["_seconds"]},
        "shots": shots,
        "dropped": dropped if args.media == "frames" and cols * rows > 1 else [],
        "texts": result.get("texts", {}),
    }
    Path(args.out).write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n")
    (Path(args.out).with_suffix(".raw.txt")).write_text(msg)
    print(f"tokens in {usage.get('prompt_tokens')} out {usage.get('completion_tokens')} "
          f"cost ${usage.get('cost')} time {resp['_seconds']}s -> {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
