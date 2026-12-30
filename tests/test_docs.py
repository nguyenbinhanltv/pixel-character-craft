"""Lint: frontmatter both agents accept, links, documented commands and shell syntax."""
import json
import re
import subprocess
import unittest

from common import ROOT, SKILL

import pixelchar
from pxc import library, qc
from pxc.job import KEY_WORDS

DOCS = [p for p in ROOT.rglob("*.md") if ".git" not in p.parts]


def frontmatter():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    head = re.match(r"---\n(.*?)\n---\n", text, re.S).group(1)
    fields, parent = {}, None
    for line in head.splitlines():
        key, _, value = line.strip().partition(": ")
        if line.startswith("  "):
            fields[parent][key] = value.strip('"')
        elif value:
            fields[key] = value
        else:
            parent = key.rstrip(":")
            fields[parent] = {}
    return fields, text


class SkillFile(unittest.TestCase):
    def test_frontmatter_is_portable(self):
        fields, text = frontmatter()
        self.assertEqual(set(fields), {"name", "description", "license", "metadata"})
        self.assertEqual(fields["name"], SKILL.name)
        self.assertRegex(fields["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(fields["name"]), 64)
        self.assertLessEqual(len(fields["description"]), 1024)
        self.assertNotRegex(fields["description"], r"[<>]|: ")  # an unquoted ": " would break YAML
        self.assertLess(len(text.encode()), 8000)
        self.assertLess(text.count("\n"), 500)

    def test_no_agent_specific_syntax(self):
        for path in [SKILL / "SKILL.md", *(SKILL / "references").glob("*.md")]:
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"\$ARGUMENTS|\$\{CLAUDE_|!`", path.name)

    def test_openai_metadata(self):
        text = (SKILL / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertIn(f"${SKILL.name}", text)
        self.assertLessEqual(len(re.search(r'display_name: "(.*)"', text).group(1)), 64)

    def test_no_plugin_manifest_above_the_skill(self):
        self.assertEqual([p for p in ROOT.rglob("plugin.json")], [])

    def test_licence_ships_with_the_skill(self):
        for name in ("LICENSE", "NOTICE"):
            self.assertEqual((ROOT / name).read_text(), (SKILL / name).read_text())
        self.assertIn("nb3-pixel-character-craft contributors", (SKILL / "THIRD_PARTY_NOTICES.md").read_text())


class Markdown(unittest.TestCase):
    def test_links_resolve(self):
        for path in DOCS:
            text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
            for target in re.findall(r"\]\(([^)\s]+)\)", text):
                if not re.match(r"[a-z]+:|#", target):
                    self.assertTrue((path.parent / target.split("#")[0]).exists(), f"{path.name}: {target}")

    def test_fences_are_closed_and_tables_are_even(self):
        for path in DOCS:
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(sum(x.lstrip().startswith("```") for x in lines) % 2, 0, path.name)
            fenced, width = False, None
            for number, line in enumerate(lines, 1):
                fenced ^= line.lstrip().startswith("```")
                cells = len(re.findall(r"(?<!\\)\|", re.sub(r"`[^`]*`", "", line))) if line.startswith("|") and not fenced else None
                if cells and width:
                    self.assertEqual(cells, width, f"{path.name}:{number} has a different number of columns")
                width = cells

    def test_documented_commands_parse(self):
        found = 0
        for path in DOCS:
            text = path.read_text(encoding="utf-8")
            for line in re.findall(r"^python3 \S*pixelchar\.py (.+)$", text, re.M):
                import shlex
                pixelchar.parse(shlex.split(line))
                found += 1
        self.assertGreaterEqual(found, 3)

    def test_english_is_the_default_and_translations_keep_up(self):
        """NAME.md is English and NAME.vi.md is Vietnamese, with the same headings, lists, tables and commands."""
        switch = r"^\*\*English\*\* · \[Tiếng Việt\]\((\S+)\)$|^\[English\]\((\S+)\) · \*\*Tiếng Việt\*\*$"
        translated = [p for p in DOCS if p.name.endswith(".vi.md")]
        self.assertEqual(len(translated), 3)
        for path in set(DOCS) - set(translated):
            text = re.sub(switch, "", path.read_text(encoding="utf-8"), flags=re.M)
            self.assertNotRegex(text, r"[ăđơưĂĐƠƯạ-ỹẠ-Ỹ]", path.name)

        def outline(text):
            lines = re.sub(r"```.*?```", "", text, flags=re.S).splitlines()
            shape = [re.match(r"#+ |\d+\. |- (\[.\])?|\|", x) for x in lines]
            return [m.group() for m in shape if m], re.findall(r"```bash\n(.*?)```", text, re.S)

        for path in translated:
            default = path.with_name(path.name.replace(".vi.md", ".md"))
            ours, theirs = (p.read_text(encoding="utf-8") for p in (default, path))
            self.assertEqual(re.search(switch, ours, re.M).group(1), path.name)
            self.assertEqual(re.search(switch, theirs, re.M).group(2), default.name)
            self.assertEqual(outline(ours), outline(theirs), path.name)

    def test_references_match_the_data(self):
        text = (SKILL / "references" / "options.md").read_text(encoding="utf-8")
        spec = library.load("profiles.json")
        for name in [*spec["profiles"], *spec["views"], *library.load("poses.json")["cycles"], *library.quadruped.SLIDERS]:
            self.assertIn(f"`{name}`", text)
        for name, (low, high) in library.quadruped.SLIDERS.items():
            self.assertRegex(text, rf"`{name}` \| {low} to {high} ")
        for name, p in spec["profiles"].items():
            self.assertRegex(text, rf"`{name}` \| {p['cell']} \| about {p['height']} px")
        table = (SKILL / "references" / "image-models.md").read_text(encoding="utf-8")
        for name, target in spec["image"]["targets"].items():
            for w, h in list(target["sizes"].values())[:3]:
                self.assertIn(f"{w}x{h}", table, name)

    def test_every_failure_code_has_advice(self):
        source = (SKILL / "scripts" / "pxc" / "qc.py").read_text(encoding="utf-8")
        codes = set(re.findall(r'"code": "(\w+)"', source)) | {"clipped", "touches_slot", "low_resolution", "ground_line",
                                                               "not_pixel_art", "key_conflict", "colour_shift", "uneven_scale",
                                                               "stray_marks", "frame_shift", "halo", "wrong_facing", "off_card"}
        from pxc import prompts
        text = (SKILL / "references" / "troubleshooting.md").read_text(encoding="utf-8")
        for code in codes:
            self.assertIn(f"`{code}`", text)
            self.assertIn(code, prompts.FIXES)

    def test_new_pose_example_renders(self):
        text = (SKILL / "references" / "extending.md").read_text(encoding="utf-8")
        entry = json.loads("{" + re.search(r"```json\n(.*?)```", text, re.S).group(1) + "}")
        table = library.load("poses.json")["cycles"]
        table.update(entry)
        self.addCleanup(table.pop, "kick")
        for frame in range(4):
            for direction in ("S", "E", "N"):
                _, dropped = library.render("studio_80", "topdown4", "kick", direction, frame)
                self.assertEqual(dropped, 0)


class Prompts(unittest.TestCase):
    def prompt(self, cycle, direction, view="topdown4", profile="studio_80", weapon=""):
        from pxc import prompts
        frames = [{"dir": direction, "frame": f} for f in range(library.cycle(profile, cycle)["frames"])]
        meta = {"frames": frames, "key": [255, 0, 255], "grid": [100, 100], "cols": 4, "rows": 1, "aspect": "4:3"}
        job = {"profile": profile, "view": view, "character": "a scout", "weapon": weapon, "key": "magenta"}
        text = prompts.compose(job, {"cycle": cycle, "kind": "cycle", "armed": bool(weapon)}, meta, [(None, "the character")], [])
        self.assertNotRegex(text, r"[{}]|None|\n\n\n")
        return text

    def test_text_agrees_with_the_card(self):
        self.assertIn("eyes closed", self.prompt("sleep", "S"))
        self.assertIn("head nearest the viewer", self.prompt("sleep", "N"))
        self.assertIn("Frame 5 and 6: lying on the back", self.prompt("death", "S"))
        for direction in "SEN":
            self.assertIn("in frame 5 and 6 the eyes are closed", self.prompt("death", direction))
        self.assertNotIn("walking", self.prompt("idle", "NE", "iso8"))
        self.assertIn("only the eye nearest the viewer", self.prompt("walk", "E"))
        self.assertIn("both eyes visible", self.prompt("walk", "E", "side2", "side_chibi_64"))
        self.assertIn("Frames 2 and 4 share a pose", self.prompt("wave", "S"))
        self.assertIn("breathing motion is small", self.prompt("idle", "E", "side2", "side_chibi_64"))
        self.assertIn("Frames: 1 raise guard", self.prompt("guard", "S", weapon="axe"))
        self.assertIn("dark brown", self.prompt("guard", "S", weapon="axe"))


class Shell(unittest.TestCase):
    def test_installer_syntax(self):
        subprocess.run(["bash", "-n", str(ROOT / "scripts" / "install.sh")], check=True)


if __name__ == "__main__":
    unittest.main()
