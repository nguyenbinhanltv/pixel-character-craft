"""Every pose fits its cell and card, stays readable, and walks do not drift from the reference rig."""
import hashlib
import unittest

from common import TempCase  # noqa: F401  (sets sys.path)

import numpy as np

from pxc import cards, library, raster

# Silhouettes of the eight walk frames facing E. The rig was checked pixel by pixel against the
# upstream generator when it was ported; these hashes keep later edits from changing it unnoticed.
WALK_E = {
    "chibi_32": "31a3c0eb3c7e9db0",
    "cozy_48": "c7fec7b5f9035d46",
    "studio_80": "04596c8fa2b9e3b8",
    "heroic_128": "b60dc2f9858af097",
    "side_chibi_64": "25b561a9594b893e",
    "pet_64": "40d1d3167c7cd5af",
}


def looks(profile):
    p = library.profile(profile)
    for view in p["views"]:
        for species in (library.load("species.json") if p["subject"] == "quadruped" else [None]):
            yield {"profile": profile, "view": view, "species": species, "weapon": p["subject"] == "humanoid"}


def margins(look, cycle, directions):
    """Smallest free space around the mannequin: (above, below, beside)."""
    box = []
    for d in directions:
        for f in range(library.cycle(look["profile"], cycle)["frames"]):
            ys, xs = np.where(cards.frame_image(look, cycle, d, f)[..., 3] > 0)
            cell = library.geometry(look["profile"], cycle, look["view"])["cell"]
            box.append((ys.min(), cell - 1 - ys.max(), min(xs.min(), cell - 1 - xs.max())))
    return np.array(box).min(0)


def check_profile(case, profile):
    targets = library.load("profiles.json")["image"]["targets"]
    for look in looks(profile):
        drawn = [d for d, _, flipped in library.rows(look["view"], True) if not flipped]
        for cycle in library.cycles_for(profile):
            with case.subTest(cycle=cycle, **look):
                count = library.cycle(profile, cycle)["frames"]
                slot = cards.slot_for(look, cycle, drawn)  # raises when a pose is cut off by the cell
                case.assertIn(count, (1, 4, 6, 8))
                layouts = cards.choose_layout(len(drawn) if cycle == "turnaround" else count, slot["w"], slot["h"], targets["2k"])
                case.assertGreaterEqual(layouts[0]["block"], targets["2k"]["want"])
                above, below, beside = margins(look, cycle, drawn)
                case.assertGreaterEqual(above, max(3, library.profile(profile)["height"] // 10), "no room for hair")
                case.assertGreaterEqual(below, 1)
                case.assertGreaterEqual(beside, 2)


class Poses(unittest.TestCase):
    def test_moving_frames_differ(self):
        for cycle in ("walk", "run", "attack_slash", "cast", "hurt", "death", "jump"):
            for direction in ("S", "E", "N"):
                frames = [library.render("studio_80", "topdown4", cycle, direction, f, weapon=True)[0]
                          for f in range(library.cycle("studio_80", cycle)["frames"])]
                self.assertEqual(len({f.tobytes() for f in frames}), len(frames), f"{cycle} {direction}")

    def test_jump_leaves_the_ground(self):
        lows = []
        for f in range(6):
            cell = library.render("side_chibi_64", "side2", "jump", "E", f)[0]
            lows.append(int(np.where(cell[..., 3].any(1))[0][-1]))
        self.assertGreaterEqual(max(lows) - min(lows), 8)

    def test_nothing_sinks_into_the_floor_seen_from_the_side(self):
        for name, p in library.load("profiles.json")["profiles"].items():
            for cycle in library.cycles_for(name):
                ground = library.geometry(name, cycle, "side2")["foot"][1]
                low = [int(np.where(library.render(name, "side2", cycle, "E", f)[0][..., 3].any(1))[0][-1]) - ground
                       for f in range(library.cycle(name, cycle)["frames"])]
                self.assertLessEqual(max(low), 2, (name, cycle, low))
                if cycle in ("idle", "sleep"):  # breathing and sleeping stay on the ground
                    self.assertLessEqual(max(low) - min(low), 0 if p["subject"] == "humanoid" else 1, (name, cycle, low))
                if cycle == "death":
                    self.assertGreaterEqual(low[-1], -2, (name, low))

    def test_weapon_guide_shows_in_every_frame(self):
        guides = [np.array(c[:3]) for c in (raster.PROP, raster.PROP_BEHIND)]
        for name, p in library.load("profiles.json")["profiles"].items():
            if p["subject"] != "humanoid":
                continue
            for view in p["views"]:
                for d, _, flipped in library.rows(view, True):
                    for cycle in ("attack_slash", "guard"):
                        for f in range(library.cycle(name, cycle)["frames"]) if not flipped else ():
                            cell = library.render(name, view, cycle, d, f, weapon=True)[0]
                            seen = sum((cell[..., :3] == g).all(-1).sum() for g in guides)
                            self.assertGreaterEqual(seen, 2, (name, view, cycle, d, f))

    def test_back_views_have_no_eyes(self):
        for direction, eyes in (("S", True), ("N", False)):
            cell = library.render("studio_80", "iso8", "turnaround", direction, 0)[0]
            top = np.where(cell[..., 3].any(1))[0][0]
            face = cell[top + 3:top + 15, 34:46, :3]
            self.assertEqual(bool((face == raster.OUTLINE[:3]).all(-1).any()), eyes, direction)

    def test_rig_is_unchanged(self):
        for profile, want in WALK_E.items():
            view = library.profile(profile)["views"][0]
            data = b"".join((library.render(profile, view, "walk", "E", f)[0][..., 3] > 0).tobytes() for f in range(library.cycle(profile, "walk")["frames"]))
            self.assertEqual(hashlib.sha256(data).hexdigest()[:16], want, profile)

    def test_bad_sliders_are_refused(self):
        for sliders in ({"leg_length": 0}, {"leg_length": float("nan")}, {"wings": 1}):
            with self.assertRaises(library.UsageError):
                library.render("pet_64", "iso8", "walk", "E", 0, "dog", sliders)


for _name in library.load("profiles.json")["profiles"]:
    setattr(Poses, f"test_fits_{_name}", lambda self, name=_name: check_profile(self, name))


if __name__ == "__main__":
    unittest.main()
