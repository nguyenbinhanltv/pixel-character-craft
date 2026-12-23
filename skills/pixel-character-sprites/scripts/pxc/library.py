"""Loads the JSON assets and renders any (profile, view, cycle, direction, frame)."""
from __future__ import annotations

import functools
import json
from pathlib import Path

from . import human, quadruped
from . import raster as r

SKILL_DIR = Path(__file__).resolve().parents[2]
ASSETS = SKILL_DIR / "assets"
DIRS = ["S", "SE", "E", "NE", "N", "NW", "W", "SW"]
BACK = {"NE", "N", "NW"}


class UsageError(ValueError):
    """A problem the caller can fix; printed without a traceback."""


def read_json(path: Path):
    """Parsed JSON object, or None when the file is damaged."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def write_json(path: Path, data) -> None:
    """Write through a temporary file, so that an interrupted run never leaves half a file."""
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


@functools.lru_cache(maxsize=None)
def load(name: str) -> dict:
    return json.loads((ASSETS / name).read_text(encoding="utf-8"))


def pick(table: dict, key: str, what: str):
    if key not in table:
        raise UsageError(f"unknown {what} '{key}'; use one of: {', '.join(table)}")
    return table[key]


def profile(name: str) -> dict:
    return pick(load("profiles.json")["profiles"], name, "profile")


def view(name: str) -> dict:
    return pick(load("profiles.json")["views"], name, "view")


def cycles_for(profile_name: str) -> list:
    table = load("poses.json")["cycles"]
    if profile(profile_name)["subject"] == "quadruped":
        return [k for k, c in table.items() if "gait" in c]
    return list(table)


def cycle(profile_name: str, name: str) -> dict:
    """Resolved cycle: label, fps, loop, frames, wide, and keys or gait."""
    allowed = cycles_for(profile_name)
    if name not in allowed:
        raise UsageError(f"unknown cycle '{name}' for {profile_name}; use one of: {', '.join(allowed)}")
    data = load("poses.json")
    spec = {"wide": False, **data["cycles"][name]}
    override = data["overrides"].get(profile_name, {}).get(name)
    if override:
        spec.pop("gait", None)
        spec.update(override)
    if "keys" in spec:
        spec["frames"] = len(spec["keys"])
    return spec


def geometry(profile_name: str, cycle_name: str, view_name: str) -> dict:
    """Final cell size and ground pivot for this cycle.

    Seen from the side nothing hangs below the ground line, so the feet stand lower in the cell
    and leave more room for hair and hats.
    """
    p = profile(profile_name)
    g = p["wide"] if cycle(profile_name, cycle_name)["wide"] else p
    cell, foot = g["cell"], g["foot_y"]
    if view_name == "side2":
        foot = g.get("side_foot_y", foot)
    return {"cell": cell, "foot": [cell // 2, round(foot)], "foot_y": foot}


def rows(view_name: str, mirror: bool) -> list:
    """[(direction, source direction, flipped)] in sheet order."""
    v = view(view_name)
    return [(d, v["mirror"][d], True) if mirror and d in v["mirror"] else (d, d, False) for d in v["rows"]]


def render(profile_name: str, view_name: str, cycle_name: str, direction: str, frame: int,
           species: str = "dog", sliders: dict | None = None, weapon: bool = False):
    """Return (RGBA cell, number of pixels that did not fit in the cell)."""
    p, v, spec = profile(profile_name), view(view_name), cycle(profile_name, cycle_name)
    geo = geometry(profile_name, cycle_name, view_name)
    cv = r.Canvas((geo["cell"], geo["cell"]), geo["cell"] / 2, geo["foot_y"], v["pitch_sin"])
    num = DIRS.index(direction)
    yaw = num * 45.0
    if p["subject"] == "quadruped":
        base = pick(load("species.json"), species, "species")["rig"]
        try:
            rig = quadruped.morph(base, sliders or {})
        except ValueError as exc:
            raise UsageError(str(exc)) from None
        return quadruped.render(rig, spec["gait"], frame, cv, num, yaw), cv.dropped
    rig = human.rig_config(p)
    head_yaw = None
    if view_name == "side2" and "side_yaw" in p:
        sign = 1.0 if direction == "E" else -1.0
        yaw, head_yaw, num = sign * p["side_yaw"], sign * p["side_head_yaw"], 1 if sign > 0 else 7
    pose = spec["keys"][frame] if "keys" in spec else human.gait(rig, spec["gait"], frame, num)
    if not weapon:
        pose = {k: x for k, x in pose.items() if k != "weapon"}
    return human.render(rig, pose, cv, num, yaw, head_yaw), cv.dropped
