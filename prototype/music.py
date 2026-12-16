"""Tiny procedural music generator, so the demo has a royalty-free, beat-synced track.

The arrangement follows the edit: a quiet intro under the hook, the beat building
through the stencil shot, the full groove under the sped-up process, a riser into
the reveal, an impact on the reveal, then a half-time outro that fades out.
"""
import wave

import numpy as np

SR = 44100


def _t(dur):
    return np.arange(int(dur * SR)) / SR


def _env(dur, decay):
    return np.exp(-_t(dur) / decay)


def _lowpass(x, width):
    if width <= 1:
        return x
    k = np.ones(width) / width
    return np.convolve(x, k, mode="same")


def kick():
    t = _t(0.45)
    freq = 45 + 85 * np.exp(-t / 0.04)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    return np.sin(phase) * _env(0.45, 0.12) * 1.0


def clap(rng):
    n = rng.standard_normal(int(0.2 * SR))
    n = np.diff(n, prepend=0)  # brighten
    n = _lowpass(n, 3)
    return n * _env(0.2, 0.05) * 0.35


def hat(rng, open_=False):
    d = 0.12 if open_ else 0.05
    n = np.diff(rng.standard_normal(int(d * SR)), prepend=0)
    n = np.diff(n, prepend=0)
    return n * _env(d, d / 3) * 0.08


def saw(freq, dur, harmonics=8):
    t = _t(dur)
    out = np.zeros_like(t)
    for h in range(1, harmonics + 1):
        out += np.sin(2 * np.pi * freq * h * t) / h
    return out


def pad_chord(freqs, dur):
    t = _t(dur)
    out = np.zeros_like(t)
    for f in freqs:
        for det in (-0.6, 0.6):
            out += np.sin(2 * np.pi * (f + det) * t)
    att = np.minimum(1, t / 0.3)
    rel = np.minimum(1, (dur - t) / 0.3)
    return out * att * rel / (len(freqs) * 2)


def whoosh(rng, dur=0.5):
    t = _t(dur)
    n = rng.standard_normal(len(t))
    n = _lowpass(n, 6)
    env = np.sin(np.pi * t / dur) ** 2
    return n * env * 0.25


def riser(rng, dur):
    t = _t(dur)
    n = np.diff(rng.standard_normal(len(t)), prepend=0)
    sweep = np.sin(2 * np.pi * np.cumsum(220 + 1400 * (t / dur) ** 2) / SR)
    env = (t / dur) ** 2
    return (n * 0.18 + sweep * 0.12) * env


def impact(rng):
    t = _t(1.6)
    boom = np.sin(2 * np.pi * (38 + 30 * np.exp(-t / 0.1)) * t) * np.exp(-t / 0.5)
    crash = np.diff(rng.standard_normal(len(t)), prepend=0) * np.exp(-t / 0.6) * 0.15
    return boom * 0.9 + crash


def add(buf, sig, at):
    i = int(at * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(sig))
    buf[i:j] += sig[: j - i]


def render(path, duration, bpm=120, drop_at=None, whooshes=(), seed=7):
    rng = np.random.default_rng(seed)
    beat = 60 / bpm
    bar = beat * 4
    drums = np.zeros(int(duration * SR) + SR)
    bass = np.zeros_like(drums)
    pads = np.zeros_like(drums)
    fx = np.zeros_like(drums)
    sidechain = np.ones_like(drums)

    drop_at = drop_at if drop_at is not None else duration * 0.6
    intro_end, build_end = beat * 4, beat * 9

    # Am - F - C - G
    roots = [55.0, 43.65, 65.41, 49.0]
    chords = [
        [220.0, 261.63, 329.63],
        [174.61, 220.0, 261.63],
        [196.0, 261.63, 329.63],
        [196.0, 246.94, 293.66],
    ]

    n_beats = int(duration / beat) + 1
    for b in range(n_beats):
        at = b * beat
        pos = b % 4
        half_time = at >= drop_at
        full = build_end <= at < drop_at
        if at >= intro_end and (not half_time or pos == 0):
            add(drums, kick(), at)
            sc = 1 - 0.7 * _env(0.25, 0.08)
            i = int(at * SR)
            sidechain[i : i + len(sc)] = np.minimum(sidechain[i : i + len(sc)], sc)
        if (full and pos in (1, 3)) or (half_time and pos == 2):
            add(drums, clap(rng), at)
        # hats: 8ths in intro/build, 16ths in full groove
        steps = 4 if full else 2
        for s in range(steps):
            add(drums, hat(rng, open_=(full and s == 2)), at + s * beat / steps)

    n_bars = int(duration / bar) + 1
    for k in range(n_bars):
        at = k * bar
        idx = k % 4
        add(pads, pad_chord(chords[idx], bar), at)
        if at + bar > intro_end:
            for b in range(4):
                if at + b * beat >= intro_end:
                    note = saw(roots[idx], beat * 0.9, 6) * _env(beat * 0.9, 0.35)
                    add(bass, note, at + b * beat)

    for w in whooshes:
        add(fx, whoosh(rng), max(0, w - 0.3))
    add(fx, riser(rng, bar / 2), drop_at - bar / 2)
    add(fx, impact(rng), drop_at)

    bass = _lowpass(bass, 18) * 0.35 * sidechain
    pads = pads * 0.22 * (0.5 + 0.5 * sidechain)
    mix = drums + bass + pads + fx
    mix = mix[: int(duration * SR)]

    # fade out over the last 1.5s
    fade = int(1.5 * SR)
    mix[-fade:] *= np.linspace(1, 0, fade)
    mix /= np.max(np.abs(mix)) + 1e-9
    mix *= 0.89  # about -1 dBFS

    # light stereo widening: delay the pad on one side
    left = mix
    right = np.roll(mix, int(0.012 * SR)) * 0.6 + mix * 0.4
    stereo = np.stack([left, right], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def pluck(freq, dur=1.2):
    """Soft, piano-ish pluck: a few decaying harmonics."""
    t = _t(dur)
    out = (np.sin(2 * np.pi * freq * t)
           + 0.35 * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-t / 0.15)
           + 0.15 * np.sin(2 * np.pi * 3 * freq * t) * np.exp(-t / 0.08))
    att = np.minimum(1, t / 0.005)
    return out * att * np.exp(-t / 0.45)


def _echo(x, delay, feedback, taps=4):
    out = x.copy()
    d = int(delay * SR)
    g = feedback
    for k in range(1, taps + 1):
        out[d * k:] += x[: len(x) - d * k] * g
        g *= feedback
    return out


def render_ambient(path, duration, bpm=80, drop_at=None, seed=11):
    """Calm, cinematic bed: slow pads, sparse echoing plucks, a soft swell and
    a low hit on the reveal, then everything opens up and fades out."""
    rng = np.random.default_rng(seed)
    beat = 60 / bpm
    bar = beat * 4
    n = int(duration * SR) + SR
    pads = np.zeros(n)
    plucks = np.zeros(n)
    fx = np.zeros(n)
    drop_at = drop_at if drop_at is not None else duration * 0.65

    chords = [
        [220.0, 261.63, 329.63],   # Am
        [174.61, 220.0, 261.63],   # F
        [196.0, 261.63, 329.63],   # C
        [196.0, 246.94, 293.66],   # G
    ]
    roots = [110.0, 87.31, 130.81, 98.0]

    n_bars = int(duration / bar) + 1
    for k in range(n_bars):
        at = k * bar
        idx = k % 4
        bright = 1.0 if at >= drop_at else 0.6
        add(pads, pad_chord(chords[idx] + [roots[idx]], bar + 0.6) * bright, at)
        # sparse arpeggio, one octave up; denser after the reveal
        notes = [c * 2 for c in chords[idx]]
        pattern = [0, 2, 1, 2] if at >= drop_at else [0, None, 2, None]
        for b, p in enumerate(pattern):
            if p is not None and at + b * beat > beat * 2:
                add(plucks, pluck(notes[p]) * 0.5, at + b * beat)

    # swell into the reveal, then a soft low hit
    sw = bar
    t = _t(sw)
    swell = rng.standard_normal(len(t))
    swell = _lowpass(swell, 30) * (t / sw) ** 3 * 0.9
    add(fx, swell, drop_at - sw)
    th = _t(2.5)
    hit = np.sin(2 * np.pi * (42 + 20 * np.exp(-th / 0.15)) * th) * np.exp(-th / 0.9)
    add(fx, hit * 0.8, drop_at)

    pads = _lowpass(pads, 8) * 0.35
    plucks = _echo(plucks, beat * 0.75, 0.38) * 0.5
    mix = (pads + plucks + fx)[: int(duration * SR)]

    fade_in = int(0.8 * SR)
    mix[:fade_in] *= np.linspace(0, 1, fade_in)
    fade = int(2.0 * SR)
    mix[-fade:] *= np.linspace(1, 0, fade)
    mix /= np.max(np.abs(mix)) + 1e-9
    mix *= 0.85

    left = mix
    right = np.roll(mix, int(0.017 * SR)) * 0.7 + mix * 0.3
    pcm = (np.stack([left, right], axis=1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
