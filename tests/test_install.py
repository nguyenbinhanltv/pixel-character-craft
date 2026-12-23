"""Run the installer against a temporary home folder."""
import os
import subprocess
import unittest

from common import ROOT, SKILL, TempCase

SCRIPT = ROOT / "scripts" / "install.sh"


class Install(TempCase):
    def run_script(self, *args, ok=True, script=SCRIPT, cwd=None, **extra):
        env = {k: v for k, v in os.environ.items() if k not in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "XDG_DATA_HOME")}
        done = subprocess.run(["bash", str(script), *args], capture_output=True, text=True, cwd=cwd, env={**env, "HOME": str(self.tmp), **extra})
        self.assertEqual(done.returncode == 0, ok, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def path(self, *parts):
        return self.tmp.joinpath(*parts, "skills", SKILL.name)

    def test_link_for_both_agents_and_uninstall(self):
        self.run_script("--dry-run")
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.run_script()
        self.run_script()  # repeating is safe
        for folder in (".claude", ".agents"):
            self.assertEqual(self.path(folder).resolve(), SKILL)
        self.run_script("--uninstall")
        self.assertFalse(self.path(".claude").exists() or self.path(".agents").exists())
        self.assertTrue((SKILL / "SKILL.md").exists())

    def test_codex_never_gets_two_copies(self):
        self.run_script("--agent", "codex")
        self.assertIn("twice", self.run_script("--agent", "codex", "--codex-home", ok=False))
        self.run_script("--agent", "codex", "--uninstall")
        self.run_script("--agent", "codex", "--codex-home")
        self.assertEqual(self.path(".codex").resolve(), SKILL)

    def test_project_copy_is_complete_and_protects_edits(self):
        project = self.tmp / "my game"
        project.mkdir()
        self.run_script("--project", str(project))
        copy = self.path("my game", ".claude")
        self.assertFalse(copy.is_symlink())
        want = sorted(p.relative_to(SKILL) for p in SKILL.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
        have = sorted(p.relative_to(copy) for p in copy.rglob("*") if p.is_file() and p.name != ".install-manifest")
        self.assertEqual(want, have)
        self.run_script("--project", str(project))
        (copy / "SKILL.md").write_text("mine")
        self.assertIn("was changed", self.run_script("--project", str(project), ok=False))
        self.assertIn("was changed", self.run_script("--project", str(project), "--uninstall", ok=False))
        self.assertEqual((copy / "SKILL.md").read_text(), "mine")

    def test_foreign_folder_is_left_alone(self):
        other = self.path(".agents")
        other.mkdir(parents=True)
        (other / "SKILL.md").write_text("someone else's")
        self.assertIn("not installed by this script", self.run_script(ok=False))
        self.assertFalse(self.path(".claude").exists())  # nothing was half-installed
        self.assertEqual((other / "SKILL.md").read_text(), "someone else's")

    def test_only_its_own_links_are_replaced(self):
        for target, ok in ((self.tmp / "gone" / "skills" / SKILL.name, True), (self.tmp / "fork" / "skills" / SKILL.name, False)):
            if not ok:
                target.mkdir(parents=True)
            link = self.path(".claude")
            link.parent.mkdir(parents=True, exist_ok=True)
            if link.is_symlink():
                link.unlink()
            link.symlink_to(target)
            out = self.run_script("--agent", "claude", ok=ok)  # dangling: the repository moved; existing: another checkout
            self.assertIn("installed" if ok else "Remove the link", out)
            self.assertEqual(link.resolve(), SKILL if ok else target)

    @unittest.skipIf(os.geteuid() == 0, "root ignores permissions")
    def test_failed_update_keeps_the_old_copy(self):
        self.run_script("--copy")
        skills = self.path(".claude").parent
        skills.chmod(0o555)
        try:
            self.assertIn("cannot write", self.run_script("--copy", ok=False))
            self.assertIn("cannot write", self.run_script("--uninstall", ok=False))
        finally:
            skills.chmod(0o755)
        self.assertTrue((self.path(".claude") / "SKILL.md").exists())
        self.assertEqual([p.name for p in (self.tmp / ".claude").iterdir()], ["skills"])
        self.run_script("--copy")

    def test_overlapping_installs_are_pointed_out(self):
        project = self.tmp / "game"
        project.mkdir()
        self.run_script()
        out = self.run_script("--project", str(project))
        self.assertIn("Claude Code prefers the copy in your account", out)
        self.assertIn("Codex will list this skill twice", out)

    def test_linked_codex_folder_is_one_copy(self):
        (self.tmp / ".agents" / "skills").mkdir(parents=True)
        (self.tmp / ".codex").mkdir()
        (self.tmp / ".codex" / "skills").symlink_to(self.tmp / ".agents" / "skills")
        self.run_script()
        self.run_script()

    def test_cdpath_and_symlinked_script(self):
        (self.tmp / "game").mkdir()
        self.run_script("--project", "game", cwd=self.tmp, CDPATH=".")
        self.assertTrue((self.path("game", ".claude") / "SKILL.md").exists())
        self.assertIn("removed", self.run_script("--project", "game", "--uninstall", cwd=self.tmp))
        self.assertIn("not installed", self.run_script("--project", "game", "--uninstall", cwd=self.tmp))
        link = self.tmp / "install-skill"
        link.symlink_to(SCRIPT)
        self.run_script("--dry-run", script=link)

    def test_bad_options(self):
        for args in (["--agent", "x"], ["--agent"], ["--nope"], ["--project", str(self.tmp / "none")]):
            self.run_script(*args, ok=False)


if __name__ == "__main__":
    unittest.main()
