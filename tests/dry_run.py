#!/usr/bin/env python3
"""Drive the real command line through whole jobs with a simulated image model.

    python3 tests/dry_run.py [turnaround|combat|missing] [--keep DIR]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills" / "pixel-character-sprites" / "scripts" / "pixelchar.py"

CASES = {
    "turnaround": ["--character", "a young ranger with short auburn hair, a leather vest and grey trousers", "--view", "iso8",
                   "--profile", "studio_80", "--cycles", "turnaround,idle"],
    "combat": ["--character", "a knight with a red cape and steel armour", "--view", "topdown4", "--profile", "studio_80",
               "--cycles", "attack_slash,hurt", "--weapon", "short sword"],
    "missing": ["--character", "a village blacksmith"],
}


def cli(*args, expect=0):
    done = subprocess.run([sys.executable, str(CLI), *(a if isinstance(a, bytes) else str(a) for a in args)], capture_output=True, text=True)
    if done.returncode != expect:
        raise SystemExit(f"{' '.join(map(str, args[:2]))}: exit {done.returncode}, expected {expect}\n{done.stdout}{done.stderr}")
    return json.loads(done.stdout)


def drive(job, setup, say=print):
    """Follow `next` until the job is built or needs a person. Returns the last response."""
    from fake_model import answer
    cli("setup", job, *setup)
    for _ in range(30):
        todo = cli("next", job)
        if todo["action"] == "ask":
            say("  ask:", ", ".join(q["field"] for q in todo["questions"]))
            return todo
        if todo["action"] in ("generate", "regenerate"):
            for request in todo["requests"]:
                answer(request)
            say(f"  {todo['action']}: {', '.join(r['step'] for r in todo['requests'])}")
        elif todo["action"] == "review":
            say(f"  review: {todo['gate']}, warnings {[w['code'] for w in todo['warnings']]}")
            cli("approve", job, todo["gate"])
        elif todo["action"] == "build":
            report = cli("build", job)
            say(f"  build: {report['status']}, " + ", ".join(f"{b['sheet']} {b['size'][0]}x{b['size'][1]}" for b in report["built"]))
            return report
    raise SystemExit("job did not finish")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case", nargs="?", choices=list(CASES))
    ap.add_argument("--keep", help="write the job folders here instead of a temporary directory")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(args.keep or tmp).resolve()
        for name in [args.case] if args.case else CASES:
            print(name)
            result = drive(base / name, CASES[name])
            if name != "missing" and result.get("status") == "fail":
                raise SystemExit(json.dumps(result, indent=2))
    print("simulated image model only; no real image was generated")


if __name__ == "__main__":
    main()
