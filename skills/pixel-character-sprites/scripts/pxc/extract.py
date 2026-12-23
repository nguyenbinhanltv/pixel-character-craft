"""Turn a generated image back into art-pixel frames using the card's grid.

Pipeline: mask the background, register the picture against the card (offset and scale),
follow the real pixel lattice inside each slot, sample block centres, remove key spill,
drop debris from neighbouring slots, and place every frame relative to the shared ground
anchor. Frames are never re-centred one by one, because that would erase the animation.
"""
from __future__ import annotations

from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

from .cards import MIN_BLOCK
from .library import UsageError

ASPECT_TOLERANCE = 0.03
CORE = (0.3, 0.4, 0.5, 0.6, 0.7)
PATCH = 3  # a key-like patch counts as paint when at least this many art pixels lie away from its border


class IntakeError(ValueError):
    """The image cannot be used; the message says what to change when regenerating."""

    def __init__(self, message, code="off_card"):
        super().__init__(message)
        self.code = code


def keyness(rgb: np.ndarray, key) -> np.ndarray:
    """How strongly each colour leans toward the key hue: about 1 for the key, 0 for greys."""
    rgb = rgb.astype(np.float32)
    on = [i for i in range(3) if key[i] > 127]
    off = [i for i in range(3) if key[i] <= 127]
    return (rgb[..., on].min(-1) - rgb[..., off].max(-1)) / 255.0


def load(path: Path, key) -> np.ndarray:
    """Read any image as RGB on the key colour. Real transparency counts as background."""
    try:
        image = Image.open(path)
        image.load()
    except (OSError, SyntaxError) as exc:
        raise IntakeError(f"cannot read {path}: {exc}") from None
    rgba = np.array(image.convert("RGBA"))
    rgb = rgba[..., :3].copy()
    rgb[rgba[..., 3] < 128] = key
    return rgb


def background(rgb: np.ndarray, key) -> tuple:
    """Return (boolean background mask, measured background colour)."""
    edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]).astype(np.float32)
    keyed = edge[keyness(edge, key) > 0.55]
    if len(keyed) < 0.6 * len(edge):
        raise IntakeError("the border is not the flat key colour; ask for a solid "
                          f"rgb{tuple(int(v) for v in key)} background with no floor, shadow, gradient or frame")
    color = np.median(keyed, axis=0)
    near = ((rgb.astype(np.float32) - color) ** 2).sum(-1) < 95.0 ** 2
    return near & (keyness(rgb, key) > 0.5 * keyness(color, key)), color


# -- registration ---------------------------------------------------------------------

def _bands(profile: np.ndarray, count: int):
    """Split a 1-D occupancy profile into `count` runs, merging across the smallest gaps."""
    idx = np.where(profile)[0]
    if not len(idx):
        return None
    cuts = np.where(np.diff(idx) > 1)[0]
    runs = [[int(a), int(b) + 1] for a, b in zip(np.r_[idx[0], idx[cuts + 1]], np.r_[idx[cuts], idx[-1]])]
    while len(runs) > count:
        i = min(range(len(runs) - 1), key=lambda j: runs[j + 1][0] - runs[j][1])
        runs[i:i + 2] = [[runs[i][0], runs[i + 1][1]]]
    return runs if len(runs) == count else None


def _blobs(mask: np.ndarray, cols: int, count: int):
    """Bounding boxes in reading order, or None when the picture is not cols x rows figures."""
    nrows = -(-count // cols)
    rows = _bands(mask.sum(1) > 1, nrows)
    if rows is None:
        return None
    boxes = []
    for i, (y0, y1) in enumerate(rows):
        spans = _bands(mask[y0:y1].sum(0) > 1, min(cols, count - i * cols))
        if spans is None:
            return None
        for x0, x1 in spans:
            ys = np.where(mask[y0:y1, x0:x1].any(1))[0]
            boxes.append((x0, y0 + ys[0], x1, y0 + ys[-1] + 1))
    return np.array(boxes, dtype=float)


def _comb(edges: np.ndarray, pitch: float, span: float = 0.05) -> tuple:
    """Find the pitch near `pitch` whose grid lines carry the most edge energy."""
    best = (-1.0, pitch)
    for p in np.linspace(pitch * (1 - span), pitch * (1 + span), 81):
        lines = np.arange(0, len(edges) - 1, p)
        for phase in np.linspace(0, p, 12, endpoint=False):
            at = np.round(lines + phase).astype(int)
            score = edges[at[at < len(edges)]].mean()
            if score > best[0]:
                best = (score, p)
    return best[1]


def _own_grid(rgb: np.ndarray, nominal: tuple, low: float = 0.70, high: float = 1.35):
    """Block size of the picture relative to the card's, with the phase of each axis; None when it is the card's."""
    gray = rgb.astype(np.float32)
    edges = [np.abs(np.diff(gray, axis=1)).mean((0, 2)), np.abs(np.diff(gray, axis=0)).mean((1, 2))]
    edges = [np.convolve(e, np.ones(3), "same") for e in edges]  # a sharp edge is one pixel wide and easy to miss

    def comb(scale):
        """Edge strength on grid lines at this scale relative to the average, the same half a block
        away, and the phase of each axis."""
        total, middle, phases = 0.0, 0.0, []
        for e, pitch in zip(edges, nominal[:2]):
            p = pitch * scale
            at = np.arange(0, len(e) - 1 - p, p)[:, None] + np.linspace(0, p, 24, endpoint=False)
            score = e[np.round(at).astype(int)].mean(0)
            total += float(score.max() / max(1e-6, e.mean()))
            middle += float(np.roll(score, 12)[score.argmax()] / max(1e-6, e.mean()))
            phases.append(float(at[0, score.argmax()]) + 1)  # edge i lies between pixels i and i + 1
        return total, middle, phases

    scales = np.arange(low, high, 0.002)
    scale = float(scales[np.argmax([comb(s)[0] for s in scales])])
    (best, middle, phases), usual = comb(scale), comb(1.0)[0]
    # Every second line of the card's own grid fits as well, but then the lines between are just as strong.
    skips = scale > 1.35 and middle > 0.65 * best
    return None if abs(scale - 1) < 0.02 or best < 1.2 * usual or skips else (scale, phases)


def _own_fit(fg: np.ndarray, card_mask: np.ndarray, nominal: tuple, own: tuple) -> tuple:
    """Stand a lone figure with its own block size on the mannequin's feet."""
    (scale, phases), fit = own, []
    for axis, (pitch, phase) in enumerate(zip(nominal[:2], phases)):
        have, want = (np.where(m.any(axis))[0] for m in (fg, card_mask))
        p = pitch * scale
        at = have[-1] - p * want[-1] if axis else (have[0] + have[-1]) / 2 - p * (want[0] + want[-1]) / 2
        fit.append((p, phase + p * round((at - phase) / p)))
    return fit[0][0], fit[1][0], fit[0][1], fit[1][1]


def _overlap(mask, meta, card_mask, fit) -> float:
    """IoU of the picture's silhouette with the mannequins under a registration."""
    (px, py, tx, ty), (gw, gh) = fit, meta["grid"]
    xs = np.round((np.arange(gw) + 0.5) * px + tx).astype(int)
    ys = np.round((np.arange(gh) + 0.5) * py + ty).astype(int)
    inside = (ys[:, None] >= 0) & (ys[:, None] < mask.shape[0]) & (xs >= 0) & (xs < mask.shape[1])
    seen = mask[np.ix_(ys.clip(0, mask.shape[0] - 1), xs.clip(0, mask.shape[1] - 1))] & inside
    return (seen & card_mask).sum() / max(1, (seen | card_mask).sum())


def register(rgb: np.ndarray, fg: np.ndarray, meta: dict, card_mask: np.ndarray) -> dict:
    """Map card grid coordinates to image pixels: x = px * gx + tx, y = py * gy + ty."""
    (h, w), (gw, gh) = fg.shape, meta["grid"]
    drift = (w / h) / (gw / gh) - 1.0
    fits = []
    if abs(drift) <= ASPECT_TOLERANCE:
        fits.append(("nominal", (w / gw, h / gh, 0.0, 0.0)))
    # One figure gives no spacing to measure, and hair would be mistaken for a larger scale.
    alone = len(meta["frames"]) == 1 and fits
    boxes = None if alone else _blobs(fg, meta["cols"], len(meta["frames"]))
    if boxes is not None:
        want = _blobs(card_mask, meta["cols"], len(meta["frames"]))
        if want is not None:
            # Feet and horizontal centres are the parts hair and clothes change least.
            gx, gy = want[:, [0, 2]].mean(1), want[:, 3]
            ix, iy = boxes[:, [0, 2]].mean(1), boxes[:, 3]
            scales = []
            if np.ptp(gx) > 5:
                scales.append(np.polyfit(gx, ix, 1)[0])
            if meta["rows"] > 1:
                scales.append(np.polyfit(gy, iy, 1)[0])
            pitch = float(np.median(scales)) if scales else float(np.median((boxes[:, 3] - boxes[:, 1]) / (want[:, 3] - want[:, 1])))
            if pitch > 1:
                gray = rgb.astype(np.float32)
                pitch = _comb(np.abs(np.diff(gray, axis=1)).mean((0, 2)), pitch)
                fits.append(("figures", (pitch, pitch, float(np.median(ix - pitch * gx)), float(np.median(iy - pitch * gy)))))
    if not fits:
        raise IntakeError(f"image is {w}x{h} but the card is {meta['aspect']}, and {len(meta['frames'])} separate figures "
                          f"in {meta['rows']} row(s) were not found; request aspect {meta['aspect']} and copy the card layout")
    scored = [(_overlap(fg, meta, card_mask, f) + (0.02 if n == "nominal" else 0.0), n, f) for n, f in fits]
    score, name, fit = max(scored)
    if score < 0.25:
        raise IntakeError("the figures do not line up with the pose card; the model ignored the layout. "
                          "Regenerate with the pose card attached as the layout reference")
    return {"method": name, "fit": fit, "overlap": round(float(score), 3), "aspect_error": round(float(drift), 4)}


# -- lattice --------------------------------------------------------------------------

def _follow(edges: np.ndarray, start: float, pitch: float, count: int) -> np.ndarray:
    """Place count+1 grid lines near start + i*pitch on strong edges (dynamic programming).

    Lines may wander because generated grids drift locally; uneven spacing is penalised so
    flat areas keep the nominal pitch.
    """
    reach = max(2, int(round(pitch * 1.1)))
    offsets = np.arange(-reach, reach + 1)
    base = np.round(start + np.arange(count + 1) * pitch).astype(int)
    pos = base[:, None] + offsets
    pad = np.pad(edges, 1)  # edges[i] is the step between pixels i-1 and i
    gain = pad[pos.clip(0, len(pad) - 1)] / (np.percentile(edges, 98) + 1e-6)
    gain[(pos < 0) | (pos >= len(pad))] = 0.0
    gain = np.minimum(gain, 1.5) - 0.03 * (offsets / pitch) ** 2
    step = offsets[None, :] - offsets[:, None]                     # previous -> next
    total, back = gain[0].copy(), []
    for i in range(1, count + 1):
        spacing = (base[i] - base[i - 1] + step - pitch) / pitch
        cost = np.where(np.abs(spacing) > 0.45, 1e6, 14.0 * spacing ** 2)
        table = total[:, None] - cost
        back.append(table.argmax(0))
        total = table.max(0) + gain[i]
    j = int(total.argmax())
    path = [j]
    for b in reversed(back):
        j = int(b[j])
        path.append(j)
    return base + offsets[np.array(path[::-1])]


def _sample(rgb: np.ndarray, xs: np.ndarray, ys: np.ndarray, key) -> tuple:
    """Median colour of each block's centre, plus the share of centre samples that disagree."""
    h, w = rgb.shape[:2]
    stack = []
    for fy in CORE:
        yy = np.floor(ys[:-1] + (ys[1:] - ys[:-1]) * fy).astype(int)
        for fx in CORE:
            xx = np.floor(xs[:-1] + (xs[1:] - xs[:-1]) * fx).astype(int)
            block = rgb[np.ix_(yy.clip(0, h - 1), xx.clip(0, w - 1))].astype(np.int16)
            block[(yy < 0) | (yy >= h)] = key
            block[:, (xx < 0) | (xx >= w)] = key
            stack.append(block)
    stack = np.stack(stack)
    color = np.median(stack, axis=0)
    off = (np.abs(stack - color).max(-1) > 40).mean(0)
    return color.astype(np.uint8), off


def _softness(rgb: np.ndarray, xs: np.ndarray, ys: np.ndarray, solid: np.ndarray) -> list:
    """How much of each colour step happens inside a block instead of at its border.

    About 0 for real pixel art; about 0.5 when colours blend smoothly from block to block, or
    when the picture has finer pixels than the card's grid.
    """
    values = []
    for axis in (0, 1):
        img, a, b, mask = (rgb, ys, xs, solid) if axis == 0 else (rgb.swapaxes(0, 1), xs, ys, solid.T)
        mid = np.floor((a[:-1] + a[1:]) / 2).astype(int).clip(0, img.shape[0] - 1)

        def at(f):
            return img[np.ix_(mid, np.floor(b[:-1] + (b[1:] - b[:-1]) * f).astype(int).clip(0, img.shape[1] - 1))].astype(np.int16)

        centre, inside = at(0.5), np.abs(at(0.75) - at(0.25)).max(-1)
        step = np.abs(centre[:, 1:] - centre[:, :-1]).max(-1)
        both = mask[:, 1:] & mask[:, :-1] & (step > 40)
        values += list((np.maximum(inside[:, 1:], inside[:, :-1])[both] / step[both]).clip(0, 1))
    return values


# -- clean-up -------------------------------------------------------------------------

def _shift(m, dy, dx):
    out = np.zeros_like(m)
    h, w = m.shape[:2]
    out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = m[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    return out


def _touching(mask):
    return _shift(mask, 1, 0) | _shift(mask, -1, 0) | _shift(mask, 0, 1) | _shift(mask, 0, -1)


def _pieces(mask: np.ndarray, diagonal: bool = True) -> list:
    """Connected pieces of a mask, each as a list of (y, x)."""
    h, w = mask.shape
    seen, pieces = np.zeros_like(mask), []
    around = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy or dx) and (diagonal or not (dy and dx))]
    for y, x in zip(*np.where(mask)):
        if seen[y, x]:
            continue
        seen[y, x], queue, piece = True, deque([(y, x)]), []
        while queue:
            cy, cx = queue.popleft()
            piece.append((cy, cx))
            for dy, dx in around:
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    queue.append((ny, nx))
        pieces.append(piece)
    return pieces


def enclosed(bg: np.ndarray) -> np.ndarray:
    """Background that cannot be reached from the slot's border: gaps between limbs, or paint in the key colour."""
    outside = np.zeros_like(bg)
    outside[0], outside[-1], outside[:, 0], outside[:, -1] = bg[0], bg[-1], bg[:, 0], bg[:, -1]
    while True:
        grown = outside | (_touching(outside) & bg)
        if (grown == outside).all():
            return bg & ~outside
        outside = grown


def cut_out(color: np.ndarray, bg_color, key) -> tuple:
    """Return (RGBA, count of interior pixels that resemble the key)."""
    lean = keyness(color, key) / max(0.2, float(keyness(np.asarray(bg_color), key)))
    far = np.sqrt(((color.astype(np.float32) - bg_color) ** 2).sum(-1))
    # Blurred borders are allowed to stray far from the background colour, but only next to it.
    # Anything else that is pink or purple is the character's own paint and must survive.
    near = (far < 95) & (lean > 0.6)
    bg = near & (far < 45)
    bg |= _touching(bg) & near
    # A narrow gap between limbs or strands is blurred all the way through; real paint has a clean middle.
    odd = near & ~bg
    for piece in _pieces(odd, diagonal=False):
        ys, xs = np.array(piece).T
        if (odd & ~_touching(~odd))[ys, xs].sum() < PATCH:
            bg[ys, xs] = True
    bg |= _touching(bg) & (lean > 0.55)                            # one ring of halo
    holes = enclosed(bg)
    middle = holes & ~_touching(~holes)
    for piece in _pieces(holes, diagonal=False):
        ys, xs = np.array(piece).T
        clean = far[ys, xs][middle[ys, xs]]
        if len(clean) >= PATCH and np.median(clean) > 24:
            bg[ys, xs] = False
    edge = ~bg & _touching(bg)
    inner = ~bg & ~edge
    # Spill: an edge pixel that leans to the key clearly more than the paint next to it.
    around = np.stack([_shift(np.where(inner, lean, -1.0), dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)]).max(0)
    around = np.where(around < 0, 0.0, around)
    spill = edge & (lean > around + 0.12) & (lean > 0.12)
    out = color.astype(np.float32)
    t = np.clip(lean - np.maximum(around, 0.0), 0.0, 0.6)[..., None]
    out = np.where(spill[..., None], np.clip((out - t * bg_color) / (1.0 - t), 0, 255), out)
    rgba = np.dstack([out.round().astype(np.uint8), np.where(bg, 0, 255).astype(np.uint8)])
    return rgba, int((inner & (lean > 0.5)).sum())


def drop_debris(rgba: np.ndarray) -> int:
    """Remove specks, and small pieces cut off at the slot border (a neighbour's cape tip)."""
    h, w = rgba.shape[:2]
    pieces = _pieces(rgba[..., 3] > 0)
    largest, removed = max(map(len, pieces), default=0), 0
    for piece in pieces:
        at_edge = any(y in (0, h - 1) or x in (0, w - 1) for y, x in piece)
        if len(piece) <= 2 or (at_edge and len(piece) < 0.10 * largest):
            for y, x in piece:
                rgba[y, x] = 0
            removed += len(piece)
    return removed


# -- main entry -----------------------------------------------------------------------

def _sideways(mask: np.ndarray, target: np.ndarray) -> np.ndarray:
    """How far each row of a figure stands to the side of its mannequin.

    Counts only what both edges agree on. Hair, a cape or a wider body move one edge, or both
    apart, and must not be taken for a figure in the wrong place.
    """
    both = mask.any(1) & target.any(1)
    left = mask.argmax(1)[both] - target.argmax(1)[both]
    right = target[:, ::-1].argmax(1)[both] - mask[:, ::-1].argmax(1)[both]
    return np.where(left * right > 0, np.sign(left) * np.minimum(abs(left), abs(right)), 0)


def _bottom(mask: np.ndarray) -> int:
    return int(np.where(mask.any(1))[0][-1])


def settle(cells: list, targets: list) -> tuple:
    """Moves (dx, dy) that put misplaced figures back: one for the whole card, and one for each frame.

    The picture is trusted: a small offset is how the character is built, and correcting it would
    make cards of one animation jump against each other. On finished sprites the natural offset
    stays below 4% of the body height.
    """
    pairs = [(c[..., 3] > 0, t[..., 3] > 0) for c, t in zip(cells, targets)]
    live = [i for i, (m, t) in enumerate(pairs) if m.any() and t.any()]
    own = [(0, 0)] * len(cells)
    if not live:
        return (0, 0), own
    slack = max(1, round(0.04 * float(np.median([_bottom(t) - np.where(t.any(1))[0][0] for _, t in pairs]))))
    side = {i: _sideways(*pairs[i]) for i in live}
    dx = int(np.median(np.concatenate(list(side.values()))))
    feet = [_bottom(pairs[i][0]) - _bottom(pairs[i][1]) for i in live]
    dy = int(np.median(feet))
    shared = (-dx if abs(dx) > slack else 0, -dy if 2 <= abs(dy) <= 4 and min(abs(f) for f in feet) > 0 else 0)
    for i in live:
        away = int(np.median(side[i])) - dx if len(side[i]) else 0
        if abs(away) > max(2, slack):
            own[i] = (-away, 0)
    return shared, own


def _stray(mask: np.ndarray, body: np.ndarray) -> int:
    """Pixels of loose pieces that lie away from both the character and its mannequin."""
    pieces = sorted(_pieces(mask), key=len, reverse=True)[1:]
    for _ in range(3):
        body = body | _touching(body)
    return sum(len(p) for p in pieces if not any(body[y, x] for y, x in p))


def extract(path: Path, card: tuple) -> tuple:
    """Return (list of RGBA cells, list of RGBA mannequin cells, report)."""
    meta, card_grid, card_mask = card
    key = np.array(meta["key"])
    rgb = load(path, key)
    is_bg, bg_color = background(rgb, key)
    if (~is_bg).mean() < 0.01:
        raise IntakeError("the image is empty", "missing_frames")
    place = register(rgb, ~is_bg, meta, card_mask)
    result = _read(rgb, card, bg_color, place)
    result[2]["blocks"] = 1.0
    if len(meta["frames"]) == 1 and place["method"] == "nominal" and (own := _own_grid(rgb, place["fit"])):
        # A design may be drawn with smaller or larger blocks. A grid that merely drifts looks alike,
        # so read it both ways: on the wrong grid the lines have to skip and crowd.
        other = _read(rgb, card, bg_color, {**place, "method": "figures", "fit": _own_fit(~is_bg, card_mask, place["fit"], own)})
        if other[2]["uneven"] < 0.54 * result[2]["uneven"]:
            return other
    elif place["method"] == "nominal" and (own := _own_grid(rgb, place["fit"], 0.95, 2.1)):
        result[2]["blocks"] = round(own[0], 2)
    return result


def _read(rgb: np.ndarray, card: tuple, bg_color: np.ndarray, place: dict) -> tuple:
    """Sample every frame of the picture under one registration."""
    meta, card_grid, card_mask = card
    key = np.array(meta["key"])
    px, py, tx, ty = place["fit"]
    block = min(px, py)
    if block < MIN_BLOCK:
        raise IntakeError(f"{rgb.shape[1]}x{rgb.shape[0]} gives only {block:.1f} px per art pixel "
                          f"(need {MIN_BLOCK:.0f}); request a larger image or fewer frames per card", "low_resolution")

    soft = rgb.astype(np.float32)
    cell, (fx, fy) = meta["cell"], meta["foot"]
    cells, targets, stats, soft_steps, uneven = [], [], [], [], []
    for spec in meta["frames"]:
        x0, y0, x1, y1 = spec["slot"]
        ix0, ix1 = (int(np.clip(v * px + tx, 0, rgb.shape[1])) for v in (x0, x1))
        iy0, iy1 = (int(np.clip(v * py + ty, 0, rgb.shape[0])) for v in (y0, y1))
        window = soft[iy0:iy1, ix0:ix1]
        if min(window.shape[:2]) < 8:
            raise IntakeError("a frame falls outside the picture; keep the card's margins and layout")
        ex = np.abs(np.diff(window, axis=1)).max(-1).mean(0)
        ey = np.abs(np.diff(window, axis=0)).max(-1).mean(1)
        xs = _follow(ex, x0 * px + tx - ix0, px, x1 - x0) + ix0
        ys = _follow(ey, y0 * py + ty - iy0, py, y1 - y0) + iy0
        uneven += [np.abs(np.diff(xs) / px - 1).mean(), np.abs(np.diff(ys) / py - 1).mean()]
        color, off = _sample(rgb, xs, ys, key)
        rgba, conflicts = cut_out(color, bg_color, key)
        soft_steps += _softness(rgb, xs, ys, rgba[..., 3] > 0)
        pruned = drop_debris(rgba)
        mask = rgba[..., 3] > 0
        ax, ay = spec["anchor"]
        out = np.zeros((cell, cell, 4), dtype=np.uint8)
        yy, xx = np.where(mask)
        cy, cx = yy + y0 - ay + fy, xx + x0 - ax + fx
        ok = (cy >= 0) & (cy < cell) & (cx >= 0) & (cx < cell)
        out[cy[ok], cx[ok]] = rgba[yy[ok], xx[ok]]
        want = np.zeros((cell, cell, 4), dtype=np.uint8)
        gy, gx = np.where(card_mask[y0:y1, x0:x1])
        want[gy + y0 - ay + fy, gx + x0 - ax + fx, :3] = card_grid[gy + y0, gx + x0]
        want[gy + y0 - ay + fy, gx + x0 - ax + fx, 3] = 255
        border = mask[0].sum() + mask[-1].sum() + mask[:, 0].sum() + mask[:, -1].sum()
        body = card_mask[y0:y1, x0:x1]
        holes = enclosed(~mask) & body & ~_touching(~body)  # see-through where the mannequin is solid
        cells.append(out)
        targets.append(want)
        stats.append({"clipped": int((~ok).sum()), "touches_slot": int(border), "pruned": pruned,
                      "key_like": conflicts, "holes": int(holes.sum()), "impure": float((off[mask] > 0.35).mean()) if mask.any() else 0.0})

    shared, own = settle(cells, targets)
    for i, (dx, dy) in enumerate(own):
        before = (cells[i][..., 3] > 0).sum()
        cells[i] = _shift(cells[i], shared[1] + dy, shared[0] + dx)
        stats[i]["clipped"] += int(before - (cells[i][..., 3] > 0).sum())
        stats[i]["corrected"] = [dx, dy]
        stats[i]["stray"] = _stray(cells[i][..., 3] > 0, targets[i][..., 3] > 0)
    report = {"image": [int(rgb.shape[1]), int(rgb.shape[0])], "block_px": round(float(block), 2), "register": place["method"],
              "overlap": place["overlap"], "uneven": round(float(np.mean(uneven)), 4), "softness": round(float(np.median(soft_steps)), 3) if len(soft_steps) >= 50 else 0.0, "shift": list(shared), "background": [int(v) for v in bg_color], "frames": stats}
    return cells, targets, report
