#!/usr/bin/env python3
"""Universal multi-LLM installer for the Leads Hunter Agent Skill (zero dependencies).

Installs `skills/leads-hunter/` into one, several, detected, or all supported
LLM coding agent directories (global or project-scoped), or prints the standalone
system prompt for web/chat LLMs (ChatGPT, Claude Web, Gemini Gems, Ollama).

Examples:
  python install.py --list
  python install.py --detect --dry-run
  python install.py --detect
  python install.py --target claude,cursor,antigravity,codex
  python install.py --target agents --scope project --project-dir /path/to/repo
  python install.py --dir /custom/skills/leads-hunter
  python install.py --prompt
  python install.py --uninstall --all
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

SKILL_NAME = "leads-hunter"
REPO_ROOT = Path(__file__).resolve().parent
SKILL_SRC = REPO_ROOT / "skills" / SKILL_NAME
SYSTEM_PROMPT_SRC = REPO_ROOT / "adapters" / "system-prompt.md"
CURSOR_RULE_SRC = REPO_ROOT / "adapters" / "cursor-rule.mdc"

IGNORE_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db"}
IGNORE_SUFFIXES = {".pyc", ".pyo", ".db", ".sqlite", ".sqlite3"}


@dataclass(frozen=True)
class TargetSpec:
    id: str
    label: str
    detect_home_dir: str
    global_rel: str
    project_rel: str
    extra_project_rule: tuple[str, Path] | None = None


TARGETS: dict[str, TargetSpec] = {
    "agents": TargetSpec(
        id="agents",
        label="Open Agent Skills Standard (~/.agents — npx skills, universal)",
        detect_home_dir=".agents",
        global_rel=".agents/skills/leads-hunter",
        project_rel=".agents/skills/leads-hunter",
    ),
    "claude": TargetSpec(
        id="claude",
        label="Claude Code",
        detect_home_dir=".claude",
        global_rel=".claude/skills/leads-hunter",
        project_rel=".claude/skills/leads-hunter",
    ),
    "codex": TargetSpec(
        id="codex",
        label="OpenAI Codex CLI",
        detect_home_dir=".codex",
        global_rel=".codex/skills/leads-hunter",
        project_rel=".codex/skills/leads-hunter",
    ),
    "antigravity": TargetSpec(
        id="antigravity",
        label="Google Antigravity (agy)",
        detect_home_dir=".gemini",
        global_rel=".gemini/config/skills/leads-hunter",
        project_rel=".agents/skills/leads-hunter",
    ),
    "gemini": TargetSpec(
        id="gemini",
        label="Gemini CLI",
        detect_home_dir=".gemini",
        global_rel=".gemini/skills/leads-hunter",
        project_rel=".gemini/skills/leads-hunter",
    ),
    "cursor": TargetSpec(
        id="cursor",
        label="Cursor",
        detect_home_dir=".cursor",
        global_rel=".cursor/skills/leads-hunter",
        project_rel=".cursor/skills/leads-hunter",
        extra_project_rule=(".cursor/rules/leads-hunter.mdc", CURSOR_RULE_SRC),
    ),
    "opencode": TargetSpec(
        id="opencode",
        label="OpenCode",
        detect_home_dir=".opencode",
        global_rel=".config/opencode/skills/leads-hunter",
        project_rel=".opencode/skills/leads-hunter",
    ),
    "copilot": TargetSpec(
        id="copilot",
        label="GitHub Copilot",
        detect_home_dir=".copilot",
        global_rel=".copilot/skills/leads-hunter",
        project_rel=".github/skills/leads-hunter",
    ),
    "windsurf": TargetSpec(
        id="windsurf",
        label="Windsurf (Codeium)",
        detect_home_dir=".codeium",
        global_rel=".codeium/windsurf/skills/leads-hunter",
        project_rel=".windsurf/skills/leads-hunter",
    ),
    "cline": TargetSpec(
        id="cline",
        label="Cline / Roo Code",
        detect_home_dir=".cline",
        global_rel=".cline/skills/leads-hunter",
        project_rel=".clinerules/leads-hunter",
    ),
}


def _home_dir(override: str | None = None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    return Path.home().resolve()


def detect_targets(home: Path) -> list[str]:
    found: list[str] = []
    for key, spec in TARGETS.items():
        candidate = home / spec.detect_home_dir
        alt = home / ".config" / "opencode" if key == "opencode" else None
        if candidate.exists() or (alt is not None and alt.exists()):
            found.append(key)
    if "agents" not in found:
        found.insert(0, "agents")
    return found


def resolve_dest(spec: TargetSpec, *, scope: str, home: Path, project_dir: Path) -> Path:
    base = home if scope == "global" else project_dir
    return base / (spec.global_rel if scope == "global" else spec.project_rel)


def _ignore_filter(_src: str, names: list[str]) -> set[str]:
    return {n for n in names if n in IGNORE_NAMES or any(n.endswith(s) for s in IGNORE_SUFFIXES)}


def install_to_path(dest: Path, *, symlink: bool = False, dry_run: bool = False) -> str:
    if not SKILL_SRC.exists():
        raise FileNotFoundError(f"Skill source not found at {SKILL_SRC}")
    action = "symlink" if symlink else "copy"
    if dry_run:
        return f"[dry-run] would {action} {SKILL_SRC} -> {dest}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink() or dest.is_file():
        dest.unlink()
    elif dest.exists():
        shutil.rmtree(dest)
    if symlink:
        os.symlink(SKILL_SRC, dest, target_is_directory=True)
    else:
        shutil.copytree(SKILL_SRC, dest, ignore=_ignore_filter)
    return f"installed ({action}): {dest}"


def uninstall_path(dest: Path, *, dry_run: bool = False) -> str:
    if not dest.exists() and not dest.is_symlink():
        return f"not present: {dest}"
    if dry_run:
        return f"[dry-run] would remove {dest}"
    if dest.is_symlink() or dest.is_file():
        dest.unlink()
    else:
        shutil.rmtree(dest)
    return f"removed: {dest}"


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="install.py",
        description="Install the Leads Hunter skill into any LLM coding agent or export a standalone prompt.",
    )
    ap.add_argument("--list", action="store_true", help="List all supported LLM targets and paths")
    ap.add_argument("--detect", action="store_true", help="Auto-detect installed LLM tools on this machine")
    ap.add_argument("--all", action="store_true", help="Install for all supported LLM targets")
    ap.add_argument("--target", help=f"Comma-separated targets ({', '.join(TARGETS.keys())})")
    ap.add_argument("--dir", help="Install directly into a custom destination directory")
    ap.add_argument("--scope", choices=("global", "project"), default="global", help="Install scope (default: global)")
    ap.add_argument("--project-dir", default=".", help="Project root when --scope project is used")
    ap.add_argument("--home-dir", help="Override home directory (useful for testing or custom containers)")
    ap.add_argument("--link", action="store_true", help="Create symlinks instead of copying files")
    ap.add_argument("--uninstall", action="store_true", help="Remove installed skill from selected targets")
    ap.add_argument("--dry-run", action="store_true", help="Preview actions without touching the filesystem")
    ap.add_argument("--prompt", action="store_true", help="Print standalone system prompt for ChatGPT/Claude/Gemini web")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    home = _home_dir(args.home_dir)
    project_dir = Path(args.project_dir).expanduser().resolve()

    if args.prompt:
        if not SYSTEM_PROMPT_SRC.exists():
            print(f"Error: missing {SYSTEM_PROMPT_SRC}", file=sys.stderr)
            return 1
        print(SYSTEM_PROMPT_SRC.read_text(encoding="utf-8"))
        return 0

    if args.list:
        print("Supported LLM targets:\n")
        for key, spec in TARGETS.items():
            g_path = resolve_dest(spec, scope="global", home=home, project_dir=project_dir)
            print(f"  {key:13} {spec.label}")
            print(f"                global : {g_path}")
            print(f"                project: {spec.project_rel}")
        print("\nFor web/chat LLMs (ChatGPT, Claude.ai, Gemini Gems, Ollama), run: python install.py --prompt")
        return 0

    if args.dir:
        custom = Path(args.dir).expanduser().resolve()
        msg = uninstall_path(custom, dry_run=args.dry_run) if args.uninstall else install_to_path(
            custom, symlink=args.link, dry_run=args.dry_run
        )
        print(msg)
        return 0

    if args.all:
        selected = list(TARGETS.keys())
    elif args.target:
        selected = [t.strip().lower() for t in args.target.split(",") if t.strip()]
        invalid = [t for t in selected if t not in TARGETS]
        if invalid:
            print(f"Unknown target(s): {', '.join(invalid)}. Valid: {', '.join(TARGETS.keys())}", file=sys.stderr)
            return 2
    else:
        # Default behavior: auto-detect installed tools when --detect or no flag is passed.
        selected = detect_targets(home) if args.scope == "global" else ["agents"]

    seen_dests: set[Path] = set()
    for key in selected:
        spec = TARGETS[key]
        dest = resolve_dest(spec, scope=args.scope, home=home, project_dir=project_dir)
        if dest in seen_dests:
            continue
        seen_dests.add(dest)
        if args.uninstall:
            print(f"[{key}] {uninstall_path(dest, dry_run=args.dry_run)}")
            if args.scope == "project" and spec.extra_project_rule:
                rule_dest = project_dir / spec.extra_project_rule[0]
                print(f"[{key}] {uninstall_path(rule_dest, dry_run=args.dry_run)}")
        else:
            print(f"[{key}] {install_to_path(dest, symlink=args.link, dry_run=args.dry_run)}")
            if args.scope == "project" and spec.extra_project_rule and spec.extra_project_rule[1].exists():
                rule_dest = project_dir / spec.extra_project_rule[0]
                if args.dry_run:
                    print(f"[{key}] [dry-run] would copy rule -> {rule_dest}")
                else:
                    rule_dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(spec.extra_project_rule[1], rule_dest)
                    print(f"[{key}] installed rule: {rule_dest}")

    if not args.uninstall and not args.dry_run:
        print("\nDone! Trigger the skill in your LLM by asking e.g.:")
        print('  "Use leads-hunter to find and audit local businesses in Austin, TX within 2km."')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
