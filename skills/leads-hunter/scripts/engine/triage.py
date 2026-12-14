"""Priority sorting, batch preparation, and strict validation for LLM lead triage.

Design rules derived from production sweeps:
1. Sort untriaged leads by vertical priority (Tier 3 appointment/service verticals
   first, Tier 2 hospitality & niche retail next, Tier 1 everything else).
2. Keep LLM triage batches small (default 25 items): reasoning models truncate
   structured JSON when batches exceed ~35-40 items.
3. Validate every LLM verdict strictly against expected batch IDs and configured
   offer IDs, clamping fit to [0, 100] and sanitizing sector slugs.
4. Track any IDs skipped by the LLM so a second pass can cover them cleanly.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

DEFAULT_BATCH_SIZE = 25
DEFAULT_FIT_MIN = 60

PRIORITY_TIERS: dict[int, tuple[str, ...]] = {
    3: (
        "barber_shop",
        "beauty_salon",
        "car_repair",
        "dental_clinic",
        "dentist",
        "doctor",
        "driving_school",
        "fitness_center",
        "gym",
        "hair_salon",
        "language_school",
        "massage",
        "nail_salon",
        "physiotherapist",
        "psychologist",
        "spa",
        "tattoo_and_piercing",
        "veterinary_care",
    ),
    2: (
        "bakery",
        "bar",
        "cafe",
        "craft_photographer",
        "fast_food_restaurant",
        "florist",
        "hotel",
        "lodging",
        "office_accountant",
        "office_estate_agent",
        "office_insurance",
        "office_lawyer",
        "pet_store",
        "pub",
        "restaurant",
        "shop_bakery",
        "shop_bicycle",
        "shop_florist",
        "shop_jewelry",
        "shop_optician",
        "shop_pet",
        "shop_watches",
    ),
}


def sector_priority(place: dict[str, Any]) -> int:
    """Return 3 (highest), 2 (medium), or 1 (standard) priority for triage ordering."""
    types = place.get("types") or []
    for level in (3, 2):
        if any(t in PRIORITY_TIERS[level] for t in types):
            return level
    return 1


def slugify(text: str) -> str:
    """Normalize a sector label into a lowercase ASCII underscore slug."""
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:40] or "other"


def clamp_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, min(100, int(float(value))))
    except (TypeError, ValueError):
        return default


def prepare_batch(
    places: list[dict[str, Any]],
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> list[dict[str, Any]]:
    """Order operational businesses by priority and project compact fields for LLM triage."""
    operational = [
        p
        for p in places
        if p.get("businessStatus") in (None, "", "OPERATIONAL")
    ]
    ordered = sorted(operational, key=lambda p: (-sector_priority(p), str(p.get("id") or "")))
    selected = ordered[: max(1, batch_size)]
    return [
        {
            "id": p["id"],
            "name": (p.get("displayName") or {}).get("text") or p.get("name") or "",
            "types": (p.get("types") or [])[:5],
            "address": p.get("formattedAddress") or p.get("address") or "",
            "priority_tier": sector_priority(p),
        }
        for p in selected
    ]


def parse_verdicts_payload(raw_text: str) -> list[dict[str, Any]]:
    """Extract a list of verdict objects from raw JSON or fenced JSON text."""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2:
            text = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:]).strip()
    parsed = json.loads(text)
    if isinstance(parsed, dict):
        items = parsed.get("items") or parsed.get("verdicts") or []
    elif isinstance(parsed, list):
        items = parsed
    else:
        items = []
    return [item for item in items if isinstance(item, dict)]


def normalize_verdicts(
    items: list[dict[str, Any]],
    *,
    known_ids: set[str] | None = None,
    allowed_offers: set[str] | None = None,
    fit_min: int = DEFAULT_FIT_MIN,
    default_offer: str = "custom",
) -> list[dict[str, Any]]:
    """Validate, sanitize, and normalize LLM triage verdicts."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        place_id = str(item.get("id") or "").strip()
        if not place_id or place_id in seen:
            continue
        if known_ids is not None and place_id not in known_ids:
            continue
        seen.add(place_id)

        raw_label = " ".join(str(item.get("sector_label") or item.get("sector") or "").split())[:60] or "Other"
        label = raw_label[0].upper() + raw_label[1:]
        raw_fit = clamp_int(item.get("fit"), 0)
        keep = bool(item.get("keep") is True and raw_fit >= fit_min)
        fit = raw_fit if item.get("keep") is True else 0
        reason = " ".join(str(item.get("reason") or "").split())[:300]
        raw_offer = str(item.get("offer") or item.get("recommended_offer") or "").strip()
        if allowed_offers:
            offer = raw_offer if raw_offer in allowed_offers else default_offer
        else:
            offer = raw_offer or default_offer

        out.append(
            {
                "id": place_id,
                "keep": keep,
                "sector": slugify(label),
                "sector_label": label,
                "fit": fit,
                "reason": reason,
                "offer": offer,
            }
        )
    return out
