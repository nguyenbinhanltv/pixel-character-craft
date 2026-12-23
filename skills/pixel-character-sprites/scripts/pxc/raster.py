"""Tiny z-buffered renderer that turns ellipsoids and capsules into outlined pixel art.

Coordinates: local body space is +x = the character's left, +y = up, +z = forward. The
canvas is rendered with padding on every side so that pixels falling outside the final
cell can be counted and reported instead of silently disappearing.
"""
from __future__ import annotations

import math

import numpy as np

OUTLINE = (18, 18, 22, 255)
LEFT = (94, 98, 107, 255)      # the character's LEFT limbs
MID = (156, 160, 166, 255)     # head, torso, tail
RIGHT = (216, 220, 227, 255)   # the character's RIGHT limbs
PROP = (232, 150, 40, 255)     # weapon guide where it is in plain sight
PROP_BEHIND = (128, 72, 16, 255)  # the same guide where the body covers it

PAD = 48


def yaw_matrix(deg: float) -> np.ndarray:
    a = math.radians(deg)
    s, c = math.sin(a), math.cos(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def pitch_matrix(deg: float) -> np.ndarray:
    """Rotate about the local x axis; positive tips the body forward."""
    a = math.radians(deg)
    s, c = math.sin(a), math.cos(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def roll_matrix(deg: float) -> np.ndarray:
    a = math.radians(deg)
    s, c = math.sin(a), math.cos(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def roll(mask: np.ndarray, dy: int, dx: int) -> np.ndarray:
    return np.roll(np.roll(mask, dy, axis=0), dx, axis=1)


class Canvas:
    def __init__(self, cell, foot_x: float, foot_y: float, pitch_sin: float):
        self.cell_w, self.cell_h = cell
        self.w, self.h = self.cell_w + 2 * PAD, self.cell_h + 2 * PAD
        self.cx, self.cy = foot_x + PAD, foot_y + PAD
        self.psin, self.pcos = pitch_sin, math.sqrt(1.0 - pitch_sin * pitch_sin)
        self.z = np.full((self.h, self.w), -1e9, dtype=np.float32)
        self.part = np.zeros((self.h, self.w), dtype=np.int16)
        self.rgba = np.zeros((self.h, self.w, 4), dtype=np.uint8)
        self.dropped = 0

    def project(self, world):
        x, y, z = world
        return (self.cx + x, self.cy - y * self.pcos + z * self.psin,
                z * self.pcos + y * self.psin)

    def ellipsoid(self, center, radii, basis, part, color, bias=0.0):
        rx, ry, rz = radii
        if min(radii) <= 0.1:
            return
        sx, sy, depth = self.project(basis @ np.asarray(center, dtype=float))
        reach = max(radii) + 2.0
        x0, x1 = max(1, math.floor(sx - reach)), min(self.w - 2, math.ceil(sx + reach))
        y0, y1 = max(1, math.floor(sy - reach)), min(self.h - 2, math.ceil(sy + reach))
        if x0 > x1 or y0 > y1:
            return
        # Ray-ellipsoid intersection. The offset is a sum of an x part and a y part, so each body
        # axis needs one row, one column and a broadcast instead of a full 3-D grid.
        view = basis.T @ np.array([0.0, self.psin, self.pcos])
        inv = (1.0 / (rx * rx), 1.0 / (ry * ry), 1.0 / (rz * rz))
        dx = np.arange(x0, x1 + 1) + 0.5 - sx
        dy = (np.arange(y0, y1 + 1) + 0.5 - sy)[:, None]
        a = b = 0.0
        c = -1.0
        for k in range(3):
            offset = dx * basis[0, k] + dy * (self.psin * basis[2, k] - self.pcos * basis[1, k])
            a += float(view[k] * view[k] * inv[k])
            b = b + offset * (2.0 * view[k] * inv[k])
            c = c + offset * offset * inv[k]
        disc = b * b - 4.0 * a * c
        hit = disc >= 0.0
        z = np.where(hit, depth + (-b + np.sqrt(np.maximum(disc, 0.0))) / (2.0 * a) + bias, -1e9)
        window = (slice(y0, y1 + 1), slice(x0, x1 + 1))
        win = hit & (z > self.z[window])
        self.z[window][win] = z[win]
        self.part[window][win] = part
        self.rgba[window][win] = color

    def capsule(self, a, b, ra, rb, basis, part, color, bias=0.0, steps=14):
        for i in range(steps + 1):
            u = i / float(steps)
            r = ra + (rb - ra) * u
            self.ellipsoid([a[k] + (b[k] - a[k]) * u for k in range(3)], (r, r, r),
                           basis, part, color, bias)

    # -- outlining ------------------------------------------------------------------
    def prune_spurs(self):
        mask = self.part > 0
        n = sum(roll(mask, dy, dx).astype(int) for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        spur = mask & (n <= 1)
        self.part[spur], self.rgba[spur], self.z[spur] = 0, 0, -1e9

    def neighbours(self):
        for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            yield dy, roll(self.part, dy, dx), roll(self.z, dy, dx)

    def ink(self, crease: np.ndarray) -> np.ndarray:
        """Return the outlined image. `crease` marks interior separation lines."""
        mask = self.part > 0
        ring = np.zeros_like(mask)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ring |= roll(mask, dy, dx)
        ring &= ~mask
        dark = ring | crease
        near = sum(roll(dark, dy, dx).astype(int)
                   for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx)
        out = self.rgba.copy()
        out[crease & (near >= 1)] = OUTLINE
        out[ring] = OUTLINE
        return out

    def crop(self, image: np.ndarray) -> np.ndarray:
        """Cut the cell out of the padded canvas and record how many pixels were lost."""
        inside = image[PAD:PAD + self.cell_h, PAD:PAD + self.cell_w].copy()
        self.dropped = int((image[..., 3] > 0).sum() - (inside[..., 3] > 0).sum())
        return inside


def two_bone(top, end, upper, lower, bend=1.0, reach=0.996):
    """Analytic 2-bone IK in the sagittal (y, z) plane. bend=+1 folds the joint forward."""
    dy, dz = end[1] - top[1], end[2] - top[2]
    dist = math.hypot(dy, dz)
    longest, shortest = (upper + lower) * reach, abs(upper - lower) + 0.5
    if dist > longest:
        k = longest / dist
        dy, dz, dist = dy * k, dz * k, longest
        end = (end[0], top[1] + dy, top[2] + dz)
    elif dist < shortest:
        dist = shortest
    cos_a = max(-1.0, min(1.0, (upper * upper + dist * dist - lower * lower) / (2.0 * upper * dist)))
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    uy, uz = dy / dist, dz / dist
    py, pz = uz, -uy
    if pz * bend < 0.0:
        py, pz = -py, -pz
    joint = (0.5 * (top[0] + end[0]),
             top[1] + upper * (uy * cos_a + py * sin_a),
             top[2] + upper * (uz * cos_a + pz * sin_a))
    return joint, end
