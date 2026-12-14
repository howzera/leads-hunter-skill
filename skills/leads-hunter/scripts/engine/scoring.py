"""SSRF-safe website audit and deterministic 0-100 lead scoring engine.

Scoring never relies on LLM guesswork: every point maps to a verifiable,
auditable technical or commercial signal code.

Key real-world safeguard:
OpenStreetMap frequently omits website tags in smaller towns. When a lead comes
from OSM and has NOT been verified via Google Place Details or manual/web lookup,
missing `websiteUri` is recorded as `website_unverified` (0 points) by default
rather than falsely claiming `no_website` (+45 points), unless explicitly
confirmed or configured with `trust_osm_no_site=True`.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .platforms import BOOKING_KINDS, inspect_html

MAX_HTML_BYTES = 400_000
REQUEST_TIMEOUT_S = 10
MAX_REDIRECTS = 5

# Signal code -> (points, short_label, severity, diagnostic_summary)
SIGNALS: dict[str, tuple[int, str, str, str]] = {
    "no_website": (
        45,
        "No website",
        "high",
        "Verified business without its own website to capture search traffic, explain services, or convert inquiries.",
    ),
    "social_only": (
        40,
        "Social-only link",
        "high",
        "Listed website points only to a social profile or link-in-bio page instead of an owned converting web presence.",
    ),
    "site_down": (
        40,
        "Website unreachable or broken",
        "high",
        "Listed website fails to load or returns HTTP 4xx/5xx, actively losing prospective visitors.",
    ),
    "no_https": (
        15,
        "No HTTPS",
        "medium",
        "Website serves over insecure HTTP, triggering browser warnings and hurting search trust.",
    ),
    "no_viewport": (
        15,
        "Not mobile-friendly (no viewport)",
        "medium",
        "Missing mobile viewport meta tag, degrading mobile readability where most local searches happen.",
    ),
    "very_slow": (
        20,
        "Very slow on mobile (PageSpeed < 30)",
        "medium",
        "Mobile performance score is critically low (<30/100), causing high bounce rates.",
    ),
    "slow": (
        10,
        "Slow on mobile (PageSpeed 30-49)",
        "low",
        "Mobile performance score is below 50/100 and leaves conversion speed on the table.",
    ),
    "instagram": (
        15,
        "Has Instagram presence",
        "strength",
        "Business invests in social visibility; pairing that audience with a dedicated landing/booking funnel converts well.",
    ),
    "strong_reviews": (
        25,
        "Strong reputation (>=4.3 stars, >=100 reviews)",
        "strength",
        "Established demand and proven revenue capacity; strong candidate for conversion optimization.",
    ),
    "good_reviews": (
        15,
        "Good reputation (>=4.0 stars, >=30 reviews)",
        "strength",
        "Solid customer base with healthy reviews indicating real local demand.",
    ),
    "no_booking": (
        15,
        "No online booking detected",
        "medium",
        "Appointment or reservation-driven business without detected online booking or table reservation.",
    ),
    "website_unverified": (
        0,
        "Website unverified (OSM missing tag)",
        "info",
        "OpenStreetMap has no website tag; verify via Google Place Details or web search before assuming no website.",
    ),
    "closed": (
        0,
        "Marked closed",
        "info",
        "Business is marked temporarily or permanently closed.",
    ),
}

SOCIAL_ONLY_HOSTS: tuple[str, ...] = (
    "beacons.ai",
    "bio.link",
    "facebook.com",
    "fb.com",
    "fb.me",
    "instagram.com",
    "linkin.bio",
    "linktr.ee",
    "sites.google.com",
    "tiktok.com",
    "wa.me",
    "whatsapp.com",
)

# Verticals busy during meal hours -> visit/call during quiet afternoon windows.
QUIET_AFTERNOON_TYPES: tuple[str, ...] = (
    "bar",
    "brunch_restaurant",
    "cafe",
    "coffee_shop",
    "fast_food_restaurant",
    "meal_takeaway",
    "pizza_restaurant",
    "pub",
    "restaurant",
    "seafood_restaurant",
    "spanish_restaurant",
    "tapas_restaurant",
    "wine_bar",
)
DEFAULT_QUIET_WINDOW: tuple[str, str] = ("16:30", "19:30")

# Business types where missing online booking/reservation is a concrete conversion leak.
BOOKING_TYPES: tuple[str, ...] = QUIET_AFTERNOON_TYPES + (
    "barber_shop",
    "beauty_salon",
    "car_repair",
    "car_wash",
    "chiropractor",
    "dental_clinic",
    "dentist",
    "doctor",
    "driving_school",
    "fitness_center",
    "gym",
    "hair_care",
    "hair_salon",
    "hotel",
    "language_school",
    "lodging",
    "massage",
    "nail_salon",
    "physiotherapist",
    "psychologist",
    "skin_care_clinic",
    "spa",
    "tanning_studio",
    "tattoo_and_piercing",
    "veterinary_care",
    "wellness_center",
    "yoga_studio",
)

VIEWPORT_RE = re.compile(r"<meta[^>]+name\s*=\s*[\"']?viewport", re.I)


def booking_matters(types: list[str] | None) -> bool:
    """Return True if the business vertical typically depends on bookings or reservations."""
    return any(t in BOOKING_TYPES for t in (types or []))


def visit_window(types: list[str] | None) -> tuple[str, str] | None:
    """Return recommended off-peak visit window for hospitality venues, else None."""
    return DEFAULT_QUIET_WINDOW if any(t in QUIET_AFTERNOON_TYPES for t in (types or [])) else None


def extract_host(url: str) -> str:
    return re.sub(r"^[a-z]+://(www\.)?", "", url.strip().lower()).split("/")[0].split(":")[0]


def is_social_only_url(url: str) -> bool:
    host = extract_host(url)
    return any(host == dom or host.endswith("." + dom) for dom in SOCIAL_ONLY_HOSTS)


def _is_public_ip(ip_text: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_text)
    except ValueError:
        return False
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_public_http_url(url: str, *, resolve_dns: bool = True) -> tuple[bool, str]:
    """Guard against SSRF: enforce http/https and block private/loopback/metadata hosts."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        return False, "unsupported_scheme"
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return False, "blocked_host"
    try:
        if not _is_public_ip(host):
            return False, "blocked_ip"
        return True, ""
    except ValueError:
        pass
    if not resolve_dns:
        return True, ""
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        return False, "dns_error"
    if not infos:
        return False, "dns_empty"
    for info in infos:
        ip_str = info[4][0]
        if not _is_public_ip(ip_str):
            return False, "blocked_resolved_ip"
    return True, ""


class _SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        ok, reason = validate_public_http_url(newurl, resolve_dns=True)
        if not ok:
            raise URLError(f"Blocked redirect target ({reason})")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _safe_http_get(url: str, timeout: int = REQUEST_TIMEOUT_S) -> tuple[int, str, str]:
    ok, reason = validate_public_http_url(url, resolve_dns=True)
    if not ok:
        raise ValueError(f"Blocked URL ({reason})")
    opener = build_opener(_SafeRedirectHandler())
    req = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; LeadsHunterAudit/1.0)",
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
        },
        method="GET",
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_HTML_BYTES)
            charset = resp.headers.get_content_charset() or "utf-8"
            html = raw.decode(charset, errors="replace")
            return int(resp.status), str(resp.geturl()), html
    except HTTPError as err:
        return int(err.code), str(err.geturl()), ""


def check_site(
    url: str,
    *,
    fetch_fn: Callable[[str], tuple[int, str, str]] = _safe_http_get,
) -> dict[str, Any]:
    """Audit a business website safely without executing JavaScript or touching private networks."""
    cleaned = (url or "").strip()
    if not cleaned:
        return {"has_site": False}
    if not cleaned.startswith(("http://", "https://")):
        cleaned = "https://" + cleaned
    if is_social_only_url(cleaned):
        return {"has_site": True, "social_only": True, "social_url": cleaned[:200]}

    try:
        status, final_url, html = fetch_fn(cleaned)
    except (URLError, TimeoutError, ValueError, OSError) as err:
        return {"has_site": True, "down": True, "error": type(err).__name__}

    if status >= 400:
        return {"has_site": True, "down": True, "http_status": status}

    if is_social_only_url(final_url):
        return {"has_site": True, "social_only": True, "social_url": final_url[:200]}

    found = inspect_html(html)
    return {
        "has_site": True,
        "http_status": status,
        "final_url": final_url[:300],
        "https": final_url.startswith("https://"),
        "viewport": bool(VIEWPORT_RE.search(html)),
        "booking": any(p["kind"] in BOOKING_KINDS for p in found["platforms"]),
        "found": found,
    }


def has_instagram(place: dict[str, Any], site: dict[str, Any]) -> bool:
    """Detect Instagram presence passively from OSM tags, social-only URL, or homepage links."""
    osm = place.get("osm") or {}
    if osm.get("contact:instagram") or osm.get("instagram"):
        return True
    if site.get("social_only") and "instagram.com" in (site.get("social_url") or "").lower():
        return True
    return bool(((site.get("found") or {}).get("social") or {}).get("instagram"))


def score_lead(
    place: dict[str, Any],
    site: dict[str, Any],
    *,
    booking_needed: bool | None = None,
    website_verified: bool = True,
) -> tuple[int, list[str]]:
    """Compute deterministic (0-100 score, signal_codes) from place and website audit data."""
    if place.get("businessStatus") in ("CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"):
        return 0, ["closed"]

    if booking_needed is None:
        booking_needed = booking_matters(place.get("types"))

    codes: list[str] = []
    has_site = bool(site.get("has_site", bool(place.get("websiteUri"))))

    if not has_site:
        if website_verified:
            codes.append("no_website")
        else:
            codes.append("website_unverified")
    elif site.get("social_only"):
        codes.append("social_only")
    elif site.get("down"):
        codes.append("site_down")
    else:
        if site.get("https") is False:
            codes.append("no_https")
        if site.get("viewport") is False:
            codes.append("no_viewport")
        speed = site.get("pagespeed")
        if speed is not None:
            if int(speed) < 30:
                codes.append("very_slow")
            elif int(speed) < 50:
                codes.append("slow")

    if has_instagram(place, site):
        codes.append("instagram")

    rating = float(place.get("rating") or 0.0)
    reviews = int(place.get("userRatingCount") or 0)
    if rating >= 4.3 and reviews >= 100:
        codes.append("strong_reviews")
    elif rating >= 4.0 and reviews >= 30:
        codes.append("good_reviews")

    if booking_needed and not place.get("reservable") and not site.get("booking"):
        if has_site or website_verified:
            codes.append("no_booking")

    total = min(100, sum(SIGNALS[c][0] for c in codes if c in SIGNALS))
    return total, codes


def describe_signals(codes: list[str]) -> list[dict[str, Any]]:
    """Expand signal codes into human-readable objects with points and severity."""
    result = []
    for code in codes:
        pts, label, severity, detail = SIGNALS.get(code, (0, code, "info", ""))
        result.append(
            {
                "code": code,
                "points": pts,
                "label": label,
                "severity": severity,
                "detail": detail,
            }
        )
    return result
