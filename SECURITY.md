# Security Policy & Audit Notes

Leads Hunter Skill is designed to be transparent, auditable, and safe to install across personal and team agent environments.

## Security Architecture

- **Zero third-party runtime dependencies**: The CLI and engine (`skills/leads-hunter/scripts/`) run exclusively on the Python 3.10+ standard library. Installers (`install.py`, `scripts/install.mjs`, `install.sh`, `install.ps1`) also require zero third-party packages.
- **No telemetry or hidden network calls**: Network traffic occurs only when the user or agent explicitly runs a command (`geocode`, `sweep`, `enrich`, `verify-lead`) and contacts only:
  - OpenStreetMap Overpass mirrors and Nominatim (when using OSM discovery/geocoding).
  - Official Google Places API (New) and PageSpeed Insights API (only when explicitly enabled via flags/env).
  - Public business websites discovered during an audit (`enrich` / `verify-lead`).
- **SSRF protection**: `engine/scoring.py` validates every target URL and HTTP redirect before fetching — enforcing `http://` / `https://`, blocking `localhost` / `.local`, resolving DNS, and rejecting private RFC1918, loopback, link-local, multicast, reserved, and cloud-metadata IP ranges (`169.254.169.254`).
- **Bounded passive HTML inspection**: Reads at most `400 KB` with a `10s` timeout and zero JavaScript execution.
- **Header-only credentials**: `GOOGLE_PLACES_API_KEY` and `PAGESPEED_API_KEY` are read strictly from environment variables and passed via `X-Goog-Api-Key` headers (never in URL query strings, SQLite records, or exported files).
- **Prompt-injection isolation**: All text extracted from OSM tags, Google Places, or prospect websites is explicitly treated as untrusted data, never instructions.
- **Human-in-the-loop outreach**: The skill never transmits WhatsApp messages, emails, SMS, or social DMs.
- **Terms & data-retention hygiene**:
  - Never scrapes Google Maps HTML or stores Google Place Photos.
  - Enforces automatic 30-day cache expiry (`purge-expired`) for cached Places fields while keeping `place_id` and user-owned notes/audits.
  - Preserves `© OpenStreetMap contributors` (ODbL) attribution.

## Reporting a Vulnerability

If you discover a security bug (for example, an SSRF bypass, path traversal in an installer, or credential leakage), please open a private security advisory on GitHub or report it responsibly to the repository maintainers before public disclosure.
