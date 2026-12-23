#!/usr/bin/env python3
"""pixelchar: turn a character idea into engine-ready pixel-art sprite sheets.

    setup JOB --character "..." --view iso8 --profile studio_80 --cycles idle,walk
    next JOB                what to do now: ask, generate, review, regenerate or build
    approve JOB design      accept a review gate (design or pilot)
    redo JOB STEP           reject an image and request it again
    build JOB               write sheets, engine data and previews

Results are JSON on stdout. Exit codes: 0 ok, 1 usage error, 2 output incomplete or failed QC, 3 missing dependencies.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # the installed skill folder stays untouched
VENV = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "pixel-character-sprites" / "venv"


def ensure_dependencies():
    """Use NumPy and Pillow from this interpreter, or switch to the private venv if it exists."""
    if sys.version_info < (3, 9):
        print(json.dumps({"error": f"Python {sys.version.split()[0]} is too old; 3.9 or newer is needed"}))
        sys.exit(3)
    try:
        import numpy  # noqa: F401
        import PIL  # noqa: F401
        return
    except ImportError as exc:
        missing = exc.name
    python = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if python.exists() and not os.environ.get("PIXELCHAR_REEXEC"):
        os.environ["PIXELCHAR_REEXEC"] = "1"
        sys.stdout.flush()
        os.execv(str(python), [str(python), __file__, *sys.argv[1:]])
    print(json.dumps({"error": f"Python package missing: {missing}", "fix": [
        f"python3 -m venv '{VENV}'", f"'{VENV}/bin/pip' install -r '{Path(__file__).resolve().parent / 'requirements.txt'}'"],
        "note": "Needs network access. Ask the user before installing; then run the same command again."}, indent=2))
    sys.exit(3)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        """Usage errors follow the same contract as every other error: JSON on stdout, exit code 1."""
        print(json.dumps({"error": message, "usage": " ".join(self.format_usage().split()[1:])}, ensure_ascii=False, indent=2))
        sys.exit(1)


def parse(argv):
    ap = Parser(prog="pixelchar.py", description=__doc__, allow_abbrev=False,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    def add(name, text, job=True):
        p = sub.add_parser(name, help=text, description=text, allow_abbrev=False)
        if job:
            p.add_argument("job", help="job folder inside the user's project, e.g. sprites/knight")
        return p

    p = add("setup", "create a job or change its settings")
    p.add_argument("--character", help="role, hair, outfit and main colours, in English")
    p.add_argument("--view", help="iso8, topdown4 or side2")
    p.add_argument("--profile", help="size and body type; see `list`")
    p.add_argument("--cycles", help="comma-separated, e.g. turnaround,idle,walk,attack_slash")
    p.add_argument("--species", help="body plan for pet_64: cat, dog, piglet or fox")
    p.add_argument("--slider", action="append", metavar="NAME=VALUE", help="pet_64 anatomy, e.g. leg_length=0.65 (repeatable; 1 resets one, 'none' resets all)")
    p.add_argument("--weapon", help="weapon in the right hand, e.g. 'short sword', or 'none'")
    p.add_argument("--no-mirror", dest="mirror", action="store_false", default=None, help="generate west-facing rows instead of flipping east")
    p.add_argument("--mirror", dest="mirror", action="store_true", default=None, help="flip east-facing rows (default)")
    p.add_argument("--key", help="background key: auto, magenta, green or blue")
    p.add_argument("--target", help="image size you can get: 2k (default), 1k, or auto for tools without a size option")
    p.add_argument("--style", help="bundled style reference; see `list`; 'none' clears it")
    p.add_argument("--style-note", help="style in words")
    p.add_argument("--reference", help="the user's own picture of the character (copied into the job); 'none' clears it")
    p.add_argument("--force", action="store_true", help="set aside images that a changed setting makes unusable")
    add("next", "report the next action")
    add("approve", "accept a review gate").add_argument("gate", choices=["design", "pilot"])
    p = add("redo", "reject an image and request it again")
    p.add_argument("step")
    p.add_argument("--note", default="", help="what to change, in English; 'none' drops earlier notes")
    p = add("build", "write sheets, engine data and previews")
    p.add_argument("--colors", type=int, default=0, help="palette size (default depends on the profile)")
    add("list", "show profiles, views, cycles, species and styles", job=False)
    add("doctor", "check Python and packages", job=False)
    return ap.parse_args(argv)


def settings(args) -> dict:
    from pxc.library import UsageError
    out = {k: v for k in ("character", "view", "profile", "species", "weapon", "mirror", "key", "target", "style", "style_note", "reference")
           if (v := getattr(args, k)) is not None}
    for k in ("species", "weapon", "style", "style_note", "reference"):
        if k in out and out[k].strip().lower() == "none":  # only what was typed: an absent option keeps its value
            out[k] = ""
    if args.cycles is not None:
        out["cycles"] = [c.strip() for c in args.cycles.split(",") if c.strip()]
    if args.slider:
        try:
            out["sliders"] = {} if args.slider == ["none"] else {
                k.strip(): float(v) for k, v in (s.split("=", 1) for s in args.slider)}
        except ValueError:
            raise UsageError("--slider needs NAME=NUMBER, e.g. leg_length=0.65") from None
    if out.get("reference"):
        out["reference"] = str(Path(out["reference"]).expanduser().resolve())
    try:
        json.dumps(out, ensure_ascii=False).encode()
    except UnicodeEncodeError:
        raise UsageError("a setting contains text that is not valid UTF-8") from None
    return out


def catalog() -> dict:
    from pxc import job, library, quadruped
    spec, poses = library.load("profiles.json"), library.load("poses.json")["cycles"]
    return {"views": {k: v["label"] for k, v in spec["views"].items()},
            "profiles": {k: {"label": p["label"], "cell": p["cell"], "height": p["height"], "views": p["views"]} for k, p in spec["profiles"].items()},
            "cycles": {k: c["label"] for k, c in poses.items()}, "pet_cycles": library.cycles_for("pet_64"),
            "species": {k: v["label"] for k, v in library.load("species.json").items()},
            "sliders": {k: list(v) for k, v in quadruped.SLIDERS.items()}, "styles": list(job.starters()),
            "targets": list(spec["image"]["targets"]), "keys": ["auto", *spec["image"]["keys"]]}


def run(args) -> int:
    from pxc.job import Job
    result, code = {"ok": True}, 0
    if args.cmd == "list":
        result = catalog()
    elif args.cmd == "doctor":
        import numpy
        import PIL
        result = {"ok": True, "python": sys.version.split()[0], "executable": sys.executable, "numpy": numpy.__version__,
                  "pillow": PIL.__version__, "skill": str(Path(__file__).resolve().parents[1])}
    else:
        job = Job(args.job)
        if args.cmd == "setup":
            note = job.setup(settings(args), args.force)
            result = {"job": str(job.dir), **note, "missing": [q["field"] for q in job.questions()]}
            if not result["missing"]:
                steps = job.steps()
                result.update(images_total=len(steps), images_left=job.left(), key=job.key(),
                              steps=[s["id"] for s in steps])
        elif args.cmd == "next":
            result = job.next_action()
        elif args.cmd == "approve":
            result.update(job.approve(args.gate))
        elif args.cmd == "redo":
            result.update(job.redo(args.step, args.note))
        elif args.cmd == "build":
            result = job.build(args.colors)
            code = 2 if result["status"] == "fail" else 0
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return code


def main() -> int:
    args = parse(sys.argv[1:])
    ensure_dependencies()
    from pxc.library import UsageError
    try:
        return run(args)
    except (UsageError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
