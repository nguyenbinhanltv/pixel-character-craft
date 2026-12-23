"""Checks that decide whether an extracted card is usable. Thresholds live in LIMITS.

Every finding carries a level (fail / warn), a code, and a sentence the agent can act on.
What these checks cannot see: identity, taste, one recoloured garment, and left/right limb
swaps. Look at the preview.
"""
from __future__ import annotations

import numpy as np

LIMITS = {
    "block_px": (5.0, 7.0),         # fail below, warn below
    "height_ratio": (0.80, 0.90, 1.30, 1.45),  # fail<, warn<, warn>, fail>  (hair and hats add height)
    "one_height": (0.09, 0.16),      # one frame taller or shorter than the rest, relative to the mannequins
    "impure": (0.12, 0.30),         # share of blocks whose centre is not one flat colour
    "softness": (0.25, 0.40),       # share of a colour step that happens inside a block
    "blocks": 1.1,                  # size of the picture's pixels relative to the card's grid
    "ground_px": (2, 4),            # feet above/below where the mannequin has them
    "clipped_px": (1, 12),
    "same_frame": 0.985,            # two frames this alike, while their mannequins differ
    "same_colours": (0.65, 0.50),   # colour overlap between frames; low means the outfit changed
    "pose_margin": 0.06,            # another pose fits this much better than the intended one
    "slot_touch_px": (1, 6),
    "moved_px": (3, 8),             # sideways correction that a single frame needed
    "pruned_px": 5,                 # loose parts removed at a slot border
    "stray_px": 3,                  # loose marks away from the body
    "glow": 0.5,                    # share of the outline that is a bright rim
    "facing": (0.02, 0.05),         # the mirrored pose fits this much better on average
    "key_like": 0.01,               # share of paint that resembles the background
    "holes": (0.03, 0.08),          # share of the body that vanished with the background
}


def _iou(a, b) -> float:
    return float((a & b).sum() / max(1, (a | b).sum()))


def _bottom(mask) -> int:
    rows = np.where(mask.any(1))[0]
    return int(rows[-1]) if len(rows) else -1


def _height(mask) -> int:
    rows = np.where(mask.any(1))[0]
    return int(rows[-1] - rows[0] + 1) if len(rows) else 0


def alike(a, b) -> float:
    ma, mb = a[..., 3] > 0, b[..., 3] > 0
    same = ma & mb & (np.abs(a[..., :3].astype(int) - b[..., :3]).max(-1) < 24)
    return float(same.sum() / max(1, (ma | mb).sum()))


def _graded(value, limits, code, text, out, low=False):
    warn, fail = (limits[1], limits[0]) if low else limits
    beyond = (lambda v, lim: v < lim) if low else (lambda v, lim: v >= lim)
    if beyond(value, fail):
        out.append({"level": "fail", "code": code, "message": text})
    elif beyond(value, warn):
        out.append({"level": "warn", "code": code, "message": text})


def _colours(cell) -> np.ndarray:
    """Share of the sprite near each of 8x8x8 coarse colours. Every pixel is spread over the
    neighbouring bins, so that a barely visible drift does not jump from one bin to the next."""
    c = cell[cell[..., 3] > 0][:, :3] / 255.0 * 7
    low = np.minimum(np.floor(c).astype(int), 6)
    part, out = c - low, np.zeros(512)
    for r, g, b in np.ndindex(2, 2, 2):
        corner = low + (r, g, b)
        weight = np.prod(np.where((r, g, b), part, 1 - part), axis=1)
        out += np.bincount(corner[:, 0] * 64 + corner[:, 1] * 8 + corner[:, 2], weight, 512)
    return out / max(1, len(c))


def _touching(mask) -> np.ndarray:
    p = np.pad(mask, 1)
    return p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]


def _glow(cell) -> float:
    """Share of the outermost pixels that are bright and much lighter than the pixels just inside them."""
    mask = cell[..., 3] > 0
    ring = mask & _touching(~mask)
    light = cell[..., :3] @ np.array([0.3, 0.59, 0.11])
    inner = np.pad(np.where(mask & ~ring, light, np.nan), 1, constant_values=np.nan)
    near = np.stack([inner[:-2, 1:-1], inner[2:, 1:-1], inner[1:-1, :-2], inner[1:-1, 2:]])
    seen = ring & ~np.isnan(near).all(0)
    darkest = np.where(np.isnan(near), 999, near).min(0)
    return float(((light[seen] > 170) & (light[seen] > darkest[seen] + 60)).mean()) if seen.any() else 0.0


def check(cells: list, guides: list, report: dict, one_view: bool = True) -> dict:
    """Compare extracted frames with their mannequins. Returns {status, findings, metrics}.

    `one_view` is False for a turnaround, where the visible colours change with the direction.
    """
    found: list = []
    masks = [c[..., 3] > 0 for c in cells]
    targets = [g[..., 3] > 0 for g in guides]
    n = len(cells)
    names = [str(i + 1) for i in range(n)]
    empty = [names[i] for i in range(n) if masks[i].sum() < 0.25 * targets[i].sum()]
    if empty:
        found.append({"level": "fail", "code": "missing_frames", "message": f"frame {', '.join(empty)} is empty or mostly missing"})
    _graded(report["block_px"], LIMITS["block_px"], "low_resolution",
            f"only {report['block_px']} real px per art pixel; request a larger image", found, low=True)

    live = [i for i in range(n) if names[i] not in empty and targets[i].any()]
    ratio = float(np.median([_height(masks[i]) / max(1, _height(targets[i])) for i in live])) if live else 0.0
    lo_fail, lo_warn, hi_warn, hi_fail = LIMITS["height_ratio"]
    if live and not lo_warn <= ratio <= hi_warn:
        found.append({"level": "warn" if lo_fail <= ratio <= hi_fail else "fail", "code": "wrong_scale",
                      "message": f"figures are {ratio:.2f}x the mannequin height; match the pose card's size"})

    if live and ratio:
        each = [_height(masks[i]) / max(1, _height(targets[i])) / ratio - 1 for i in live]
        odd = max(range(len(live)), key=lambda k: abs(each[k]))
        _graded(abs(each[odd]), LIMITS["one_height"], "uneven_scale",
                f"frame {names[live[odd]]} is {abs(each[odd]):.0%} {'taller' if each[odd] > 0 else 'shorter'} than the others", found)

    ground = [_bottom(masks[i]) - _bottom(targets[i]) for i in live]
    if ground:
        worst = max(ground, key=abs)
        _graded(abs(worst), LIMITS["ground_px"], "ground_line",
                f"feet are off the ground line by up to {worst:+d} px (+ is lower)", found)

    impure = float(np.mean([f["impure"] for f in report["frames"]]))
    art: list = []
    _graded(impure, LIMITS["impure"], "not_pixel_art",
            f"{impure:.0%} of blocks are not flat; ask for hard square blocks at the card's grid size", art)
    _graded(report["softness"], LIMITS["softness"], "not_pixel_art",
            "colours blend smoothly or the pixels are finer than the card's grid; ask for hard square blocks at that grid size", art)
    if report.get("blocks", 1.0) > LIMITS["blocks"]:
        art.append({"level": "warn", "code": "not_pixel_art",
                    "message": f"the pixels are about {report['blocks']:.1f}x as large as the card's grid, so details come out uneven"})
    found += sorted(art, key=lambda f: f["level"] != "fail")[:1]  # the worst of them
    for field, code, text in (("clipped", "clipped_px", "px fell outside the output cell"),
                              ("touches_slot", "slot_touch_px", "px touch a slot border; keep figures separated")):
        worst = max(f[field] for f in report["frames"])
        _graded(worst, LIMITS[code], field, f"{worst} {text}", found)
    area = max(1, int(sum(m.sum() for m in masks)))
    share = sum(f["key_like"] for f in report["frames"]) / area
    lost = max(f["holes"] / max(1, t.sum()) for f, t in zip(report["frames"], targets))
    _graded(lost, LIMITS["holes"], "key_conflict",
            f"{lost:.0%} of the body vanished with the background, so it was painted in the background colour; switch the key colour", found)
    if share >= LIMITS["key_like"] and not any(f["code"] == "key_conflict" for f in found):
        found.append({"level": "warn", "code": "key_conflict", "message":
                      f"{share:.0%} of the character resembles the background; it was kept, but look for damaged edges"})
    for key_, limit, code, text in (("pruned", LIMITS["pruned_px"], "touches_slot", "px at the slot border were cut off; something may be missing"),
                                    ("stray", LIMITS["stray_px"], "stray_marks", "px are not connected to the character; look for text, a watermark or a stray mark")):
        for i, f in enumerate(report["frames"]):
            if f[key_] >= limit:
                found.append({"level": "warn", "code": code, "message": f"frame {names[i]}: {f[key_]} {text}"})
    for i, f in enumerate(report["frames"]):
        moved = abs(f["corrected"][0])
        _graded(moved, LIMITS["moved_px"], "frame_shift",
                f"frame {names[i]} stood {moved} px too far to the side" + (" and was moved back; check the motion" if moved < LIMITS["moved_px"][1] else ""), found)
    glow = float(np.median([_glow(c) for c in cells]))
    if glow > LIMITS["glow"]:
        found.append({"level": "warn", "code": "halo", "message": "the outline is much brighter than the pixels inside it; look for a glow around the figures"})

    twins, wrong, turned, better, clear = [], [], [], [], False
    for i in live:
        for j in live:
            if j > i and alike(cells[i], cells[j]) > LIMITS["same_frame"]:
                guide = alike(guides[i], guides[j])
                if guide < 0.90:
                    twins.append(f"{names[i]}={names[j]}")
                    clear |= guide < 0.75  # small breathing steps may round to the same pixels
        own = _iou(masks[i], targets[i])
        rival = max(((_iou(masks[i], targets[j]), j) for j in range(n) if j != i), default=(0.0, i))
        # Hair or a cape shifts the best overlap, so both readings may look for their best place.
        straight, flipped = (max(_iou(np.roll(m, dx, 1), targets[i]) for dx in range(-8, 9)) for m in (masks[i], masks[i][:, ::-1]))
        better.append(flipped - straight)
        if flipped > straight + LIMITS["pose_margin"] and flipped >= rival[0]:
            turned.append(names[i])
        elif rival[0] > own + LIMITS["pose_margin"]:
            wrong.append(f"{names[i]} (looks like {names[rival[1]]})")
    if twins:
        found.append({"level": "fail" if clear or len(twins) * 2 >= n else "warn", "code": "repeated_pose", "message": f"identical frames where the poses differ: {', '.join(twins)}"})
    if wrong:
        found.append({"level": "fail" if len(wrong) * 2 >= n else "warn", "code": "wrong_pose",
                      "message": f"pose does not match the card in frame {', '.join(wrong)}"})
    # Small poses differ little from their mirror image in one frame, but do so in all of them.
    average = float(np.mean(better)) if better else 0.0
    if turned or average > LIMITS["facing"][0]:
        found.append({"level": "fail" if len(turned) * 2 >= n or average > LIMITS["facing"][1] else "warn", "code": "wrong_facing",
                      "message": f"{'frame ' + ', '.join(turned) if turned else 'the card'} faces the opposite way"})
    if one_view and len(live) > 1:
        hist = np.array([_colours(cells[i]) for i in live])
        typical = np.median(hist, axis=0)
        share_ = [float(np.minimum(h, typical).sum() / max(typical.sum(), 1e-6)) for h in hist]
        odd = int(np.argmin(share_))
        _graded(share_[odd], LIMITS["same_colours"][::-1], "colour_shift",
                f"frame {names[live[odd]]} shares only {share_[odd]:.0%} of its colours with the others", found, low=True)
    fit = float(np.mean([_iou(m, t) for m, t in zip(masks, targets)]))
    if fit < 0.45:
        found.append({"level": "fail", "code": "off_card", "message": f"silhouettes overlap the pose card by only {fit:.0%}"})
    status = "fail" if any(f["level"] == "fail" for f in found) else "warn" if found else "pass"
    return {"status": status, "findings": found,
            "metrics": {"block_px": report["block_px"], "height_ratio": round(ratio, 2), "impure": round(impure, 3),
                        "ground_px": ground, "pose_fit": round(fit, 3)}}
