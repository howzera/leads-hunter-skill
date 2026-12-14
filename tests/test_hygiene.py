"""Repository hygiene, schema integrity, and generic secret-leak prevention tests."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
    re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"),
    re.compile(r"C:\\Users\\[A-Za-z0-9._-]+\\"),
    re.compile(r"/home/[a-z0-9._-]+/"),
)

TEXT_EXTS = {".py", ".mjs", ".js", ".json", ".md", ".mdc", ".sh", ".ps1", ".txt", ".example"}


class TestRepoHygiene(unittest.TestCase):
    def test_skill_frontmatter_is_valid(self):
        skill_md = (REPO_ROOT / "skills" / "leads-hunter" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        self.assertIn("name: leads-hunter", skill_md)
        self.assertIn("description:", skill_md)

    def test_platform_manifests_for_antigravity_claude_and_codex(self):
        agy = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(agy["name"], "leads-hunter")
        self.assertTrue((REPO_ROOT / agy["logo"]).exists())

        claude_plugin = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_plugin["name"], "leads-hunter")
        claude_mkt = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_mkt["plugins"][0]["name"], "leads-hunter")

        codex_plugin = json.loads((REPO_ROOT / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(codex_plugin["name"], "leads-hunter")
        codex_mkt = json.loads((REPO_ROOT / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(codex_mkt["plugins"][0]["name"], "leads-hunter")

        openai_yaml = (REPO_ROOT / "skills" / "leads-hunter" / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertIn('display_name: "Leads Hunter"', openai_yaml)
        self.assertIn("$leads-hunter", openai_yaml)
        self.assertFalse((REPO_ROOT / "bin").exists(), "Avoid root bin/ folder for Claude.ai plugin compatibility")

    def test_all_json_files_parse_cleanly(self):
        for path in REPO_ROOT.rglob("*.json"):
            if "__pycache__" in path.parts or "node_modules" in path.parts:
                continue
            with self.subTest(path=str(path.relative_to(REPO_ROOT))):
                json.loads(path.read_text(encoding="utf-8"))

    def test_shell_script_uses_lf_line_endings(self):
        raw = (REPO_ROOT / "install.sh").read_bytes()
        self.assertNotIn(b"\r\n", raw, "install.sh must use Unix LF line endings")

    def test_no_hardcoded_secrets_or_personal_paths(self):
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file() or path.suffix not in TEXT_EXTS:
                continue
            if "__pycache__" in path.parts or ".git" in path.parts:
                continue
            if path.name == "test_hygiene.py":
                continue
            content = path.read_text(encoding="utf-8", errors="replace")
            for pattern in SECRET_PATTERNS:
                self.assertIsNone(
                    pattern.search(content),
                    f"Matched disallowed pattern {pattern.pattern!r} in {path.relative_to(REPO_ROOT)}",
                )


if __name__ == "__main__":
    unittest.main()
