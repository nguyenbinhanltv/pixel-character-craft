"""Assemble frames into sheets: shared palette, mirroring, previews and engine files."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image


def build_palette(cells: list, count: int) -> np.ndarray:
    """Pick up to `count` colours. Seeds are spread apart first, so a rare but distinct colour
    (an eye catchlight, a gem) keeps its own entry instead of being averaged away."""
    pixels = np.concatenate([c[c[..., 3] > 0][:, :3] for c in cells]).astype(np.int32)
    coarse, inverse, weight = np.unique(pixels // 6, axis=0, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    points = np.stack([np.bincount(inverse, pixels[:, k]) / weight for k in range(3)], axis=1)
    keep = weight >= max(1, len(pixels) // 20000)
    points, weight = points[keep], weight[keep].astype(float)
    axes = np.array([0.55, 0.77, 0.34])  # rough luma sensitivity
    p = points * axes
    seeds = [int(weight.argmax())]
    dist = ((p - p[seeds[0]]) ** 2).sum(1)
    while len(seeds) < min(count, len(p)):
        i = int((dist * weight ** 0.35).argmax())
        if dist[i] < 16:
            break
        seeds.append(i)
        dist = np.minimum(dist, ((p - p[i]) ** 2).sum(1))
    centers = p[seeds]
    for _ in range(8):
        owner = ((p[:, None] - centers) ** 2).sum(-1).argmin(1)
        for k in range(len(centers)):
            mine = owner == k
            if mine.any():
                centers[k] = np.average(p[mine], axis=0, weights=weight[mine])
    return np.unique(np.round(centers / axes).clip(0, 255).astype(np.uint8), axis=0)


def snap(cell: np.ndarray, palette: np.ndarray) -> np.ndarray:
    out, mask = cell.copy(), cell[..., 3] > 0
    axes = np.array([0.55, 0.77, 0.34])
    d = (((cell[mask][:, None, :3].astype(float) - palette) * axes) ** 2).sum(-1)
    out[mask, :3] = palette[d.argmin(1)]
    out[~mask] = 0
    return out


def assemble(rows: list) -> np.ndarray:
    """rows: list of frame lists, all the same cell size."""
    return np.concatenate([np.concatenate(frames, axis=1) for frames in rows], axis=0)


def _backdrop(h: int, w: int) -> np.ndarray:
    yy, xx = np.mgrid[:h, :w]
    tone = np.where((yy // 8 + xx // 8) % 2, 96, 112).astype(np.uint8)
    return np.dstack([tone, tone, tone + 6])


def _flatten(cell: np.ndarray) -> np.ndarray:
    out, m = _backdrop(*cell.shape[:2]), cell[..., 3] > 0
    out[m] = cell[m][:, :3]
    return out


def preview_png(path: Path, sheet: np.ndarray, limit: int = 1600) -> None:
    image = Image.fromarray(_flatten(sheet))
    scale = max(1, min(4, limit // max(image.size)))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.resize((image.width * scale, image.height * scale), Image.NEAREST).save(path)


def preview_gif(path: Path, rows: list, fps: float, scale: int = 3) -> None:
    """All directions side by side, playing in place."""
    frames = []
    for i in range(len(rows[0])):
        strip = np.concatenate([_flatten(row[i]) for row in rows], axis=1)
        im = Image.fromarray(strip)
        frames.append(im.resize((im.width * scale, im.height * scale), Image.NEAREST).quantize(128, dither=Image.Dither.NONE))
    path.parent.mkdir(parents=True, exist_ok=True)
    extra = {"save_all": True, "append_images": frames[1:]} if len(frames) > 1 else {}
    frames[0].save(path, duration=round(1000 / fps), loop=0, disposal=2, **extra)


def aseprite_json(name: str, cycle: str, spec: dict, cell: int, foot: list, dirs: list, extra: dict) -> dict:
    """Aseprite 'array' layout with index file names (the form Phaser expects) and the pivot in `slices`."""
    n, ms = spec["frames"], round(1000 / spec["fps"])
    frames, tags = [], []
    for r, d in enumerate(dirs):
        for f in range(n):
            frames.append({"filename": str(r * n + f), "frame": {"x": f * cell, "y": r * cell, "w": cell, "h": cell},
                           "rotated": False, "trimmed": False, "spriteSourceSize": {"x": 0, "y": 0, "w": cell, "h": cell},
                           "sourceSize": {"w": cell, "h": cell}, "duration": ms})
        tags.append({"name": f"{cycle}_{d}", "from": r * n, "to": r * n + n - 1, "direction": "forward"})
    pivot = [{"frame": 0, "bounds": {"x": 0, "y": 0, "w": cell, "h": cell}, "pivot": {"x": foot[0], "y": foot[1]}}]
    return {"frames": frames, "meta": {
        "app": "pixel-character-sprites", "version": "1", "image": f"{name}.png", "format": "RGBA8888",
        "size": {"w": n * cell, "h": len(dirs) * cell}, "scale": "1", "frameTags": tags,
        "slices": [{"name": "ground", "color": "#0000ffff", "keys": pivot}],
        "sprite": {"cycle": cycle, "cell": cell, "pivot": {"x": foot[0], "y": foot[1]}, "fps": spec["fps"], "loop": spec["loop"],
                   "directions": dirs, **extra}}}


def godot_tres(sheets: list) -> str:
    """One Godot 4 SpriteFrames resource holding every cycle and direction."""
    head, atlas, anims = [], [], []
    for i, s in enumerate(sheets, 1):
        head.append(f'[ext_resource type="Texture2D" path="{s["image"]}" id="{i}"]')
    k = 0
    for i, s in enumerate(sheets, 1):
        c = s["cell"]
        for r, d in enumerate(s["dirs"]):
            refs = []
            for f in range(s["frames"]):
                k += 1
                atlas.append(f'[sub_resource type="AtlasTexture" id="a{k}"]\natlas = ExtResource("{i}")\n'
                             f'region = Rect2({f * c}, {r * c}, {c}, {c})')
                refs.append('{\n"duration": 1.0,\n"texture": SubResource("a%d")\n}' % k)
            anims.append('{\n"frames": [%s],\n"loop": %s,\n"name": &"%s_%s",\n"speed": %s\n}'
                         % (", ".join(refs), "true" if s["loop"] else "false", s["cycle"], d, float(s["fps"])))
    return (f'[gd_resource type="SpriteFrames" load_steps={k + len(sheets) + 1} format=3]\n\n'
            + "\n".join(head) + "\n\n" + "\n\n".join(atlas) + "\n\n[resource]\nanimations = [" + ", ".join(anims) + "]\n")
