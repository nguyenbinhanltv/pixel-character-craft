"""Four-legged rig: species proportions + gait -> one mannequin frame (64 px cell)."""
from __future__ import annotations

import copy
import math

import numpy as np

from . import raster as r

(HEAD, MUZZLE, R_EAR, L_EAR, NECK, CHEST, WAIST, RUMP,
 RF, LF, RR, LR, TAIL) = range(1, 14)
TORSO, FACE, EARS = (CHEST, WAIST, RUMP, NECK), (HEAD, MUZZLE), (R_EAR, L_EAR)

WALK_FWD = [1.0, 0.5, 0.0, -0.5, -1.0, -0.45, 0.20, 0.78]
WALK_LIFT = [0.0, 0.0, 0.0, 0.0, 0.04, 0.65, 1.0, 0.38]
WALK_FOLD = [0.0, 0.0, 0.0, 0.0, 0.15, 0.85, 1.0, 0.25]
RUN_F_FWD = [1.0, 0.35, -0.45, -1.0, -0.70, -0.05, 0.62, 0.92]
RUN_F_LIFT = [0.10, 0.0, 0.0, 0.35, 0.95, 1.0, 0.65, 0.28]
RUN_F_FOLD = [0.0, 0.0, 0.0, 0.25, 0.85, 1.0, 0.55, 0.10]
RUN_R_FWD = [-0.95, -0.45, 0.30, 0.95, 0.55, -0.15, -0.78, -1.0]
RUN_R_LIFT = [0.45, 0.95, 0.65, 0.0, 0.0, 0.10, 0.55, 0.85]

EYES = {0: [(-4, 0), (3, 0)], 1: [(-1, 0), (5, -1)], 2: [(4, -1)]}
EYES.update({8 - d: [(-dx - 1, dy) for dx, dy in EYES[d]] for d in (1, 2)})
NOSE = {0: (0, 2), 1: (3, 1), 2: (7, 0), 6: (-7, 0), 7: (-3, 1)}

# name -> (min, max). Outside this range the anatomy stops being drawable.
SLIDERS = {
    "head_scale": (0.7, 1.4), "body_length": (0.6, 1.4), "body_chub": (0.7, 1.4),
    "leg_length": (0.5, 1.4), "muzzle_scale": (0.0, 1.6), "ear_scale": (0.3, 2.2),
    "tail_scale": (0.0, 1.5),
}


def morph(base: dict, sliders: dict) -> dict:
    """Apply anatomy sliders to a species preset. Raises ValueError on bad input."""
    for name, value in sliders.items():
        if name not in SLIDERS:
            raise ValueError(f"unknown slider '{name}'; use one of {', '.join(SLIDERS)}")
        lo, hi = SLIDERS[name]
        if not isinstance(value, (int, float)) or not lo <= value <= hi:
            raise ValueError(f"slider {name}={value} is outside {lo}..{hi}")
    s = {name: float(sliders.get(name, 1.0)) for name in SLIDERS}
    sp = copy.deepcopy(base)

    old = sp["sh_y"] - sp["ankle_y0"]
    rise = max(4.2, old * s["leg_length"]) - old
    for key in ("sh_y", "hip_y", "chest_y", "waist_y", "rump_y", "head_y"):
        sp[key] += rise
    for key in ("L1_f", "L2_f", "L1_r", "L2_r"):
        sp[key] *= s["leg_length"]
    for key in ("stride_f", "stride_r"):
        sp[key] *= max(0.55, min(1.35, s["leg_length"]))
    for key in ("lift_f", "lift_r"):
        sp[key] *= max(0.60, min(1.30, s["leg_length"]))

    for key in ("chest_z", "rump_z", "sh_z", "hip_z", "head_z"):
        sp[key] *= s["body_length"]
    for point in sp["tail_pts"]:
        point[2] += sp["rump_z"] - base["rump_z"]

    for key in ("chest_r", "waist_r", "rump_r"):
        sp[key][0] *= s["body_chub"]
        sp[key][1] *= s["body_chub"]
    for key in ("sh_x", "hip_x"):
        sp[key] *= 0.5 + 0.5 * s["body_chub"]

    sp["head_r"] = [v * s["head_scale"] for v in sp["head_r"]]
    for key in ("ear_x_base", "ear_x_tip", "ear_y_base"):
        sp[key] *= s["head_scale"]
    sp["ear_y_tip"] = sp["ear_y_base"] + (sp["ear_y_tip"] - sp["ear_y_base"]) * s["ear_scale"]
    for key in ("ear_ra", "ear_rb"):
        sp[key] *= max(0.7, min(1.3, 0.5 + 0.5 * s["ear_scale"]))

    m = s["muzzle_scale"]
    if m <= 0.05:
        sp["muzzle_len"], sp["muzzle_r"] = 0.0, [0.0, 0.0, 0.0]
    elif sp["muzzle_len"] <= 0.0:
        if "muzzle_scale" in sliders and m != 1.0:
            sp["muzzle_len"], sp["muzzle_r"] = 4.6 * m, [3.8 * m, 2.6 * m, 3.0 * m]
    else:
        sp["muzzle_len"] *= m
        sp["muzzle_r"] = [v * (0.4 + 0.6 * m) for v in sp["muzzle_r"]]

    root = sp["tail_pts"][0]
    sp["tail_pts"] = [root] + [[root[k] + (p[k] - root[k]) * s["tail_scale"] for k in range(3)]
                               for p in sp["tail_pts"][1:]]
    sp["tail_wag_amp"] *= max(0.5, min(1.5, s["tail_scale"]))
    return sp


def _motion(sp, cycle, f, front):
    """Return body bobs plus (fwd, lift, fold) for RF, LF, RR, LR."""
    a = 2.0 * math.pi * f / 8.0
    if cycle == "idle":
        b = 0.5 - 0.5 * math.cos(a)
        return (0.55 * b, 0.40 * b, 0.60 * b, 0.5 * math.cos(2 * a), 0.35 * b,
                [(0.6, 0, 0), (-0.3, 0, 0), (-0.4, 0, 0), (0.4, 0, 0)])
    if cycle == "walk":
        fs, fl = (0.60, 0.68) if front else (1.0, 1.0)

        def fore(p):
            return sp["stride_f"] * fs * WALK_FWD[p], sp["lift_f"] * fl * WALK_LIFT[p], WALK_FOLD[p]

        def hind(p):
            return sp["stride_r"] * fs * WALK_FWD[p], sp["lift_r"] * fl * WALK_LIFT[p], 0.0

        return (0.40 * math.sin(2 * a), 0.40 * math.sin(2 * a - 0.6), 0.45 * math.sin(2 * a + 0.2),
                0.60 * math.sin(2 * a - 0.8), 0.20 * math.sin(2 * a - 0.3),
                [fore((f + 6) % 8), fore((f + 2) % 8), hind(f % 8), hind((f + 4) % 8)])
    if cycle == "run":
        fs, fl = (0.58, 0.64) if front else (1.0, 1.0)
        stride, lift = sp["run_stride"] * fs, sp["run_lift"] * fl

        def fore(p):
            return stride * RUN_F_FWD[p], lift * RUN_F_LIFT[p], RUN_F_FOLD[p]

        def hind(p):
            return stride * RUN_R_FWD[p], lift * RUN_R_LIFT[p], 0.0

        n = (f + 1) % 8
        return (1.35 * math.sin(a - 0.6) + 0.45, 1.35 * math.sin(a + 1.8) + 0.45,
                1.10 * math.sin(a - 0.8) + 0.35, 1.20 * math.sin(a + 2.4), -0.55 * math.sin(a - 0.5),
                [fore(f % 8), fore(n), hind(f % 8), hind(n)])
    raise KeyError(cycle)


def _front_leg(side, sp, top_y, fwd, lift, fold, idle):
    top = (side * sp["sh_x"], top_y, sp["sh_z"])
    x, floor = side * sp["sh_x"] * (0.96 if idle else 0.88), sp["ankle_y0"]
    y, z = floor + lift, sp["sh_z"] + fwd
    if fold <= 0.05:
        joint = (0.5 * (top[0] + x), 0.52 * top_y + 0.48 * y, 0.52 * sp["sh_z"] + 0.48 * z - 0.12)
        return top, joint, (x, y, z), (x, max(floor - 0.15, y - 0.15), z + 1.5)
    joint, paw = r.two_bone(top, (x, y + 0.30 * fold, z - 1.15 * fold), sp["L1_f"], sp["L2_f"], 1.0, 0.992)
    return top, joint, paw, (paw[0], max(floor, paw[1] - 0.7 * fold), paw[2] + 1.2 * (1.0 - 0.5 * fold))


def _hind_leg(side, sp, top_y, fwd, lift, _fold, idle):
    top = (side * sp["hip_x"], top_y, sp["hip_z"])
    x, floor = side * sp["hip_x"] * (0.96 if idle else 0.88), sp["ankle_y0"]
    joint, paw = r.two_bone(top, (x, floor + lift, sp["hip_z"] + fwd), sp["L1_r"], sp["L2_r"], -1.0, 0.992)
    return top, joint, paw, (paw[0], max(floor - 0.15, paw[1] - (0.4 if lift > 0.5 else 0.15)), paw[2] + 1.55)


def render(sp: dict, cycle: str, frame: int, cv: r.Canvas, dir_num: int, yaw: float):
    a = 2.0 * math.pi * frame / 8.0
    front_bob, rear_bob, head_bob, tail_bob, perk, legs = _motion(sp, cycle, frame, dir_num in (0, 4))
    body = r.yaw_matrix(yaw)

    cv.ellipsoid((0.0, sp["chest_y"] + front_bob, sp["chest_z"]), sp["chest_r"], body, CHEST, r.RIGHT)
    cv.ellipsoid((0.0, sp["waist_y"] + 0.5 * (front_bob + rear_bob), sp["waist_z"]), sp["waist_r"], body, WAIST, r.MID, 0.05)
    cv.ellipsoid((0.0, sp["rump_y"] + rear_bob, sp["rump_z"]), sp["rump_r"], body, RUMP, r.RIGHT)
    cv.capsule((0.0, sp["chest_y"] + 1.2 + front_bob, sp["chest_z"] + 1.0),
               (0.0, sp["head_y"] - 2.6 + head_bob, sp["head_z"] - 1.2), 4.6, 4.2, body, NECK, r.RIGHT, 0.06, 10)
    head = (0.0, sp["head_y"] + head_bob, sp["head_z"])
    cv.ellipsoid(head, sp["head_r"], body, HEAD, r.MID, 0.35)
    if sp["muzzle_len"] > 0.0:
        cv.ellipsoid((0.0, sp["head_y"] - 1.9 + head_bob, sp["head_z"] + sp["muzzle_len"]),
                     sp["muzzle_r"], body, MUZZLE, r.RIGHT, 0.38)
    for side, part, color in ((-1.0, R_EAR, r.RIGHT), (1.0, L_EAR, r.LEFT)):
        cv.capsule((side * sp["ear_x_base"], sp["head_y"] + sp["ear_y_base"] + head_bob, sp["head_z"] + sp["ear_z_base"]),
                   (side * sp["ear_x_tip"], sp["head_y"] + sp["ear_y_tip"] + head_bob + perk, sp["head_z"] + sp["ear_z_tip"]),
                   sp["ear_ra"], sp["ear_rb"], body, part, color, 0.25, 10)

    tail = []
    for i, (x, y, z) in enumerate(sp["tail_pts"]):
        u = i / float(max(1, len(sp["tail_pts"]) - 1))
        tail.append((x + sp["tail_wag_amp"] * u ** 1.35 * math.sin(a - 0.55 * u),
                     sp["rump_y"] + y + rear_bob + tail_bob * u, z + 0.75 * u * math.cos(2.0 * a - 0.5 * u)))
    for i in range(len(tail) - 1):
        cv.capsule(tail[i], tail[i + 1], sp["tail_r"][i], sp["tail_r"][i + 1], body, TAIL, r.MID, 0.10 + 0.02 * i, 10)

    idle = cycle == "idle"
    for (side, part, color, build, base, bob), leg in zip((
            (-1.0, RF, r.RIGHT, _front_leg, sp["sh_y"], front_bob), (1.0, LF, r.LEFT, _front_leg, sp["sh_y"], front_bob),
            (-1.0, RR, r.RIGHT, _hind_leg, sp["hip_y"], rear_bob), (1.0, LR, r.LEFT, _hind_leg, sp["hip_y"], rear_bob)), legs):
        top, joint, paw, toe = build(side, sp, base + bob, *leg, idle)
        which = "f" if part in (RF, LF) else "r"
        cv.capsule(top, joint, sp["leg_ra_" + which], sp["leg_rb_" + which], body, part, color, 0.14, 10)
        cv.capsule(joint, paw, sp["leg_rb_" + which], 1.9, body, part, color, 0.16, 10)
        cv.capsule(paw, toe, 2.05, 1.85, body, part, color, 0.18, 6)
    return _finish(cv, dir_num, cv.project(body @ np.asarray(head)))


def _finish(cv: r.Canvas, dir_num: int, head_px):
    cv.prune_spurs()
    part, mask = cv.part, cv.part > 0
    crease = np.zeros_like(mask)
    for _, other, z in cv.neighbours():
        torso = np.isin(part, TORSO) & np.isin(other, TORSO)
        face = np.isin(part, FACE) & np.isin(other, FACE)
        ear = (np.isin(part, EARS) & (other == HEAD)) | ((part == HEAD) & np.isin(other, EARS))
        chin = ~np.isin(part, FACE) & np.isin(other, FACE) & (z > cv.z + 1.2)
        split = mask & (other > 0) & (other != part) & ~torso & ~face & ~ear & (z > cv.z + 2.6)
        crease |= chin | split | (ear & (z > cv.z + 3.2))
    if dir_num in (0, 4):
        for right, left in ((RF, LF), (RR, LR)):
            seam = np.zeros_like(crease)
            for dx in (-1, 1):
                seam |= (part == left) & np.roll(part == right, dx, 1) & ~crease & ~np.roll(crease, dx, 1)
            crease |= seam
    fore, hind = np.isin(part, (RF, LF)), np.isin(part, (RR, LR))
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        crease |= fore & r.roll(hind, dy, dx) & ~crease & ~r.roll(crease, dy, dx)

    image = cv.ink(crease)
    hx, hy = int(round(head_px[0] - 0.5)), int(round(head_px[1] - 0.5))
    for dx, dy in EYES.get(dir_num, ()):
        x, y = hx + dx, hy + dy
        if np.all(np.isin(part[y:y + 2, x:x + 2], FACE)):
            image[y:y + 2, x:x + 2] = r.OUTLINE
    if dir_num in NOSE:
        x, y = hx + NOSE[dir_num][0], hy + NOSE[dir_num][1]
        if part[y, x] in FACE:
            image[y, x] = r.OUTLINE
            if dir_num == 0 and part[y, x - 1] in FACE:
                image[y, x - 1] = r.OUTLINE
    return cv.crop(image)
