#!/usr/bin/env node
/**
 * Universal multi-LLM installer for the Leads Hunter Agent Skill (zero npm dependencies).
 *
 * Usage:
 *   node scripts/install.mjs --list
 *   node scripts/install.mjs --detect
 *   node scripts/install.mjs --target antigravity,claude,codex
 *   node scripts/install.mjs --target agents --scope project --project-dir ./my-repo
 *   node scripts/install.mjs --all
 *   node scripts/install.mjs --prompt
 *   node scripts/install.mjs --uninstall --all
 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");
const SKILL_NAME = "leads-hunter";
const SKILL_SRC = path.join(REPO_ROOT, "skills", SKILL_NAME);
const PROMPT_SRC = path.join(REPO_ROOT, "adapters", "system-prompt.md");
const CURSOR_RULE_SRC = path.join(REPO_ROOT, "adapters", "cursor-rule.mdc");

const IGNORE_NAMES = new Set(["__pycache__", ".DS_Store", "Thumbs.db"]);
const IGNORE_EXTS = [".pyc", ".pyo", ".db", ".sqlite", ".sqlite3"];

const TARGETS = {
  agents: {
    label: "Open Agent Skills Standard (~/.agents — npx skills, universal)",
    detectHome: ".agents",
    globalRel: ".agents/skills/leads-hunter",
    projectRel: ".agents/skills/leads-hunter",
  },
  claude: {
    label: "Claude Code",
    detectHome: ".claude",
    globalRel: ".claude/skills/leads-hunter",
    projectRel: ".claude/skills/leads-hunter",
  },
  codex: {
    label: "OpenAI Codex CLI",
    detectHome: ".codex",
    globalRel: ".codex/skills/leads-hunter",
    projectRel: ".codex/skills/leads-hunter",
  },
  antigravity: {
    label: "Google Antigravity (agy)",
    detectHome: ".gemini",
    globalRel: ".gemini/config/skills/leads-hunter",
    projectRel: ".agents/skills/leads-hunter",
  },
  gemini: {
    label: "Gemini CLI",
    detectHome: ".gemini",
    globalRel: ".gemini/skills/leads-hunter",
    projectRel: ".gemini/skills/leads-hunter",
  },
  cursor: {
    label: "Cursor",
    detectHome: ".cursor",
    globalRel: ".cursor/skills/leads-hunter",
    projectRel: ".cursor/skills/leads-hunter",
    projectRuleRel: ".cursor/rules/leads-hunter.mdc",
  },
  opencode: {
    label: "OpenCode",
    detectHome: ".opencode",
    globalRel: ".config/opencode/skills/leads-hunter",
    projectRel: ".opencode/skills/leads-hunter",
  },
  copilot: {
    label: "GitHub Copilot",
    detectHome: ".copilot",
    globalRel: ".copilot/skills/leads-hunter",
    projectRel: ".github/skills/leads-hunter",
  },
  windsurf: {
    label: "Windsurf (Codeium)",
    detectHome: ".codeium",
    globalRel: ".codeium/windsurf/skills/leads-hunter",
    projectRel: ".windsurf/skills/leads-hunter",
  },
  cline: {
    label: "Cline / Roo Code",
    detectHome: ".cline",
    globalRel: ".cline/skills/leads-hunter",
    projectRel: ".clinerules/leads-hunter",
  },
};

function parseArgs(argv) {
  const opts = {
    list: false,
    detect: false,
    all: false,
    target: "",
    dir: "",
    scope: "global",
    projectDir: ".",
    homeDir: "",
    uninstall: false,
    dryRun: false,
    prompt: false,
    help: false,
  };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--list") opts.list = true;
    else if (arg === "--detect") opts.detect = true;
    else if (arg === "--all") opts.all = true;
    else if (arg === "--uninstall") opts.uninstall = true;
    else if (arg === "--dry-run") opts.dryRun = true;
    else if (arg === "--prompt") opts.prompt = true;
    else if (arg === "-h" || arg === "--help") opts.help = true;
    else if (arg === "--target" && argv[i + 1]) opts.target = argv[++i];
    else if (arg === "--dir" && argv[i + 1]) opts.dir = argv[++i];
    else if (arg === "--scope" && argv[i + 1]) opts.scope = argv[++i];
    else if (arg === "--project-dir" && argv[i + 1]) opts.projectDir = argv[++i];
    else if (arg === "--home-dir" && argv[i + 1]) opts.homeDir = argv[++i];
    else {
      console.error(`Unknown argument: ${arg}`);
      process.exit(2);
    }
  }
  return opts;
}

function shouldSkip(name) {
  return IGNORE_NAMES.has(name) || IGNORE_EXTS.some((ext) => name.endsWith(ext));
}

function copyFiltered(src, dest) {
  fs.mkdirSync(dest, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    if (shouldSkip(entry.name)) continue;
    const srcPath = path.join(src, entry.name);
    const destPath = path.join(dest, entry.name);
    if (entry.isDirectory()) copyFiltered(srcPath, destPath);
    else fs.copyFileSync(srcPath, destPath);
  }
}

function installTo(dest, dryRun) {
  if (dryRun) return `[dry-run] would copy ${SKILL_SRC} -> ${dest}`;
  fs.rmSync(dest, { recursive: true, force: true });
  copyFiltered(SKILL_SRC, dest);
  return `installed: ${dest}`;
}

function uninstallFrom(dest, dryRun) {
  if (!fs.existsSync(dest)) return `not present: ${dest}`;
  if (dryRun) return `[dry-run] would remove ${dest}`;
  fs.rmSync(dest, { recursive: true, force: true });
  return `removed: ${dest}`;
}

function detectTargets(home) {
  const found = [];
  for (const [key, spec] of Object.entries(TARGETS)) {
    const primary = path.join(home, spec.detectHome);
    const alt = key === "opencode" ? path.join(home, ".config", "opencode") : null;
    if (fs.existsSync(primary) || (alt && fs.existsSync(alt))) {
      found.push(key);
    }
  }
  if (!found.includes("agents")) found.unshift("agents");
  return found;
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  const home = path.resolve(opts.homeDir || os.homedir());
  const projectDir = path.resolve(opts.projectDir);

  if (opts.help) {
    console.log(`Leads Hunter Universal LLM Skill Installer

Options:
  --list                     List all supported LLM targets
  --detect                   Auto-detect installed LLM tools (default)
  --all                      Install to all supported LLM targets
  --target <a,b,...>         Install to specific targets (${Object.keys(TARGETS).join(",")})
  --dir <path>               Install into a custom directory
  --scope global|project     Install globally (default) or inside --project-dir
  --project-dir <path>       Target repository root for project scope
  --home-dir <path>          Override home directory
  --uninstall                Remove skill from selected targets
  --dry-run                  Preview without modifying files
  --prompt                   Print standalone system prompt for ChatGPT/Claude.ai/Gemini`);
    return;
  }

  if (opts.prompt) {
    process.stdout.write(fs.readFileSync(PROMPT_SRC, "utf8"));
    return;
  }

  if (opts.list) {
    console.log("Supported LLM targets:\n");
    for (const [key, spec] of Object.entries(TARGETS)) {
      console.log(`  ${key.padEnd(13)} ${spec.label}`);
      console.log(`                global : ${path.join(home, spec.globalRel)}`);
      console.log(`                project: ${spec.projectRel}`);
    }
    return;
  }

  if (opts.dir) {
    const dest = path.resolve(opts.dir);
    console.log(opts.uninstall ? uninstallFrom(dest, opts.dryRun) : installTo(dest, opts.dryRun));
    return;
  }

  let selected;
  if (opts.all) {
    selected = Object.keys(TARGETS);
  } else if (opts.target) {
    selected = opts.target
      .split(",")
      .map((s) => s.trim().toLowerCase())
      .filter(Boolean);
    const bad = selected.filter((k) => !(k in TARGETS));
    if (bad.length) {
      console.error(`Unknown target(s): ${bad.join(", ")}`);
      process.exit(2);
    }
  } else {
    selected = opts.scope === "global" ? detectTargets(home) : ["agents"];
  }

  const seen = new Set();
  for (const key of selected) {
    const spec = TARGETS[key];
    const dest = path.join(opts.scope === "global" ? home : projectDir, opts.scope === "global" ? spec.globalRel : spec.projectRel);
    if (seen.has(dest)) continue;
    seen.add(dest);

    if (opts.uninstall) {
      console.log(`[${key}] ${uninstallFrom(dest, opts.dryRun)}`);
      if (opts.scope === "project" && spec.projectRuleRel) {
        const ruleDest = path.join(projectDir, spec.projectRuleRel);
        console.log(`[${key}] ${uninstallFrom(ruleDest, opts.dryRun)}`);
      }
    } else {
      console.log(`[${key}] ${installTo(dest, opts.dryRun)}`);
      if (opts.scope === "project" && spec.projectRuleRel && fs.existsSync(CURSOR_RULE_SRC)) {
        const ruleDest = path.join(projectDir, spec.projectRuleRel);
        if (opts.dryRun) {
          console.log(`[${key}] [dry-run] would copy rule -> ${ruleDest}`);
        } else {
          fs.mkdirSync(path.dirname(ruleDest), { recursive: true });
          fs.copyFileSync(CURSOR_RULE_SRC, ruleDest);
          console.log(`[${key}] installed rule: ${ruleDest}`);
        }
      }
    }
  }
}

main();
