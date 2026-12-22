"""Find tempo, beat grid and the drop of every track in assets/music/<mood>/*.mp3.

    python3 analyze_music.py        # writes library/music.json

Plain signal maths (numpy), no model:
  * onset strength = positive spectral flux of a short-time FFT
  * tempo = strongest autocorrelation lag of the onset curve, 80-165 BPM preferred
  * beat phase = the offset whose beat grid collects the most onset energy
  * drop = the bar line where the energy of the next 4 bars rises most over the last 4
"""
import json
import subprocess
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MUSIC = HERE / "assets" / "music"
OUT = HERE / "library" / "music.json"
SR, HOP, NFFT = 22050, 512, 2048


def load(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


def analyze(path):
    x = load(path)
    n = 1 + (len(x) - NFFT) // HOP
    idx = np.arange(NFFT)[None, :] + HOP * np.arange(n)[:, None]
    spec = np.abs(np.fft.rfft(x[idx] * np.hanning(NFFT), axis=1))
    logs = np.log1p(spec * 10)
    flux = np.maximum(np.diff(logs, axis=0), 0).sum(1)
    flux = np.concatenate([[0], flux])
    flux = flux - np.convolve(flux, np.ones(16) / 16, "same")
    onset = np.maximum(flux, 0)
    fps = SR / HOP

    # Tempo: autocorrelation of the onset curve, weighted towards 80-165 BPM.
    ac = np.correlate(onset, onset, "full")[len(onset) - 1:]
    best, bpm = -1, 120.0
    for b in np.arange(70, 180, 0.5):
        lag = fps * 60 / b
        i0 = int(lag)
        v = ac[i0] * (1 - (lag - i0)) + ac[i0 + 1] * (lag - i0)
        w = 1.0 if 80 <= b <= 165 else 0.6
        if v * w > best:
            best, bpm = v * w, b
    period = fps * 60 / bpm

    # Beat phase.
    phases = np.arange(0, period, 0.5)
    score = [onset[np.round(np.arange(p, len(onset) - 1, period)).astype(int)].sum() for p in phases]
    first = phases[int(np.argmax(score))] / fps

    # Energy per beat, then the bar where the next 4 bars rise most over the previous 4.
    rms = np.sqrt(np.convolve(x ** 2, np.ones(HOP) / HOP, "same")[::HOP])
    beat_s = 60 / bpm
    beats = np.arange(first, len(x) / SR - beat_s, beat_s)
    e = np.array([rms[int(b * fps):int((b + beat_s) * fps)].mean() for b in beats])
    dur = len(x) / SR
    drop, gain = None, 0.0
    for k in range(16, len(beats) - 16, 4):
        if beats[k] > dur * 0.75:
            break
        g = e[k:k + 16].mean() / max(e[k - 16:k].mean(), 1e-6)
        if g > gain:
            drop, gain = beats[k], g
    return {"bpm": round(float(bpm), 2), "first_beat": round(float(first), 3),
            "drop": round(float(drop), 3) if drop is not None and gain > 1.25 else None,
            "drop_gain": round(float(gain), 2), "duration": round(dur, 2)}


def main():
    tracks = []
    for f in sorted(MUSIC.glob("*/*.mp3")):
        a = analyze(f)
        tracks.append({"file": str(f.relative_to(HERE / "assets")), "mood": f.parent.name, **a})
        print(f"{f.parent.name:<10} {f.name:<18} {a['bpm']:>6} BPM  drop {a['drop']}  (x{a['drop_gain']})  {a['duration']}s")
    OUT.write_text(json.dumps(tracks, indent=1) + "\n")
    print(f"{len(tracks)} tracks -> {OUT}")


if __name__ == "__main__":
    main()
