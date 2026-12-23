"""Humanoid rig: profile proportions + pose -> one mannequin frame.

A pose is a plain dict (see references/extending.md). Lengths are fractions of the leg length so
one pose works for every body profile; angles are degrees.
"""
from __future__ import annotations

import math

import numpy as np

from . import raster as r

HEAD, CHEST, WAIST, R_ARM, L_ARM, R_LEG, L_LEG, NECK, WEAPON = range(1, 10)

RIG_DEFAULTS = {
    "neck_r": 0.0, "arm_out_mult": 1.0, "stance_x": None, "walk_foot_x_scale": 0.78,
    "front_stride_scale": 0.88, "front_lift_scale": 0.92,
    "thigh": 0.535, "shin": 0.495, "leg_slack": 0.0, "toe_drop": 0.35,
    "elbow_out": None, "hand_out": None, "arm_lean": 0.30, "head_z": 0.0, "fist": 0.0,
    "arm_bias": [[0.18, 0.22, 0.0], [0.18, 0.22, 0.0]], "head_bias": 0.45, "prop_bias": 0.5,
}

# Eight-phase walk: contact, down, passing, up, toe-off, lift, swing, reach.
WALK_FWD = [0.96, 0.44, -0.08, -0.66, -0.96, -0.54, 0.08, 0.66]
WALK_LIFT = [0.0, 0.0, 0.0, 0.04, 0.14, 0.64, 0.88, 0.34]
WALK_TOE = [12.0, 0.0, 0.0, -18.0, -26.0, -16.0, -6.0, 6.0]
WALK_BOB = [-0.15, -1.0, 0.12, 0.95, -0.15, -1.0, 0.12, 0.95]
REST = ({}, {})  # right and left limb with nothing set


def rig_config(profile: dict) -> dict:
    rig = {**RIG_DEFAULTS, **profile["rig"]}
    rig.setdefault("unit", profile["cell"] / 64.0)
    if rig.get("ankle_r") is None:
        rig["ankle_r"] = rig["foot_r"]
    return rig


def _arm(swing=0.0, elbow=16.0, out=0.0, inward=0.0):
    return {"swing": swing, "elbow": elbow, "out": out, "in": inward}


def _leg(fwd=0.0, lift=0.0, toe=0.0, side=None):
    return {"fwd": fwd, "lift": lift, "toe": toe, "side": side}


def gait(rig: dict, cycle: str, frame: int, dir_num: int) -> dict:
    """Procedural idle / walk / run. Returns a pose in pixels (`px: True`)."""
    a = 2.0 * math.pi * frame / 8.0
    front = dir_num in (0, 4)
    if cycle == "idle":
        breath = 0.5 - 0.5 * math.cos(a)
        # Sink from the full height: the legs cannot reach any higher, so rising would lift the feet.
        return {"px": True, "bob": -rig["idle_bob"] * breath, "stance": "wide",
                "legs": [_leg(-rig["idle_stagger"]), _leg(rig["idle_stagger"])],
                "arms": [_arm(5.0 - 3.0 * breath, 16.0 + 4.0 * breath),
                         _arm(-5.0 + 3.0 * breath, 16.0 + 4.0 * breath)],
                "elbow_out": 0.45 * rig["unit"]}
    c = math.cos(a)
    if cycle == "walk":
        stride = rig["walk_stride"] * (rig["front_stride_scale"] if front else 1.0)
        lift = rig["walk_lift"] * (rig["front_lift_scale"] if front else 1.0)
        lag = math.cos(a - 2.0 * math.pi * 0.45 / 8.0)

        def leg(p):
            return _leg(stride * WALK_FWD[p], lift * WALK_LIFT[p], WALK_TOE[p])

        def arm(swing, curl):
            return _arm(rig["walk_arm_amp"] * (swing if swing >= 0 else swing * 0.72), 16.0 + 22.0 * curl)

        return {"px": True, "bob": rig["walk_bob"] * WALK_BOB[frame % 8], "stance": "inline",
                "lean": 3.2 + math.cos(2.0 * a), "head_lean": 3.2 * 0.45, "twist": 5.5 * c,
                "legs": [leg(frame % 8), leg((frame + 4) % 8)],
                "arms": [arm(-c, 0.5 - 0.5 * lag), arm(-math.cos(a + math.pi), 0.5 + 0.5 * lag)],
                "elbow_out": 0.75 * rig["unit"] * rig["arm_out_mult"]}
    if cycle == "run":
        stride = rig["run_stride"] * (min(0.84, rig.get("run_front_stride", rig["front_stride_scale"] + 0.08)) if front else 1.0)
        lift = rig["run_lift"] * (min(0.95, rig.get("run_front_lift", rig["front_lift_scale"] + 0.08)) if front else 1.0)
        air = max(0.0, -math.sin(2.0 * a)) * lift * 0.22

        def leg(cos_p, swing):
            up = max(lift * swing ** 0.78 + air, max(0.0, -cos_p) * lift * 0.52 + air)
            return _leg(stride * cos_p, up, -22.0 * swing + 10.0 * max(0.0, cos_p))

        cl = math.cos(a + math.pi)
        return {"px": True, "bob": 0.35 * rig["unit"] - rig["run_bob"] * math.sin(2.0 * a), "stance": "inline",
                "lean": rig["run_lean"] + 2.5 * math.cos(2.0 * a), "head_lean": rig["run_lean"] * 0.45,
                "twist": 16.0 * c,
                "legs": [leg(c, max(0.0, -math.sin(a))), leg(cl, max(0.0, math.sin(a)))],
                "arms": [_arm(-rig["run_arm_amp"] * c, 62.0 + 14.0 * max(0.0, -c)),
                         _arm(-rig["run_arm_amp"] * cl, 62.0 + 14.0 * max(0.0, -cl))],
                "elbow_out": 0.85 * rig["unit"] * rig["arm_out_mult"]}
    raise KeyError(cycle)


def _tilt(p, pivot, twist, lean):
    """Twist about y, then lean about x, both around `pivot`."""
    x, y, z = p[0] - pivot[0], p[1] - pivot[1], p[2] - pivot[2]
    t, l = math.radians(twist), math.radians(lean)
    x, z = x * math.cos(t) - z * math.sin(t), x * math.sin(t) + z * math.cos(t)
    y, z = y * math.cos(l) - z * math.sin(l), y * math.sin(l) + z * math.cos(l)
    return pivot[0] + x, pivot[1] + y, pivot[2] + z


def render(rig: dict, pose: dict, canvas: r.Canvas, dir_num: int, yaw: float, head_yaw=None):
    """Draw one posed frame and return the cell image (RGBA array)."""
    leg_len = rig["hip_y"] + rig["leg_slack"] - rig["ankle_y0"]
    k = 1.0 if pose.get("px") else leg_len
    unit = rig["unit"]
    bob = pose.get("bob", 0.0) * k
    lean, twist = pose.get("lean", 0.0), pose.get("twist", 0.0)
    hip_y = rig["hip_y"] + bob
    pivot = (0.0, hip_y, 0.0)

    pitch = pose.get("pitch", 0.0)
    if pose.get("lying"):  # on the back, tilted just enough for heels and head to rest on the ground
        pitch = math.degrees(math.asin((rig["head_ry"] - rig["ankle_r"]) / (rig["head_y"] - rig["ankle_y0"]))) - 90.0
    root = r.roll_matrix(pose.get("roll", 0.0)) @ r.pitch_matrix(pitch)
    lift = np.array([0.0, pose.get("rise", 0.0) * k, pose.get("slide", 0.0) * k])
    anchor = np.array([0.0, rig["ankle_y0"], 0.0])
    moved = bool(pose.get("roll") or pitch or lift.any())

    def place(p):
        return root @ (np.asarray(p, dtype=float) - anchor) + anchor + lift if moved else p

    body = r.yaw_matrix(yaw)
    turned = body @ root if moved else body

    def blob(p, radii, part, color, bias=0.0):
        """Oriented ellipsoid; `turned` already contains the root rotation."""
        q = place(p)
        canvas.ellipsoid(root.T @ np.asarray(q, dtype=float) if moved else q, radii, turned, part, color, bias)

    def tube(a, b, ra, rb, part, color, bias=0.0):
        canvas.capsule(place(a), place(b), ra, rb, body, part, color, bias)

    # torso
    chest = _tilt((0.0, rig["chest_y"] + bob, 0.0), pivot, 0.0, lean)
    waist = _tilt((0.0, rig["waist_y"] + bob, 0.0), pivot, 0.0, lean)
    blob(chest, (rig["chest_rx"], rig["chest_ry"], rig["chest_rz"]), CHEST, r.MID)
    blob(waist, (rig["waist_rx"], rig["waist_ry"], rig["waist_rz"]), WAIST, r.MID, 0.06)
    if rig["neck_r"] > 0.0:
        collar = _tilt((0.0, rig["sh_y"] + 2.2 + bob, 0.0), pivot, 0.0, lean)
        blob(collar, (rig["chest_rx"] * 0.88, 3.6, rig["chest_rz"] * 0.85), CHEST, r.MID, 0.04)
        neck = _tilt((0.0, rig["head_y"] - rig["head_ry"] + 0.4 + bob, 0.0), pivot, 0.0, lean)
        blob(neck, (rig["neck_r"], 3.4, rig["neck_r"]), NECK, r.RIGHT, 0.08)

    # head
    head = _tilt((0.0, rig["head_y"] + bob, rig["head_z"]), pivot, 0.0, pose.get("head_lean", lean * 0.6))
    radii = (rig["head_rx"], rig["head_ry"], rig["head_rz"])
    head_basis = body if head_yaw is None else r.yaw_matrix(head_yaw)
    head_world = body @ np.asarray(place(head), dtype=float)
    canvas.ellipsoid(head_basis.T @ head_world, radii, head_basis, HEAD, r.MID, rig["head_bias"])

    # legs: index 0 = right (screen-left when facing the viewer), 1 = left
    for side, spec, part, color in ((-1.0, pose["legs"][0], R_LEG, r.RIGHT), (1.0, pose["legs"][1], L_LEG, r.LEFT)):
        hip = _tilt((side * rig["hip_x"], hip_y, 0.0), pivot, -twist * 0.45, 0.0)
        if spec.get("side") is not None:
            foot_x = side * (rig["hip_x"] + spec["side"] * k)
        elif pose.get("stance") == "inline":
            foot_x = side * rig["hip_x"] * rig["walk_foot_x_scale"]
        else:
            foot_x = side * (rig["hip_x"] + (0.3 * unit if rig["stance_x"] is None else rig["stance_x"]))
        ankle = (foot_x, rig["ankle_y0"] + spec.get("lift", 0.0) * k, spec.get("fwd", 0.0) * k)
        knee, ankle = r.two_bone(hip, ankle, leg_len * rig["thigh"], leg_len * rig["shin"])
        t = math.radians(spec.get("toe", 0.0))
        toe = (ankle[0],
               max(rig["ankle_y0"] - rig["toe_drop"], ankle[1] - rig["toe_drop"] + rig["toe_len"] * math.sin(t)),
               ankle[2] + rig["toe_len"] * math.cos(t))
        tube(hip, knee, rig["leg_ra"], rig["leg_rb"], part, color)
        tube(knee, ankle, rig["leg_rb"], rig["ankle_r"], part, color)
        tube(ankle, toe, rig["foot_r"], rig["foot_r"] * rig.get("toe_taper", 0.88), part, color)

    # arms
    elbow_out = rig["elbow_out"] if rig["elbow_out"] is not None else pose.get("elbow_out", 0.6 * unit)
    hand_out = rig["hand_out"] if rig["hand_out"] is not None else 0.15 * unit
    hands = []
    for i, (side, part, color) in enumerate(((-1.0, R_ARM, r.RIGHT), (1.0, L_ARM, r.LEFT))):
        spec = pose.get("arms", REST)[i]
        shoulder = _tilt((side * rig["sh_x"], rig["sh_y"] + bob, 0.0), pivot, twist, lean)
        a1 = math.radians(spec.get("swing", 0.0) + lean * rig["arm_lean"])
        a2 = a1 + math.radians(spec.get("elbow", 16.0))
        o1 = math.radians(spec.get("out", 0.0))
        o2 = o1 - math.radians(spec.get("in", 0.0))
        elbow = (shoulder[0] + side * (elbow_out + rig["upper_arm"] * math.sin(o1)),
                 shoulder[1] - rig["upper_arm"] * math.cos(a1) * math.cos(o1),
                 shoulder[2] + rig["upper_arm"] * math.sin(a1) * math.cos(o1))
        fore = np.array([side * math.sin(o2), -math.cos(a2) * math.cos(o2), math.sin(a2) * math.cos(o2)])
        hand = (elbow[0] + side * hand_out + rig["fore_arm"] * fore[0],
                elbow[1] + rig["fore_arm"] * fore[1], elbow[2] + rig["fore_arm"] * fore[2])
        b1, b2, b3 = rig["arm_bias"][i]
        tube(shoulder, elbow, rig["arm_ra"], rig["arm_rb"], part, color, b1)
        if rig["fist"]:
            tube(elbow, hand, rig["arm_rb"], rig["arm_rb"] * 1.05, part, color, b2)
            h = rig["hand_r"]
            blob(hand, (h, h * 0.95, h), part, color, b3)
        else:
            tube(elbow, hand, rig["arm_rb"], rig["hand_r"], part, color, b2)
        hands.append((np.asarray(hand, dtype=float), a2, o2, side))

    weapon, covered = pose.get("weapon"), None
    if weapon:
        hand, _, o2, side = hands[0 if weapon.get("hand", "right") == "right" else 1]
        a3, o3 = math.radians(weapon.get("aim", 90.0)), o2 + math.radians(weapon.get("out", 0.0))
        axis = np.array([side * math.sin(o3), -math.cos(a3) * math.cos(o3), math.sin(a3) * math.cos(o3)])
        size = weapon.get("length", 1.0) * leg_len
        back = weapon.get("back", 0.15) * leg_len
        near = (body @ np.asarray(place(hand), dtype=float))[2] > (body @ np.asarray(place(chest), dtype=float))[2]

        def rod(bias):
            tube(hand - axis * back, hand + axis * size, 1.15 * max(0.8, unit), 0.8 * max(0.8, unit), WEAPON, r.PROP, bias)

        rod(rig["prop_bias"] if near else 0.5)
        # Draw it again in front of everything, only to learn where the body covers it.
        kept = canvas.part.copy(), canvas.z.copy(), canvas.rgba.copy()
        rod(1e4)
        covered = (canvas.part == WEAPON) & ~np.isin(kept[0], (0, WEAPON))
        if (kept[0] == WEAPON).sum() >= 4:  # the hand that holds it hides the grip; that needs no mark
            covered &= kept[0] != (R_ARM if side < 0 else L_ARM)
        canvas.part, canvas.z, canvas.rgba = kept

    if abs(pitch) > 40 or pose.get("head_lean", 0.0) > 30:
        dir_num = -1  # lying down or bowing: upright eye positions would mislead the image model
    return _finish(canvas, rig, dir_num, head_world, covered)


def _finish(cv: r.Canvas, rig: dict, dir_num: int, head_world, covered=None):
    cv.prune_spurs()
    part, mask = cv.part, cv.part > 0
    crease = np.zeros_like(mask)
    for dy, other, z in cv.neighbours():
        smooth = (((part == CHEST) & np.isin(other, (WAIST, NECK)))
                  | (np.isin(part, (WAIST, NECK)) & (other == CHEST)))
        chin = (part != HEAD) & (other == HEAD) & (dy == -1) & (z > cv.z + 1.0)
        split = mask & (other > 0) & (other != part) & ~smooth & (z > cv.z + rig["crease_dz"])
        crease |= chin | split
    if dir_num in (0, 4):
        crease |= _front_seams(part, crease, rig)
    image = cv.ink(crease)
    if covered is not None:
        image[covered & (cv.part > 0)] = r.PROP_BEHIND
    eyes = rig["eyes"].get(str(dir_num))
    if eyes:
        sx, sy, _ = cv.project(head_world)
        hx, hy = int(round(sx - 0.5)), int(round(sy - 0.5))
        ew, eh = rig["eye_w"], rig["eye_h"]
        for dx, dy in eyes:
            x, y = hx + dx, hy + dy
            if np.all(part[y:y + eh, x:x + ew] == HEAD):
                image[y:y + eh, x:x + ew] = r.OUTLINE
    return cv.crop(image)


def _front_seams(part, crease, rig):
    """Front/back views have almost equal depth, so separate arms and thighs explicitly."""
    seams = np.zeros_like(crease)
    rows = np.where(part == CHEST)[0]
    if len(rows):
        below = np.arange(part.shape[0])[:, None] >= rows.min() + max(1, int(round(2.0 * rig["unit"])))
        torso, arms = np.isin(part, (CHEST, WAIST)), np.isin(part, (R_ARM, L_ARM))
        for dx in (-1, 1):
            seams |= torso & np.roll(arms, dx, 1) & below & ~crease & ~np.roll(crease, dx, 1)
    legs = np.zeros_like(crease)
    base = crease | seams
    for dx in (-1, 1):
        legs |= (part == L_LEG) & np.roll(part == R_LEG, dx, 1) & ~base & ~np.roll(base, dx, 1)
    return seams | legs
