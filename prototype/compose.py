"""Compose an edit plan from a template + a style + a project's shots.

    template  (library/templates/*.json)  the story: ordered slots measured in beats
    style     (library/styles/*.json)     the look: tempo, speeds, grades, music, text
    project   (projects/*.json)           the footage: shots the AI tagged in the clips
                                          (role, in/out, subject position), plus copy

Any template works with any style. Slots are measured in beats, so the same template
is longer in a slow style and snappier in a fast one, and every cut lands on the beat.

    python3 compose.py --list
    python3 compose.py --project projects/demo_session.json --check
    python3 compose.py --project projects/demo_session.json -t process_reveal -s vintage \\
        --render out/process_reveal__vintage.mp4
"""
import argparse
import json
import random
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE / "library"

ZOOMS = {
    "none": [1.0, 1.0],
    "push": [1.0, 1.08],
    "pull": [1.12, 1.0],
    "punch": [1.18, 1.0],
    "tight": [1.9, 2.1],
}

DEFAULT_TEXT = {
    "before": ["BEFORE"], "after": ["AFTER"], "fresh": ["FRESH"], "healed": ["HEALED"],
    "design": ["DESIGN"], "skin": ["ON SKIN"],
    "fresh_tag": ["FRESH"], "healed_tag": ["HEALED"], "design_tag": ["DESIGN"],
}

# Labels on a top/bottom split sit near the top of each half, inside the safe zone.
SPLIT_Y = (300, 1060)

SHOT_HINTS_MY = {
    "reveal": "ပြီးသွားတဲ့ tattoo ကို သုတ်ပြီး ဖြည်းဖြည်း pan (wipe-down)",
    "stencil": "Stencil ကပ်ထားတာ",
    "process": "ဆွဲနေတာ (အရှည်ကြီး ရိုက်ထားလို့ရ)",
    "before": "Cover-up မလုပ်ခင် tattoo အဟောင်း",
    "healed": "အနာကျက်ပြီး ပုံ/clip (သဘာဝအလင်း၊ ထောင့်တူ)",
    "design": "ပုံကြမ်း / iPad design (ပုံ သို့ clip)",
    "flash_sheet": "Flash sheet တစ်ခုလုံး",
    "flash_detail": "Flash design တစ်ခုချင်း close-up",
    "reaction": "Client မှန်ထဲ ပထမဆုံး ကြည့်တဲ့ reaction (ခွင့်ပြုချက်နဲ့)",
}


def load(kind, name):
    return json.loads((LIB / kind / f"{name}.json").read_text())


def names(kind):
    return sorted(p.stem for p in (LIB / kind).glob("*.json"))


class MissingShots(Exception):
    def __init__(self, roles):
        self.roles = roles
        super().__init__(", ".join(roles))


def slot_roles(slot):
    """Footage roles a slot needs (asset and card slots need none from the project)."""
    if "split" in slot:
        return slot["split"]
    if "grid" in slot:
        return [slot["grid"]]
    return [slot["shot"]] if "shot" in slot else []


def needed_shots(template):
    req, opt = [], []
    for slot in template["slots"]:
        roles = slot_roles(slot)
        for r in roles:
            (opt if slot.get("optional") else req).append(r)
    return sorted(set(req)), sorted(set(opt) - set(req))


def is_still(shot):
    return shot["clip"].lower().endswith((".jpg", ".jpeg", ".png", ".webp"))


MOODS = {  # which real tracks (assets/music/<mood>) suit each style
    "ink_drop": ["trap", "dark"], "neon_night": ["house", "synthwave"],
    "cinematic": ["cinematic"], "dark_edgy": ["trap", "dark"], "energetic": ["house", "hiphop"],
    "soft_bright": ["chill", "lofi"], "vintage": ["lofi", "jazz"], "noir": ["jazz", "cinematic", "dark"],
    "vhs": ["hiphop", "lofi"], "luxury_gold": ["rnb", "chill"], "minimal_white": ["lofi", "chill"],
    "horror_red": ["dark", "trap"], "synthwave": ["synthwave"], "polaroid": ["lofi", "chill"],
}


def pick_track(style, music, rng):
    """A real track for the style, or None for the built-in generated music.
    music: "auto" (a track of the style's moods), "code" (generated), or a file under
    assets/ (e.g. music/trap/mixkit-400.mp3)."""
    lib = HERE / "library" / "music.json"
    if music == "code" or not lib.exists():
        return None
    tracks = [t for t in json.loads(lib.read_text()) if (HERE / "assets" / t["file"]).exists()]
    if music != "auto":
        return next((t for t in tracks if t["file"] == music), None)
    moods = style["music"].get("moods") or MOODS.get(style["id"], [])
    pool = [t for t in tracks if t["mood"] in moods]
    with_drop = [t for t in pool if t.get("drop")]
    return rng.choice(with_drop or pool) if pool else None


def fold_bpm(bpm, target):
    """The track's tempo at the octave closest to the style's (cuts are per beat)."""
    while bpm > target * 1.4:
        bpm /= 2
    while bpm < target / 1.4:
        bpm *= 2
    return bpm


class Composer:
    def __init__(self, template, style, project, music="auto", seed=None):
        self.t, self.s, self.p = template, style, project
        self.track = pick_track(style, music, random.Random(seed))
        bpm = style["music"]["bpm"]
        if self.track:
            bpm = fold_bpm(self.track["bpm"], bpm)
        self.beat = 60 / bpm
        self.shots = {}
        for shot in project["shots"]:
            self.shots.setdefault(shot["role"], []).append(shot)
        self.cursor = {}

    # -- footage -------------------------------------------------------------

    def take(self, shot, dur, speed, slot, sequential=False):
        """One segment of `dur` seconds from `shot` at `speed`."""
        base = {"clip": shot["clip"], "cx": shot.get("cx", 0.5), "cy": shot.get("cy", 0.5)}
        if is_still(shot):
            return {**base, "duration": dur}
        if slot.get("freeze"):
            return {**base, "freeze_at": shot.get("best_frame", shot["out"] - 0.1), "duration": dur}
        a, b = shot["in"], shot["out"]
        span = dur * speed
        if span > b - a:  # not enough footage: slow it down to fit
            span = b - a
            speed = span / dur
        start = a
        if sequential:
            key = id(shot)
            start = self.cursor.get(key, a)
            if start + span > b:
                start = a
            self.cursor[key] = start + span
        return {**base, "in": round(start, 3), "out": round(start + span, 3),
                "speed": round(speed, 4)}

    def track_offset(self, total, drop_at):
        """Where in the track the video starts: the track's drop lands on the video's drop
        (the reveal) when the track allows it, otherwise start on a bar line, as early in
        the song's energetic part as fits."""
        t = self.track
        beat = 60 / t["bpm"]
        bar = 4 * beat
        room = t["duration"] - total - 1.0
        if t.get("drop") and drop_at is not None:
            o = t["drop"] - drop_at
            if 0 <= o <= room:
                return round(o, 3)
        # No alignment possible: start at the drop (energetic) or at the first bar.
        start = t["drop"] if t.get("drop") and t["drop"] <= room else t["first_beat"]
        while start > room and start - bar >= 0:
            start -= bar
        return round(max(0.0, start), 3)

    def grade(self, look):
        """The style's grade for a look; looks a style doesn't define fall back
        (outro -> accent, asset/card -> default) so any template fits any style."""
        g = self.s["grades"]
        for k in (look, {"outro": "accent", "card": "default", "asset": "default"}.get(look), "default"):
            if k and k in g:
                return g[k]
        return next(iter(g.values()))

    def speed(self, name):
        sp = self.s["speeds"]
        if name in sp:
            return sp[name]
        if name == "fastest":
            return sp.get("fast", 2.0) * 1.5
        return 1.0

    def transition(self, name):
        """A template's transition in this style. Styles without it (e.g. ink_burst in a
        style with no ink mattes) get the nearest one they do have, so every template
        works with every style."""
        trs = self.s.get("transitions", {})
        if name in trs:
            return trs[name]
        for alt in {"ink_burst": ["zoom", "whip", "dip"], "ink_bloom": ["zoom", "dip", "whip"],
                    "whip": ["zoom", "dip"], "zoom": ["whip", "dip"], "dip": ["zoom", "whip"]}.get(name, []):
            if alt in trs:
                return trs[alt]
        return next(iter(trs.values()), {"type": "fade", "duration": 0.3})

    def finish(self, seg, slot, shot, first_cut, cut_index=0):
        look = slot.get("look", "default")
        tr = slot.get("transition_in")
        if tr and first_cut:
            seg["transition_in"] = self.transition(tr)
        seg["role"] = slot["role"]
        seg["grade"] = self.grade(look)
        grain = self.s.get("grain", {}).get(look, 0)
        if grain:
            seg["grain"] = grain
        z = ZOOMS[slot.get("zoom", "none")]
        k = shot.get("zoom", 1.0) if shot else 1.0
        seg["zoom"] = [round(z[0] * k, 3), round(z[1] * k, 3)]
        if slot.get("zoom") == "tight" and shot and "hook_cx" in shot:
            seg["cx"], seg["cy"] = shot["hook_cx"], shot.get("hook_cy", seg["cy"])
        glitch = self.s.get("glitch")
        if glitch:
            if slot.get("drop") and first_cut:
                seg["glitch"] = glitch["drop"]
            elif cut_index % 2 == 0 and slot["role"] != "outro":
                seg["glitch"] = glitch["cuts"]
        if slot.get("drop") and first_cut and self.s.get("flash_on_drop"):
            seg["flash"] = self.s.get("flash_color", True)
        return seg

    def slot_segments(self, slot):
        dur = slot["beats"] * self.beat
        speed = self.speed(slot.get("speed", "real"))

        if "split" in slot:
            halves = []
            for role in slot["split"]:
                shot = self.shots[role][0]
                part = self.take(shot, dur, self.s["speeds"]["slow"], {"freeze": False})
                halves.append(part)
            seg = {"split": halves, "duration": dur}
            return [self.finish(seg, slot, None, True)]

        if slot.get("growth"):
            # Fake time-lapse built from the shot's best (finished) frame.
            shot = self.shots[slot["shot"]][0]
            seg = self.take(shot, dur, 1.0, {"freeze": True})
            g = self.p.get("growth", {})
            seg["growth"] = {"hours": g.get("hours", slot.get("hours", 3)), "box": g.get("box")}
            return [self.finish(seg, slot, shot, True)]

        if "grid" in slot:
            # 2x2 wall of finished pieces; cell k appears `stagger_beats` beats after k-1.
            cells = [self.take(sh, dur, self.s["speeds"]["slow"], {"freeze": False})
                     for sh in self.shots[slot["grid"]][:4]]
            seg = {"grid": cells, "duration": dur,
                   "stagger": round(slot.get("stagger_beats", 1) * self.beat, 3)}
            return [self.finish(seg, slot, None, True)]

        if "card" in slot:
            seg = {"color": slot["card"], "duration": dur}
            return [self.finish(seg, slot, None, True)]

        if "asset" in slot:
            # Stock footage that belongs to the style (e.g. ink in water), not the project.
            # A style without it borrows it (and its grade) from a style that has it.
            name = slot["asset"]
            lender = self.s if name in self.s.get("assets", {}) else next(
                (load("styles", n) for n in names("styles")
                 if name in load("styles", n).get("assets", {})), None)
            if lender is None:
                return []
            shot = lender["assets"][name]
            seg = self.finish(self.take(shot, dur, speed, slot), slot, shot, True)
            if lender is not self.s and "asset" not in self.s["grades"]:
                seg["grade"] = lender["grades"].get("asset", seg["grade"])
            return [seg]
        else:
            # "pool" lets a montage also use other roles' footage (e.g. stencil + process).
            pool = [sh for r in slot.get("pool", [slot["shot"]]) for sh in self.shots.get(r, [])]
        if not slot.get("montage"):
            shot = pool[0]
            return [self.finish(self.take(shot, dur, speed, slot), slot, shot, True)]

        cut = self.s["cut_beats"] * self.beat
        n = max(1, round(dur / cut))
        ramp = self.s.get("ramp") if slot.get("ramp") else None
        if ramp:
            s1, s2, frac = ramp
            speed = 1 / (frac / s1 + (1 - frac) / s2)   # average speed of the ramp
        segs = []
        for i in range(n):
            d = cut if i < n - 1 else dur - cut * (n - 1)
            shot = pool[i % len(pool)]
            seg = self.take(shot, d, speed, slot, sequential=True)
            if ramp and seg.get("speed", 0) >= speed * 0.99:
                seg["ramp"] = ramp
            segs.append(self.finish(seg, slot, shot, i == 0, i))
        return segs

    # -- text ----------------------------------------------------------------

    def lines(self, key):
        texts = self.p.get("texts", {})
        override = texts.get("by_style", {}).get(self.s["id"], {})
        lines = override.get(key) or texts.get(key) or DEFAULT_TEXT.get(key)
        if not lines:
            return None
        if self.s.get("uppercase"):
            lines = [ln.upper() if ln.isascii() else ln for ln in lines]
        return lines

    def text_spec(self, key, start, end, y=None):
        lines = self.lines(key)
        if not lines:
            return None
        spec = dict(self.s["text"].get(key) or self.s["text"]["tag"])
        if y is not None:
            spec["y"] = y
        return {**spec, "start": round(start, 3), "end": round(end, 3), "lines": lines}

    # -- plan ----------------------------------------------------------------

    def compose(self):
        missing = [r for r in needed_shots(self.t)[0] if r not in self.shots]
        if missing:
            raise MissingShots(missing)

        trans = self.s.get("transition")
        d = trans["duration"] if trans else 0.0
        segments, slot_first = [], []
        for slot in self.t["slots"]:
            roles = slot_roles(slot)
            if any(r not in self.shots for r in roles):
                continue  # optional slot without footage
            slot_first.append((slot, len(segments)))
            segments.extend(self.slot_segments(slot))

        # Timeline: a transition into segment i overlaps the cut by its duration
        # (the style's crossfade on every cut, or a slot's own transition_in).
        over = [0.0] + [(sg.get("transition_in") or trans or {}).get("duration", 0.0)
                        for sg in segments[1:]]
        # Same rule as render.join_segments: a transition never takes more than half a shot.
        fps = 30
        for i in range(1, len(segments)):
            lim = min(round(seg_len(segments[i - 1]) * fps) // 2, round(seg_len(segments[i]) * fps) // 2)
            over[i] = min(round(over[i] * fps), lim) / fps
        starts, t = [], 0.0
        for i, seg in enumerate(segments):
            t -= over[i]
            starts.append(t)
            t += seg_len(seg)
        total = t

        texts, drop_at = [], None
        for k, (slot, idx) in enumerate(slot_first):
            a = starts[idx] + over[idx] / 2 + (0.1 if idx else 0)
            if k + 1 < len(slot_first):
                nxt = slot_first[k + 1][1]
                b = starts[nxt] + over[nxt] / 2
            else:
                b = total
            if slot.get("drop") and drop_at is None:
                drop_at = starts[idx] + over[idx] / 2
            if slot.get("words"):
                # Kinetic captions: one line per beat-group, hard cuts, slammed in.
                lines = self.lines(slot["words"]) or []
                spec0 = self.s["text"].get(slot["words"]) or self.s["text"]["tag"]
                if lines:
                    a0 = starts[idx] + over[idx]
                    step = (b - a0) / len(lines)
                    for j, ln in enumerate(lines):
                        texts.append({**spec0, "lines": [ln], "start": round(a0 + j * step, 3),
                                      "end": round(a0 + (j + 1) * step - 0.02, 3)})
                continue
            if slot.get("text"):
                spec = self.text_spec(slot["text"], a, b - 0.05)
                if spec:
                    texts.append(spec)
            for key, y in zip(slot.get("split_text", []), SPLIT_Y):
                spec = self.text_spec(key, a, b - 0.05, y=y)
                if spec:
                    texts.append(spec)

        plan = {
            "template": self.t["id"], "style": self.s["id"],
            "title": f"{self.t['name']} × {self.s['name']}",
            "output": {"width": 1080, "height": 1920, "fps": 30},
            "music": {**self.s["music"], "drop_at": round(drop_at, 3) if drop_at else None},
            "segments": segments, "texts": texts,
        }
        if self.track:
            plan["music"]["track"] = self.track["file"]
            plan["music"]["offset"] = self.track_offset(total, drop_at)
        if trans:
            plan["transition"] = trans
        if self.s.get("fade_out"):
            plan["fade_out"] = self.s["fade_out"]
        # Styles can carry their own grades (ffmpeg filters) and a whole-frame finish
        # (letterbox, scanlines, a photo frame), drawn under the captions.
        if self.s.get("grade_defs"):
            plan["grade_defs"] = self.s["grade_defs"]
        if self.s.get("post"):
            plan["post"] = self.s["post"]
        plan["duration"] = round(total, 2)
        return plan


def seg_len(seg):
    if "duration" in seg:
        return seg["duration"]
    return (seg["out"] - seg["in"]) / seg["speed"]


def compose(template_id, style_id, project, music="auto", seed=None):
    return Composer(load("templates", template_id), load("styles", style_id), project,
                    music, seed).compose()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--project")
    ap.add_argument("-t", "--template")
    ap.add_argument("-s", "--style")
    ap.add_argument("--list", action="store_true", help="list templates and styles")
    ap.add_argument("--check", action="store_true",
                    help="which templates this project's footage can make, and what's missing")
    ap.add_argument("--plan-out", help="write the composed plan here")
    ap.add_argument("--music", default="auto",
                    help="auto = a real track that suits the style (default); code = generated "
                         "beat; or a file under assets/, e.g. music/trap/mixkit-400.mp3")
    ap.add_argument("--seed", type=int, help="fixes the track choice")
    ap.add_argument("--render", help="render the composed plan to this mp4")
    args = ap.parse_args()

    if args.list:
        print("TEMPLATES")
        for n in names("templates"):
            t = load("templates", n)
            req, opt = needed_shots(t)
            print(f"  {n:<22} {t['name_my']}  | shots: {', '.join(req)}"
                  + (f" (+optional {', '.join(opt)})" if opt else ""))
        print("STYLES")
        for n in names("styles"):
            s = load("styles", n)
            print(f"  {n:<22} {s['name_my']}  | {s['music'].get('style', 'house')} {s['music']['bpm']} BPM")
        return

    project = json.loads(Path(args.project).read_text())

    if args.check:
        have = {s["role"] for s in project["shots"]}
        for n in names("templates"):
            t = load("templates", n)
            req, _ = needed_shots(t)
            miss = [r for r in req if r not in have]
            if not miss:
                print(f"  OK       {n}")
            else:
                print(f"  MISSING  {n}: " + "; ".join(f"{r} = {SHOT_HINTS_MY.get(r, r)}" for r in miss))
        return

    try:
        plan = compose(args.template, args.style, project, args.music, args.seed)
    except MissingShots as e:
        print(f"Can't make '{args.template}' yet. Missing shots:", file=sys.stderr)
        for r in e.roles:
            print(f"  - {r}: {SHOT_HINTS_MY.get(r, r)}", file=sys.stderr)
        sys.exit(2)

    out = Path(args.plan_out or HERE / "out" / f"{args.template}__{args.style}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
    print(f"plan: {out}  ({plan['duration']}s, {len(plan['segments'])} segments)")

    if args.render:
        clips = project.get("clips_dir", "assets/clips")
        subprocess.run([sys.executable, str(HERE / "render.py"), str(out),
                        "--clips", str((HERE / clips).resolve()), "--out", args.render], check=True)


if __name__ == "__main__":
    main()
