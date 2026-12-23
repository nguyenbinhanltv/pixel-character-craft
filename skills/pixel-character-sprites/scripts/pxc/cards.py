"""Pose cards: lay posed mannequins on a pixel grid and describe that grid in a sidecar.

The sidecar JSON is the only place the grid is written down. The extractor and QC read it
back, so a card and its extraction can never disagree about cell size or frame positions.
"""
from __future__ import annotations

import functools
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

from . import library as lib
from .library import UsageError

MIN_BLOCK = 5.0    # below this many real px per art pixel, extraction is unreliable
GOOD_BLOCK = 11.5  # above this, prefer fewer rows over bigger blocks


@functools.lru_cache(maxsize=4096)
def _frame(profile, view, cycle, direction, frame, species, sliders, weapon):
    return lib.render(profile, view, cycle, direction, frame, species, dict(sliders), weapon)


def frame_image(look: dict, cycle: str, direction: str, frame: int):
    """RGBA mannequin cell. `look` holds profile, view, species, sliders, weapon."""
    image, dropped = _frame(look["profile"], look["view"], cycle, direction, frame, look.get("species") or "dog",
                            tuple(sorted((look.get("sliders") or {}).items())), look.get("weapon", False))
    if dropped:
        raise UsageError(f"{cycle}/{direction} frame {frame + 1} does not fit its cell ({dropped} px cut off); "
                         "use less extreme sliders or a larger profile")
    return image


def bounds(image: np.ndarray, foot) -> tuple:
    ys, xs = np.where(image[..., 3] > 0)
    return foot[0] - xs.min(), xs.max() + 1 - foot[0], foot[1] - ys.min(), ys.max() + 1 - foot[1]


def slot_for(look: dict, cycle: str, directions) -> dict:
    """One slot size for the whole cycle: the posed extents plus room for hair and clothes."""
    p, spec, geo = lib.profile(look["profile"]), lib.cycle(look["profile"], cycle), lib.geometry(look["profile"], cycle, look["view"])
    ext = np.array([bounds(frame_image(look, cycle, d, f), geo["foot"]) for d in directions for f in range(spec["frames"])])
    left, right, up, down = (int(v) for v in ext.max(axis=0))
    room = max(2, round(p["height"] * 0.09))
    left, right, up, down = left + room, right + room, up + room, down + 2
    if not spec["wide"]:
        w, h, ground = p["slot"]
        left, right, up, down = max(left, w // 2), max(right, w - w // 2), max(up, ground), max(down, h - ground)
    cell, foot = geo["cell"], geo["foot"]
    return {"w": left + right, "h": up + down, "ax": left, "ay": up, "cell": cell, "foot": foot}


def choose_layout(count: int, w: int, h: int, target: dict, max_cols: int = 4) -> list:
    """Split `count` frames into cards. Returns one layout per card.

    Fewest cards first; then the fewest rows among layouts with comfortable blocks;
    otherwise the layout with the largest blocks.
    """
    best = None
    for parts in range(1, count + 1):
        if count % parts:
            continue
        per, options = count // parts, []
        for cols in range(1, min(max_cols, per) + 1):
            nrows = math.ceil(per / cols)
            if nrows * cols - per > per % 2:  # only odd counts may leave one slot empty
                continue
            for aspect, (width, height) in target["sizes"].items():
                gw, gh = cols * w, nrows * h
                if gw * height < gh * width:
                    gw = math.ceil(gh * width / height)
                else:
                    gh = math.ceil(gw * height / width)
                options.append({"cols": cols, "rows": nrows, "aspect": aspect, "grid": [gw, gh],
                                "size": [width, height], "block": min(width / gw, height / gh), "per": per})
        roomy = [o for o in options if o["block"] >= GOOD_BLOCK]
        pickd = min(roomy, key=lambda o: (o["rows"], -o["block"])) if roomy else max(options, key=lambda o: o["block"])
        if best is None or pickd["block"] > best["block"]:
            best = {**pickd, "parts": parts}
        if best["block"] >= target["want"]:
            break
    if best["block"] < MIN_BLOCK:
        raise UsageError(f"only {best['block']:.1f} px per art pixel at this output size (need {MIN_BLOCK:.0f}); "
                         "choose a smaller profile or a higher-resolution image target")
    return [dict(best) for _ in range(best["parts"])]


def compose(look: dict, cycle: str, poses: list, slot: dict, layout: dict, key, target_name: str) -> tuple:
    """Draw `poses` = [(direction, frame)] and return (card image, sidecar dict)."""
    gw, gh = layout["grid"]
    cols, nrows = layout["cols"], layout["rows"]
    grid = np.zeros((gh, gw, 3), dtype=np.uint8)
    grid[:] = key
    frames = []
    for i, (direction, frame) in enumerate(poses):
        c, row = i % cols, i // cols
        x0, x1 = round(c * gw / cols), round((c + 1) * gw / cols)
        y0, y1 = round(row * gh / nrows), round((row + 1) * gh / nrows)
        ax = x0 + (x1 - x0 - slot["w"]) // 2 + slot["ax"]
        ay = y0 + (y1 - y0 - slot["h"]) // 2 + slot["ay"]
        cell = frame_image(look, cycle, direction, frame)
        ys, xs = np.where(cell[..., 3] > 0)
        grid[ys - slot["foot"][1] + ay, xs - slot["foot"][0] + ax] = cell[ys, xs, :3]
        frames.append({"dir": direction, "frame": frame, "slot": [x0, y0, x1, y1], "anchor": [ax, ay]})
    scale = max(1, int(layout["block"]))
    image = Image.fromarray(grid).resize((gw * scale, gh * scale), Image.NEAREST)
    meta = {"schema": 1, "cycle": cycle, "grid": [gw, gh], "scale": scale, "cols": cols, "rows": nrows,
            "aspect": layout["aspect"], "request_px": layout["size"], "block_px": round(layout["block"], 2),
            "target": target_name, "key": [int(v) for v in key], "cell": slot["cell"], "foot": slot["foot"],
            "frames": frames}
    # What an existing picture depends on. Output size and scale are left out: they may change freely.
    fixed = json.dumps([meta["grid"], meta["key"], slot["cell"], slot["foot"], frames]).encode()
    meta["signature"] = hashlib.sha256(grid.tobytes() + fixed).hexdigest()[:16]
    return image, meta


def write(path: Path, image: Image.Image, meta: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    lib.write_json(path.with_suffix(".json"), meta)


def read(path: Path) -> tuple:
    """Return (sidecar, grid RGB array, mannequin mask) for a card written by `write`."""
    path = Path(path)
    side = path.with_suffix(".json")
    if not path.exists() or not side.exists():
        raise UsageError(f"pose card {path} or its .json sidecar is missing; run `next` to recreate it")
    meta = lib.read_json(side)
    if meta is None:
        raise UsageError(f"{side} is damaged; delete it and run `next`")
    s = meta["scale"]
    grid = np.asarray(Image.open(path).convert("RGB"))[s // 2::s, s // 2::s]
    if list(grid.shape[1::-1]) != meta["grid"]:
        raise UsageError(f"{path.name} does not match its sidecar; delete both and run `next`")
    return meta, grid, (grid != np.array(meta["key"])).any(-1)


def on_key(sprite: np.ndarray, key, size: int = 1024) -> Image.Image:
    """Put a transparent sprite on a square key-coloured canvas at an integer scale."""
    h, w = sprite.shape[:2]
    side = max(h, w)
    canvas = np.zeros((side, side, 3), dtype=np.uint8)
    canvas[:] = key
    y0, x0 = (side - h) // 2, (side - w) // 2
    m = sprite[..., 3] > 0
    canvas[y0:y0 + h, x0:x0 + w][m] = sprite[..., :3][m]
    scale = max(1, size // side)
    return Image.fromarray(canvas).resize((side * scale, side * scale), Image.NEAREST)
