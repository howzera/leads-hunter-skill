"""Tests for both Python (`install.py`) and Node.js (`scripts/install.mjs`) universal multi-LLM installers."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PY_INSTALLER = REPO_ROOT / "install.py"
NODE_INSTALLER = REPO_ROOT / "scripts" / "install.mjs"


class TestInstallers(unittest.TestCase):
    def test_python_installer_detect_project_and_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_proj = Path(tmp) / "project"
            (fake_home / ".claude").mkdir(parents=True)
            (fake_home / ".cursor").mkdir(parents=True)
            fake_proj.mkdir(parents=True)

            # Auto-detect installs to agents + claude + cursor
            res = subprocess.run(
                [sys.executable, str(PY_INSTALLER), "--detect", "--home-dir", str(fake_home)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("[claude]", res.stdout)
            self.assertIn("[cursor]", res.stdout)
            self.assertIn("[agents]", res.stdout)
            self.assertTrue((fake_home / ".claude/skills/leads-hunter/SKILL.md").exists())
            self.assertTrue((fake_home / ".cursor/skills/leads-hunter/scripts/leads_hunter.py").exists())
            self.assertTrue((fake_home / ".agents/skills/leads-hunter/SKILL.md").exists())

            # Project scope with Cursor also installs .cursor/rules/leads-hunter.mdc
            subprocess.run(
                [
                    sys.executable,
                    str(PY_INSTALLER),
                    "--target",
                    "cursor,antigravity",
                    "--scope",
                    "project",
                    "--project-dir",
                    str(fake_proj),
                    "--home-dir",
                    str(fake_home),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue((fake_proj / ".cursor/skills/leads-hunter/SKILL.md").exists())
            self.assertTrue((fake_proj / ".cursor/rules/leads-hunter.mdc").exists())
            self.assertTrue((fake_proj / ".agents/skills/leads-hunter/SKILL.md").exists())

            # Verify installed CLI runs standalone from the installed folder
            cli = fake_home / ".claude/skills/leads-hunter/scripts/leads_hunter.py"
            est = subprocess.run(
                [sys.executable, str(cli), "estimate", "--radius", "1500", "--source", "osm"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn('"estimated_google_calls": 0', est.stdout)

            # Uninstall cleanly
            subprocess.run(
                [sys.executable, str(PY_INSTALLER), "--uninstall", "--all", "--home-dir", str(fake_home)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertFalse((fake_home / ".claude/skills/leads-hunter").exists())
            self.assertFalse((fake_home / ".agents/skills/leads-hunter").exists())

    def test_python_installer_prompt_output(self):
        res = subprocess.run(
            [sys.executable, str(PY_INSTALLER), "--prompt"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Leads Hunter", res.stdout)
        self.assertIn("Overpass QL", res.stdout)

    def test_node_installer_matches_python_behavior(self):
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node not installed in test environment")

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_proj = Path(tmp) / "project"
            (fake_home / ".codex").mkdir(parents=True)
            (fake_home / ".gemini").mkdir(parents=True)
            fake_proj.mkdir(parents=True)

            res = subprocess.run(
                [node_bin, str(NODE_INSTALLER), "--detect", "--home-dir", str(fake_home)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("[codex]", res.stdout)
            self.assertIn("[antigravity]", res.stdout)
            self.assertTrue((fake_home / ".codex/skills/leads-hunter/SKILL.md").exists())
            self.assertTrue((fake_home / ".gemini/config/skills/leads-hunter/SKILL.md").exists())

            subprocess.run(
                [
                    node_bin,
                    str(NODE_INSTALLER),
                    "--target",
                    "cursor",
                    "--scope",
                    "project",
                    "--project-dir",
                    str(fake_proj),
                    "--home-dir",
                    str(fake_home),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue((fake_proj / ".cursor/rules/leads-hunter.mdc").exists())


if __name__ == "__main__":
    unittest.main()
