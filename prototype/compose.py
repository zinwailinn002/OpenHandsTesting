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


def needed_shots(template):
    req, opt = [], []
    for slot in template["slots"]:
        roles = slot.get("split") or [slot["shot"]]
        for r in roles:
            (opt if slot.get("optional") else req).append(r)
    return sorted(set(req)), sorted(set(opt) - set(req))


def is_still(shot):
    return shot["clip"].lower().endswith((".jpg", ".jpeg", ".png", ".webp"))


class Composer:
    def __init__(self, template, style, project):
        self.t, self.s, self.p = template, style, project
        self.beat = 60 / style["music"]["bpm"]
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

    def finish(self, seg, slot, shot, first_cut, cut_index=0):
        look = slot.get("look", "default")
        seg["role"] = slot["role"]
        seg["grade"] = self.s["grades"][look]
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
            seg["flash"] = True
        return seg

    def slot_segments(self, slot):
        dur = slot["beats"] * self.beat
        speed = self.s["speeds"].get(slot.get("speed", "real"), 1.0)

        if "split" in slot:
            halves = []
            for role in slot["split"]:
                shot = self.shots[role][0]
                part = self.take(shot, dur, self.s["speeds"]["slow"], {"freeze": False})
                halves.append(part)
            seg = {"split": halves, "duration": dur}
            return [self.finish(seg, slot, None, True)]

        pool = self.shots[slot["shot"]]
        if not slot.get("montage"):
            shot = pool[0]
            return [self.finish(self.take(shot, dur, speed, slot), slot, shot, True)]

        cut = self.s["cut_beats"] * self.beat
        n = max(1, round(dur / cut))
        segs = []
        for i in range(n):
            d = cut if i < n - 1 else dur - cut * (n - 1)
            shot = pool[i % len(pool)]
            segs.append(self.finish(self.take(shot, d, speed, slot, sequential=True),
                                    slot, shot, i == 0, i))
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
            roles = slot.get("split") or [slot["shot"]]
            if any(r not in self.shots for r in roles):
                continue  # optional slot without footage
            slot_first.append((slot, len(segments)))
            segments.extend(self.slot_segments(slot))

        # Timeline, accounting for crossfades (each one overlaps the cut by d).
        starts, t = [], 0.0
        for i, seg in enumerate(segments):
            starts.append(t if i == 0 else t - d * i)
            t += seg_len(seg)
        total = t - d * (len(segments) - 1)

        texts, drop_at = [], None
        for k, (slot, idx) in enumerate(slot_first):
            a = starts[idx] + (d / 2 if idx else 0) + 0.1
            b = starts[slot_first[k + 1][1]] + d / 2 if k + 1 < len(slot_first) else total
            if slot.get("drop") and drop_at is None:
                drop_at = starts[idx]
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
        if trans:
            plan["transition"] = trans
        if self.s.get("fade_out"):
            plan["fade_out"] = self.s["fade_out"]
        plan["duration"] = round(total, 2)
        return plan


def seg_len(seg):
    if "duration" in seg:
        return seg["duration"]
    return (seg["out"] - seg["in"]) / seg["speed"]


def compose(template_id, style_id, project):
    return Composer(load("templates", template_id), load("styles", style_id), project).compose()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--project")
    ap.add_argument("-t", "--template")
    ap.add_argument("-s", "--style")
    ap.add_argument("--list", action="store_true", help="list templates and styles")
    ap.add_argument("--check", action="store_true",
                    help="which templates this project's footage can make, and what's missing")
    ap.add_argument("--plan-out", help="write the composed plan here")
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
            print(f"  {n:<22} {s['name_my']}  | {s['music']['style']} {s['music']['bpm']} BPM")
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
        plan = compose(args.template, args.style, project)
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
