"""Render an edit plan (JSON) into a vertical short video with FFmpeg.

The edit plan is what the AI agent produces: which clip goes in which role, the
in/out points, speed, crop center and zoom, plus on-screen text. This script only
executes the plan, so the same renderer works for every template.

Usage:
    python3 render.py plans/demo_process_reveal.json --out out/demo.mp4
"""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import growth
import music

HERE = Path(__file__).resolve().parent
ACCENT = (255, 59, 92)

GRADES = {
    # Punchier look for process shots; keep the reveal close to true ink colour.
    "punch": "eq=contrast=1.08:saturation=1.10:brightness=0.01,vignette=angle=PI/5",
    "light": "eq=contrast=1.03:saturation=1.03",
    # Dark / edgy style: crushed blacks, low saturation, heavy vignette.
    "dark": ("eq=contrast=1.28:brightness=-0.05:saturation=0.7,"
             "curves=all='0/0 0.25/0.14 0.75/0.82 1/1',vignette=angle=PI/3.6"),
    "dark_reveal": ("eq=contrast=1.15:brightness=-0.02:saturation=0.95,"
                    "curves=all='0/0 0.2/0.14 0.8/0.86 1/1',vignette=angle=PI/4"),
    # Vintage: faded film, warm cast, lifted blacks.
    "vintage": ("curves=preset=vintage,eq=saturation=0.85:contrast=0.97,"
                "colorbalance=rm=0.04:bm=-0.04,vignette=angle=PI/4"),
    "vintage_reveal": "curves=all='0/0.05 1/0.97',eq=saturation=0.95,colorbalance=rm=0.02:bm=-0.02",
    # Soft & bright: airy, lifted shadows, gentle saturation (suits fine line work).
    "soft": "eq=brightness=0.04:contrast=0.94:saturation=0.9,curves=all='0/0.06 0.5/0.56 1/1'",
    "soft_reveal": "eq=brightness=0.03:contrast=0.98:saturation=0.97,curves=all='0/0.04 1/1'",
    # Cinematic style: moody black-and-white process, gentle teal/warm colour on the reveal.
    # Ink Drop style: near-monochrome, inky process; full colour on the reveal.
    "ink": ("eq=contrast=1.14:brightness=0.0:saturation=0.5,"
            "curves=all='0/0 0.3/0.25 0.75/0.8 1/1',vignette=angle=PI/4.5"),
    "ink_reveal": ("eq=contrast=1.08:saturation=1.15:brightness=0.02,unsharp=5:5:0.5,"
                   "vignette=angle=PI/6"),
    # End frame under the CTA: the finished piece, dimmed so white text reads.
    "ink_outro": "eq=brightness=-0.16:contrast=1.08:saturation=0.75,vignette=angle=PI/3.2",
    # Ink-in-water b-roll, inverted: white smoke-like ink on black, so white text reads.
    # Neon Night: teal shadows, warm skin, punchy blacks so linework pops.
    "neon": ("eq=contrast=1.14:saturation=1.22:brightness=-0.01,"
             "colorbalance=rs=-0.05:bs=0.08:rh=0.05:bh=-0.03,vignette=angle=PI/4.5"),
    "neon_hero": ("eq=contrast=1.1:saturation=1.15:brightness=0.01,"
                  "colorbalance=rs=-0.03:bs=0.05:rh=0.04,unsharp=5:5:0.6,vignette=angle=PI/5"),
    "neon_outro": ("eq=contrast=1.1:saturation=0.9:brightness=-0.14,"
                   "colorbalance=rs=-0.04:bs=0.07,vignette=angle=PI/3.2"),
    "ink_water": "negate,hue=s=0,eq=contrast=1.35:brightness=-0.04,vignette=angle=PI/4",
    "mono": "hue=s=0,eq=contrast=1.15:brightness=-0.03,vignette=angle=PI/4.5",
    "cinematic": ("eq=contrast=1.06:saturation=0.95,"
                  "colorbalance=rs=-0.03:bs=0.03:rh=0.03:bh=-0.03,vignette=angle=PI/4.5"),
}


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")


def is_still(seg):
    return "freeze_at" in seg or str(seg.get("clip", "")).lower().endswith(IMAGE_EXT)


def seg_duration(seg):
    if "split" in seg or "grid" in seg or "color" in seg or is_still(seg):
        return seg["duration"]
    return (seg["out"] - seg["in"]) / seg["speed"]


# ---------------------------------------------------------------- video ----

def window(seg, src_w, src_h, W, H):
    """Largest W:H window in the source, centred on (cx, cy) and clamped to the frame.
    Returns the crop box and the subject's position inside it (for zooming)."""
    a = W / H
    cx, cy = seg.get("cx", 0.5), seg.get("cy", 0.5)
    if src_w / src_h > a:
        ch, cw = src_h, int(src_h * a) // 2 * 2
        x, y = max(0, min(src_w - cw, round(cx * src_w - cw / 2))), 0
    else:
        cw, ch = src_w, int(src_w / a) // 2 * 2
        x, y = 0, max(0, min(src_h - ch, round(cy * src_h - ch / 2)))
    rel_x = (cx * src_w - x) / cw
    rel_y = (cy * src_h - y) / ch
    return cw, ch, x, y, rel_x, rel_y


def video_filter(seg, out, src_w, src_h, n_frames, interpolate=False):
    W, H, fps = out["width"], out["height"], out["fps"]
    cw, ch, x, y, rel_x, rel_y = window(seg, src_w, src_h, W, H)
    z0, z1 = seg.get("zoom", [1.0, 1.0])
    parts = [f"crop={cw}:{ch}:{x}:{y}"]
    if interpolate:
        # Motion-compensated in-between frames, after the crop (fewer pixels to estimate).
        parts.append(f"minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")
    if abs(z0 - 1) < 1e-6 and abs(z1 - 1) < 1e-6:
        parts.append(f"scale={W}:{H}:flags=lanczos")
    else:
        # Upscale 2x before zoompan so its integer pan steps don't jitter.
        parts.append(f"scale={W * 2}:{H * 2}:flags=lanczos")
        z = f"{z0}+({z1}-{z0})*on/{max(1, n_frames - 1)}"
        px = f"max(0,min(iw-iw/zoom,{rel_x:.4f}*iw-iw/zoom/2))"
        py = f"max(0,min(ih-ih/zoom,{rel_y:.4f}*ih-ih/zoom/2))"
        parts.append(f"zoompan=z='{z}':x='{px}':y='{py}':d=1:s={W}x{H}:fps={fps}")
    parts.append(GRADES[seg.get("grade", "punch")])
    if seg.get("grain"):
        parts.append(f"noise=alls={seg['grain']}:allf=t")
    if seg.get("glitch"):
        # RGB split + noise burst on the first few frames: a glitchy cut-in.
        g = 0.2 if seg["glitch"] is True else float(seg["glitch"])
        parts.append(f"rgbashift=rh=-28:bh=28:gv=6:enable='lt(t,{g})'")
        parts.append(f"noise=alls=40:allf=t:enable='lt(t,{g})'")
    if seg.get("flash"):
        col = seg["flash"] if isinstance(seg["flash"], str) else "white"
        parts.append(f"fade=t=in:st=0:d=0.3:color={col}")
    parts.append("format=yuv420p")
    return ",".join(parts)


def probe_fps(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=r_frame_rate", "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True).stdout.strip()
    num, den = out.split("/")
    return float(num) / float(den)


def probe_size(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height", "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True).stdout.strip()
    w, h = out.split(",")
    return int(w), int(h)


def render_segment(seg, out, clips_dir, dst, tmp):
    fps = out["fps"]
    dur = seg_duration(seg)
    n_frames = round(dur * fps)
    enc = ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
           "-r", str(fps), "-frames:v", str(n_frames), str(dst)]

    if "split" in seg:
        # Top/bottom comparison (before/after, fresh/healed): render each half, then stack.
        half = dict(out, height=out["height"] // 2)
        halves = []
        for k, part in enumerate(seg["split"]):
            sub = {**{k2: v for k2, v in seg.items() if k2 not in ("split",)}, **part}
            sub.setdefault("duration", dur)
            if not is_still(sub):
                sub["speed"] = (sub["out"] - sub["in"]) / dur
            f = tmp / f"{dst.stem}_half{k}.mp4"
            render_segment(sub, half, clips_dir, f, tmp)
            halves.append(f)
        run(["ffmpeg", "-y", "-i", str(halves[0]), "-i", str(halves[1]), "-filter_complex",
             "[0:v][1:v]vstack=2,drawbox=x=0:y=ih/2-3:w=iw:h=6:color=white@0.9:t=fill"] + enc)
        return

    if seg.get("growth"):
        render_growth(seg, out, clips_dir, dst, tmp, enc)
        return

    if "grid" in seg:
        # 2x2 wall: each cell is a 9:16 shot at half size; cell k stays black until
        # k * stagger, then lands with a short white flash (on the beat).
        cell_out = dict(out, width=out["width"] // 2, height=out["height"] // 2)
        files = []
        for k, part in enumerate(seg["grid"]):
            sub = {**{k2: v for k2, v in seg.items() if k2 not in ("grid", "stagger", "flash")},
                   **part}
            sub.setdefault("duration", dur)
            if not is_still(sub):
                sub["speed"] = (sub["out"] - sub["in"]) / dur
            f = tmp / f"{dst.stem}_cell{k}.mp4"
            render_segment(sub, cell_out, clips_dir, f, tmp)
            files.append(f)
        cw, ch, st = cell_out["width"], cell_out["height"], seg.get("stagger", 0.5)
        boxes = []
        for k in range(len(files)):
            x, y = (k % 2) * cw, (k // 2) * ch
            t0 = k * st
            if t0 > 0:
                boxes.append(f"drawbox=x={x}:y={y}:w={cw}:h={ch}:color=black:t=fill:"
                             f"enable='lt(t,{t0:.3f})'")
            boxes.append(f"drawbox=x={x}:y={y}:w={cw}:h={ch}:color=white@0.75:t=fill:"
                         f"enable='between(t,{t0:.3f},{t0 + 0.07:.3f})'")
        lines = (f"drawbox=x={cw - 4}:y=0:w=8:h=ih:color=black:t=fill,"
                 f"drawbox=x=0:y={ch - 4}:w=iw:h=8:color=black:t=fill")
        inputs = sum((["-i", str(f)] for f in files), [])
        n = len(files)
        layout = "|".join(f"{(k % 2) * cw}_{(k // 2) * ch}" for k in range(n))
        run(["ffmpeg", "-y"] + inputs + ["-filter_complex",
             "".join(f"[{k}:v]" for k in range(n)) + f"xstack=inputs={n}:layout={layout}:fill=black,"
             + ",".join(boxes) + "," + lines + ",format=yuv420p"] + enc)
        return

    if "color" in seg:
        # Solid end card (text goes on top in the overlay pass).
        run(["ffmpeg", "-y", "-f", "lavfi", "-i",
             f"color=c={seg['color']}:s={out['width']}x{out['height']}:r={fps}:d={dur + 0.5}",
             "-vf", "format=yuv420p"] + enc)
        return

    src = style_asset(clips_dir, seg["clip"])
    src_w, src_h = probe_size(src)
    # Slow motion with too few real frames stutters: interpolate in-between frames.
    smooth = (not is_still(seg) and not seg.get("ramp") and seg.get("speed", 1) < 1
              and probe_fps(src) * seg["speed"] < fps * 0.9)
    vf = video_filter(seg, out, src_w, src_h, n_frames, interpolate=smooth)
    if is_still(seg):
        still = src
        if "freeze_at" in seg:
            still = tmp / f"{dst.stem}.png"
            run(["ffmpeg", "-y", "-ss", str(seg["freeze_at"]), "-i", str(src),
                 "-frames:v", "1", str(still)])
        run(["ffmpeg", "-y", "-loop", "1", "-framerate", str(fps), "-t", f"{dur + 0.5}",
             "-i", str(still), "-vf", vf] + enc)
    else:
        if seg.get("ramp"):
            # Speed ramp: the first part of the source at s1 (fast), the rest at s2 (slow).
            s1, s2, frac = seg["ramp"]
            a = (seg["out"] - seg["in"]) * frac
            remap = f"if(lt(T\\,{a:.4f})\\,T/{s1}\\,{a:.4f}/{s1}+(T-{a:.4f})/{s2})/TB"
            pre = (f"trim=start={seg['in']}:end={seg['out']},setpts=PTS-STARTPTS,"
                   f"setpts={remap},fps={fps}")
        else:
            pre = (f"trim=start={seg['in']}:end={seg['out']},"
                   f"setpts=(PTS-STARTPTS)/{seg['speed']}" + ("" if smooth else f",fps={fps}"))
        run(["ffmpeg", "-y", "-i", str(src), "-vf", f"{pre},{vf}"] + enc)


# ----------------------------------------------------------- transitions ----

def ink_matte(tr, idx, d, W, H, fps):
    """Filter chain turning an ink-on-white clip into a 0..255 reveal mask: ink (black)
    becomes white = show the next shot. Rotated to portrait, sped to fit `d`, edges
    hardened, and forced to fully open by the end so the cut never pops."""
    z = tr.get("zoom", 1.2)
    m_in, m_len = tr.get("in", 0.0), tr.get("len", 1.5)
    tail = tr.get("force_from", 0.6)
    return (f"[{idx}:v]trim=start={m_in}:duration={m_len},setpts=(PTS-STARTPTS)*{d / m_len:.5f},"
            f"fps={fps},transpose=1,scale={round(W * z)}:{round(H * z)},crop={W}:{H},"
            f"format=gray,negate,lut=y='clip((val-50)*1.7\\,0\\,255)',"
            f"geq=lum='min(255\\,lum(X\\,Y)+255*max(0\\,(T/{d:.4f}-{tail})/{1 - tail:.3f}))',"
            f"trim=end_frame={round(d * fps)},format=gbrp")


def render_growth(seg, out, clips_dir, dst, tmp, enc):
    """Fake time-lapse: the tattoo in one frame grows from blank skin (see growth.py)."""
    W, H, fps = out["width"], out["height"], out["fps"]
    n = round(seg_duration(seg) * fps)
    src = style_asset(clips_dir, seg["clip"])
    sw, sh = probe_size(src)
    cw, ch, x, y, _, _ = window(seg, sw, sh, W, H)
    z = seg.get("zoom", [1.0, 1.0])[0]
    if z > 1:
        ncw, nch = int(cw / z) // 2 * 2, int(ch / z) // 2 * 2
        x = max(0, min(sw - ncw, round(seg.get("cx", 0.5) * sw - ncw / 2)))
        y = max(0, min(sh - nch, round(seg.get("cy", 0.5) * sh - nch / 2)))
        cw, ch = ncw, nch
    still = tmp / f"{dst.stem}_still.png"
    run(["ffmpeg", "-y", "-ss", str(seg["freeze_at"]), "-i", str(src), "-frames:v", "1",
         "-vf", f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos", str(still)])
    opts = seg["growth"] if isinstance(seg["growth"], dict) else {}
    font = str(Path(__file__).resolve().parent / "assets" / "fonts" / "Anton-400.ttf")
    vf = GRADES[seg.get("grade", "punch")] + (f",noise=alls={seg['grain']}:allf=t"
                                               if seg.get("grain") else "") + ",format=yuv420p"
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-", "-vf", vf] + enc
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for frame in growth.frames(Image.open(still), n, fps, hours=opts.get("hours", 3.0), box=opts.get("box"),
                               font=font if Path(font).exists() else None):
        proc.stdin.write(frame)
    proc.stdin.close()
    if proc.wait():
        raise subprocess.CalledProcessError(proc.returncode, cmd)


def style_asset(clips_dir, rel):
    """Style assets (ink mattes) are written relative to a clips folder under assets/;
    fall back to assets/<folder>/<name> when the project's clips live elsewhere."""
    p = clips_dir / rel
    if p.exists():
        return p
    q = Path(__file__).resolve().parent / "assets" / Path(rel).parent.name / Path(rel).name
    return q if q.exists() else p


def join_segments(plan, seg_files, out, clips_dir, dst):
    """Join rendered segments, each cut either hard, an xfade (any FFmpeg transition
    name), or an ink-matte reveal. A transition into segment i overlaps the end of i-1
    and the start of i by its duration. Returns (segment start times, total length)."""
    W, H, fps = out["width"], out["height"], out["fps"]
    segs = plan["segments"]
    default = plan.get("transition")
    trans = [None] + [s.get("transition_in", default) for s in segs[1:]]
    lens = [round(seg_duration(s) * fps) for s in segs]          # in frames
    dfr = [0] + [round(t["duration"] * fps) if t else 0 for t in trans[1:]] + [0]
    for i in range(1, len(segs)):                                  # never longer than a shot
        dfr[i] = min(dfr[i], lens[i - 1] // 2, lens[i] // 2)

    inputs = []
    for f in seg_files:
        inputs += ["-i", str(f)]
    chains, pieces, extra = [], [], len(seg_files)
    norm = "setsar=1,format=yuv420p"
    for i in range(len(segs)):
        parts = []
        if dfr[i]:
            parts.append(("head", 0, dfr[i]))
        if lens[i] - dfr[i] - dfr[i + 1] > 0:
            parts.append(("body", dfr[i], lens[i] - dfr[i + 1]))
        if dfr[i + 1]:
            parts.append(("tail", lens[i] - dfr[i + 1], lens[i]))
        chains.append(f"[{i}:v]split={len(parts)}" + "".join(f"[s{i}{p[0]}]" for p in parts))
        for name, a, b in parts:
            chains.append(f"[s{i}{name}]trim=start_frame={a}:end_frame={b},"
                          f"setpts=PTS-STARTPTS,{norm}[{name}{i}]")
    for i in range(len(segs)):
        if dfr[i]:
            tr, d = trans[i], dfr[i] / fps
            if tr.get("type") == "ink":
                inputs += ["-i", str(style_asset(clips_dir, tr["matte"]))]
                chains.append(ink_matte(tr, extra, d, W, H, fps) + f"[m{i}]")
                chains.append(f"[tail{i - 1}]format=gbrp[ta{i}];[head{i}]format=gbrp[hb{i}];"
                              f"[ta{i}][hb{i}][m{i}]maskedmerge,{norm}[tr{i}]")
                extra += 1
            else:
                chains.append(f"[tail{i - 1}][head{i}]xfade=transition={tr.get('type', 'fade')}:"
                              f"duration={d:.4f}:offset=0,{norm}[tr{i}]")
            pieces.append(f"[tr{i}]")
        if lens[i] - dfr[i] - dfr[i + 1] > 0:
            pieces.append(f"[body{i}]")
    chains.append("".join(pieces) + f"concat=n={len(pieces)}:v=1:a=0[vout]")
    run(["ffmpeg", "-y"] + inputs + ["-filter_complex", ";".join(chains), "-map", "[vout]",
         "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-r", str(fps),
         "-pix_fmt", "yuv420p", str(dst)])
    starts, t = [], 0
    for i in range(len(segs)):
        t -= dfr[i]
        starts.append(t / fps)
        t += lens[i]
    return starts, t / fps


# ----------------------------------------------------------------- text ----

def display_font(size):
    """Condensed display face for kinetic English captions (Anton, OFL)."""
    return ImageFont.truetype(str(HERE / "assets" / "fonts" / "Anton-400.ttf"), size,
                              layout_engine=ImageFont.Layout.RAQM)


def font(weight, size):
    path = HERE / "assets" / "fonts" / f"NotoSansMyanmar-{weight}.ttf"
    # RAQM does the complex-script shaping Burmese needs.
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.RAQM)


def text_size(draw, s, f):
    l, t, r, b = draw.textbbox((0, 0), s, font=f)
    return r - l, b - t, l, t


def draw_centered(img, draw, y, s, f, fill=(255, 255, 255), stroke=0, shadow=True):
    w, h, l, t = text_size(draw, s, f)
    x = (img.width - w) / 2 - l
    if shadow:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((x + 4, y - t + 6), s, font=f, fill=(0, 0, 0, 170),
                                stroke_width=stroke, stroke_fill=(0, 0, 0, 170))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)))
    draw.text((x, y - t), s, font=f, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
    return h


def pill(img, cx, y, w, h, color, radius):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(
        (cx - w / 2, y, cx + w / 2, y + h), radius=radius, fill=color)
    img.alpha_composite(layer)


def render_text(spec, W, H, dst):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = spec["y"]
    style = spec["style"]

    if style == "clean":
        # Minimal: plain white text with a soft shadow, no boxes.
        size = spec.get("size", 64)
        f = font(spec.get("weight", 700), size)
        for line in spec["lines"]:
            h = draw_centered(img, d, y, line, f, fill=tuple(spec.get("color", (255, 255, 255))))
            y += max(h, size) + int(size * 0.45)

    elif style == "glitch":
        # Bold text with offset red/cyan copies behind it.
        size = spec.get("size", 110)
        f = font(900, size)
        for line in spec["lines"]:
            w, h, l, t = text_size(d, line, f)
            x = (W - w) / 2 - l
            for dx, col in ((-7, (255, 40, 70, 220)), (7, (0, 230, 255, 220))):
                d.text((x + dx, y - t), line, font=f, fill=col)
            d.text((x, y - t), line, font=f, fill=(255, 255, 255))
            y += max(h, size) + int(size * 0.3)

    elif style == "elegant":
        # Thin, small, widely tracked. Tracking is only applied to Latin text:
        # spacing Burmese character by character would break its shaping.
        # Burmese strokes are much finer than tracked capitals, so thin small Burmese
        # disappears on bright skin: give those lines a heavier weight and ~20% more size.
        base = spec.get("size", 44)
        for line in spec["lines"]:
            size, weight = base, spec.get("weight", 400)
            if not line.isascii():
                size, weight = round(base * 1.2), max(weight, 700)
            elif spec.get("tracking"):
                line = (" " * spec["tracking"]).join(line)
            f = font(weight, size)
            h = draw_centered(img, d, y, line, f, fill=tuple(spec.get("color", (255, 255, 255))))
            y += max(h, size) + int(size * 0.6)

    elif style == "kinetic":
        # Huge condensed caps, one idea per beat. Optional per-line sizes, so a CTA can be
        # "BOOK NOW" big with "@yourstudio" small under it.
        sizes = spec.get("sizes") or [spec.get("size", 190)]
        color = tuple(spec.get("color", (255, 255, 255)))
        for i, line in enumerate(spec["lines"]):
            size = sizes[min(i, len(sizes) - 1)]
            text = line.upper() if spec.get("upper", True) else line
            f = display_font(size)
            while text_size(d, text, f)[0] > W * 0.86 and size > 40:   # fit the safe width
                size = int(size * 0.93)
                f = display_font(size)
            h = draw_centered(img, d, y, text, f, fill=color)
            y += max(h, size) + int(size * 0.18)

    elif style == "hook":
        f = font(900, 96)
        for line in spec["lines"]:
            h = draw_centered(img, d, y, line, f, stroke=5)
            y += max(h, 96) + 34

    elif style == "step":
        tf = font(900, 38)
        tw, th, _, _ = text_size(d, spec["tag"], tf)
        pill(img, W / 2, y, tw + 56, th + 30, ACCENT + (255,), 30)
        draw_centered(img, d, y + 15, spec["tag"], tf, shadow=False)
        y += th + 30 + 22
        f = font(900, 64)
        for line in spec["lines"]:
            lw, lh, _, _ = text_size(d, line, f)
            pill(img, W / 2, y - 14, lw + 70, lh + 40, (0, 0, 0, 150), 26)
            draw_centered(img, d, y + 6, line, f, shadow=False)
            y += lh + 60

    elif style == "label":
        f = font(700, 44)
        for line in spec["lines"]:
            lw, lh, _, _ = text_size(d, line, f)
            pill(img, W / 2, y - 18, lw + 64, lh + 40, (0, 0, 0, 160), 30)
            draw_centered(img, d, y + 2, line, f, shadow=False)
            y += lh + 56

    elif style == "cta":
        f = font(900, 76)
        widths = [text_size(d, s, f) for s in spec["lines"]]
        box_w = max(w for w, _, _, _ in widths) + 110
        box_h = sum(max(h, 76) + 40 for _, h, _, _ in widths) + 50
        pill(img, W / 2, y - 30, box_w, box_h, ACCENT + (235,), 40)
        y += 20
        for line, (_, h, _, _) in zip(spec["lines"], widths):
            draw_centered(img, d, y, line, f, shadow=False)
            y += max(h, 76) + 40
    else:
        raise ValueError(f"unknown text style {style}")

    img.save(dst)


# ---------------------------------------------------------------- main -----

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--clips", default=str(HERE / "assets" / "clips"))
    ap.add_argument("--out", default=str(HERE / "out" / "demo.mp4"))
    args = ap.parse_args()

    plan = json.loads(Path(args.plan).read_text())
    GRADES.update(plan.get("grade_defs", {}))
    out = plan["output"]
    W, H, fps = out["width"], out["height"], out["fps"]
    clips_dir = Path(args.clips)
    dst = Path(args.out)
    dst.parent.mkdir(parents=True, exist_ok=True)

    tmp = Path(tempfile.mkdtemp(prefix="render_"))
    try:
        seg_files, cuts, todo, t = [], [], [], 0.0
        for i, seg in enumerate(plan["segments"]):
            f = tmp / f"seg{i:02d}.mp4"
            parts = seg.get("split") or seg.get("grid")
            clip = seg.get("clip") or (" | ".join(Path(p["clip"]).name for p in parts) if parts
                                       else f"card {seg.get('color')}")
            print(f"segment {i}: {seg['role']:<8} {clip}  ({seg_duration(seg):.2f}s)")
            todo.append((seg, f))
            seg_files.append(f)
            t += seg_duration(seg)
            cuts.append(t)
        total = t
        # Slow-motion interpolation uses one core, so several shots are rendered at once.
        with ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) - 1))) as pool:
            list(pool.map(lambda x: render_segment(x[0], out, clips_dir, x[1], tmp), todo))

        joined = tmp / "joined.mp4"
        starts, total = join_segments(plan, seg_files, out, clips_dir, joined)
        roles = [s["role"] for s in plan["segments"]]
        print("timeline:", ", ".join(f"{r}@{t:.2f}" for r, t in zip(roles, starts)),
              f"| total {total:.2f}s")

        m = plan.get("music", {})
        wav = tmp / "music.wav"
        drop_at = m.get("drop_at")
        if drop_at is None and "reveal" in roles:
            drop_at = starts[roles.index("reveal")]
        if m.get("track"):
            # A real track: cut out the aligned part, short fade in, longer fade out,
            # loudness normalised for phones (about -14 LUFS like Reels/TikTok).
            src = HERE / "assets" / m["track"]
            fo = min(1.5, total / 4)
            run(["ffmpeg", "-y", "-ss", str(m.get("offset", 0)), "-t", f"{total:.3f}", "-i", str(src),
                 "-af", f"afade=t=in:d=0.03,afade=t=out:st={total - fo:.3f}:d={fo},"
                        "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "44100", "-ac", "2", str(wav)])
        elif m.get("style") == "lofi":
            music.render_lofi(wav, total, bpm=m.get("bpm", 84), drop_at=drop_at)
        elif m.get("style") == "trap":
            music.render_trap(wav, total, bpm=m.get("bpm", 140), drop_at=drop_at)
        elif m.get("style") == "ambient":
            music.render_ambient(wav, total, bpm=m.get("bpm", 80), drop_at=drop_at)
        else:
            # Whooshes on the cuts into the stencil and process sections.
            whooshes = [starts[i] for i in range(1, len(roles)) if roles[i] != roles[i - 1]
                        and roles[i] in ("stencil", "process")]
            music.render(wav, total, bpm=m.get("bpm", 120), drop_at=drop_at, whooshes=whooshes)

        inputs = ["-i", str(joined), "-i", str(wav)]
        chains, last = [], "0:v"
        if plan.get("post"):
            font_path = str(HERE / "assets" / "fonts" / "Anton-400.ttf").replace(":", "\\:")
            chains.append(f"[0:v]{plan['post'].replace('{FONT}', font_path)}[post]")
            last = "post"
        for k, spec in enumerate(plan["texts"]):
            png = tmp / f"text{k:02d}.png"
            render_text(spec, W, H, png)
            dur = spec["end"] - spec["start"]
            inputs += ["-loop", "1", "-framerate", str(fps), "-t", f"{dur:.3f}", "-i", str(png)]
            idx = k + 2
            fd = spec.get("fade", 0.2)
            chain = f"[{idx}:v]format=rgba"
            if fd:
                fo = max(0.0, dur - fd)
                chain += (f",fade=t=in:st=0:d={fd}:alpha=1"
                          f",fade=t=out:st={fo:.3f}:d={fd}:alpha=1")
            if spec.get("pop"):
                # Slam in: start a bit bigger and settle to full size in ~0.12s.
                p = spec["pop"]
                chain += f",scale=w='iw*(1+{p}*max(0\\,1-t/0.12))':h=-1:eval=frame"
            chains.append(chain + f",setpts=PTS+{spec['start']}/TB[t{k}]")
            chains.append(f"[{last}][t{k}]overlay=x='(W-w)/2':y='(H-h)/2':eof_action=pass[v{k}]")
            last = f"v{k}"
        fade_out = plan.get("fade_out", 0)
        if fade_out:
            chains.append(f"[{last}]fade=t=out:st={total - fade_out:.3f}:d={fade_out}[vend]")
            last = "vend"
        graph = ";".join(chains)

        run(["ffmpeg", "-y"] + inputs + [
            "-filter_complex", graph, "-map", f"[{last}]", "-map", "1:a",
            # Film grain is incompressible: cap the bitrate so files stay phone-friendly
            # (Reels/TikTok re-encode to a few Mbps anyway).
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-maxrate", "10M",
            "-bufsize", "20M", "-pix_fmt", "yuv420p",
            "-r", str(fps), "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}",
            "-movflags", "+faststart", str(dst)])
        print(f"done: {dst}  ({total:.1f}s)")
    except subprocess.CalledProcessError as e:
        err = e.stderr if isinstance(e.stderr, str) else (e.stderr or b"").decode(errors="replace")
        print(err[-3000:])
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
