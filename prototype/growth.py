"""Fake time-lapse of a tattoo being made, from ONE frame of the finished piece.

The frame is split into layers with plain image maths (no AI):
  blank   - the skin with the tattoo painted out (normalised blur of the skin around it)
  stencil - the strongest lines, tinted stencil-purple
  lines   - the darkest ink (linework)
  full    - the finished tattoo (the frame itself)
Then the tattoo "grows" out from its centre: stencil goes on, lines spread, shading fills
in, with stepped frames, a little exposure flicker and camera jitter so it reads as a
locked-off time-lapse, and an hours counter on top.
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont


def _box(a, r, axis):
    """Box blur of radius r along one axis (edge-clamped), via cumulative sums."""
    if r < 1:
        return a
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float64)
    n = a.shape[axis]
    hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
    lo = np.take(c, np.arange(0, n), axis=axis)
    return ((hi - lo) / (2 * r + 1)).astype(np.float32)


def _blur(a, r):
    """Approximate Gaussian blur (sigma ~ r) of an (H, W) or (H, W, C) float array:
    three box passes per axis."""
    b = max(1, int(round(r * 0.9)))
    for _ in range(3):
        a = _box(_box(a, b, 0), b, 1)
    return a


def _dilate(m, size):
    im = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(size))
    return np.asarray(im, np.float32) / 255


def _erode(m, size):
    im = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(size))
    return np.asarray(im, np.float32) / 255


def _drop_border_blobs(m):
    """Keep the tattoo: the largest blob, plus any blob that does not touch the frame
    edge. Other edge blobs (straps, hair, shadows) are dropped."""
    h, w = m.shape
    k = 4
    small = Image.fromarray((m > 0.5).astype(np.uint8) * 255).resize((w // k, h // k), Image.NEAREST)
    sw, sh = small.size
    label = 0
    comps = []
    while True:
        arr = np.asarray(small)
        ys, xs = np.nonzero(arr == 255)
        if not len(ys) or label >= 250:
            break
        label += 1
        ImageDraw.floodfill(small, (int(xs[0]), int(ys[0])), label)
        arr = np.asarray(small)
        cy, cx = np.nonzero(arr == label)
        edge = cy.min() == 0 or cx.min() == 0 or cy.max() == sh - 1 or cx.max() == sw - 1
        comps.append((label, len(cy), edge))
    arr = np.asarray(small)
    if not comps:
        return m * 0
    biggest = max(comps, key=lambda c: c[1])[0]
    keep_labels = [c[0] for c in comps if c[0] == biggest or not c[2]]
    keep = np.isin(arr, keep_labels).astype(np.uint8) * 255
    keep = np.asarray(Image.fromarray(keep).resize((w, h), Image.NEAREST), np.float32) / 255
    return m * _dilate(keep, 2 * k + 1)


def _fill_holes(m):
    """Close holes enclosed by the mask (e.g. a coloured centre inside a ring)."""
    h, w = m.shape
    k = 2
    small = Image.fromarray((m > 0.5).astype(np.uint8) * 255).resize((w // k, h // k), Image.NEAREST)
    pad = Image.new("L", (small.width + 2, small.height + 2), 0)
    pad.paste(small, (1, 1))
    ImageDraw.floodfill(pad, (0, 0), 128)
    holes = (np.asarray(pad, np.uint8)[1:-1, 1:-1] == 0).astype(np.uint8) * 255
    holes = np.asarray(Image.fromarray(holes).resize((w, h), Image.NEAREST), np.float32) / 255
    return np.maximum(m, holes)


def _smooth_noise(h, w, cells, rng):
    small = rng.random((cells, max(2, round(cells * w / h)))).astype(np.float32)
    im = Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    return np.asarray(im, np.float32) / 255


def layers(img, box=None):
    """img: float32 (H, W, 3) in [0, 1]. box: optional [x0, y0, x1, y1] (0-1) where the
    tattoo is, set by the editor; nothing outside it is treated as ink.
    Returns the layers and two growth-order maps."""
    h, w, _ = img.shape
    gray = img @ np.array([0.299, 0.587, 0.114], np.float32)
    # Local skin brightness, ignoring dark (ink) pixels: normalised convolution, twice.
    wgt = np.ones_like(gray)
    for _ in range(2):
        bg = _blur(gray * wgt, 18) / np.maximum(_blur(wgt, 18), 1e-3)
        ink = np.clip((bg - gray) / np.maximum(bg * 0.55, 1e-3), 0, 1)
        wgt = (ink < 0.12).astype(np.float32)
    # The tattoo region: dark pixels, holes closed (light skin inside petals), minus
    # anything dark that runs off the frame edge.
    # Only ink on skin counts: busy backgrounds (scarves, clothes, bracelets) are dark
    # too. Skin = YCbCr skin range, closed so the tattoo inside it is included.
    rgb = img * 255
    cb = 128 - 0.168736 * rgb[..., 0] - 0.331264 * rgb[..., 1] + 0.5 * rgb[..., 2]
    cr = 128 + 0.5 * rgb[..., 0] - 0.418688 * rgb[..., 1] - 0.081312 * rgb[..., 2]
    skin_px = ((cb > 77) & (cb < 127) & (cr > 133) & (cr < 173)).astype(np.float32)
    skin = _erode(_dilate(_erode(skin_px, 5), 45), 31)
    if box:
        # Colour ink (greens, reds) is barely darker than skin: also count pixels whose
        # colour is far from the local skin colour. Only inside the editor's box.
        wc = wgt * skin
        bgc = _blur(img * wc[..., None], 18) / np.maximum(_blur(wc, 18), 1e-3)[..., None]
        col = np.clip(np.linalg.norm(img - bgc, axis=-1) / 0.32, 0, 1)
        ink = np.maximum(ink, col)
        yy0, xx0 = np.mgrid[0:h, 0:w]
        x0, y0, x1, y1 = box
        roi = ((xx0 >= x0 * w) & (xx0 <= x1 * w) & (yy0 >= y0 * h) & (yy0 <= y1 * h))
        roi = roi.astype(np.float32)
        ink = ink * _blur(roi, 4)
        # Stay off the limb's outline: skin meeting background reads as "ink" too.
        # The limb inside the box: per row, everything between its outermost skin
        # pixels (a big dark piece in the middle isn't skin-coloured, but is inside the
        # arm). Spans are widened over nearby rows where ink reaches the edge.
        sk = _erode(skin_px, 5) * roi > 0.5
        limb = np.zeros_like(gray)
        any_ = sk.any(1)
        L_ = np.where(any_, sk.argmax(1), w)
        R_ = np.where(any_, w - 1 - sk[:, ::-1].argmax(1), -1)
        win = max(1, h // 64)
        for y in range(h):
            a, b = max(0, y - win), min(h, y + win + 1)
            lo, hi = L_[a:b].min(), R_[a:b].max()
            if hi > lo:
                limb[y, lo:hi + 1] = 1
        skin = np.maximum(skin, limb * roi)
        core = _erode(limb * roi, 21)
        raw = _dilate(((ink > 0.3) * roi * core).astype(np.float32), 3)
    else:
        raw = _drop_border_blobs(_dilate(((ink > 0.3) * skin).astype(np.float32), 3))
    tattoo = _fill_holes(_erode(_dilate(raw, 31), 15))
    if box:
        tattoo = tattoo * _erode(skin, 13)
    ink = ink * _dilate(tattoo, 5)
    tattoo = _dilate(tattoo, 7)
    keep = 1 - tattoo
    # Fill from skin only (not sky, clothes or the bracelet next to it).
    src = keep * np.maximum(skin_px, 1e-3)
    # Paint the tattoo out: normalised convolution, coarse to fine, so even the middle of
    # a big piece gets skin colour from far away and the edges from close by.
    blank = None
    for r in (180, 70, 22):
        den = _blur(src, r)
        est = _blur(img * src[..., None], r) / np.maximum(den, 1e-6)[..., None]
        den = den / max(float(src.max()), 1e-6)
        if blank is None:
            blank = est
        else:
            a = np.clip(den / 0.35, 0, 1)[..., None]
            blank = est * a + blank * (1 - a)
    # Put skin texture back (outside the ink) so the blank plate doesn't look plastic.
    # Outside the tattoo the frame stays exactly as shot; soft seam at the mask edge.
    seam = _blur(keep, 3)[..., None]
    blank = np.clip(img * seam + blank * (1 - seam), 0, 1)
    lines = np.clip((ink - 0.42) / 0.25, 0, 1)
    ys, xs = np.nonzero(ink > 0.3)
    cy, cx = (ys.mean(), xs.mean()) if len(ys) else (h / 2, w / 2)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rng = np.random.default_rng(7)
    rad = np.hypot((yy - cy) / h, (xx - cx) / w)
    rad = rad / max(float(rad[tattoo > 0].max()) if tattoo.any() else 1.0, 1e-3)
    order_lines = np.clip(rad * 0.8 + _smooth_noise(h, w, 9, rng) * 0.35, 0, 1.2) / 1.2
    order_shade = np.clip((yy / h) * 0.5 + rad * 0.4 + _smooth_noise(h, w, 6, rng) * 0.4, 0, 1.3) / 1.3
    return dict(img=img, blank=blank, ink=ink, lines=lines, tattoo=tattoo,
                order_lines=order_lines, order_shade=order_shade)


def _reveal(order, p, soft=0.06):
    return np.clip((p * (1 + soft) - order) / soft, 0, 1)


def composite(L, P):
    """The tattoo at progress P in [0, 1]."""
    img, blank = L["img"], L["blank"]
    sten_a = np.clip((P - 0.06) / 0.08, 0, 1)
    pl = np.clip((P - 0.16) / 0.40, 0, 1)
    ps = np.clip((P - 0.50) / 0.42, 0, 1)
    M = np.maximum(L["lines"] * _reveal(L["order_lines"], pl), _reveal(L["order_shade"], ps))
    if ps >= 1:
        M = np.maximum(M, L["tattoo"])
    out = blank + (img - blank) * M[..., None]
    # Stencil: soft purple lines, hidden where ink has gone over them.
    purple = np.array([0.42, 0.22, 0.62], np.float32)
    a = (np.clip(_STENCIL_CACHE.setdefault(id(L), _stencil(L["lines"])) * 0.75, 0, 1)
         * sten_a * (1 - M))[..., None]
    out = out * (1 - a * (1 - purple))
    # Fresh ink looks a little red around the work in progress.
    red = (np.clip(M * (1 - M) * 4, 0, 1) * L["tattoo"] * 0.04)[..., None] * np.array([1.0, -0.3, -0.3], np.float32)
    return np.clip(out + red, 0, 1)


_STENCIL_CACHE = {}


def _stencil(lines):
    """Stencil = outlines only: thin lines stay as they are, filled areas become edges."""
    m = (lines > 0.5).astype(np.float32)
    edge = np.clip(m - _erode(m, 5), 0, 1)
    return _blur(np.maximum(edge, lines * (1 - _erode(m, 9))), 1.2)


def frames(still, n, fps, hours=4.0, font=None, step_fps=12, seed=3, box=None):
    """Yield n RGB frames (bytes) of the full-size growth, counter drawn on top.
    still: PIL image at output size. Work is done at half size, then scaled up."""
    W, H = still.size
    small = np.asarray(still.convert("RGB").resize((W // 2, H // 2), Image.LANCZOS),
                       np.float32) / 255
    L = layers(small, box)
    rng = np.random.default_rng(seed)
    hold = max(1, round(fps / step_fps))
    big = ImageFont.truetype(font, 168) if font else ImageFont.load_default()
    smallf = ImageFont.truetype(font, 46) if font else ImageFont.load_default()
    cur = None
    for i in range(n):
        t = i / max(n - 1, 1)
        P = float(np.clip((t - 0.05) / 0.85, 0, 1))
        if i % hold == 0 or cur is None:
            P_step = P
            f = composite(L, P_step)
            f = np.clip(f * (1 + rng.normal(0, 0.018)), 0, 1)
            dx, dy = rng.integers(-2, 3, size=2)
            f = np.roll(f, (int(dy), int(dx)), axis=(0, 1))
            cur = Image.fromarray((f * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
            cur_P = P_step
        im = cur.copy()
        d = ImageDraw.Draw(im)
        mins = int(round(hours * 60 * cur_P))
        label = f"{mins // 60}:{mins % 60:02d}"
        # Lower third: the tattoo usually fills the middle and top of the crop.
        cx, y = W // 2, round(H * 0.70)
        bb = d.textbbox((0, 0), label, font=big)
        tw = bb[2] - bb[0]
        for ox, oy in ((4, 6), (0, 0)):
            d.text((cx - tw // 2 - bb[0] + ox, y + oy), label, font=big,
                   fill=(0, 0, 0) if ox else (255, 255, 255))
        sub = "HRS"
        sb = d.textbbox((0, 0), sub, font=smallf)
        d.text((cx - (sb[2] - sb[0]) // 2 - sb[0], y + 205), sub, font=smallf, fill=(255, 255, 255))
        bw = 420
        d.rectangle([cx - bw // 2, y + 275, cx + bw // 2, y + 283], fill=(255, 255, 255, 90))
        d.rectangle([cx - bw // 2, y + 275, cx - bw // 2 + int(bw * cur_P), y + 283],
                    fill=(255, 255, 255))
        yield im.tobytes()
