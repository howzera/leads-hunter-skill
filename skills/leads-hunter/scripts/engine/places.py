"""Optional Google Places API (New) and PageSpeed Insights client.

Cost & compliance architecture:
- API keys are ALWAYS sent via HTTP headers (`X-Goog-Api-Key`), NEVER in URL
  query strings (avoids leaking secrets into proxy/debug logs).
- Strict field-mask SKU discipline:
  * Nearby Search uses Pro fields only (free tier: 5,000 calls/month).
  * Text Search for OSM -> Google place_id bridging requests ONLY `places.id`
    ("IDs Only" SKU: free & unlimited).
  * Place Details uses Enterprise fields (free tier: 1,000 calls/month) and is
    invoked ONLY on AI-qualified leads.
- Never scrapes Google Maps web pages; never downloads/stores Place Photos.
"""

from __future__ import annotations

import json
import os
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

NEARBY_URL = "https://places.googleapis.com/v1/places:searchNearby"
SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
PAGESPEED_URL = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"

PRO_FIELDS: tuple[str, ...] = (
    "id",
    "displayName",
    "formattedAddress",
    "location",
    "types",
    "primaryType",
    "businessStatus",
    "googleMapsUri",
)

ENTERPRISE_FIELDS: tuple[str, ...] = PRO_FIELDS + (
    "websiteUri",
    "rating",
    "userRatingCount",
    "regularOpeningHours",
    "nationalPhoneNumber",
    "reservable",
)

# Strictly valid Google Places Table A types (avoiding invalid types such as `place_of_worship` that return HTTP 400).
EXCLUDED_PRIMARY_TYPES: tuple[str, ...] = (
    "atm",
    "bank",
    "bus_station",
    "bus_stop",
    "cemetery",
    "church",
    "city_hall",
    "courthouse",
    "embassy",
    "fire_station",
    "gas_station",
    "hindu_temple",
    "hospital",
    "light_rail_station",
    "local_government_office",
    "mosque",
    "park",
    "parking",
    "playground",
    "police",
    "post_office",
    "primary_school",
    "school",
    "secondary_school",
    "subway_station",
    "synagogue",
    "tourist_attraction",
    "train_station",
    "transit_station",
    "university",
)

FREE_MONTHLY_QUOTAS: dict[str, int] = {
    "nearby_pro": 5000,
    "details_enterprise": 1000,
    "text_ids": 0,  # Unlimited free tier (0 indicates uncapped in reporting).
}


class PlacesError(RuntimeError):
    """Raised on Google Places API configuration, network, or quota errors."""


def _http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    body: dict[str, Any] | None = None,
    timeout: int = 30,
) -> tuple[int, dict[str, Any]]:
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = dict(headers)
    if payload is not None:
        req_headers.setdefault("Content-Type", "application/json")
    req = Request(url, data=payload, headers=req_headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw)
    except HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {"error": {"message": raw[:200]}}
        return err.code, parsed
    except (URLError, TimeoutError, json.JSONDecodeError, OSError) as err:
        raise PlacesError(f"Google API unreachable ({type(err).__name__}).") from None


class PlacesClient:
    """Thin SKU-aware wrapper around Google Places API (New) and PageSpeed Insights."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        pagespeed_key: str | None = None,
        lang: str = "en",
        region: str = "",
        on_call: Callable[[str], None] | None = None,
        http_fn: Callable[..., tuple[int, dict[str, Any]]] = _http_json,
    ) -> None:
        self.api_key = (api_key if api_key is not None else os.environ.get("GOOGLE_PLACES_API_KEY", "")).strip()
        self.pagespeed_key = (
            pagespeed_key
            if pagespeed_key is not None
            else (os.environ.get("PAGESPEED_API_KEY", "").strip() or self.api_key)
        )
        self.lang = lang.strip() or "en"
        self.region = region.strip().upper()
        self.on_call = on_call or (lambda _sku: None)
        self._http = http_fn

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _call(
        self,
        method: str,
        url: str,
        mask: str,
        sku: str,
        *,
        body: dict[str, Any] | None = None,
        timeout: int = 30,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise PlacesError("Missing GOOGLE_PLACES_API_KEY environment variable.")
        self.on_call(sku)
        headers = {"X-Goog-Api-Key": self.api_key}
        if mask:
            headers["X-Goog-FieldMask"] = mask
        status, data = self._http(method, url, headers=headers, body=body, timeout=timeout)
        if status != 200:
            msg = (data.get("error") or {}).get("message", "") if isinstance(data, dict) else ""
            raise PlacesError(f"Google Places API returned HTTP {status}: {str(msg)[:200]}")
        return data if isinstance(data, dict) else {}

    def nearby(
        self,
        lat: float,
        lng: float,
        radius_m: float,
        *,
        excluded_types: tuple[str, ...] = EXCLUDED_PRIMARY_TYPES,
    ) -> list[dict[str, Any]]:
        """Fetch up to 20 nearest businesses inside the circle using Pro fields only."""
        body: dict[str, Any] = {
            "maxResultCount": 20,
            "rankPreference": "DISTANCE",
            "languageCode": self.lang,
            "excludedPrimaryTypes": list(excluded_types),
            "locationRestriction": {
                "circle": {
                    "center": {"latitude": float(lat), "longitude": float(lng)},
                    "radius": float(radius_m),
                }
            },
        }
        if self.region:
            body["regionCode"] = self.region
        mask = ",".join(f"places.{f}" for f in PRO_FIELDS)
        data = self._call("POST", NEARBY_URL, mask, "nearby_pro", body=body)
        return data.get("places") or []

    def find_id(self, name: str, address: str, lat: float, lng: float) -> str | None:
        """Bridge an OSM business to its Google Place ID via the free IDs-Only SKU."""
        body: dict[str, Any] = {
            "textQuery": f"{name} {address}".strip(),
            "pageSize": 1,
            "languageCode": self.lang,
            "locationBias": {
                "circle": {
                    "center": {"latitude": float(lat), "longitude": float(lng)},
                    "radius": 150.0,
                }
            },
        }
        if self.region:
            body["regionCode"] = self.region
        data = self._call("POST", SEARCH_URL, "places.id", "text_ids", body=body)
        places = data.get("places") or []
        return str(places[0]["id"]) if places and places[0].get("id") else None

    def details(self, place_id: str) -> dict[str, Any]:
        """Fetch Enterprise details (website, rating, hours, phone, reservable) for one lead."""
        params = urlencode({"languageCode": self.lang})
        url = f"{DETAILS_URL.format(place_id=place_id)}?{params}"
        mask = ",".join(ENTERPRISE_FIELDS)
        return self._call("GET", url, mask, "details_enterprise")

    def pagespeed_mobile(self, target_url: str) -> int | None:
        """Return mobile performance score 0-100 from PageSpeed Insights, or None on failure."""
        params = urlencode({"url": target_url, "strategy": "mobile", "category": "performance"})
        url = f"{PAGESPEED_URL}?{params}"
        headers = {"X-Goog-Api-Key": self.pagespeed_key} if self.pagespeed_key else {}
        try:
            status, data = self._http("GET", url, headers=headers, timeout=90)
            if status != 200:
                return None
            score = data["lighthouseResult"]["categories"]["performance"]["score"]
            return round(float(score) * 100)
        except (PlacesError, KeyError, TypeError, ValueError):
            return None
