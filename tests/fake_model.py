"""Stand-in for an image model, used by tests and dry runs. It is not a drawing tool.

It repaints the pose card's mannequins with a simple costume and saves them the way a real
model returns pictures: resampled to a non-integer block size, blurred and JPEG-compressed.
Passing these tests proves the pipeline, not the quality of any real image model.
"""
from __future__ import annotations

import io
import json
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from PIL.PngImagePlugin import PngInfo

COSTUME = {(18, 18, 22): (34, 24, 30), (94, 98, 107): (58, 92, 158), (156, 160, 166): (232, 186, 150),
           (216, 220, 227): (196, 64, 54), (232, 150, 40): (190, 196, 205), (128, 72, 16): (232, 186, 150)}


def read_card(path):
    meta = json.loads(Path(path).with_suffix(".json").read_text())
    s = meta["scale"]
    grid = np.asarray(Image.open(path).convert("RGB"))[s // 2::s, s // 2::s].copy()
    return meta, grid


def paint(meta, grid, costume=None):
    """Recolour the mannequins and give each one a hair tuft that breaks the outline."""
    out = grid.copy()
    for old, new in (costume or COSTUME).items():
        out[(np.abs(grid.astype(int) - old) < 3).all(-1)] = new
    for f in meta["frames"]:
        x0, y0, x1, y1 = f["slot"]
        ys, xs = np.where((grid[y0:y1, x0:x1] == (156, 160, 166)).all(-1))  # head and torso, never a raised arm
        head = ys < ys.min() + max(3, (ys.max() - ys.min()) // 6)
        cx, top = int(np.median(xs[head])) + x0, ys.min() + y0
        out[max(y0 + 1, top - 2):top + 3, max(x0 + 1, cx - 3):cx + 3] = (92, 58, 40)
    return out


def render(meta, art, size=None, blur=0.8, quality=90, shift=(0, 0), wobble=0.0, alpha=False):
    """Resample block art to a model-like picture and return a PIL image."""
    w, h = size or meta["request_px"]
    gh, gw = art.shape[:2]
    yy, xx = np.mgrid[:h, :w] + 0.5
    ux = (xx - shift[0]) * gw / w + wobble * np.sin(2 * np.pi * (xx / w * 2.3 + 0.2))
    uy = (yy - shift[1]) * gh / h + wobble * np.sin(2 * np.pi * (yy / h * 1.7 + 0.4))
    image = Image.fromarray(art[np.floor(uy).astype(int).clip(0, gh - 1), np.floor(ux).astype(int).clip(0, gw - 1)])
    if alpha:
        a = np.asarray(image)
        solid = (a != np.array(meta["key"])).any(-1)
        return Image.fromarray(np.dstack([a * solid[..., None], solid * 255]).astype(np.uint8))
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    if quality:
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=quality)
        image = Image.open(buffer).convert("RGB")
    return image


def answer(request, **options):
    """Fulfil one entry of `next`'s requests list."""
    meta, grid = read_card(request["images"][-1])
    path = Path(request["save_as"])
    path.parent.mkdir(parents=True, exist_ok=True)
    mark = PngInfo()
    mark.add_text("id", uuid.uuid4().hex)  # a real model never returns the same file twice
    render(meta, paint(meta, grid), **options).save(path, pnginfo=mark)
