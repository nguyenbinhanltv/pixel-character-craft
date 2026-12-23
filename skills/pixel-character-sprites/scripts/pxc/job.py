"""A job folder is the whole state: job.json plus files. `next_action` says what to do now."""
from __future__ import annotations

import hashlib
import re
import shlex
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from . import cards, extract, prompts, qc, raster, sheet
from . import library as lib
from .library import UsageError

EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
DEFAULTS = {"mirror": True, "key": "auto", "target": "2k"}
LOOKS = ("character", "style", "style_note", "reference")
KEY_WORDS = {
    "magenta": r"pink|magenta|purple|violet|lavender|fuchsia|lilac|mauve|plum|orchid|rose",
    "green": r"green|lime|emerald|jade|olive|mint|teal|leaf|moss",
    "blue": r"blue|navy|azure|indigo|cobalt|cyan|sapphire",
}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


class Job:
    def __init__(self, folder):
        self.dir = Path(folder).expanduser().resolve()
        if self.dir == lib.SKILL_DIR or lib.SKILL_DIR in self.dir.parents:
            raise UsageError("the job folder must be in the user's project, not inside the installed skill")
        self.file = self.dir / "job.json"
        self.data = lib.read_json(self.file) if self.file.exists() else {}
        if self.data is None:
            raise UsageError(f"{self.file} is damaged; repair it, or start a new job folder and copy raw/ into it")

    def require(self):
        if not self.data:
            raise UsageError(f"no job at {self.dir}; run `setup` first")
        return self

    def save(self):
        lib.write_json(self.file, self.data)

    # -- settings ---------------------------------------------------------------------
    def setup(self, changes: dict, force: bool = False) -> dict:
        """Merge settings. Pictures that no longer match their pose card are set aside, never kept silently."""
        before = self.data
        for name in self._pictures() if before else []:
            self._origin(name)  # while the settings that it was drawn with are still known
        design = self.intake(self.step("design")) if before and self.steps() and self.raw("design") else None
        new = {**DEFAULTS, **before, **changes}
        if new.get("profile") and "profile" in changes:  # drop answers that only fit the other kind of body
            pet = lib.profile(new["profile"])["subject"] == "quadruped"
            for k in ("weapon",) if pet else ("species", "sliders"):
                if k not in changes:
                    new.pop(k, None)
        if changes.get("sliders"):
            new["sliders"] = {k: v for k, v in {**(before.get("sliders") or {}), **changes["sliders"]}.items() if v != 1}
        self._validate(new)
        if changes.get("reference"):
            new["reference"] = self._keep_reference(Path(changes["reference"]))
        looks = bool(before) and any((before.get(k) or "") != (new.get(k) or "") for k in LOOKS)
        self.data, note, switched = new, {}, ""
        # Corrections were written for the old look; repeating them would bring it back.
        rearmed = (before.get("weapon") or "") != (new.get("weapon") or "")
        void = [k for k in {**before.get("notes", {}), **before.get("fixes", {})} if looks or (rearmed and _armed(k))]
        for table in ("notes", "fixes"):
            new[table] = {k: v for k, v in before.get(table, {}).items() if k not in void}
        if dropped := {k: v for k, v in before.get("notes", {}).items() if k in void}:
            note["dropped_notes"] = dropped
        if looks:
            new.pop("previous", None)
        if new["key"] != "auto":
            new["key_used"] = new["key"]
        elif "key" in changes or "key_used" not in new or not self._pictures() or (looks and self._mentions(new["key_used"])):
            old, new["key_used"] = new.get("key_used"), self._pick_key()
            if old and old != new["key_used"]:
                switched = (f" The background changes from {old} to {new['key_used']}, because the description now names a "
                            f"colour close to {old}; `--key {old}` keeps it.")
        stale = self._stale()
        if stale and not force:
            self.data = before
            raise UsageError(f"this change makes existing pictures unusable: {', '.join(stale)}.{switched} "
                             "Start a new job folder, or repeat with --force to set them aside and draw them again")
        if "design" in stale and not looks and design and design["status"] != "fail":
            self._keep_design()  # same character, other size, view or background
        for name in stale:
            self._set_aside(name)
        new.setdefault("approved", {})
        if stale:
            note["set_aside"] = stale
        if looks and self.raw("design"):
            new["approved"] = {}
            rest = len([p for p in self._pictures() if p != "design"])
            note["note"] = "the design picture predates this change; run `redo JOB design` to draw it again" + (
                f" (that also sets aside the {rest} picture(s) that copied it)" if rest else "")
        self.save()
        return note

    def _pictures(self) -> list:
        """Steps with a picture in raw/, including animations that are not in the list at the moment."""
        known = ["design", *lib.load("poses.json")["cycles"]]
        return sorted({p.stem for p in (self.dir / "raw").glob("*") if p.suffix in EXTENSIONS
                       and any(p.stem == k or p.stem.startswith(k + "_") for k in known)})

    def _origin(self, name: str) -> dict:
        """The design and weapon that a picture was drawn from, noted when it is first seen.

        Stored by content, so a rejected picture that the user puts back is still recognised.
        """
        known, mark, design = self.data.setdefault("origins", {}), _digest(self.raw(name)), self.raw("design")
        if mark not in known:
            known[mark] = {"design": _digest(design) if design else "", "weapon": self.data.get("weapon") or ""}
            self.save()
        return known[mark]

    def _other_design(self, name: str) -> bool:
        return name != "design" and bool(self.raw("design")) and self._origin(name)["design"] != _digest(self.raw("design"))

    def left(self) -> int:
        """How many pictures still have to be drawn: missing ones and failed ones."""
        return sum(not self.raw(s["id"]) or self.intake(s)["status"] == "fail" for s in self.steps())

    def _stale(self) -> list:
        """Pictures in raw/ that the current settings cannot use."""
        steps = {s["id"]: s for s in self.steps()}
        if not steps:
            return []  # answers are missing; checked again as soon as they are complete
        return [p for p in self._pictures()
                if (self._outdated(steps[p]) if p in steps else any(p == c or p.startswith(c + "_") for c in self.data["cycles"]))]

    def _group(self, gate: str) -> list:
        """The steps that a review shows: the design, or everything up to the pilot."""
        steps = self.steps()
        last = next((i for i, s in enumerate(steps) if s["gate"] == gate), None)
        if last is None:
            raise UsageError(f"unknown gate '{gate}'; use design or pilot")
        return [s for s in steps[:last + 1] if s["kind"] == steps[last]["kind"]]

    def _seal(self, gate: str) -> str:
        """Identifies the exact pictures of a review; empty while one is missing or failed."""
        found = [self.raw(s["id"]) and self.intake(s) for s in self._group(gate)]
        return "+".join(r["stamp"] for r in found) if all(r and r["status"] != "fail" for r in found) else ""

    def _approved(self, gate: str) -> bool:
        """An approval counts only for the pictures it was given to."""
        seal = self._seal(gate)
        return bool(seal) and self.data["approved"].get(gate) == seal

    def _outdated(self, step: dict) -> bool:
        side = self.dir / "cards" / f"{step['id']}.json"
        meta = lib.read_json(side) if side.exists() else None
        if meta and meta.get("signature") != self._compose(step)[1]["signature"]:
            return True
        return step["armed"] and self._origin(step["id"])["weapon"] != (self.data.get("weapon") or "")

    def _bin(self, name: str, suffix: str) -> Path:
        """An unused path in raw/rejected/."""
        folder, n = self.dir / "raw" / "rejected", 1
        folder.mkdir(parents=True, exist_ok=True)
        while list(folder.glob(f"{name}-{n}.*")):
            n += 1
        return folder / f"{name}-{n}{suffix}"

    def _set_aside(self, name: str):
        copy = (self.result(name) or {}).get("copy")
        while raw := self.raw(name):  # a step may have both a .png and a .jpg
            if copy and (self.dir / copy).is_file() and _digest(self.dir / copy) == _digest(raw):
                raw.unlink()  # failed pictures were copied there when they failed
            else:
                raw.rename(self._bin(name, raw.suffix))

    def _keep_design(self):
        """Remember the current design, so that the next one can be drawn from it."""
        (self.dir / "refs").mkdir(parents=True, exist_ok=True)
        Image.fromarray(self.frames("design")[0]).save(self.dir / "refs" / "earlier.png")
        self.data["previous"] = "refs/earlier.png"

    def _validate(self, d: dict):
        image = lib.load("profiles.json")["image"]
        lib.pick({"auto": 1, **image["keys"]}, d["key"], "key")
        lib.pick(image["targets"], d["target"], "target")
        if d.get("view"):
            lib.view(d["view"])
        for c in d.get("cycles") or []:
            lib.pick(lib.load("poses.json")["cycles"], c, "animation")
        if d.get("style"):
            lib.pick(starters(), d["style"], "style")
        if not d.get("profile"):
            return
        p = lib.profile(d["profile"])
        if d.get("view") and d["view"] not in p["views"]:
            raise UsageError(f"{d['profile']} supports views: {', '.join(p['views'])}")
        for c in d.get("cycles") or []:
            lib.cycle(d["profile"], c)
        if p["subject"] == "quadruped":
            if d.get("weapon"):
                raise UsageError("weapon only applies to humanoid profiles")
            if d.get("species"):
                base = lib.pick(lib.load("species.json"), d["species"], "species")["rig"]
                try:
                    lib.quadruped.morph(base, d.get("sliders") or {})
                except ValueError as exc:
                    raise UsageError(str(exc)) from None
        elif d.get("species") or d.get("sliders"):
            raise UsageError("species and sliders only apply to profile pet_64")

    def _keep_reference(self, source: Path) -> str:
        """Copy the user's picture into the job as PNG, named after its content."""
        try:
            picture = ImageOps.exif_transpose(Image.open(source)).convert("RGBA")  # phones store photos sideways
        except (OSError, SyntaxError):
            raise UsageError(f"cannot read the reference picture {source}") from None
        name = f"refs/reference-{hashlib.sha256(picture.tobytes()).hexdigest()[:8]}.png"
        (self.dir / "refs").mkdir(parents=True, exist_ok=True)
        picture.save(self.dir / name)
        return name

    def questions(self) -> list:
        """What still has to be asked. Never guessed, because each answer changes what is paid for."""
        d, spec, out = self.data, lib.load("profiles.json"), []

        def ask(field, question, options=None, suggest=None):
            out.append({"field": field, "question": question, **({"options": options} if options else {}),
                        **({"suggest": suggest} if suggest else {})})

        if not d.get("character"):
            ask("character", "Who or what is the character? Role, hair, outfit, two to four main colours.")
        if not d.get("view"):
            ask("view", "Which camera does the game use?", {k: v["label"] for k, v in spec["views"].items()}, "topdown4")
        if not d.get("profile"):
            ask("profile", "Which size and body type?", {
                k: f"{p['label']}; {p['cell']}x{p['cell']} px cell" for k, p in spec["profiles"].items()
                if not d.get("view") or d["view"] in p["views"]}, "studio_80")
        elif lib.profile(d["profile"])["subject"] == "quadruped" and not d.get("species"):
            ask("species", "Which body plan is closest?", {k: v["label"] for k, v in lib.load("species.json").items()})
        if not d.get("cycles"):
            table = lib.load("poses.json")["cycles"]
            names = lib.cycles_for(d["profile"]) if d.get("profile") else list(table)
            ask("cycles", "Which animations?", {k: table[k]["label"] for k in names}, "walk")
        elif "weapon" not in d and set(d["cycles"]) & {"attack_slash", "guard"}:
            ask("weapon", "Which weapon is in the right hand, or none?", suggest="none")
        return out

    def key(self) -> str:
        return self.data["key_used"]

    def _pick_key(self) -> str:
        """The first background colour whose hue the description does not mention."""
        return next((k for k in KEY_WORDS if not self._mentions(k)), "magenta")

    def _mentions(self, key: str) -> bool:
        words = [str(self.data.get(k) or "") for k in ("character", "style_note", "weapon")]
        words.append(self.data.get("notes", {}).get("design", ""))
        return bool(re.search(rf"\b({KEY_WORDS[key]})", " ".join(words).lower()))

    def look(self) -> dict:
        d = self.data
        return {"profile": d["profile"], "view": d["view"], "species": d.get("species"),
                "sliders": d.get("sliders"), "weapon": bool(d.get("weapon"))}

    # -- steps ------------------------------------------------------------------------
    def canonical(self) -> list:
        return [d for d, _, flipped in lib.rows(self.data["view"], self.data["mirror"]) if not flipped]

    def steps(self) -> list:
        """Every image to generate, in order: design, turnaround, pilot, then the rest."""
        d = self.data
        if self.questions():
            return []
        pilot = lib.view(d["view"])["pilot"]
        image = lib.load("profiles.json")["image"]
        target = image["targets"][d["target"]]
        steps = [{"id": "design", "kind": "design", "cycle": "idle", "poses": [(pilot, 0)], "gate": "design", "armed": False}]
        cycles = list(dict.fromkeys(d["cycles"]))
        cycles.sort(key=lambda c: c != "turnaround")
        always = [x for x, _, flipped in lib.rows(d["view"], True) if not flipped]
        for cycle in cycles:
            spec = lib.cycle(d["profile"], cycle)
            armed = bool(d.get("weapon")) and any("weapon" in k for k in spec.get("keys", []))
            if cycle == "turnaround":
                groups = [("", [(x, 0) for x in self.canonical()])]
            else:
                order = sorted(self.canonical(), key=lambda x: x != pilot)
                groups = [(f"_{x}", [(x, f) for f in range(spec["frames"])]) for x in order]
            for suffix, poses in groups:
                # Extra directions get their own slot size, so that --no-mirror keeps the finished cards.
                mine = {x for x, _ in poses}
                slot = cards.slot_for(self.look(), cycle, next((g for g in (always, [x for x in self.canonical() if x not in always])
                                                               if mine <= set(g)), self.canonical()))
                layouts = cards.choose_layout(len(poses), slot["w"], slot["h"], target)
                per = len(poses) // len(layouts)
                for i, layout in enumerate(layouts):
                    steps.append({"id": f"{cycle}{suffix}" + (f"_{i + 1}" if len(layouts) > 1 else ""), "kind": "cycle",
                                  "cycle": cycle, "poses": poses[i * per:(i + 1) * per], "slot": slot, "layout": layout,
                                  "gate": None, "armed": armed})
        motion = [s for s in steps if s["kind"] == "cycle" and s["cycle"] != "turnaround"]
        if motion:
            first = [s for s in motion if s["cycle"] == motion[0]["cycle"] and s["poses"][0][0] == pilot]
            first[-1]["gate"] = "pilot"
        elif len(steps) > 1:
            steps[-1]["gate"] = "pilot"
        return steps

    def step(self, name: str) -> dict:
        table = {s["id"]: s for s in self.steps()}
        return lib.pick(table, name, "step")

    def raw(self, step_id: str):
        hits = [self.dir / "raw" / f"{step_id}{e}" for e in EXTENSIONS if (self.dir / "raw" / f"{step_id}{e}").exists()]
        return max(hits, key=lambda p: p.stat().st_mtime) if hits else None

    def _compose(self, step: dict) -> tuple:
        image = lib.load("profiles.json")["image"]
        slot, layout = step.get("slot"), step.get("layout")
        if step["kind"] == "design":
            slot = cards.slot_for(self.look(), "idle", [x for x, _, flipped in lib.rows(self.data["view"], True) if not flipped])
            target = image["targets"][self.data["target"]]
            side = max(slot["w"], slot["h"]) + 4
            layout = cards.choose_layout(1, side, side, {**target, "sizes": {"1:1": target["sizes"]["1:1"]}})[0]
        return cards.compose(self.look(), step["cycle"], step["poses"], slot, layout, image["keys"][self.key()], self.data["target"])

    def card(self, step: dict) -> Path:
        """Create the pose card if it is missing or old. A card that a picture was drawn from stays as it is."""
        path = self.dir / "cards" / f"{step['id']}.png"
        side = path.with_suffix(".json")
        have = lib.read_json(side) if path.exists() and side.exists() else None
        if have and self.raw(step["id"]):
            return path
        picture, meta = self._compose(step)
        if have != meta:
            cards.write(path, picture, meta)
        return path

    def result(self, step_id: str):
        path = self.dir / "frames" / f"{step_id}.json"
        return lib.read_json(path) if path.exists() else None

    def frames(self, step_id: str) -> list:
        strip = np.array(Image.open(self.dir / "frames" / f"{step_id}.png").convert("RGBA"))
        cell = strip.shape[0]
        return [strip[:, i:i + cell] for i in range(0, strip.shape[1], cell)]

    def intake(self, step: dict) -> dict:
        """Extract and check a raw image; cached until the image or the card changes."""
        raw, card_path = self.raw(step["id"]), self.card(step)
        card = cards.read(card_path)
        stamp = hashlib.sha256(raw.read_bytes() + card[0]["signature"].encode()).hexdigest()[:16]
        old = self.result(step["id"])
        if old and old["stamp"] == stamp and ("preview" not in old or (self.dir / "frames" / f"{step['id']}.png").exists()):
            return old
        record = {"step": step["id"], "source": str(raw.relative_to(self.dir)), "stamp": stamp, "failures": 0}
        self._origin(step["id"])
        try:
            cells, targets, report = extract.extract(raw, card)
        except extract.IntakeError as exc:
            record.update(status="fail", findings=[{"level": "fail", "code": exc.code, "message": str(exc)}])
        else:
            record.update(qc.check(cells, targets, report, one_view=step["cycle"] != "turnaround"))
            record["report"] = {k: v for k, v in report.items() if k != "frames"}
            strip = np.concatenate(cells, axis=1)
            (self.dir / "frames").mkdir(parents=True, exist_ok=True)
            Image.fromarray(strip).save(self.dir / "frames" / f"{step['id']}.png")
            sheet.preview_png(self.dir / "preview" / f"{step['id']}.png", np.concatenate([strip, np.concatenate(targets, axis=1)]))
            record["preview"] = f"preview/{step['id']}.png"
            if len(cells) > 1 and step["cycle"] != "turnaround":
                sheet.preview_gif(self.dir / "preview" / f"{step['id']}.gif", [cells], lib.cycle(self.data["profile"], step["cycle"])["fps"])
                record["motion"] = f"preview/{step['id']}.gif"
        if record["status"] == "fail":
            record["failures"] = (old or {}).get("failures", 0) + 1
            # The next attempt gets the same file name, so keep a copy now.
            copy = self.dir / old["copy"] if old and old.get("copy") else None
            if not (copy and copy.is_file() and _digest(copy) == _digest(raw)):
                copy = Path(shutil.copy2(raw, self._bin(step["id"], raw.suffix)))
            record["copy"] = str(copy.relative_to(self.dir))
        lib.write_json(self.dir / "frames" / f"{step['id']}.json", record)
        return record

    # -- requests ---------------------------------------------------------------------
    def _reference_card(self, step_id: str, index: int, name: str, key) -> Path:
        """An approved sprite re-rendered on a clean grid: a sharper reference than the raw image."""
        path = self.dir / "refs" / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        cards.on_key(self.frames(step_id)[index], key).save(path)
        return path

    def request(self, step: dict) -> dict:
        d = self.data
        card_path = self.card(step)
        meta, _, mask = cards.read(card_path)
        if step["kind"] == "design":  # measured, because a piglet is much lower than its profile's usual animal
            step = {**step, "height": int(np.ptp(np.where(mask.any(1))[0])) + 1}
        images = []
        if step["kind"] == "design":
            if d.get("reference") and not (self.dir / d["reference"]).is_file():
                raise UsageError(f"{d['reference']} is missing from the job; pass the picture again with `setup JOB --reference PATH`, "
                                 "or `--reference none` to go on without it")
            earlier = bool(d.get("previous")) and (self.dir / d["previous"]).is_file()
            if earlier:
                path = self.dir / "refs" / "earlier_design.png"
                cards.on_key(np.array(Image.open(self.dir / d["previous"]).convert("RGBA")), meta["key"]).save(path)
                images.append((path, "an earlier version of this character: keep everything that the text below does not change"))
            if d.get("reference"):
                images.append((self.dir / d["reference"], "the character to turn into pixel art: keep its identity, hair, outfit and colours"))
            if d.get("style") and not earlier:  # an earlier version shows the style, and three pictures are the limit
                path = self.dir / "refs" / "style.png"
                path.parent.mkdir(parents=True, exist_ok=True)
                sprite = np.array(Image.open(starters()[d["style"]]).convert("RGBA"))
                cards.on_key(sprite, meta["key"]).save(path)
                images.append((path, "style reference: copy its outline, shading and level of detail, not its character or pose"))
        else:
            pilot = lib.view(d["view"])["pilot"]
            heading = step["poses"][0][0]
            turn = next((s for s in self.steps() if s["cycle"] == "turnaround" and s["id"] != step["id"]
                         and heading in [p[0] for p in s["poses"]]), None)
            done = turn and self.raw(turn["id"]) and self.result(turn["id"])
            if done and done["status"] != "fail" and heading != pilot:
                index = [p[0] for p in turn["poses"]].index(heading)
                images.append((self._reference_card(turn["id"], index, f"character_{heading}", meta["key"]), "the character seen from this direction: identity, outfit and colours"))
                images.append((self._reference_card("design", 0, "character", meta["key"]), "the same character from the front, for details"))
            else:
                images.append((self._reference_card("design", 0, "character", meta["key"]), "the character: identity, outfit, colours and pixel style"))
        guide = "a grey mannequin that fixes" if len(step["poses"]) == 1 else "grey mannequins that fix"
        images.append((card_path, f"the pose card: {guide} pose, size, position and block grid"))
        old, raw = self.result(step["id"]), self.raw(step["id"])
        fixes = [f["code"] for f in old["findings"] if f["level"] == "fail"] if raw and old and old["status"] == "fail" else d.get("fixes", {}).get(step["id"], [])
        prompt = self.dir / "prompts" / f"{step['id']}.txt"
        prompt.parent.mkdir(parents=True, exist_ok=True)
        text = prompts.compose({**d, "key": self.key()}, step, meta, images, fixes, d.get("notes", {}).get(step["id"], ""))
        prompt.write_text(text, encoding="utf-8")
        w, h = meta["request_px"]
        return {"step": step["id"], "prompt_file": str(prompt), "images": [str(p) for p, _ in images], "aspect": meta["aspect"],
                "size": f"about {w}x{h}", "save_as": str(self.dir / "raw" / f"{step['id']}.png")}

    def next_action(self) -> dict:
        self.require()
        ask = self.questions()
        if ask:
            return {"action": "ask", "questions": ask}
        todo, warnings, steps, left = [], [], self.steps(), self.left()
        for step in steps:
            if not self.raw(step["id"]):
                todo.append(step)
            else:
                record = self.intake(step)
                if record["status"] == "fail":
                    return self._regenerate(step, record, left)
                warnings += self._warnings(step["id"], record)
                if step["kind"] == "design" and not self._approved("design"):
                    warnings += self._headroom()
            if step["gate"] and (todo or not self._approved(step["gate"])):
                if todo:
                    return self._generate(todo, steps, warnings)
                records = [self.result(s["id"]) for s in self._group(step["gate"])]
                job = shlex.quote(str(self.dir))
                return {"action": "review", "gate": step["gate"], "warnings": warnings, "images_left": left,
                        "show": [self._abs(r[k]) for r in records for k in ("preview", "motion") if k in r],
                        "then": f"approve {job} {step['gate']}, or redo {job} STEP --note \"what to change\"",
                        "steps": [r["step"] for r in records]}
        if todo:
            return self._generate(todo, steps, warnings)
        return {"action": "build", "warnings": warnings}

    def _warnings(self, name: str, record: dict) -> list:
        """Findings of a usable picture, and whether it shows another version of the character."""
        old = [{"level": "warn", "code": "old_design", "message": "drawn from another design than the current one; compare them, or redo this picture"}]
        return [{"step": name, **f} for f in record["findings"] + old * self._other_design(name)]

    def _headroom(self) -> list:
        """Warn before the approval when a hat or hair is too tall for the animation cards."""
        view, look = self.data["view"], {**self.look(), "weapon": False}
        ahead = lib.view(view)["pilot"]

        def head(cycle, f):  # rows from the ground to the top of the head; a raised arm does not count
            cell = cards.frame_image(look, cycle, ahead, f)
            return lib.geometry(look["profile"], cycle, view)["foot"][1] - int(np.where((cell[..., :3] == raster.MID[:3]).all(-1).any(1))[0][0])

        drawn = np.where(self.frames("design")[0][..., 3].any(1))[0]
        extra = lib.geometry(look["profile"], "idle", view)["foot"][1] - int(drawn[0]) - head("idle", 0)
        if extra <= 3:
            return []
        room = {s["cycle"]: s["slot"]["ay"] - max(head(s["cycle"], f) for d, f in s["poses"])
                for s in self.steps() if s["kind"] == "cycle" and s["poses"][0][0] == ahead}
        tight = sorted(c for c, free in room.items() if extra >= free)
        return [{"step": "design", "level": "warn", "code": "touches_slot", "message":
                 f"hat or hair rises {extra} px above the mannequin, but {', '.join(tight)} leaves room for {min(room.values()) - 1}; "
                 "it would be cut off there, so ask for a lower one"}] if tight else []

    def _regenerate(self, step: dict, record: dict, left: int) -> dict:
        out = {"action": "regenerate", "why": record["findings"], "failures": record["failures"],
               "ask_user_first": record["failures"] >= 3, "preview": self._abs(record.get("preview")),
               "requests": [self.request(step)], "images_left": left}
        other = next((k for k in KEY_WORDS if k != self.key() and not self._mentions(k)), None)
        if other and any(f["code"] == "key_conflict" for f in record["findings"]):
            command = f"setup {shlex.quote(str(self.dir))} --key {other} --force"
            rest = [p for p in self._pictures() if p != step["id"]]
            if rest:  # switching the background costs all of them, so it is the user's choice
                out["other_background"] = {"command": command, "draws_again": sorted([step["id"], *rest])}
            else:
                out.update(run_first=command, requests=[])
        return out

    def _generate(self, todo, steps, warnings):
        return {"action": "generate", "requests": [self.request(s) for s in todo], "warnings": warnings,
                "images_left": self.left(), "images_total": len(steps)}

    def _abs(self, rel):
        return str(self.dir / rel) if rel else None

    def approve(self, gate: str) -> dict:
        self.require()
        if gate == "pilot" and not self._approved("design"):
            raise UsageError("approve the design first")
        seal = self._seal(gate)
        if not seal:
            bad = [s["id"] for s in self._group(gate) if not self.raw(s["id"]) or self.intake(s)["status"] == "fail"]
            raise UsageError(f"nothing to approve yet: {', '.join(bad)} has no usable picture; run `next`")
        self.data["approved"][gate] = seal
        # Pictures that copied another design would mix two characters in one sheet.
        gone = [p for p in self._pictures() if self._other_design(p)] if gate == "design" else []
        for name in gone:
            self._set_aside(name)
        self.save()
        return {"set_aside": gone} if gone else {}

    def redo(self, name: str, note: str = "") -> dict:
        """Set the current picture aside (never deleted) so that the step is requested again.

        Every other picture copies the design, so redoing the design sets those aside too.
        """
        step, d = self.require().step(name), self.data
        old = self.intake(step) if self.raw(name) else self.result(name)
        gone = self._pictures() if name == "design" else [name] if self.raw(name) else []
        for one in gone:
            self._origin(one)
        clear = note.strip().lower() == "none"
        if name in gone and name == "design":
            if not note or clear:
                d.pop("previous", None)
            elif old["status"] != "fail":
                self._keep_design()
        for one in gone:
            self._set_aside(one)
        if old:
            d.setdefault("fixes", {})[name] = [f["code"] for f in old["findings"]]
        if clear:
            d.get("notes", {}).pop(name, None)
        elif note:  # keep earlier corrections: the next picture must satisfy all of them
            earlier = d.setdefault("notes", {}).get(name, "")
            d["notes"][name] = f"{earlier}; {note}" if earlier else note
        if name == "design" and d["key"] == "auto" and self._mentions(d["key_used"]):
            d["key_used"] = self._pick_key()
        self.save()
        return {"set_aside": gone, **({"notes": d["notes"][name]} if d.get("notes", {}).get(name) else {})}

    # -- output -----------------------------------------------------------------------
    def _mirror_phase(self, cycle: str) -> int:
        """Frames to rotate flipped rows by, so that the same foot leads as in the drawn rows.

        Flipping swaps the legs, which puts a walk half a cycle out of step. The mannequins
        know the answer: compare the flipped source rows with the directions they stand in for.
        """
        spec = lib.cycle(self.data["profile"], cycle)
        n, look = spec["frames"], {**self.look(), "weapon": False}
        if not spec["loop"] or n % 2 or n < 4:
            return 0
        score = {0: 0.0, n // 2: 0.0}
        flipped = [(d, src) for d, src, f in lib.rows(self.data["view"], self.data["mirror"]) if f]
        for dst, src in flipped:
            source = [_swap_sides(cards.frame_image(look, cycle, src, f)[:, ::-1]) for f in range(n)]
            for turn in score:
                score[turn] += sum(qc.alike(source[(f + turn) % n], cards.frame_image(look, cycle, dst, f)) for f in range(n))
        return n // 2 if score[n // 2] > score[0] + 0.02 * n * len(flipped) else 0

    def _report(self, report: dict) -> dict:
        """Write report.json. Files of earlier builds stay, since a game may use them, but are named as outdated."""
        path = self.dir / "out" / "report.json"
        last = (lib.read_json(path) if path.exists() else None) or {}
        def files(r):
            return [b[k] for b in r.get("built", []) for k in ("sheet", "data")] + [f for f in [r.get("godot")] if f]
        new = set(files(report))
        report["outdated"] = [f for f in dict.fromkeys(files(last) + last.get("outdated", [])) if f not in new and (self.dir / f).is_file()]
        lib.write_json(path, report)
        return report

    def build(self, colors: int = 0) -> dict:
        self.require()
        if colors and not 2 <= colors <= 256:
            raise UsageError("--colors must be between 2 and 256")
        if self.questions():
            raise UsageError("the job is missing answers; run `next`")
        steps, results = self.steps(), {}
        for s in steps:
            if self.raw(s["id"]):
                results[s["id"]] = self.intake(s)
        bad = [k for k, r in results.items() if r["status"] == "fail"]
        by_cycle, skipped = {}, {}
        for cycle in dict.fromkeys(s["cycle"] for s in steps if s["kind"] == "cycle"):
            mine = [s for s in steps if s["kind"] == "cycle" and s["cycle"] == cycle]
            missing = [s["id"] for s in mine if s["id"] not in results or s["id"] in bad]
            if missing:
                skipped[cycle] = missing
                continue
            table = {}
            for s in mine:
                for (d, _), cell in zip(s["poses"], self.frames(s["id"])):
                    table.setdefault(d, []).append(cell)
            by_cycle[cycle] = table
        if not by_cycle:
            return self._report({"status": "fail", "built": [], "skipped": skipped, "failed": bad})
        every = [c for t in by_cycle.values() for row in t.values() for c in row]
        palette = sheet.build_palette(every, colors or lib.profile(self.data["profile"])["colors"])
        name, built, godot = re.sub(r"[^A-Za-z0-9_-]+", "_", self.dir.name).strip("_") or "character", [], []
        view_rows = lib.rows(self.data["view"], self.data["mirror"])
        for cycle, table in by_cycle.items():
            spec, geo = lib.cycle(self.data["profile"], cycle), lib.geometry(self.data["profile"], cycle, self.data["view"])
            rows, turn = [], self._mirror_phase(cycle)
            for _, src, flipped in view_rows:
                cells = [sheet.snap(c, palette) for c in table[src]]
                if flipped:
                    cells = [c[:, ::-1] for c in cells[turn:] + cells[:turn]]
                rows.append(cells)
            stem, image = f"{name}_{cycle}", sheet.assemble(rows)
            (self.dir / "out").mkdir(parents=True, exist_ok=True)
            Image.fromarray(image).save(self.dir / "out" / f"{stem}.png")
            dirs = [d for d, _, _ in view_rows]
            extra = {"mirrored": [d for d, _, f in view_rows if f], "mirrorPhase": turn, "colors": len(palette)}
            if "hit_frame" in spec:
                extra["hitFrame"] = spec["hit_frame"]
            lib.write_json(self.dir / "out" / f"{stem}.json",
                             sheet.aseprite_json(stem, cycle, spec, geo["cell"], geo["foot"], dirs, extra))
            sheet.preview_png(self.dir / "preview" / f"{stem}.png", image)
            sheet.preview_gif(self.dir / "preview" / f"{stem}.gif", rows, spec["fps"], 2)
            godot.append({"image": f"{stem}.png", "cell": geo["cell"], "dirs": dirs, "frames": spec["frames"],
                          "loop": spec["loop"], "cycle": cycle, "fps": spec["fps"]})
            built.append({"cycle": cycle, "sheet": f"out/{stem}.png", "data": f"out/{stem}.json", "preview": f"preview/{stem}.gif",
                          "size": [image.shape[1], image.shape[0]], "cell": geo["cell"], "pivot": {"x": geo["foot"][0], "y": geo["foot"][1]}})
        (self.dir / "out" / f"{name}.tres").write_text(sheet.godot_tres(godot), encoding="utf-8")
        warn = [f for k, r in results.items() for f in self._warnings(k, r)]
        status = "fail" if skipped else "warn" if warn else "pass"
        return self._report({"status": status, "built": built, "godot": f"out/{name}.tres", "skipped": skipped, "failed": bad, "findings": warn})


def _armed(step_id: str) -> bool:
    """Whether this step's mannequin can hold the weapon."""
    table = lib.load("poses.json")["cycles"]
    return any((step_id == c or step_id.startswith(c + "_")) and any("weapon" in k for k in spec.get("keys", [])) for c, spec in table.items())


def _swap_sides(cell):
    """Exchange the mannequin's left-limb and right-limb greys, as a mirror does."""
    out, rgb = cell.copy(), cell[..., :3]
    out[(rgb == raster.LEFT[:3]).all(-1), :3] = raster.RIGHT[:3]
    out[(rgb == raster.RIGHT[:3]).all(-1), :3] = raster.LEFT[:3]
    return out


def starters() -> dict:
    return {p.stem: p for p in sorted((lib.ASSETS / "starters").glob("*.png"))}
