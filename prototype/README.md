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
