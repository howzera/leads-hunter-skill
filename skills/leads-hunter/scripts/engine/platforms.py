"""Passive website technology and contact fingerprinting from public HTML.

Detects existing booking/appointment tools, reservation engines, delivery
platforms, e-commerce stacks, CMS builders, payment processors, social profile
links, WhatsApp click-to-chat links, public business emails, and a clean text
excerpt for downstream analysis.

Never scrapes social network pages directly — only records links discovered on
the business's own public website.
"""

from __future__ import annotations

import html as htmllib
import re
from typing import Any

# Substring fingerprint -> (Display Name, Category)
PLATFORMS: dict[str, tuple[str, str]] = {
    # Appointment / booking platforms
    "appbarber.": ("AppBarber", "booking"),
    "bookitit.": ("Bookitit", "booking"),
    "booksy.": ("Booksy", "booking"),
    "cal.com": ("Cal.com", "booking"),
    "calendly.": ("Calendly", "booking"),
    "doctoralia.": ("Doctoralia", "booking"),
    "flowww.": ("Flowww", "booking"),
    "fresha.": ("Fresha", "booking"),
    "koibox.": ("Koibox", "booking"),
    "mindbodyonline.": ("Mindbody", "booking"),
    "reservio.": ("Reservio", "booking"),
    "salonized.": ("Salonized", "booking"),
    "setmore.": ("Setmore", "booking"),
    "simplybook.": ("SimplyBook", "booking"),
    "square.site/appointments": ("Square Appointments", "booking"),
    "timify.": ("Timify", "booking"),
    "treatwell.": ("Treatwell", "booking"),
    "trinks.com": ("Trinks", "booking"),
    "vagaro.": ("Vagaro", "booking"),
    "zenoti.": ("Zenoti", "booking"),
    # Hospitality / table / lodging reservations
    "airbnb.": ("Airbnb", "reservations"),
    "booking.com": ("Booking.com", "reservations"),
    "covermanager.": ("CoverManager", "reservations"),
    "dish.co": ("DISH", "reservations"),
    "eltenedor.": ("ElTenedor", "reservations"),
    "opentable.": ("OpenTable", "reservations"),
    "restoo.": ("Restoo", "reservations"),
    "resy.com": ("Resy", "reservations"),
    "thefork.": ("TheFork", "reservations"),
    # Delivery platforms
    "doordash.": ("DoorDash", "delivery"),
    "glovoapp.": ("Glovo", "delivery"),
    "ifood.com": ("iFood", "delivery"),
    "just-eat.": ("Just Eat", "delivery"),
    "rappi.com": ("Rappi", "delivery"),
    "ubereats.": ("Uber Eats", "delivery"),
    # E-commerce
    "nuvemshop.": ("Nuvemshop", "ecommerce"),
    "shopify.": ("Shopify", "ecommerce"),
    "tiendanube.": ("Tiendanube", "ecommerce"),
    "woocommerce": ("WooCommerce", "ecommerce"),
    # Website builders & CMS
    "squarespace.": ("Squarespace", "cms"),
    "webflow.": ("Webflow", "cms"),
    "wix.com": ("Wix", "cms"),
    "wixsite.": ("Wix", "cms"),
    "wp-content": ("WordPress", "cms"),
    # Payments, operations & reviews
    "holded.": ("Holded", "ops"),
    "js.stripe.com": ("Stripe", "payments"),
    "mercadopago.": ("Mercado Pago", "payments"),
    "sumup.": ("SumUp", "payments"),
    "tripadvisor.": ("Tripadvisor", "reviews"),
}

BOOKING_KINDS: tuple[str, ...] = ("booking", "reservations")

SOCIAL_DOMAINS: dict[str, str] = {
    "facebook.com": "facebook",
    "fb.com": "facebook",
    "instagram.com": "instagram",
    "linkedin.com": "linkedin",
    "tiktok.com": "tiktok",
    "twitter.com": "x",
    "x.com": "x",
    "youtube.com": "youtube",
}

LINK_RE = re.compile(r"""href\s*=\s*["']([^"'#][^"']*)["']""", re.I)
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
WHATSAPP_RE = re.compile(r"(?:wa\.me|api\.whatsapp\.com|whatsapp\.com/send)", re.I)
STRIP_TAGS_RE = re.compile(r"<(script|style|noscript|svg)[^>]*>.*?</\1>|<[^>]+>", re.I | re.S)
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".avif")
MAX_EXCERPT_CHARS = 1500


def inspect_html(raw_html: str) -> dict[str, Any]:
    """Extract platforms, social links, WhatsApp flag, public emails, and text excerpt."""
    lower = raw_html.lower()
    platforms: list[dict[str, str]] = []
    seen_names: set[str] = set()
    for fragment, (name, kind) in PLATFORMS.items():
        if fragment in lower and name not in seen_names:
            seen_names.add(name)
            platforms.append({"name": name, "kind": kind})

    social: dict[str, str] = {}
    for link in LINK_RE.findall(raw_html):
        cleaned = link.strip()
        host = re.sub(r"^[a-z]+://(www\.)?", "", cleaned.lower()).split("/")[0].split(":")[0]
        for domain, network in SOCIAL_DOMAINS.items():
            if (host == domain or host.endswith("." + domain)) and network not in social:
                social[network] = cleaned[:200]

    emails = sorted(
        {
            addr.lower()
            for addr in EMAIL_RE.findall(raw_html)
            if not addr.lower().endswith(IMAGE_EXTS)
        }
    )[:5]

    text = " ".join(htmllib.unescape(STRIP_TAGS_RE.sub(" ", raw_html)).split())
    return {
        "platforms": platforms,
        "social": social,
        "whatsapp": bool(WHATSAPP_RE.search(raw_html)),
        "emails": emails,
        "excerpt": text[:MAX_EXCERPT_CHARS],
    }
