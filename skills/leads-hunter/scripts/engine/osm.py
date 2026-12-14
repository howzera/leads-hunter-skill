"""OpenStreetMap discovery (Overpass API) and geocoding (Nominatim).

Uses one lightweight Overpass query per sweep with mirror rotation and progressive
backoff. Normalizes OSM elements into the canonical place schema used across the
entire pipeline, filters out non-commercial map features and (by default) major
chains tagged with ``brand:wikidata``.

OSM data is licensed under ODbL — always preserve "© OpenStreetMap contributors"
attribution in exports and user-facing reports.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

DEFAULT_USER_AGENT = "leads-hunter-skill/1.0 (+https://github.com/howzera/leads-hunter-skill)"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

# Primary Overpass server frequently returns 429/502/504 when busy; rotate mirrors.
OVERPASS_MIRRORS: tuple[str, ...] = (
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OVERPASS_WAITS: tuple[int, ...] = (0, 5, 15, 30)

COMMERCIAL_KEYS: tuple[str, ...] = (
    "shop",
    "amenity",
    "craft",
    "office",
    "healthcare",
    "tourism",
    "leisure",
)

# Non-commercial map features, street furniture, public institutions, and utilities.
SKIP_TAGS: dict[str, set[str]] = {
    "amenity": {
        "atm",
        "bank",
        "bench",
        "bicycle_parking",
        "bicycle_rental",
        "bicycle_repair_station",
        "bus_station",
        "car_sharing",
        "charging_station",
        "clock",
        "college",
        "community_centre",
        "courthouse",
        "dog_toilet",
        "drinking_water",
        "embassy",
        "ferry_terminal",
        "fire_station",
        "fountain",
        "fuel",
        "grave_yard",
        "hospital",
        "kindergarten",
        "library",
        "lounger",
        "marketplace",
        "motorcycle_parking",
        "parcel_locker",
        "parking",
        "parking_entrance",
        "place_of_worship",
        "police",
        "post_box",
        "post_office",
        "prison",
        "public_bookcase",
        "recycling",
        "school",
        "shelter",
        "social_facility",
        "taxi",
        "telephone",
        "toilets",
        "townhall",
        "university",
        "vending_machine",
        "waste_basket",
        "water_point",
    },
    "leisure": {
        "common",
        "garden",
        "marina",
        "nature_reserve",
        "outdoor_seating",
        "park",
        "picnic_table",
        "pitch",
        "playground",
        "slipway",
        "swimming_area",
        "track",
    },
    "tourism": {
        "artwork",
        "attraction",
        "camp_site",
        "information",
        "museum",
        "picnic_site",
        "viewpoint",
    },
    "office": {
        "association",
        "diplomatic",
        "government",
        "ngo",
        "political_party",
        "religion",
    },
    "shop": {"vacant"},
}

# Maps common OSM tags to Google Places-style canonical types for priority & booking rules.
CANONICAL_TYPE_MAP: dict[tuple[str, str], str] = {
    ("amenity", "bar"): "bar",
    ("amenity", "cafe"): "cafe",
    ("amenity", "clinic"): "doctor",
    ("amenity", "dentist"): "dentist",
    ("amenity", "doctors"): "doctor",
    ("amenity", "driving_school"): "driving_school",
    ("amenity", "fast_food"): "fast_food_restaurant",
    ("amenity", "ice_cream"): "cafe",
    ("amenity", "language_school"): "language_school",
    ("amenity", "pub"): "pub",
    ("amenity", "restaurant"): "restaurant",
    ("amenity", "veterinary"): "veterinary_care",
    ("healthcare", "dentist"): "dentist",
    ("healthcare", "doctor"): "doctor",
    ("healthcare", "physiotherapist"): "physiotherapist",
    ("healthcare", "psychotherapist"): "psychologist",
    ("leisure", "fitness_centre"): "gym",
    ("leisure", "sports_centre"): "gym",
    ("shop", "bakery"): "bakery",
    ("shop", "barber"): "barber_shop",
    ("shop", "beauty"): "beauty_salon",
    ("shop", "car_repair"): "car_repair",
    ("shop", "florist"): "florist",
    ("shop", "hairdresser"): "hair_salon",
    ("shop", "massage"): "massage",
    ("shop", "pet"): "pet_store",
    ("shop", "tattoo"): "tattoo_and_piercing",
    ("tourism", "apartment"): "lodging",
    ("tourism", "chalet"): "lodging",
    ("tourism", "guest_house"): "lodging",
    ("tourism", "hostel"): "lodging",
    ("tourism", "hotel"): "hotel",
    ("tourism", "motel"): "lodging",
}


class DiscoveryError(RuntimeError):
    """Raised when an upstream geographic discovery service cannot be reached."""


def get_user_agent() -> str:
    return os.environ.get("LEADS_HUNTER_USER_AGENT", "").strip() or DEFAULT_USER_AGENT


def build_overpass_query(
    lat: float,
    lng: float,
    radius_m: float,
    keys: tuple[str, ...] = COMMERCIAL_KEYS,
    timeout_s: int = 90,
) -> str:
    """Build a single compact Overpass QL query covering named commercial POIs."""
    joined = "|".join(keys)
    return (
        f"[out:json][timeout:{int(timeout_s)}];"
        f'nwr(around:{int(radius_m)},{lat:.6f},{lng:.6f})[name][~"^({joined})$"~"."];'
        "out tags center;"
    )


def normalize_osm_element(
    element: dict[str, Any],
    *,
    keys: tuple[str, ...] = COMMERCIAL_KEYS,
    skip: dict[str, set[str]] = SKIP_TAGS,
    include_chains: bool = False,
) -> dict[str, Any] | None:
    """Convert an Overpass element into the canonical place dictionary."""
    tags = element.get("tags") or {}
    name = (tags.get("name") or "").strip()
    if not name:
        return None

    kind = next(((k, str(tags[k])) for k in keys if tags.get(k)), None)
    if kind is None or kind[1] in skip.get(kind[0], ()) or tags.get("disused"):
        return None

    # Major national/international chains carry brand:wikidata in OSM.
    if not include_chains and tags.get("brand:wikidata"):
        return None

    center = element.get("center") or element
    lat, lng = center.get("lat"), center.get("lon")
    if lat is None or lng is None:
        return None

    street = " ".join(p for p in (tags.get("addr:street"), tags.get("addr:housenumber")) if p)
    address = ", ".join(p for p in (street, tags.get("addr:postcode"), tags.get("addr:city")) if p)

    canonical = CANONICAL_TYPE_MAP.get(kind)
    raw_type = f"{kind[0]}_{kind[1]}"
    types = [t for t in (canonical, raw_type) if t]

    osm_meta = {
        k: tags[k]
        for k in (
            "opening_hours",
            "contact:instagram",
            "instagram",
            "contact:facebook",
            "contact:whatsapp",
            "email",
            "contact:email",
            "cuisine",
            "brand",
            "operator",
        )
        if tags.get(k)
    }

    place: dict[str, Any] = {
        "id": f"osm:{element['type']}/{element['id']}",
        "source": "osm",
        "displayName": {"text": name},
        "formattedAddress": address,
        "location": {"latitude": float(lat), "longitude": float(lng)},
        "types": types,
        "primaryType": types[0],
        "businessStatus": "OPERATIONAL",
        "googleMapsUri": "https://www.google.com/maps/search/?api=1&query="
        + quote(f"{name} {address}".strip()),
        "osm": osm_meta,
    }

    website = (tags.get("website") or tags.get("contact:website") or "").strip()
    phone = (tags.get("phone") or tags.get("contact:phone") or "").strip()
    if website:
        place["websiteUri"] = website if website.startswith(("http://", "https://")) else f"https://{website}"
    if phone:
        place["nationalPhoneNumber"] = phone
    if tags.get("opening_hours"):
        place["regularOpeningHours"] = {"weekdayDescriptions": [str(tags["opening_hours"])]}
    return place


def _default_post(url: str, data: dict[str, str], headers: dict[str, str], timeout: int) -> tuple[int, dict[str, Any]]:
    payload = urlencode(data).encode("utf-8")
    req = Request(url, data=payload, headers=headers, method="POST")
    try:
        with urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(body)
    except HTTPError as err:
        return err.code, {}
    except (URLError, TimeoutError, json.JSONDecodeError, OSError) as err:
        raise DiscoveryError(f"Network error calling {url}: {type(err).__name__}") from err


def _default_get(url: str, headers: dict[str, str], timeout: int) -> tuple[int, Any]:
    req = Request(url, headers=headers, method="GET")
    try:
        with urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(body)
    except HTTPError as err:
        return err.code, {}
    except (URLError, TimeoutError, json.JSONDecodeError, OSError) as err:
        raise DiscoveryError(f"Network error calling {url}: {type(err).__name__}") from err


def sweep_overpass(
    lat: float,
    lng: float,
    radius_m: float,
    *,
    keys: tuple[str, ...] = COMMERCIAL_KEYS,
    skip: dict[str, set[str]] = SKIP_TAGS,
    include_chains: bool = False,
    mirrors: tuple[str, ...] = OVERPASS_MIRRORS,
    waits: tuple[int, ...] = OVERPASS_WAITS,
    post: Callable[[str, dict[str, str], dict[str, str], int], tuple[int, dict[str, Any]]] = _default_post,
    sleep: Callable[[float], None] = time.sleep,
    user_agent: str | None = None,
) -> list[dict[str, Any]]:
    """Query Overpass with mirror rotation and progressive waits."""
    query = build_overpass_query(lat, lng, radius_m, keys=keys)
    headers = {"User-Agent": user_agent or get_user_agent()}
    last_error = "no Overpass mirror responded"

    for wait_s in waits:
        if wait_s > 0:
            sleep(wait_s)
        for mirror in mirrors:
            try:
                status, data = post(mirror, {"data": query}, headers, 120)
            except DiscoveryError as err:
                last_error = str(err)
                continue
            if status == 200 and isinstance(data, dict) and "elements" in data:
                places = [
                    p
                    for p in (
                        normalize_osm_element(el, keys=keys, skip=skip, include_chains=include_chains)
                        for el in data.get("elements") or []
                    )
                    if p is not None
                ]
                return places
            last_error = f"HTTP {status} from {mirror}"

    raise DiscoveryError(f"OpenStreetMap Overpass unavailable ({last_error}). Retry in a few minutes.")


def geocode_nominatim(
    query: str,
    *,
    limit: int = 5,
    get: Callable[[str, dict[str, str], int], tuple[int, Any]] = _default_get,
    user_agent: str | None = None,
) -> list[dict[str, Any]]:
    """Resolve a city, neighborhood, or region name to coordinates using Nominatim."""
    params = urlencode({"q": query.strip(), "format": "jsonv2", "limit": max(1, min(10, limit))})
    url = f"{NOMINATIM_URL}?{params}"
    headers = {"User-Agent": user_agent or get_user_agent(), "Accept-Language": "en"}
    status, data = get(url, headers, 30)
    if status != 200 or not isinstance(data, list):
        raise DiscoveryError(f"Nominatim geocoding failed (HTTP {status}).")
    results = []
    for item in data:
        if "lat" in item and "lon" in item:
            results.append(
                {
                    "display_name": item.get("display_name", ""),
                    "lat": float(item["lat"]),
                    "lng": float(item["lon"]),
                    "type": item.get("type", ""),
                    "importance": float(item.get("importance") or 0.0),
                    "boundingbox": item.get("boundingbox") or [],
                }
            )
    return results
