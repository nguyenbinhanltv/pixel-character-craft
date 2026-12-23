"""Extraction, checks and the job flow, using pictures from a simulated image model."""
import json
import unittest
from pathlib import Path

from common import TempCase

import numpy as np
from PIL import Image

import dry_run
import fake_model
from pxc import cards, extract, library, qc
from pxc.job import Job


def make_card(folder, profile="studio_80", view="iso8", cycle="walk", direction="SE", weapon=False, key=(255, 0, 255)):
    look = {"profile": profile, "view": view, "weapon": weapon}
    drawn = [d for d, _, flipped in library.rows(view, True) if not flipped]
    slot = cards.slot_for(look, cycle, drawn)
    count = library.cycle(profile, cycle)["frames"]
    layout = cards.choose_layout(count, slot["w"], slot["h"], library.load("profiles.json")["image"]["targets"]["2k"])[0]
    image, meta = cards.compose(look, cycle, [(direction, f) for f in range(layout["per"])], slot, layout, key, "2k")
    cards.write(folder / "card.png", image, meta)
    return cards.read(folder / "card.png")


def truth(card, art):
    """The painted grid cut into cells by the sidecar: what a perfect extraction returns."""
    meta, _, mask = card
    out = []
    for f in meta["frames"]:
        (x0, y0, x1, y1), (ax, ay), (fx, fy) = f["slot"], f["anchor"], meta["foot"]
        cell = np.zeros((meta["cell"], meta["cell"], 4), np.uint8)
        ys, xs = np.where((art[y0:y1, x0:x1] != np.array(meta["key"])).any(-1))
        cell[ys + y0 - ay + fy, xs + x0 - ax + fx, :3] = art[ys + y0, xs + x0]
        cell[ys + y0 - ay + fy, xs + x0 - ax + fx, 3] = 255
        out.append(cell)
    return out


class Extraction(TempCase):
    def recover(self, card, **defects):
        """The figures must come back whole. Where the grid drifts, one may stand a pixel off."""
        art = fake_model.paint(card[0], card[1])
        fake_model.render(card[0], art, **defects).save(self.tmp / "raw.png")
        cells, guides, report = extract.extract(self.tmp / "raw.png", card)
        for got, want in zip(cells, truth(card, art)):
            if "wobble" in defects:
                got = max((np.roll(got, (dy, dx), (0, 1)) for dy in (-1, 0, 1) for dx in (-1, 0, 1)), key=lambda c: ((c[..., 3] > 0) & (want[..., 3] > 0)).sum())
            a, b = got[..., 3] > 0, want[..., 3] > 0
            self.assertGreater((a & b).sum() / (a | b).sum(), 0.995, defects)
            self.assertLess(np.abs(got[a & b][:, :3].astype(int) - want[a & b][:, :3]).max(-1).mean(), 12, defects)
        return cells, guides, report

    def test_model_defects(self):
        card = make_card(self.tmp)
        w, h = card[0]["request_px"]
        for defects in ({"blur": 0, "quality": 0}, {}, {"blur": 1.2, "quality": 80}, {"shift": (9, -6)}, {"wobble": 0.8}, {"alpha": True},
                        {"size": (w * 7 // 8, h * 7 // 8)}):
            with self.subTest(**defects):
                cells, guides, report = self.recover(card, **defects)
                self.assertEqual(qc.check(cells, guides, report)["status"], "pass")

    def test_small_and_wide_cards(self):
        self.recover(make_card(self.tmp, "chibi_32", "topdown4", "walk", "S"))
        self.recover(make_card(self.tmp, "studio_80", "topdown4", "attack_slash", "E", True))

    def test_jump_height_survives(self):
        cells, guides, _ = self.recover(make_card(self.tmp, "side_chibi_64", "side2", "jump", "E"))
        low = [int(np.where(c[..., 3].any(1))[0][-1]) for c in cells]
        self.assertEqual(low, [int(np.where(g[..., 3].any(1))[0][-1]) for g in guides])

    def test_purple_character_on_a_green_key(self):
        card = make_card(self.tmp, key=(0, 255, 0))
        art = card[1].copy()
        art[card[2]] = (160, 64, 176)
        fake_model.render(card[0], art).save(self.tmp / "raw.png")
        cells, _, _ = extract.extract(self.tmp / "raw.png", card)
        self.assertGreater(sum((c[..., 3] > 0).sum() for c in cells), 0.99 * card[2].sum())

    def test_real_model_picture(self):
        """A full-size design picture from upstream, not from our simulator: 68 x 136 blocks of 5.25 px, read back exactly."""
        path = Path(__file__).parent / "data" / "real_model_picture.png"
        rgb = np.array(Image.open(path))
        h, w = rgb.shape[:2]
        for grid_w, grid_h, good in ((68, 136, True), (43, 86, False)):  # the true grid, and a coarser one
            pitch = w / grid_w
            middle = rgb[np.ix_(((np.arange(grid_h) + 0.5) * pitch).astype(int), ((np.arange(grid_w) + 0.5) * pitch).astype(int))]
            solid = np.sqrt(((middle.astype(float) - (254, 2, 253)) ** 2).sum(-1)) > 95
            card = np.where(solid[..., None], 156, (255, 0, 255)).astype(np.uint8)
            meta = {"grid": [grid_w, grid_h], "cols": 1, "rows": 1, "aspect": "1:2", "key": [255, 0, 255], "cell": 160, "foot": [80, 150],
                    "frames": [{"dir": "SE", "frame": 0, "slot": [0, 0, grid_w, grid_h], "anchor": [grid_w // 2, grid_h - 4]}]}
            cells, guides, report = extract.extract(path, (meta, card, solid))
            codes = [f["code"] for f in qc.check(cells, guides, report)["findings"]]
            self.assertEqual("not_pixel_art" in codes, not good, codes)
            if good:
                x, y = 80 - grid_w // 2, 150 - (grid_h - 4)
                got = cells[0][y:y + grid_h, x:x + grid_w]
                self.assertLessEqual((solid != (got[..., 3] > 0)).sum(), 3)
                both = solid & (got[..., 3] > 0)
                self.assertLess((np.abs(got[both][:, :3].astype(int) - middle[both]).max(-1) > 24).mean(), 0.005)

    def test_paint_close_to_the_background_survives(self):
        card = make_card(self.tmp, "chibi_32", "topdown4", "walk", "S")
        for paint, level in (((240, 40, 200), "warn"), ((200, 30, 200), "warn"), ((255, 0, 255), "fail")):
            art = fake_model.paint(card[0], card[1], {**fake_model.COSTUME, (156, 160, 166): paint})
            fake_model.render(card[0], art).save(self.tmp / "raw.png")
            cells, guides, report = extract.extract(self.tmp / "raw.png", card)
            found = [(f["level"], f["code"]) for f in qc.check(cells, guides, report)["findings"]]
            self.assertIn((level, "key_conflict"), found, paint)
            if level == "warn":
                self.assertGreater(sum((c[..., 3] > 0).sum() for c in cells), 0.99 * card[2].sum(), paint)

    def test_tall_hair_does_not_change_the_scale(self):
        look = {"profile": "cozy_48", "view": "topdown4"}
        slot = cards.slot_for(look, "idle", ["S"])
        layout = cards.choose_layout(1, slot["h"] + 4, slot["h"] + 4, {"want": 10, "sizes": {"1:1": [2048, 2048]}})[0]
        image, meta = cards.compose(look, "idle", [("S", 0)], slot, layout, (255, 0, 255), "2k")
        cards.write(self.tmp / "card.png", image, meta)
        card = cards.read(self.tmp / "card.png")
        art = fake_model.paint(card[0], card[1])
        ys, xs = np.where(card[2])
        art[ys.min() - 6:ys.min() + 3, int(np.median(xs)) - 5:int(np.median(xs)) + 5] = (92, 58, 40)
        fake_model.render(card[0], art).save(self.tmp / "raw.png")
        cells, guides, report = extract.extract(self.tmp / "raw.png", card)
        self.assertEqual(report["register"], "nominal")
        self.assertEqual((cells[0][..., 3] > 0).sum(), (art != np.array(meta["key"])).any(-1).sum())

    def test_design_drawn_with_other_blocks_is_read_on_its_own_grid(self):
        look = {"profile": "cozy_48", "view": "side2"}
        slot = cards.slot_for(look, "idle", ["E"])
        layout = cards.choose_layout(1, slot["h"] + 4, slot["h"] + 4, {"want": 10, "sizes": {"1:1": [2048, 2048]}})[0]
        image, meta = cards.compose(look, "idle", [("E", 0)], slot, layout, (255, 0, 255), "2k")
        cards.write(self.tmp / "card.png", image, meta)
        card = cards.read(self.tmp / "card.png")
        art = fake_model.paint(card[0], card[1])
        picture = np.array(fake_model.render(card[0], art, blur=0, quality=0).convert("RGB"))
        h, w = picture.shape[:2]
        fake_model.render(card[0], art, wobble=0.6).save(self.tmp / "drift.png")  # a drifting grid only looks like another size
        report = extract.extract(self.tmp / "drift.png", card)[2]
        self.assertEqual(report["register"], "nominal")
        for scale in (0.85, 1.0, 1.1):
            small = Image.fromarray(picture).resize((round(w * scale), round(h * scale)), Image.NEAREST)
            page = Image.new("RGB", (w, h), (255, 0, 255))
            page.paste(small, ((w - small.width) // 2, h - small.height - 20 if scale < 1 else (h - small.height) // 2))
            page.save(self.tmp / "raw.png")
            cells, _, _ = extract.extract(self.tmp / "raw.png", card)
            size = (cells[0][..., 3] > 0).sum() / (art != np.array(meta["key"])).any(-1).sum()
            self.assertAlmostEqual(float(size), 1.0, delta=0.02, msg=scale)

    def test_other_proportions_do_not_move_the_figure(self):
        """A taller, shorter or one-sided character keeps its feet on the ground and its place in the cell."""
        card = make_card(self.tmp, "heroic_128", "topdown4", "walk", "S")
        meta, grid, mask = card
        art, key = fake_model.paint(meta, grid), np.array(meta["key"], np.uint8)
        for size, cape in ((0.9, 0), (1.1, 0), (1.0, 14)):
            page = np.tile(key, (*grid.shape[:2], 1))
            for f in meta["frames"]:
                x0, y0, x1, y1 = f["slot"]
                foot, middle = np.where(mask[y0:y1, x0:x1].any(1))[0][-1] + 1, f["anchor"][0] - x0
                yy, xx = np.mgrid[:y1 - y0, :x1 - x0] + 0.5
                sy, sx = np.floor(foot + (yy - foot) / size).astype(int), np.floor(middle + (xx - middle) / size).astype(int)
                ok = (sy >= 0) & (sy < y1 - y0) & (sx >= 0) & (sx < x1 - x0)
                page[y0:y1, x0:x1][ok] = art[y0:y1, x0:x1][sy[ok], sx[ok]]
                if cape:
                    page[y0 + foot - 60:y0 + foot - 20, x0 + middle:x0 + middle + 14 + cape // 2] = (90, 30, 40)
            fake_model.render(meta, page).save(self.tmp / "raw.png")
            cells, guides, report = extract.extract(self.tmp / "raw.png", card)
            self.assertEqual((report["shift"], [f["corrected"] for f in report["frames"]]), ([0, 0], [[0, 0]] * len(cells)), (size, cape))
            self.assertNotIn("ground_line", [f["code"] for f in qc.check(cells, guides, report)["findings"]])

    def test_unusable_pictures_are_refused(self):
        card = make_card(self.tmp)
        w, h = card[0]["request_px"]
        noise = np.random.default_rng(0).integers(0, 255, (h, w, 3), dtype=np.uint8)
        flat = np.zeros((h, w, 3), np.uint8)
        flat[:] = card[0]["key"]
        for name, picture in (("scene", noise), ("empty", flat)):
            Image.fromarray(picture).save(self.tmp / f"{name}.png")
            with self.assertRaises(extract.IntakeError, msg=name):
                extract.extract(self.tmp / f"{name}.png", card)
        fake_model.render(card[0], fake_model.paint(card[0], card[1]), size=(w // 4, h // 4)).save(self.tmp / "tiny.png")
        with self.assertRaisesRegex(extract.IntakeError, "px per art pixel"):
            extract.extract(self.tmp / "tiny.png", card)
        (self.tmp / "text.png").write_text("not a picture")
        with self.assertRaises(extract.IntakeError):
            extract.extract(self.tmp / "text.png", card)


class Checks(TempCase):
    def test_broken_animations_are_caught(self):
        card = make_card(self.tmp)
        fake_model.render(card[0], fake_model.paint(card[0], card[1])).save(self.tmp / "raw.png")
        cells, guides, report = extract.extract(self.tmp / "raw.png", card)
        self.assertEqual(qc.check(cells, guides, report)["status"], "pass")

        def edit(change):
            out = [c.copy() for c in cells]
            change(out)
            return qc.check(out, guides, report)

        def headless(out):
            top = np.where(out[1][..., 3].any(1))[0][0]
            out[1][:top + 16] = 0

        def recolour(out):
            for c in out[4:]:
                c[..., :3] = np.where(c[..., 3:] > 0, 255 - c[..., :3], 0)

        for name, change, code in (
                ("frozen", lambda o: o.__setitem__(slice(None), [o[0]] * 8), "repeated_pose"),
                ("same step twice", lambda o: o.__setitem__(slice(4, 8), o[:4]), "repeated_pose"),
                ("blank", lambda o: o[2].fill(0), "missing_frames"),
                ("reversed", lambda o: o.reverse(), "wrong_pose"),
                ("floating", lambda o: o.__setitem__(1, extract._shift(o[1], -5, 0)), "ground_line"),
                ("headless", headless, "uneven_scale"),
                ("recoloured", recolour, "colour_shift")):
            result = edit(change)
            self.assertEqual(result["status"], "fail", name)
            self.assertIn(code, [f["code"] for f in result["findings"]], name)
        # A drift that nobody can see must not reject a good card.
        for seed in range(6):
            tint = np.random.default_rng(seed).integers(-4, 5, (8, 3))
            out = edit(lambda o: [np.copyto(c[..., :3], (c[..., :3].astype(int) + t).clip(0, 255).astype(np.uint8)) for c, t in zip(o, tint)])
            self.assertEqual(out["findings"], [])

    def test_bad_pictures_are_caught(self):
        card = make_card(self.tmp)
        meta, grid, _ = card
        art, key = fake_model.paint(meta, grid), np.array(meta["key"], np.uint8)
        x0, y0, x1, y1 = meta["frames"][3]["slot"]

        def look(image, name):
            image.save(self.tmp / "raw.png")
            result = qc.check(*extract.extract(self.tmp / "raw.png", card))
            return result["status"], [f["code"] for f in result["findings"]]

        def moved(by):
            out = art.copy()
            out[y0:y1, x0:x1] = key
            ys, xs = np.where((art[y0:y1, x0:x1] != key).any(-1))
            out[ys + y0, xs + x0 + by] = art[ys + y0, xs + x0]
            return out

        mirrored = np.tile(key, (*grid.shape[:2], 1))
        for f in meta["frames"]:
            a, b, c, d = f["slot"]
            ys, xs = np.where((art[b:d, a:c] != key).any(-1))
            mirrored[ys + b, 2 * f["anchor"][0] - 1 - (xs + a)] = art[ys + b, xs + a]
        marked = art.copy()
        marked[y0 + 6:y0 + 9, x0 + 4:x0 + 7] = (250, 250, 250)
        glowing = art.copy()
        body = (art != key).any(-1)
        glowing[qc._touching(body) & ~body] = (255, 255, 255)
        size = tuple(meta["request_px"])
        w, h = size
        fine = np.random.default_rng(1).integers(-60, 60, (h // 5, w // 5, 1))  # texture at half the card's block size
        fine = np.kron(fine, np.ones((5, 5, 1), int))
        fine = np.pad(fine, ((0, h - fine.shape[0]), (0, w - fine.shape[1]), (0, 0)))
        sharp = np.array(fake_model.render(meta, art, blur=0, quality=0).convert("RGB")).astype(int)
        fine = np.where((sharp == key).all(-1)[..., None], sharp, (sharp + fine).clip(0, 255)).astype(np.uint8)
        coarse = np.tile(key, (*grid.shape[:2], 1))
        for f in meta["frames"]:
            a, b, c, d = f["slot"]
            coarse[b:d, a:c] = art[b:d, a:c]
        ys, xs = (np.arange(n) // 2 * 2 for n in grid.shape[:2])
        coarse = coarse[np.ix_(ys, xs)]
        for name, image, status, code in (
                ("mirrored", fake_model.render(meta, mirrored), "fail", "wrong_facing"),
                ("blended", Image.fromarray(art).resize(size, Image.BICUBIC), "warn", "not_pixel_art"),
                ("half-size pixels", Image.fromarray(fine), "fail", "not_pixel_art"),
                ("double-size pixels", fake_model.render(meta, coarse), "warn", "not_pixel_art"),
                ("moved 6", fake_model.render(meta, moved(6)), "warn", "frame_shift"),
                ("watermark", fake_model.render(meta, marked), "warn", "stray_marks"),
                ("glow", fake_model.render(meta, glowing), "warn", "halo")):
            got = look(image, name)
            self.assertEqual((got[0], code in got[1]), (status, True), (name, got))


class Flow(TempCase):
    SETUP = ["--character", "a red-haired scout", "--view", "topdown4", "--profile", "chibi_32"]

    def fulfil(self, todo):
        for request in todo["requests"]:
            fake_model.answer(request)

    def test_missing_answers_are_asked_not_guessed(self):
        result = dry_run.drive(self.tmp / "job", dry_run.CASES["missing"], say=lambda *_: None)
        self.assertEqual([q["field"] for q in result["questions"]], ["view", "profile", "cycles"])
        self.assertFalse((self.tmp / "job" / "cards").exists())

    def test_gates_redo_and_build(self):
        folder = self.tmp / "my scout"
        dry_run.cli("setup", folder, *self.SETUP, "--cycles", "walk")
        todo = dry_run.cli("next", folder)
        self.assertEqual([r["step"] for r in todo["requests"]], ["design"])
        dry_run.cli("approve", folder, "design", expect=1)
        self.fulfil(todo)
        self.assertEqual(dry_run.cli("next", folder)["gate"], "design")
        dry_run.cli("approve", folder, "pilot", expect=1)
        dry_run.cli("redo", folder, "design", "--note", "longer hair")
        todo = dry_run.cli("next", folder)
        self.assertIn("longer hair", Path(todo["requests"][0]["prompt_file"]).read_text())
        self.assertEqual(len(list((folder / "raw" / "rejected").iterdir())), 1)
        self.fulfil(todo)
        dry_run.cli("next", folder)
        dry_run.cli("approve", folder, "design")
        todo = dry_run.cli("next", folder)
        self.assertEqual([r["step"] for r in todo["requests"]], ["walk_S"])
        self.assertEqual(dry_run.cli("build", folder, expect=2)["status"], "fail")
        self.fulfil(todo)
        self.assertEqual(dry_run.cli("next", folder)["gate"], "pilot")
        dry_run.cli("approve", folder, "pilot")
        todo = dry_run.cli("next", folder)
        self.assertEqual([r["step"] for r in todo["requests"]], ["walk_E", "walk_N"])
        self.fulfil(todo)
        self.assertEqual(dry_run.cli("next", folder)["action"], "build")
        report = dry_run.cli("build", folder)
        self.assertEqual(report["status"], "pass")
        self.check_output(folder, "my_scout_walk")

    def check_output(self, folder, stem):
        sheet = np.array(Image.open(folder / "out" / f"{stem}.png"))
        data = json.loads((folder / "out" / f"{stem}.json").read_text())
        sprite = data["meta"]["sprite"]
        cell, n = sprite["cell"], len(data["frames"]) // len(sprite["directions"])
        self.assertEqual(sheet.shape, (cell * 4, cell * 8, 4))
        self.assertEqual(set(np.unique(sheet[..., 3])), {0, 255})
        self.assertLessEqual(len(np.unique(sheet[sheet[..., 3] > 0][:, :3], axis=0)), library.profile("chibi_32")["colors"])
        self.assertEqual([f["filename"] for f in data["frames"]], [str(i) for i in range(32)])
        self.assertEqual([t["to"] - t["from"] + 1 for t in data["meta"]["frameTags"]], [n] * 4)
        # W is E flipped and half a cycle later, so that the same foot leads.
        rows = [sheet[i * cell:(i + 1) * cell].reshape(cell, n, cell, 4).swapaxes(0, 1) for i in range(4)]
        self.assertEqual((sprite["mirrored"], sprite["mirrorPhase"]), (["W"], 4))
        self.assertTrue((rows[3] == np.roll(rows[1], -4, 0)[:, :, ::-1]).all())
        godot = (folder / "out" / "my_scout.tres").read_text()
        self.assertEqual(godot.count('type="AtlasTexture"'), 32)
        self.assertEqual(godot.count("SubResource("), 32)
        self.assertIn('"name": &"walk_W"', godot)

    def test_bad_picture_is_regenerated_with_a_fix(self):
        folder = self.tmp / "job"
        dry_run.cli("setup", folder, *self.SETUP, "--cycles", "idle")
        request = dry_run.cli("next", folder)["requests"][0]
        raw = Path(request["save_as"])
        raw.parent.mkdir()
        for attempt in range(1, 4):
            Image.new("RGB", (600 + attempt, 600), (200, 200, 200)).save(raw)
            todo = dry_run.cli("next", folder)
            self.assertEqual((todo["action"], todo["failures"], todo["ask_user_first"]), ("regenerate", attempt, attempt == 3))
        self.assertIn("previous attempt failed", Path(todo["requests"][0]["prompt_file"]).read_text())

    def test_key_colour_avoids_the_character(self):
        for words, key in (("blue cape", "magenta"), ("pink hair", "green"), ("purple robe and green boots", "blue")):
            job = Job(self.tmp / words.replace(" ", ""))
            job.setup({"character": words})
            self.assertEqual(job.key(), key)

    def test_refuses_to_write_into_the_skill(self):
        self.assertIn("not inside", dry_run.cli("setup", library.SKILL_DIR / "job", expect=1)["error"])


if __name__ == "__main__":
    unittest.main()
