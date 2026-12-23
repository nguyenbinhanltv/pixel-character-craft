"""Fill the prompt templates in assets/prompts from the job and the card sidecar."""
from __future__ import annotations

from . import library as lib

FACING = {
    "S": "toward the viewer; both eyes visible.",
    "SE": "three-quarter front, turned to the lower right.",
    "E": "right-facing profile; one eye visible.",
    "NE": "three-quarter back, turned away to the upper right. Back of the head only: no eyes, no face.",
    "N": "straight away from the viewer. Back of the head only: no eyes, no face.",
    "NW": "three-quarter back, turned away to the upper left. Back of the head only: no eyes, no face.",
    "W": "left-facing profile; one eye visible.",
    "SW": "three-quarter front, turned to the lower left.",
}
# Side views of a big-head chibi turn the face toward the viewer.
HALF_FACING = {"E": "turned to the right with a three-quarter face; both eyes visible.",
               "W": "turned to the left with a three-quarter face; both eyes visible."}
LYING = {"S": "lying on the back, face up, feet nearest the viewer.", "N": "lying on the back, face up, head nearest the viewer.",
         "E": "lying on the back, face up, head to the left, feet to the right.", "W": "lying on the back, face up, head to the right, feet to the left.",
         "SE": "lying on the back, face up, head to the upper left.", "SW": "lying on the back, face up, head to the upper right.",
         "NE": "lying on the back, face up, head to the lower left.", "NW": "lying on the back, face up, head to the lower right."}
CAMERA = {"iso8": "Isometric 2:1 game camera.", "topdown4": "Raised three-quarter top-down game camera.",
          "side2": "Flat side-view camera, no perspective."}

# What to add to the prompt when a previous attempt failed a check.
FIXES = {
    "missing_frames": "Draw every figure; none may be missing.",
    "low_resolution": "Render at the highest available resolution.",
    "wrong_scale": "Keep each figure exactly as tall as its mannequin.",
    "uneven_scale": "Every figure is the same character at the same scale; none may be cropped, larger or smaller.",
    "ground_line": "Put the feet exactly where the mannequin's feet are.",
    "not_pixel_art": "Use hard-edged square blocks only, each one flat colour, on the card's grid.",
    "clipped": "Keep hair, cloth and weapon close to the body.",
    "touches_slot": "Leave clear background between neighbouring figures.",
    "key_conflict": "Keep the background colour off the character.",
    "repeated_pose": "Each frame is a different pose; copy each mannequin separately.",
    "wrong_facing": "Every figure faces the same way as its mannequin; do not mirror any of them.",
    "frame_shift": "Keep every figure centred on its own mannequin; none may slide sideways.",
    "stray_marks": "Nothing but the figures: no numbers, text, sparkle, logo or watermark.",
    "halo": "No glow, white border or sticker outline around the figures.",
    "colour_shift": "Same outfit and the same colours in every frame.",
    "wrong_pose": "Copy each mannequin's leg and arm positions frame by frame, in order.",
    "off_card": "Trace the mannequins: same positions, same sizes, same layout.",
}


def _template(name: str) -> str:
    return (lib.ASSETS / "prompts" / f"{name}.txt").read_text(encoding="utf-8")


def compose(job: dict, step: dict, meta: dict, images: list, fixes: list, note: str = "") -> str:
    profile = lib.profile(job["profile"])
    pet = profile["subject"] == "quadruped"
    spec = lib.cycle(job["profile"], step["cycle"])
    dirs = list(dict.fromkeys(f["dir"] for f in meta["frames"]))
    toward = {**FACING, **(HALF_FACING if job["view"] == "side2" and "side_yaw" in profile else {})}
    lying = [i + 1 for i, f in enumerate(meta["frames"]) if "keys" in spec and spec["keys"][f["frame"]].get("lying")]
    if len(dirs) > 1:
        facing = "one direction per figure, in order: " + " ".join(f"{i + 1}) {toward[f['dir']]}" for i, f in enumerate(meta["frames"]))
    elif len(lying) == len(meta["frames"]):
        facing = LYING[dirs[0]]
    else:
        facing = toward[dirs[0]] + (f" Frame {' and '.join(map(str, lying))}: {LYING[dirs[0]]}" if lying else "")
    face = "not visible from behind" if set(dirs) <= lib.BACK else profile["face"]
    if step["cycle"] == "sleep" or len(lying) == len(meta["frames"]):
        face = "eyes closed"
    elif set(dirs) <= {"E", "W"} and "side_yaw" not in profile:
        face += "; only the eye nearest the viewer is drawn"
    if lying and face != "eyes closed":
        face += f"; in frame {' and '.join(map(str, lying))} the eyes are closed"
    extras = []
    if job.get("weapon") and step["cycle"] != "turnaround" and step["kind"] == "cycle" and step["armed"]:
        extras.append(f"Weapon: the orange rod on the card shows where the character's {job['weapon']} is held and which way it "
                      "points. Draw the weapon along the rod, with the rod's angle and length in each frame. Where the rod turns dark brown, the body is in front "
                      "of the weapon and hides it. Do not draw the rod itself.")
    elif job.get("weapon") and step["kind"] == "design":
        extras.append(f"The character owns a {job['weapon']}; leave the hands empty here.")
    if pet:
        extras.append("Four-legged animal: all four legs readable, far legs slightly darker. Keep the species' own cheeks, ears, "
                      "fur volume and tail; ignore the card's grey belly band.")
    if step["cycle"] in ("sit", "sleep"):
        extras.append("Draw only the character: no chair, bed, pillow or blanket.")
    if note:
        extras.append(f"Requested change: {note}")
    if fixes:
        extras.append("The previous attempt failed. Correct this: " + " ".join(FIXES[c] for c in fixes if c in FIXES))
    rules = _template("rules").format(
        key_name=job["key"], key_rgb=", ".join(map(str, meta["key"])), gw=meta["grid"][0], gh=meta["grid"][1],
        mid_parts="head, belly band and tail" if pet else "head and torso").strip()
    label = spec["label"]
    still = step["cycle"] in ("idle", "sit", "sleep")
    poses = [spec["keys"][f["frame"]] for f in meta["frames"]] if "keys" in spec else []
    twice = [f"{i + 1} and {j + 1}" for i, a in enumerate(poses) for j, b in enumerate(poses) if i < j and a == b]
    text = _template("design" if step["kind"] == "design" else "cycle").format(
        images="\n".join(f"{i}. {what}" for i, (_, what) in enumerate(images, 1)),
        character=job["character"], style=job.get("style_note") or f"{profile['label']}.",
        face=face,
        height=step.get("height", profile["height"]), facing=f"{facing} {CAMERA[job['view']]}", extras="\n".join(extras), rules=rules,
        count=len(meta["frames"]), label=label.split(":")[0], cols=meta["cols"], rows=meta["rows"], aspect=meta["aspect"],
        sequence=_sequence(label, meta["frames"]),
        change="The breathing motion is small: everything else stays still between frames." if still
        else "" if step["cycle"] == "turnaround"
        else f"Frames {', '.join(twice)} share a pose; the others all differ. Do not reorder them." if twice
        else "Every frame differs; do not repeat or reorder them.")
    return "\n".join(line for i, line in enumerate(text.splitlines()) if line.strip() or text.splitlines()[i - 1].strip()) + "\n"


def _sequence(label: str, frames: list) -> str:
    """Name each frame when the cycle's label lists its beats ("slash: ready, wind-up, ...")."""
    if ":" not in label:
        return ""
    beats = [b.strip() for b in label.split(":", 1)[1].split(",")]
    named = [(i + 1, beats[f["frame"]]) for i, f in enumerate(frames) if f["frame"] < len(beats)]
    return "Frames: " + ", ".join(f"{i} {b}" for i, b in named) + "."
