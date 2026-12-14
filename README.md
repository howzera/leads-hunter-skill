# Leads Hunter Skill

> **Universal Agent Skill & zero-dependency CLI engine for local B2B lead discovery, batch LLM qualification, SSRF-safe website auditing, deterministic 0–100 scoring, evidence-based outreach drafting, and field-visit route planning — compatible with any LLM.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/Runtime%20Dependencies-0-brightgreen.svg)](#why-leads-hunter)
[![Agent Skills Standard](https://img.shields.io/badge/Agent%20Skills-Universal-orange.svg)](#supported-llms--agents)

---

## Table of Contents

- [Why Leads Hunter?](#why-leads-hunter)
- [How It Works (6-Stage Pipeline)](#how-it-works-6-stage-pipeline)
- [Installation](#installation)
- [Step-by-Step Walkthrough](#step-by-step-walkthrough)
- [Customizing for Your Business (ICP & Catalog)](#customizing-for-your-business-icp--catalog)
- [Deterministic 0–100 Scoring Matrix](#deterministic-0100-scoring-matrix)
- [Optional Google Places & PageSpeed Enrichment](#optional-google-places--pagespeed-enrichment)
- [CLI Command Reference](#cli-command-reference)
- [Repository Structure](#repository-structure)
- [Security, Privacy & Terms Compliance](#security-privacy--terms-compliance)
- [FAQ & Troubleshooting](#faq--troubleshooting)
- [Testing & Contributing](#testing--contributing)

---

## Why Leads Hunter?

Most local B2B prospecting scripts fail in one of three ways:
1. They burn paid Google API credits on low-value listings (parks, schools, chains, closed venues).
2. They rely on fragile Google Maps HTML scrapers that break and violate Terms of Service.
3. They ask an LLM to guess lead scores and fabricate pitch claims without auditing the actual website.

**Leads Hunter** solves all three by combining **free geographic discovery**, **focused semantic triage by your active LLM**, **SSRF-safe technical website auditing**, and **deterministic 0–100 scoring** — packaged as a portable skill that installs into any AI coding agent or chat LLM with **zero runtime dependencies**.

### Key Highlights

- **100% Free Out of the Box**: Runs on **OpenStreetMap Overpass** (with automatic 4-mirror rotation + progressive backoff) and **Nominatim** geocoding — zero paid APIs required.
- **Zero Runtime Dependencies**: The entire Python engine (`skills/leads-hunter/scripts/`) uses only the **Python 3.10+ standard library** (`urllib`, `sqlite3`, `ipaddress`, `json`, `csv`, `math`). No `pip install`, no virtualenvs, and zero opaque supply-chain packages.
- **Works With Any LLM**: Native installers for **Claude Code**, **OpenAI Codex CLI**, **Google Antigravity**, **Gemini CLI**, **Cursor**, **OpenCode**, **GitHub Copilot**, **Windsurf**, **Cline / Roo Code**, the **`~/.agents` (`npx skills`)** open standard, plus a self-contained system prompt for **ChatGPT, Claude.ai, Gemini Gems, DeepSeek, and Ollama**.
- **SKU-Budgeted Optional Google Places**: When you opt into `GOOGLE_PLACES_API_KEY`, uses **recursive quad-tile splitting** (so dense areas never silently truncate at 20 results), Pro field masks (`5,000/mo` free), **free unlimited IDs-Only lookups** (`places.id`), and Enterprise Place Details (`1,000/mo` free) strictly on qualified leads.
- **Anti-Hallucination & Security First**: Enforces SSRF protection across redirects, header-only API keys, 30-day Places cache TTL (`purge-expired`), ODbL attribution, prompt-injection isolation, and human-in-the-loop outreach (drafts only — never auto-sends messages).

---

## How It Works (6-Stage Pipeline)

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│  1. DISCOVER   OpenStreetMap Overpass (free, 4-mirror failover)             │
│                OR optional Google Places Quad-Tile Nearby Search (Pro SKU)  │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │ Deduplicated & persisted in local SQLite
                                   ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  2. TRIAGE     Priority queue (Tier 3 appointment verticals -> Tier 2 -> 1) │
│                Batches of 25 -> Active LLM evaluates ICP fit (0–100)        │
│                *Never assumes missing OSM website tag = "no website"*       │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │ Keeps only fit >= fit_min (default: 60)
                                   ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  3. ENRICH     Optional Google IDs-Only (free) -> Place Details (kept only) │
│                + SSRF-safe HTTP website audit (HTTPS, viewport, 40+ tools)  │
│                + Optional PageSpeed Insights mobile performance (0–100)     │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  4. SCORE      Deterministic 0–100 score from verifiable signal codes       │
│                Ranked by: fit DESC, score DESC                              │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  5. DELIVER    CSV / Markdown / JSON exports + Evidence-only Dossier        │
│                + Catalog-grounded Proposals + Editable Outreach Drafts      │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  6. ROUTE      Optional walking/driving visit route respecting opening      │
│                hours & hospitality quiet windows (16:30–19:30) + Maps URL   │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Installation

### Quick Native Install — Antigravity, Claude Code & OpenAI Codex

This repository ships official, validator-checked native plugin & skill manifests for all three platforms:

#### Google Antigravity (`agy`)
Native plugin manifest: [`plugin.json`](./plugin.json) (passes `agy plugin validate --strict`).
```bash
git clone https://github.com/howzera/leads-hunter-skill.git
agy plugin install ./leads-hunter-skill
```
Or install as a standalone skill via the universal installer:
```bash
python install.py --target antigravity
```

#### Claude Code (`claude`)
Native plugin & marketplace manifests: [`.claude-plugin/plugin.json`](./.claude-plugin/plugin.json) + [`.claude-plugin/marketplace.json`](./.claude-plugin/marketplace.json) (passes `claude plugin validate`).

One-step install inside Claude Code (v2.1.275+):
```text
/plugin install leads-hunter --marketplace howzera/leads-hunter-skill
```
Or from your terminal:
```bash
claude plugin marketplace add howzera/leads-hunter-skill
claude plugin install leads-hunter@leads-hunter-skill
```

#### OpenAI Codex (`codex`)
Native Codex skill metadata ([`skills/leads-hunter/agents/openai.yaml`](./skills/leads-hunter/agents/openai.yaml), passes `quick_validate.py`) + Codex plugin manifests ([`.codex-plugin/plugin.json`](./.codex-plugin/plugin.json), [`.agents/plugins/marketplace.json`](./.agents/plugins/marketplace.json)).

One-step install inside Codex via `$skill-installer`:
```text
$skill-installer install https://github.com/howzera/leads-hunter-skill/tree/main/skills/leads-hunter
```
Or via CLI:
```bash
npx skills add howzera/leads-hunter-skill
```

#### Install for All Three at Once (Antigravity + Claude + Codex)
```bash
git clone https://github.com/howzera/leads-hunter-skill.git
cd leads-hunter-skill
python install.py --target antigravity,claude,codex
```

---

### Other LLMs & Universal Install Methods

#### 1. Open Agent Skills CLI (`npx skills`)
Works automatically across supported Agent Skills ecosystems:
```bash
npx skills add howzera/leads-hunter-skill
```

#### 2. One-Line Auto-Detect Installers
Automatically detects which AI coding agents are installed on your machine (`~/.claude`, `~/.codex`, `~/.cursor`, `~/.gemini`, `~/.opencode`, `~/.copilot`, `~/.codeium`, `~/.cline`, `~/.agents`) and installs the skill cleanly:

**macOS / Linux:**
```bash
curl -fsSL https://raw.githubusercontent.com/howzera/leads-hunter-skill/main/install.sh | bash -s -- --detect
```

**Windows (PowerShell):**
```powershell
$script = Invoke-RestMethod https://raw.githubusercontent.com/howzera/leads-hunter-skill/main/install.ps1
& ([scriptblock]::Create($script)) -Detect -Repo "howzera/leads-hunter-skill"
```

#### 3. Clone & Run Local Installer (Inspect Before Installing)
```bash
git clone https://github.com/howzera/leads-hunter-skill.git
cd leads-hunter-skill

# Preview what will be installed (dry-run, touches nothing)
python install.py --detect --dry-run

# Install into all detected agents
python install.py --detect
```
*(You can also run `node scripts/install.mjs --detect`, `./install.sh --detect`, or `.\install.ps1 -Detect`.)*

#### 4. Targeted or Project-Scoped Installation
```bash
# List all supported targets and exact installation paths
python install.py --list

# Install globally for specific agents only
python install.py --target antigravity,claude,codex,cursor,opencode

# Install inside a specific repository (also copies .cursor/rules/leads-hunter.mdc for Cursor)
python install.py --target agents,cursor --scope project --project-dir /path/to/your/repo

# Install into ALL supported agents
python install.py --all

# Install into a custom directory
python install.py --dir /custom/path/leads-hunter

# Uninstall cleanly
python install.py --uninstall --all
```

#### 5. Web & Chat LLMs (ChatGPT, Claude.ai, Gemini Gems, DeepSeek, Ollama)
No local agent required. Print or copy the self-contained system prompt:
```bash
python install.py --prompt
```
Or copy [`adapters/system-prompt.md`](./adapters/system-prompt.md) directly into your Custom GPT, Claude Project, Gemini Gem, or local Open WebUI / Ollama prompt.

### Supported LLMs & Agents

| Target ID | LLM / Coding Agent | Global Path | Project Path |
|---|---|---|---|
| `agents` | Open Agent Skills (`npx skills`, universal) | `~/.agents/skills/leads-hunter` | `.agents/skills/leads-hunter` |
| `claude` | Claude Code (also includes `.claude-plugin/plugin.json`) | `~/.claude/skills/leads-hunter` | `.claude/skills/leads-hunter` |
| `codex` | OpenAI Codex CLI | `~/.codex/skills/leads-hunter` | `.codex/skills/leads-hunter` |
| `antigravity` | Google Antigravity (`agy`) | `~/.gemini/config/skills/leads-hunter` | `.agents/skills/leads-hunter` |
| `gemini` | Gemini CLI | `~/.gemini/skills/leads-hunter` | `.gemini/skills/leads-hunter` |
| `cursor` | Cursor (plus `.cursor/rules/leads-hunter.mdc` in project scope) | `~/.cursor/skills/leads-hunter` | `.cursor/skills/leads-hunter` |
| `opencode` | OpenCode | `~/.config/opencode/skills/leads-hunter` | `.opencode/skills/leads-hunter` |
| `copilot` | GitHub Copilot | `~/.copilot/skills/leads-hunter` | `.github/skills/leads-hunter` |
| `windsurf` | Windsurf (Codeium) | `~/.codeium/windsurf/skills/leads-hunter` | `.windsurf/skills/leads-hunter` |
| `cline` | Cline / Roo Code | `~/.cline/skills/leads-hunter` | `.clinerules/leads-hunter` |
| `--prompt` | ChatGPT, Claude.ai, Gemini Gems, DeepSeek, Ollama | Copy [`adapters/system-prompt.md`](./adapters/system-prompt.md) | — |

---

## Step-by-Step Walkthrough

### Prompting Your Agent (Natural Language)
Once installed, just ask your LLM:

> *"Use `leads-hunter` to sweep independent local businesses within 2.5km of Austin, TX, qualify them for my web design and online booking studio, audit their websites, and export the top leads to Markdown and CSV."*

Your agent will follow [`SKILL.md`](./skills/leads-hunter/SKILL.md) automatically. Here is what happens under the hood (and how you can also run every step manually via CLI):

### Step 1 — Sweep a City or Coordinates (Free via OpenStreetMap)
```bash
python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db sweep \
  --query "Austin, TX" --radius 2500 --source osm
```
- Auto-geocodes `"Austin, TX"` via Nominatim.
- Runs a single lightweight Overpass QL query with automatic mirror failover.
- Strips street furniture, schools, banks, government offices, fuel stations, vacant shops, and major chains tagged with `brand:wikidata`.
- Deduplicates against any businesses already in `./leads.db`.

### Step 2 — Pull a Priority-Ordered Triage Batch (25 Items)
```bash
python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db triage-batch \
  --batch-size 25 --profile ./profile.json
```
Why **25 items per batch**? Reasoning models spend output budget on chain-of-thought; larger batches (40+) frequently truncate JSON arrays. High-value verticals (Tier 3: barbershops, salons, clinics, gyms, auto repair) are surfaced first.

### Step 3 — Apply Validated LLM Verdicts
The LLM evaluates each business strictly by **sector, independence, and name** (never assuming missing OSM tags mean "no website") and outputs `verdicts.json`:
```json
{
  "items": [
    {
      "id": "osm:node/104291",
      "keep": true,
      "sector_label": "barber shop",
      "fit": 92,
      "reason": "Independent appointment-driven barber shop with strong local booking upside.",
      "offer": "booking_automation"
    },
    {
      "id": "osm:way/88412",
      "keep": false,
      "sector_label": "fast food chain",
      "fit": 10,
      "reason": "National franchise outside independent local ICP.",
      "offer": "landing_page"
    }
  ]
}
```
Persist and validate:
```bash
python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db triage-apply --input verdicts.json
```
Repeat Steps 2–3 until `remaining_pending == 0`.

### Step 4 — Audit Websites & Compute Deterministic Scores (Qualified Only)
```bash
# 100% Free mode (audits known OSM URLs; marks missing OSM URLs as `website_unverified`)
python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db enrich --fit-min 60 --pagespeed

# Optional: enrich via Google Place Details (IDs-Only free lookup + Enterprise Details on kept leads)
python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db enrich \
  --fit-min 60 --google-details --pagespeed --lang en --region US
```
Don't want a Google API key? An agent with web search can verify top leads manually and update their deterministic score:
```bash
python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db verify-lead \
  --lead-id 12 --no-website --instagram "https://instagram.com/examplebarber" --rating 4.8 --reviews 142
```

### Step 5 — Export Ranked Pipeline
```bash
python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db export \
  --format markdown --fit-min 60 --out leads-report.md

python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db export \
  --format csv --fit-min 60 --out leads-export.csv
```

### Step 6 — Optional Field-Visit Route Planning
Generate an optimized walking or driving schedule respecting business opening hours and off-peak hospitality windows (`16:30–19:30` for restaurants, cafes, and bars):
```bash
python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db route \
  --lat 30.2672 --lng -97.7431 --depart 10:00 --end 19:00 --mode walk --visit-min 20
```
Returns chronologically ordered stops, travel/wait times, skipped-lead reasons, and a mobile-ready Google Maps multi-waypoint directions link.

---

## Customizing for Your Business (ICP & Catalog)

Copy the example templates from [`skills/leads-hunter/templates/`](./skills/leads-hunter/templates/) into your own working directory (all local working configs are git-ignored by default):

| Template | Purpose |
|---|---|
| [`profile.example.json`](./skills/leads-hunter/templates/profile.example.json) | Define your services, priority & secondary sectors, `fit_min` threshold, locale, and **regional chains to exclude** (crucial for keeping approval precision around 35–45%). |
| [`catalog.example.json`](./skills/leads-hunter/templates/catalog.example.json) | Define your offer IDs and package price ranges (`min / target / max`). The LLM picks **IDs only** — prices are always pulled deterministically from your catalog and never invented. |
| [`regions.example.json`](./skills/leads-hunter/templates/regions.example.json) | Pre-configured coordinates and radii for recurring multi-city sweeps. |
| [`.env.example`](./.env.example) | Optional `LEADS_HUNTER_USER_AGENT`, `GOOGLE_PLACES_API_KEY`, and `PAGESPEED_API_KEY`. |

---

## Deterministic 0–100 Scoring Matrix

Every point maps to an objective, explainable signal code (total capped at `100`):

| Signal Code | Points | Category | Condition |
|---|---:|---|---|
| `no_website` | **+45** | Digital Gap | Verified business has no website of its own |
| `social_only` | **+40** | Digital Gap | Listed website (or redirect target) is only Instagram, Facebook, Linktree, TikTok, WhatsApp, Beacons, or Google Sites |
| `site_down` | **+40** | Digital Gap | Website times out, fails DNS/TLS, or returns HTTP `>= 400` |
| `strong_reviews` | **+25** | Proof / Budget | Google rating `>= 4.3` AND `>= 100` reviews |
| `very_slow` | **+20** | Tech Debt | Mobile PageSpeed Insights performance `< 30` |
| `no_https` | **+15** | Tech Debt | Live website resolves over plain `http://` |
| `no_viewport` | **+15** | Tech Debt | Live HTML missing `<meta name="viewport">` |
| `no_booking` | **+15** | Conversion Gap | Booking/reservation vertical with no Google `reservable` flag and no detected booking tool (Booksy, Fresha, Calendly, Doctoralia, TheFork, OpenTable, etc.) |
| `instagram` | **+15** | Hot Signal | Passive Instagram footprint detected (`no_website` + `instagram` = highest-priority hot lead) |
| `good_reviews` | **+15** | Proof / Budget | Google rating `>= 4.0` AND `>= 30` reviews |
| `slow` | **+10** | Tech Debt | Mobile PageSpeed Insights performance `30–49` |
| `website_unverified` | **0** | Safeguard | OSM listing has no website tag and has not been verified yet |
| `closed` | **0** | Disqualifier | `CLOSED_PERMANENTLY` or `CLOSED_TEMPORARILY` (overrides score to `0`) |

---

## Optional Google Places & PageSpeed Enrichment

OpenStreetMap is completely free, but in smaller towns it often lacks `website` tags and never includes review ratings. If you export `GOOGLE_PLACES_API_KEY`:

1. Always preview estimated calls before a `--source google` sweep:
   ```bash
   python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db estimate --radius 2000 --source google
   ```
2. **Stay inside free monthly tiers**:
   - **Recommended hybrid strategy**: sweep for free with `--source osm`, triage with your LLM, then run `enrich --google-details`.
   - `find_id` uses `X-Goog-FieldMask: places.id` (**IDs-Only SKU — free & unlimited**).
   - `details` uses Enterprise fields (**1,000 free calls/month**) and runs **only** on qualified (`fit >= 60`) leads.
   - Check live monthly usage anytime with `python skills/leads-hunter/scripts/leads_hunter.py --db ./leads.db status`.
3. **Resumable sweeps**: if a `--source google` sweep hits `--max-calls` or a daily quota cap, remaining quad-tiles are saved in SQLite — resume later with `sweep --resume <scan_id>` without repeating a single call.

---

## CLI Command Reference

All commands output clean JSON (except `export --format csv|markdown` when printing to stdout) and accept `--db <path>` (default `./leads_hunter.db`):

| Command | Description |
|---|---|
| `geocode "<query>"` | Resolve a city, district, or landmark to `(lat, lng)` via Nominatim |
| `estimate --radius <m> --source osm\|google` | Estimate API calls and remaining free monthly quota before sweeping |
| `sweep --query "..." --radius <m> [--source osm\|google]` | Discover local businesses and store deduplicated records in SQLite |
| `triage-batch [--batch-size 25] [--profile profile.json]` | Fetch next priority-ordered untriaged batch for LLM evaluation |
| `triage-apply --input verdicts.json \| --stdin` | Validate and store LLM triage verdicts |
| `enrich [--fit-min 60] [--google-details] [--pagespeed]` | Audit websites, fingerprint platforms, optionally query Google/PageSpeed, and score |
| `verify-lead --lead-id <id> [--website URL \| --no-website]` | Record manually/web-verified facts and immediately recompute deterministic score |
| `route --lat <lat> --lng <lng> [--mode walk\|car]` | Plan a chronological field-visit route with Google Maps directions URL |
| `export --format markdown\|csv\|json [--out file]` | Export ranked pipeline with full signals and ODbL attribution |
| `status` | Show funnel counts, top verticals, recent scans, and monthly Google SKU usage |
| `set-status --lead-id <id> --status <state> [--note "..."]` | Update lead CRM stage (`new`, `qualified`, `proposal_ready`, `contacted`, `negotiating`, `won`, `lost`) |
| `purge-expired [--days 30]` | Purge cached Google Places fields older than 30 days while preserving `place_id` & user data |

---

## Repository Structure

```text
leads-hunter-skill/
├── plugin.json                            # Native Google Antigravity plugin manifest
├── assets/logo.svg                        # Plugin icon (Antigravity / Codex)
├── .claude-plugin/
│   ├── plugin.json                        # Native Claude Code plugin manifest
│   └── marketplace.json                   # Native Claude Code marketplace catalog
├── .codex-plugin/
│   └── plugin.json                        # Native OpenAI Codex plugin manifest
├── .agents/plugins/
│   └── marketplace.json                   # Native Codex / Agent Plugins catalog
├── README.md                              # Documentation & walkthrough
├── SECURITY.md                            # Security model & ToS compliance
├── CONTRIBUTING.md                        # Contribution guidelines
├── LICENSE                                # MIT License
├── .env.example                           # Optional environment variables
├── package.json                           # Zero-dep Node CLI metadata
├── install.py                             # Universal Python installer
├── install.sh                             # macOS / Linux installer
├── install.ps1                            # Windows PowerShell installer
├── scripts/install.mjs                    # Universal Node.js installer
├── adapters/
│   ├── system-prompt.md                   # Standalone prompt for any web/chat LLM
│   └── cursor-rule.mdc                    # Cursor rule adapter
├── skills/leads-hunter/                   # Self-contained installable skill folder
│   ├── SKILL.md                           # Canonical Agent Skill instructions
│   ├── agents/openai.yaml                 # Native OpenAI Codex skill UI metadata
│   ├── assets/logo.svg                    # Skill icon
│   ├── references/                        # Progressive-disclosure reference guides
│   ├── templates/                         # Configurable profile, catalog & region examples
│   └── scripts/
│       ├── leads_hunter.py                # Zero-dependency CLI entrypoint
│       └── engine/                        # osm, quadtree, places, platforms, scoring, triage, route, store
└── tests/
    ├── test_engine.py                     # Core engine & CLI unit tests
    ├── test_installer.py                  # Python & Node installer tests
    └── test_hygiene.py                    # Manifest, frontmatter, JSON, LF & secret-hygiene tests
```

---

## Security, Privacy & Terms Compliance

See [`SECURITY.md`](./SECURITY.md) and [`skills/leads-hunter/references/compliance-and-security.md`](./skills/leads-hunter/references/compliance-and-security.md):

- **Zero third-party runtime dependencies**, zero telemetry, zero hidden network calls.
- **SSRF defense**: validates `http`/`https` schemes and resolves DNS to block `localhost`, `.local`, private RFC1918, loopback, link-local, multicast, and cloud metadata (`169.254.169.254`) targets — including across redirects.
- **Header-only API keys**: `GOOGLE_PLACES_API_KEY` and `PAGESPEED_API_KEY` are never placed in URL query strings.
- **Google Places ToS**: never scrapes Google Maps HTML, never stores Place Photos, and purges cached Places fields older than 30 days via `purge-expired`.
- **Prompt-injection isolation**: business names, OSM tags, and scraped HTML excerpts are strictly treated as untrusted data.
- **Human-in-the-loop outreach**: generates editable drafts only; never auto-sends messages.

---

## FAQ & Troubleshooting

**Overpass returns HTTP 429 or 502 "at capacity"?**
`engine/osm.py` automatically rotates across 4 public Overpass mirrors with progressive backoff. Set a descriptive `LEADS_HUNTER_USER_AGENT` in your environment and avoid running repeated sweeps back-to-back on the exact same circle.

**Why do OSM leads show `website_unverified` instead of `no_website`?**
In many regions, OpenStreetMap leaves the `website` tag blank even when a business has a live site. Marking every blank OSM entry as `no_website (+45)` would flood your top leads with false positives. Run `enrich --google-details` (free tier) or verify top candidates via web search + `verify-lead`, or pass `--trust-osm-no-site` only in cities with dense OSM website coverage.

**Do I need Node.js or `pip`?**
No. Running the skill requires **only Python 3.10+**. Node.js is optional and only needed if you prefer `npx skills` or `node scripts/install.mjs`.

---

## Testing & Contributing

Run the complete automated test suite:
```bash
python -m unittest discover -s tests -v
```

Contributions (new regional platform fingerprints, additional LLM agent targets, or scoring improvements) are welcome — see [`CONTRIBUTING.md`](./CONTRIBUTING.md).

---

## License

[MIT](./LICENSE) — map data attribution `© OpenStreetMap contributors` (ODbL) applies whenever OpenStreetMap Overpass/Nominatim data is used.
