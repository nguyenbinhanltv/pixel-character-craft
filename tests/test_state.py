"""What happens to finished pictures and approvals when the user changes their mind."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import common
import dry_run
import fake_model
from pxc import library
from pxc.job import Job

KNIGHT = {"character": "a scout in a brown coat", "view": "side2", "profile": "chibi_32", "cycles": ["walk"]}


def work(job, stop="build"):
    """Follow `next` and approve everything until `stop`; returns the last answer."""
    for _ in range(30):
        todo = job.next_action()
        if todo["action"] == stop or todo["action"] in ("ask", "build"):
            return todo
        if todo["action"] == "review":
            job.approve(todo["gate"])
        for request in todo.get("requests", []):
            fake_model.answer(request)
    raise AssertionError("the job did not finish")


class State(common.TempCase):
    def job(self, **changes):
        job = Job(self.tmp / "job")
        job.setup({**KNIGHT, **changes})
        return job

    def repaint(self, job, step):
        """Put a different picture of the same pose in place."""
        meta, grid = fake_model.read_card(job.dir / "cards" / f"{step}.png")
        art = fake_model.paint(meta, grid, {**fake_model.COSTUME, (156, 160, 166): (90, 60, 50)})
        fake_model.render(meta, art).save(job.raw(step))

    def steps(self, todo):
        return [r["step"] for r in todo["requests"]]

    def test_design_changes_reach_every_picture(self):
        job = self.job()
        self.assertEqual(work(job)["action"], "build")
        # Another picture under the same name is not approved, and pictures that copied the old one go.
        self.repaint(job, "design")
        self.assertEqual(job.next_action()["gate"], "design")
        self.assertEqual(job.approve("design"), {"set_aside": ["walk_E"]})
        self.assertEqual(self.steps(work(job, "generate")), ["walk_E"])
        work(job)
        self.assertIn("also sets aside the 1 picture", job.setup({"character": "a scout in a grey coat"})["note"])
        self.assertEqual(job.redo("design")["set_aside"], ["design", "walk_E"])
        todo = job.next_action()
        self.assertEqual((self.steps(todo), todo["images_left"]), (["design"], 2))

    def test_corrections_add_up_and_show_the_previous_version(self):
        job = self.job()
        for note in ("a longer coat", "add a full beard"):
            work(job, "review")
            job.redo("design", note)
        request = job.next_action()["requests"][0]
        self.assertIn("Requested change: a longer coat; add a full beard", Path(request["prompt_file"]).read_text())
        self.assertEqual([Path(p).name for p in request["images"]], ["earlier_design.png", "design.png"])
        # A second correction before the picture is drawn keeps the earlier version; `none` drops the notes.
        job.redo("design", "a red scarf")
        self.assertEqual(len(job.next_action()["requests"][0]["images"]), 2)
        job.redo("design", "none")
        self.assertNotIn("Requested change", Path(job.next_action()["requests"][0]["prompt_file"]).read_text())

    def test_rejected_pictures_are_never_overwritten(self):
        job = self.job()
        for _ in range(2):
            work(job, "review")
            job.redo("design")
        bin_ = job.dir / "raw" / "rejected"
        (bin_ / "design-1.png").unlink()
        kept = (bin_ / "design-2.png").read_bytes()
        for _ in range(2):
            work(job, "review")
            job.redo("design")
        self.assertEqual((bin_ / "design-2.png").read_bytes(), kept)
        self.assertEqual(len(list(bin_.iterdir())), 3)

    def test_the_command_line_keeps_earlier_settings(self):
        folder, picture = self.tmp / "my job", self.tmp / "me.png"
        Image.new("RGB", (40, 60), (90, 60, 50)).save(picture)
        dry_run.cli("setup", folder, "--character", "a knight", "--view", "side2", "--profile", "cozy_48", "--cycles", "attack_slash")
        self.assertEqual([q["field"] for q in dry_run.cli("next", folder)["questions"]], ["weapon"])
        dry_run.cli("setup", folder, "--weapon", "short sword", "--style", "cozy_fantasy", "--style-note", "muted", "--reference", picture)
        dry_run.cli("setup", folder, "--target", "auto")
        kept = Job(folder).data
        self.assertEqual([bool(kept[k]) for k in ("weapon", "style", "style_note", "reference")], [True] * 4)
        dry_run.cli("setup", folder, "--weapon", "none", "--style", "None")
        self.assertEqual([Job(folder).data[k] for k in ("weapon", "style")], ["", ""])
        dry_run.cli("setup", self.tmp / "pet", "--profile", "pet_64", "--species", "dog", "--character", "a corgi", "--view", "side2", "--cycles", "idle")
        self.assertEqual(dry_run.cli("setup", self.tmp / "pet", "--cycles", "idle,walk")["missing"], [])

    def test_animations_that_come_back_match_the_design_and_weapon(self):
        job = self.job(cycles=["idle", "walk", "attack_slash"], weapon="axe")
        work(job)
        job.setup({"cycles": ["idle"], "weapon": "spear"})
        with self.assertRaisesRegex(library.UsageError, "unusable: attack_slash_E;|unusable: attack_slash_E\\."):
            job.setup({"cycles": ["idle", "attack_slash"]})
        self.assertEqual(sorted(job.redo("design", "golden coat")["set_aside"]), ["attack_slash_E", "design", "idle_E", "walk_E"])
        work(job)
        job.setup({"cycles": ["idle", "walk"]})
        self.assertEqual(job.left(), 1)

    def test_an_earlier_design_can_come_back(self):
        job = self.job(cycles=["idle", "walk"])
        work(job)
        job.redo("design", "golden coat")
        work(job)
        bin_, raw = job.dir / "raw" / "rejected", job.dir / "raw"
        for name in ("design", "idle_E", "walk_E"):
            (bin_ / f"{name}-1.png").replace(raw / f"{name}.png")
        self.assertEqual(job.next_action()["gate"], "design")
        self.assertEqual(job.approve("design"), {})
        job.approve("pilot")
        self.assertEqual((job.next_action()["action"], job.next_action()["warnings"]), ("build", []))
        # One old picture under a new design is pointed out, not built silently.
        job.redo("design", "silver coat")
        work(job)
        next(bin_.glob("walk_E-*.png")).replace(raw / "walk_E.png")
        self.assertEqual([w["code"] for w in job.next_action()["warnings"]], ["old_design"])
        self.assertEqual(job.build()["status"], "warn")

    def test_notes_for_the_old_look_are_dropped(self):
        job = self.job(cycles=["idle", "attack_slash"], weapon="axe")
        work(job)
        job.redo("attack_slash_E", "the axe is visible in every frame")
        job.redo("idle_E", "same short fringe")
        self.assertEqual(job.setup({"weapon": "spear"})["dropped_notes"], {"attack_slash_E": "the axe is visible in every frame"})
        self.assertEqual(job.setup({"character": "a bald monk"})["dropped_notes"], {"idle_E": "same short fringe"})
        self.assertEqual(job.data["notes"], {})

    def test_a_conflict_in_a_late_picture_does_not_restart_the_job(self):
        job = self.job(key="magenta", cycles=["idle", "walk"])
        work(job, "review")
        job.approve("design")
        fake_model.answer(job.next_action()["requests"][0])
        job.approve("pilot")
        request = job.next_action()["requests"][0]
        meta, grid = fake_model.read_card(request["images"][-1])
        fake_model.render(meta, fake_model.paint(meta, grid, {**fake_model.COSTUME, (156, 160, 166): (255, 0, 255)})).save(request["save_as"])
        todo = job.next_action()
        self.assertEqual((self.steps(todo), todo["images_left"], "run_first" in todo), (["walk_E"], 1, False))
        self.assertEqual(todo["other_background"]["draws_again"], ["design", "idle_E", "walk_E"])
        failed = Path(request["save_as"]).read_bytes()
        fake_model.answer(todo["requests"][0])  # overwrites the failed picture, which was copied first
        self.assertEqual((job.dir / "raw" / "rejected" / "walk_E-1.png").read_bytes(), failed)
        # Switching the background keeps the character: the approved design goes along.
        job.setup({"key": "green"}, force=True)
        self.assertEqual([Path(p).name for p in job.next_action()["requests"][0]["images"]], ["earlier_design.png", "design.png"])

    def test_unusable_pictures_need_force(self):
        job = self.job(cycles=["walk", "idle"])
        work(job)
        with self.assertRaisesRegex(library.UsageError, "unusable: design, idle_E, walk_E"):
            job.setup({"profile": "cozy_48"})
        self.assertEqual(Job(job.dir).data["profile"], "chibi_32")
        # The same when an animation is dropped, the settings change, and it comes back.
        job.setup({"cycles": ["idle"]})
        job.setup({"profile": "cozy_48"}, force=True)
        with self.assertRaisesRegex(library.UsageError, "unusable: walk_E"):
            job.setup({"cycles": ["idle", "walk"]})
        # And when a change leaves a question open for a while.
        work(job)
        job.setup({"profile": "pet_64"})
        self.assertEqual(job.next_action()["questions"][0]["field"], "species")
        with self.assertRaisesRegex(library.UsageError, "unusable: design, idle_E"):
            job.setup({"species": "cat"})
        self.assertEqual(job.setup({"species": "cat"}, force=True)["set_aside"], ["design", "idle_E"])

    def test_new_pilot_is_reviewed(self):
        job = self.job(cycles=["turnaround"])
        work(job)
        job.setup({"cycles": ["turnaround", "walk"]})
        self.assertEqual(self.steps(work(job, "generate")), ["walk_E"])
        fake_model.answer(job.next_action()["requests"][0])
        self.assertEqual(job.next_action()["gate"], "pilot")

    def test_turnaround_comes_before_the_views_that_copy_it(self):
        job = self.job(view="topdown4")
        work(job)
        job.setup({"cycles": ["walk", "turnaround"]})
        job.redo("walk_N", "back of the head only")
        todo = job.next_action()
        self.assertEqual(self.steps(todo), ["turnaround"])
        fake_model.answer(todo["requests"][0])
        self.assertEqual([Path(p).name for p in work(job, "generate")["requests"][0]["images"]], ["character_N.png", "character.png", "walk_N.png"])

    def test_split_turnaround_at_small_sizes(self):
        """At 1K a turnaround needs several cards; each view must still get the part that shows it."""
        job = self.job(view="iso8", profile="studio_80", cycles=["turnaround", "idle"], target="auto")
        parts = [s["id"] for s in job.steps() if s["cycle"] == "turnaround"]
        self.assertGreater(len(parts), 1)
        work(job, "review")
        job.approve("design")
        for request in job.next_action()["requests"]:
            fake_model.answer(request)
        job.approve("pilot")
        todo = job.next_action()
        self.assertEqual(todo["action"], "generate")
        for request in todo["requests"]:
            heading = request["step"].split("_")[1]
            self.assertEqual(Path(request["images"][0]).name, f"character_{heading}.png")

    def test_more_directions_never_change_the_first_ones(self):
        job = self.job(view="topdown4", profile="heroic_128", cycles=["idle", "attack_slash"], weapon="axe")
        few = {s["id"]: s["poses"] for s in job.steps()}
        job.setup({"mirror": False})
        many = {s["id"]: s["poses"] for s in job.steps()}
        self.assertEqual({k: many.get(k) for k in few}, few)
        self.assertGreater(len(many), len(few))

    def test_no_mirror_keeps_finished_attacks(self):
        job = Job(self.tmp / "job")
        job.setup({**KNIGHT, "cycles": ["attack_slash"], "weapon": "axe"})
        work(job)
        job.setup({"mirror": False})
        self.assertEqual(self.steps(work(job, "generate")), ["attack_slash_W"])
        with self.assertRaisesRegex(library.UsageError, "unusable: attack_slash_E"):
            job.setup({"weapon": "two-handed hammer"})

    def test_weapon_is_asked_for_attacks(self):
        job = self.job(cycles=["attack_slash"])
        self.assertEqual([q["field"] for q in job.next_action()["questions"]], ["weapon"])
        job.setup({"weapon": ""})
        self.assertEqual(job.next_action()["action"], "generate")

    def test_background_colour_follows_the_description(self):
        job = self.job()
        work(job, "review")
        with self.assertRaisesRegex(library.UsageError, "from magenta to green"):
            job.setup({"character": "a mage in a purple robe"})
        job.setup({"character": "a mage in a purple robe"}, force=True)
        self.assertEqual(job.key(), "green")
        # A correction can name a new colour as well.
        work(job, "review")
        job.redo("design", "make the robe green with a pink belt")
        self.assertEqual(job.key(), "blue")

    def test_key_conflict_names_another_colour(self):
        job = self.job(key="magenta")
        request = job.next_action()["requests"][0]
        meta, grid = fake_model.read_card(request["images"][-1])
        path = Path(request["save_as"])
        path.parent.mkdir()
        fake_model.render(meta, fake_model.paint(meta, grid, {**fake_model.COSTUME, (156, 160, 166): (255, 0, 255)})).save(path)
        todo = job.next_action()
        self.assertEqual((todo["action"], todo["requests"]), ("regenerate", []))
        self.assertTrue(todo["run_first"].endswith("--key green --force"), todo["run_first"])

    def test_a_tall_hat_is_noticed_before_the_approval(self):
        job = self.job(view="topdown4", profile="studio_80")
        for rows, codes in ((4, []), (8, ["touches_slot"])):
            request = job.next_action()["requests"][0]
            meta, grid = fake_model.read_card(request["images"][-1])
            art = fake_model.paint(meta, grid)
            ys, xs = np.where((grid != np.array(meta["key"])).any(-1))
            art[ys.min() - rows:ys.min() + 4, int(np.median(xs)) - 5:int(np.median(xs)) + 5] = (60, 40, 90)
            Path(request["save_as"]).parent.mkdir(exist_ok=True)
            fake_model.render(meta, art).save(request["save_as"])
            todo = job.next_action()
            self.assertEqual((todo["action"], [w["code"] for w in todo.get("warnings", [])]), ("review", codes))
            job.redo("design")

    def test_design_prompt_gives_the_real_height(self):
        job = Job(self.tmp / "job")
        job.setup({"character": "a piglet", "view": "topdown4", "profile": "pet_64", "species": "piglet", "cycles": ["walk"]})
        self.assertIn("about 27 blocks from head to feet", Path(job.next_action()["requests"][0]["prompt_file"]).read_text())

    def test_small_picture_is_named_as_such(self):
        job = self.job()
        request = job.next_action()["requests"][0]
        fake_model.answer(request, size=(200, 200))
        self.assertEqual(job.next_action()["why"][0]["code"], "low_resolution")

    def test_old_sheets_stay_but_are_named(self):
        job = self.job(cycles=["idle", "walk"])
        work(job)
        self.assertEqual(job.build()["status"], "pass")
        out = job.dir / "out"
        job.setup({"cycles": ["idle"]})
        walk = ["out/job_walk.json", "out/job_walk.png"]
        report = job.build()
        self.assertEqual((report["status"], sorted(report["outdated"])), ("pass", walk))
        sheet = (out / "job_idle.png").read_bytes()
        job.redo("idle_E")
        self.assertEqual(job.build()["status"], "fail")
        report = json.loads((out / "report.json").read_text())
        self.assertEqual((report["status"], sorted(report["outdated"])), ("fail", ["out/job.tres", "out/job_idle.json", "out/job_idle.png", *walk]))
        self.assertEqual((out / "job_idle.png").read_bytes(), sheet)  # the last good sheet is still there
        for name in walk:
            (job.dir / name).unlink()
        self.assertNotIn(walk[0], job.build()["outdated"])

    def test_sliders_merge_and_reset(self):
        job = Job(self.tmp / "job")
        job.setup({"character": "a corgi", "view": "side2", "profile": "pet_64", "species": "dog", "cycles": ["idle"], "sliders": {"leg_length": 0.6}})
        job.setup({"sliders": {"head_scale": 1.2}})
        self.assertEqual(job.data["sliders"], {"leg_length": 0.6, "head_scale": 1.2})
        job.setup({"sliders": {"leg_length": 1.0}})
        self.assertEqual(job.data["sliders"], {"head_scale": 1.2})
        job.setup({"profile": "chibi_32"})
        self.assertNotIn("species", job.data)

    def test_reference_picture_is_kept_in_the_job(self):
        source = self.tmp / "photo.jpg"
        Image.new("RGB", (30, 40), "red").save(source)
        job = self.job(reference=str(source))
        source.unlink()
        first = Path(job.next_action()["requests"][0]["images"][0])
        self.assertTrue(first.is_file() and job.dir in first.parents)
        first.unlink()
        with self.assertRaisesRegex(library.UsageError, "missing from the job"):
            job.next_action()
        source.write_text("not a picture")
        with self.assertRaisesRegex(library.UsageError, "cannot read"):
            job.setup({"reference": str(source)})

    def test_damaged_files(self):
        job = self.job()
        work(job, "review")
        for name in ("cards/design.json", "frames/design.json"):
            path = job.dir / name
            path.write_text(path.read_text()[:40])
            self.assertEqual(Job(job.dir).next_action()["action"], "review", name)
        job.file.write_text("{")
        self.assertIn("damaged", dry_run.cli("next", job.dir, expect=1)["error"])

    def test_errors_are_json_with_exit_code_1(self):
        for args in (["next"], ["approve", "x", "desgin"], ["build", "x", "--colors", "many"], ["nonsense"],
                     ["setup", self.tmp / "job", "--character", b"caf\xe9"], ["setup", Path(__file__), "--character", "x"],
                     ["setup", self.tmp / "job", "--style", "nope"], ["setup", self.tmp / "job", "--cycles", "fly"]):
            args = [a if isinstance(a, bytes) else str(a) for a in args]
            with self.subTest(args):
                self.assertIn("error", dry_run.cli(*args, expect=1))
        self.assertFalse((self.tmp / "job" / "job.json").exists())


if __name__ == "__main__":
    unittest.main()
