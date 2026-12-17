"""Ask the AI for a different style for an already-tagged project (text only, no footage).

The model sees its own clip descriptions and shot list, not the video, so this costs a
fraction of a cent. It picks a new style (not one in --exclude) and writes captions that
fit that style, which are stored under texts.by_style.<style>.

    python3 restyle.py projects/ai_gemini.json --exclude soft_bright
"""
import argparse, json, sys
from pathlib import Path

from brain import call, library_summary, parse_json

PROMPT = """You are the editor's assistant for a tattoo artist in Myanmar. A short vertical Reel was
already made from this session with template "{template}" and style(s) {exclude}.
Now pick a DIFFERENT style from the list that would also work for this tattoo and gives a
clearly different feel, and write new captions in that style's voice.

ARTIST'S NOTE: {note}
CLIPS: {clips}
TAGGED SHOTS: {shots}
PREVIOUS CAPTIONS: {texts}

{library}

Caption rules: very short, casual Burmese (English words like "tattoo", "fine line",
"booking" are fine), at most 2 lines each, at most ~18 characters per line, no emoji, no
arrows or special symbols. hook must make people want to keep watching (a question or a
tease), label says what the tattoo is, cta asks them to book.

Reply with JSON only:
{{"style": "<id, not one of {exclude}>", "why": "<one sentence>",
  "texts": {{"hook": ["..."], "label": ["..."], "cta": ["..."]}}}}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--note", default="")
    ap.add_argument("--model")
    args = ap.parse_args()

    path = Path(args.project)
    proj = json.loads(path.read_text())
    ai = proj.get("ai", {})
    exclude = sorted(set(args.exclude) | {ai.get("style")} - {None})
    shots = [{k: s[k] for k in ("role", "clip", "in", "out", "quality", "why") if k in s}
             for s in proj["shots"]]
    texts = {k: v for k, v in proj.get("texts", {}).items() if k != "by_style"}
    prompt = PROMPT.format(template=ai.get("template"), exclude=exclude,
                           note=args.note or "(none)",
                           clips=json.dumps(ai.get("clips", {}), ensure_ascii=False),
                           shots=json.dumps(shots, ensure_ascii=False),
                           texts=json.dumps(texts, ensure_ascii=False),
                           library=library_summary())
    model = args.model or ai.get("model", "google/gemini-3.7-flash")
    resp = call(model, [{"type": "text", "text": prompt}], max_tokens=2000)
    result = parse_json(resp["choices"][0]["message"]["content"])
    style = result["style"]
    if style in exclude:
        sys.exit(f"model picked an excluded style: {style}")

    proj.setdefault("texts", {}).setdefault("by_style", {})[style] = result["texts"]
    ai.setdefault("restyles", []).append({
        "style": style, "why": result.get("why"),
        "cost": resp.get("usage", {}).get("cost"), "seconds": resp["_seconds"]})
    path.write_text(json.dumps(proj, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"style": style, "why": result.get("why"), "texts": result["texts"],
                      "cost": resp.get("usage", {}).get("cost")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
