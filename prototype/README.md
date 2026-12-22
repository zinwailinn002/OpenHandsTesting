# Prototype: AI edit plan → rendered tattoo video

An edit plan (JSON) is what the AI agent produces: which clip fills which role
(hook, stencil, process, wipe/reveal, CTA), in/out points, speed, crop centre, zoom, and
on-screen text. `render.py` executes the plan with FFmpeg. It doesn't care which template is used.

```bash
./fetch_assets.sh                     # fonts + sample clips -> assets/
python3 render.py plans/demo_process_reveal.json --out out/demo_process_reveal.mp4
```

Requires: ffmpeg, Python 3 with Pillow (built with libraqm, needed for Burmese text) and numpy.

## What's here
- `plans/demo_process_reveal.json`: the T1 "Process Reveal" template filled in for the demo clips
- `render.py`: renders the segments (9:16 crop, speed, zoom, grade, flash), the text overlays
  (drawn with Pillow + RAQM so Burmese shapes correctly), and the final mix
- `music.py`: generates a royalty-free, beat-synced track whose arrangement follows the edit
  (riser into the reveal, impact on the reveal, half-time outro)

## Demo assets
- Clips: 4 clips of one fine-line session from [Coverr](https://coverr.co) (free license, no
  attribution required). These are real footage, not Coverr's AI-generated clips.
- Font: Noto Sans Myanmar (SIL Open Font License), from Google Fonts.

## Template × style library
Templates (story structure) and styles (look, pacing, music) live in `library/` and combine freely:
7 templates × 5 styles. `compose.py` turns a template + style + project (the shots tagged in the
footage) into an edit plan for `render.py`. See `docs/template-library.md`.

```bash
python3 compose.py --list
python3 compose.py --project projects/demo_session.json --check
python3 compose.py --project projects/demo_session.json -t process_reveal -s vintage --render out/x.mp4
```

## AI brain (OpenRouter)

```
python3 brain.py assets/clips --note "Fine line floral, back piece, fresh" --grid 2x2 --out projects/ai.json
python3 score.py projects/demo_session.json projects/ai_gemini.json      # compare with hand tags
python3 compose.py --project projects/ai_gemini.json -t process_reveal -s soft_bright --render out/ai.mp4
```

`brain.py` sends 1-fps frames (clip time burned in) to a vision model, which tags shots,
picks a template + style and writes the three captions. `--model` takes any OpenRouter
model id; `--media video` sends clips instead of frames (OpenRouter needs >= $1 balance on
the key for video). The key comes from `OPENROUTER_API_KEY` (in a Claude cloud session the
proxy injects it).

### Two-pass mode (`--grid 2x2`, recommended)

1. **Pass 1** sends 4 frames per image (contact sheets): shot roles, in/out, template,
   style, captions. Images are billed per image, so this is ~4x cheaper than single frames.
2. **Pass 2** sends one full frame per shot (+ the reveal frames). The model only *detects*
   things (tattoo centre, boxes around phones/cups/clutter, boxes around gloves/hands);
   **code decides**: `clean_crop()` picks the smallest zoom (max 1.5) that keeps clutter out
   of the 9:16 window, drops process shots that can't be cropped clean, and picks the freeze
   frame with no hands in the visible window. `--refine-only PROJECT` re-runs only pass 2.

Gemini 3.7 Flash on the demo footage, scored with `score.py` against `demo_session.json`
(one session only, and runs vary, so treat these as rough):

| run | images | shots found | roles right | position error | cost (new footage) |
|---|---|---|---|---|---|
| v1: 1 frame/image | 88 | 6/8 | 6/8 | 0.097 | $0.085 |
| v2: better prompt | 88 | 8/8 | 7/8 | 0.076 | $0.092 |
| grid 2x2, reasoning low | 22 | 4/8 | 3/8 | 0.359 | $0.024 |
| grid 2x2, one pass | 22 | 7/8 | 6/8 | 0.323 | $0.030 |
| **grid 2x2 + pass 2** | 22+11 | 7/8* | 7/8* | **0.068** | **~$0.044** |

\* one run; a second run found 6/8 and tagged the chair clip as "reaction". The cluttered
4729 clip is dropped on purpose by pass 2. Turning reasoning off loses shots; keep it on.
