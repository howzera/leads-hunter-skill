# Evidence-Only Dossier, Proposals, Outreach & Visit Routes

## Anti-Hallucination Contract (Strict)

When preparing a dossier, pitch, demo page, or outreach script for a selected lead:
1. **Use ONLY verified facts** from the lead record (`name`, `sector`, `address`, `phone`, `website`, `opening_hours`, deterministic `signals`, `detected platforms`, `website excerpt`, and verified public ratings with source attribution).
2. **NEVER fabricate**:
   - Prospect service prices or menus not present in verified sources.
   - Fake customer testimonials, awards, founding years, client counts, or star ratings.
   - Guarantees of specific revenue/conversion percentages.
3. **Keep internal notes separate from client-facing content**:
   - Internal fit scores, internal triage notes, or private sales comments stay in the seller summary and NEVER leak into client-facing copy.
4. **Pricing strictly from user catalog**:
   - The LLM selects `offer` IDs and `package` IDs from the user's `catalog.json`.
   - Price ranges (`min / target / max` setup & monthly) are injected deterministically from `catalog.json`, never invented by the model. If no catalog prices are configured, show `"Custom quote"` / `"Pricing upon consultation"`.

---

## Structured Lead Material Schema

When asked to build a complete prospecting kit for a lead, output clean Markdown or JSON with these sections:

```json
{
  "business": {
    "name": "Example Studio",
    "sector": "barber_shop",
    "address": "123 Main St",
    "website": "",
    "phone": ""
  },
  "internal_summary": {
    "who": "Short factual summary of the business",
    "verified_findings": "Concrete signals from site audit & platforms",
    "why_prioritize": "Why this lead ranks high right now"
  },
  "client_diagnosis": [
    {
      "title": "Plain-language problem observed",
      "detail": "1-2 factual sentences based strictly on audit signals",
      "severity": "high | medium | low"
    }
  ],
  "recommended_offers": [
    {
      "id": "<catalog offer id>",
      "concrete_application": "What specifically gets built or automated for this business",
      "one_line_pitch": "Client-facing value sentence"
    }
  ],
  "recommended_package": {
    "id": "<catalog package id>",
    "rationale": "Why this package fits best"
  },
  "outreach_drafts": {
    "whatsapp_first": "Short, respectful first message (draft only — never auto-sent)",
    "whatsapp_followup": "Polite 1-2 line follow-up",
    "email_subject": "Specific, non-spammy subject line",
    "email_body": "Concise evidence-led email draft",
    "walk_in_script": {
      "prepare": ["Check opening hours", "Have mobile preview ready"],
      "opening_20s": "Short respectful intro",
      "discovery_questions": ["2-4 open questions about current workflow"],
      "objections": [{"q": "Common objection", "a": "Short calm answer"}],
      "next_step": "Low-friction next step (5-min demo or quick call)"
    }
  }
}
```

---

## Optional Demo / Preview Page Ethics Checklist

If your workflow includes building a speculative demonstration landing page or interactive dashboard preview for a prospect:
- Include `<meta name="robots" content="noindex, nofollow">` so the demo never competes with the business in search engines.
- Display a clear top banner: `"Demonstration concept created for [Business Name] — not the official website"` with a clear opt-out/removal contact link.
- Label any demo dashboard metrics clearly as `"Sample demo data"`.
- Never present AI-generated imagery as real photographs of the prospect's premises, food, vehicles, or staff.
- Never download and self-host Google Place Photos (violates Google Places ToS); use only owner-provided assets, properly credited public assets with permission before publication, or clearly labeled illustrative visuals.
- Verify mobile layout (`390px`) and desktop (`1440px`) with zero horizontal overflow, `prefers-reduced-motion` support, and accessible contrast (`>= 4.5:1`).

---

## Field-Visit Route Planner (`engine/route.py`)

For in-person local sales walks or drives:
```bash
python scripts/leads_hunter.py --db ./leads_hunter.db route \
  --lat 30.2672 --lng -97.7431 \
  --depart 10:00 --end 19:00 \
  --mode walk --visit-min 20 --max-stops 10
```

How the planner orders stops:
1. Starts at `(lat, lng)` at `--depart`, simulating the real clock.
2. Uses Haversine distance × `1.3` street detour factor:
   - `walk`: `4.5 km/h`, `0 min` parking
   - `car`: `22.0 km/h`, `5 min` parking per stop
3. Enforces Google `regularOpeningHours.periods` (including overnight shifts) so you never arrive at a closed door.
4. Enforces off-peak hospitality windows (`16:30–19:30`) for restaurants, cafes, bars, and fast food so you never interrupt lunch/dinner rush.
5. Caps at `10` stops to fit cleanly into a single mobile-ready Google Maps multi-waypoint directions URL (`maps_url`), and explicitly explains why any candidate was skipped.
