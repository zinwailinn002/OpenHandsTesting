"""One button: make a video from a project, choosing the template and style by itself.

    python3 make.py projects/claude_ritual.json            # one video
    python3 make.py projects/claude_ritual.json --count 3  # three different ones

Behind the scenes:
  * templates: only those the footage can make; ones that use more of the footage are
    likelier (a richer edit), and the template used last time for this project is skipped
  * styles: the finished tattoo is looked at (one frame, no AI model): colourful pieces
    lean to colour styles, black-and-grey to monochrome ones; a project can also say
    "vibe": ["dark", "fine_line", ...]. Styles used in the last few videos are skipped
  * music: a real track that suits the style (assets/music, analysed by analyze_music.py),
    its drop lined up with the reveal and cuts on its beat; a copy without sound is saved
    too, for adding a trending sound in the app
  * every choice is written to out/history.json, so videos keep looking different
Free: no model calls.
"""
import argparse
import json
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import compose

HERE = Path(__file__).resolve().parent
HISTORY = HERE / "out" / "history.json"

# What each style suits. "any" styles are good all-rounders.
STYLE_FITS = {
    "ink_drop": {"blackwork", "colour", "any"},
    "neon_night": {"colour", "healed", "any"},
    "cinematic": {"blackwork", "realism"},
    "dark_edgy": {"blackwork", "dark"},
    "energetic": {"colour", "any"},
    "soft_bright": {"fine_line", "minimal"},
    "vintage": {"traditional", "colour"},
    "noir": {"blackwork", "realism", "dark"},
    "vhs": {"traditional", "colour", "fun"},
    "luxury_gold": {"fine_line", "ornamental", "blackwork"},
    "minimal_white": {"fine_line", "minimal"},
    "horror_red": {"dark", "blackwork"},
    "synthwave": {"colour", "neo", "fun"},
    "polaroid": {"fine_line", "minimal", "colour", "healed"},
}


def reveal_frame(project):
    """The finished tattoo as an RGB array (its crop centre), or None."""
    shots = [s for s in project["shots"] if s.get("role") in ("reveal", "hero", "piece")]
    if not shots:
        return None
    s = shots[0]
    src = HERE / project.get("clips_dir", "assets/clips") / s["clip"]
    if not src.exists():
        alt = HERE / "assets" / Path(s["clip"]).parent.name / Path(s["clip"]).name
        src = alt if alt.exists() else src
    t = s.get("best_frame", (s.get("in", 0) + s.get("out", 0)) / 2)
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(src), "-frames:v", "1",
                              "-vf", "scale=320:-2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             check=True, capture_output=True).stdout
        w = 320
        img = np.frombuffer(raw, np.uint8).reshape(-1, w, 3).astype(np.float32) / 255
    except (subprocess.CalledProcessError, ValueError):
        return None
    h = img.shape[0]
    z = max(s.get("zoom", 1.0), 1.0)
    ch, cw = int(h / z), int(h * 9 / 16 / z)
    x = int(min(max(s.get("cx", 0.5) * w - cw / 2, 0), w - cw))
    y = int(min(max(s.get("cy", 0.5) * h - ch / 2, 0), h - ch))
    crop = img[y:y + ch, x:x + cw]
    # The middle of the frame is the tattoo; edges are often gloves, clothes, background.
    ch, cw = crop.shape[:2]
    return crop[int(ch * .2):int(ch * .8), int(cw * .2):int(cw * .8)]


def vibe(project):
    """Tags for the piece: the project's own, plus colour vs black-and-grey by eye."""
    tags = set(project.get("vibe", []))
    img = reveal_frame(project)
    if img is not None and img.size:
        mx, mn = img.max(-1), img.min(-1)
        sat = (mx - mn) / np.maximum(mx, 1e-3)
        r, g, b = img[..., 0], img[..., 1], img[..., 2]
        # Skin and black/grey ink are red-orange or unsaturated; colour ink is anything
        # saturated outside the skin hues (greens, blues, purples, pinks).
        skin_hue = (r >= g) & (g >= b * 0.85)
        colour = (sat > 0.3) & (mx > 0.2) & ~skin_hue
        tags.add("colour" if colour.mean() > 0.04 else "blackwork")
        if mx.mean() < 0.32:
            tags.add("dark")
    return tags


def choose(project, name, rng, history):
    have = {s["role"] for s in project["shots"]}
    mine = [h for h in history if h["project"] == name]
    last_tpl = mine[-1]["template"] if mine else None
    recent_styles = [h["style"] for h in history[-4:]]

    templates = []
    for t in compose.names("templates"):
        req, opt = compose.needed_shots(compose.load("templates", t))
        if all(r in have for r in req):
            used = len(req) + sum(r in have for r in opt)
            templates.append((t, 1.0 + used))
    if not templates:
        return None, None, None
    pool = [x for x in templates if x[0] != last_tpl] or templates
    tpl = rng.choices([t for t, _ in pool], [w for _, w in pool])[0]

    tags = vibe(project)
    styles = []
    for s in compose.names("styles"):
        fits = STYLE_FITS.get(s, {"any"})
        w = 1.0 + 2.0 * len(fits & tags) + (0.5 if "any" in fits else 0)
        if s in recent_styles:
            w *= 0.05
        styles.append((s, w))
    sty = rng.choices([s for s, _ in styles], [w for _, w in styles])[0]
    return tpl, sty, tags


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--dry", action="store_true", help="only print the choices")
    ap.add_argument("--music", default="auto", help="auto (real track for the style) or code")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    project = json.loads(Path(args.project).read_text())
    name = Path(args.project).stem
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    outdir = HERE / "out" / "auto"
    outdir.mkdir(parents=True, exist_ok=True)

    for _ in range(args.count):
        tpl, sty, tags = choose(project, name, rng, history)
        if not tpl:
            sys.exit("This footage can't make any template yet: run compose.py --check")
        t, s = compose.load("templates", tpl), compose.load("styles", sty)
        print(f"\n>> {t['name']} x {s['name']}   ({t['name_my']} / {s['name_my']})"
              f"   piece looks: {', '.join(sorted(tags)) or '-'}")
        history.append({"project": name, "template": tpl, "style": sty})
        if args.dry:
            continue
        n = sum(1 for h in history if h["project"] == name)
        mp4 = outdir / f"{name}-{n:02d}__{tpl}__{sty}.mp4"
        subprocess.run([sys.executable, str(HERE / "compose.py"), "--project", args.project,
                        "-t", tpl, "-s", sty, "--plan-out", str(mp4.with_suffix(".json")),
                        "--music", args.music, "--render", str(mp4)], check=True)
        # Same video without sound, for adding a trending sound inside Instagram/TikTok.
        silent = mp4.with_name(mp4.stem + "__nomusic.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-c:v", "copy", "-an",
                        "-movflags", "+faststart", str(silent)], check=True)
        HISTORY.write_text(json.dumps(history, indent=1) + "\n")
        plan = json.loads(mp4.with_suffix(".json").read_text())
        track = plan["music"].get("track")
        print(f"video: {mp4}\nmusic: {track or 'generated beat'}\nno-music copy: {silent}")


if __name__ == "__main__":
    main()
