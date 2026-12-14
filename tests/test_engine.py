"""Unit tests for the Leads Hunter zero-dependency Python engine & CLI."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "leads-hunter" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import leads_hunter  # noqa: E402
from engine.osm import (  # noqa: E402
    DiscoveryError,
    build_overpass_query,
    geocode_nominatim,
    normalize_osm_element,
    sweep_overpass,
)
from engine.places import PlacesClient, PlacesError  # noqa: E402
from engine.platforms import inspect_html  # noqa: E402
from engine.quadtree import distance_m, estimate_calls, initial_tiles, split_tile, sweep_circle  # noqa: E402
from engine.route import is_open_at, plan_route  # noqa: E402
from engine.scoring import (  # noqa: E402
    booking_matters,
    check_site,
    is_social_only_url,
    score_lead,
    validate_public_http_url,
    visit_window,
)
from engine.store import LeadStore  # noqa: E402
from engine.triage import normalize_verdicts, parse_verdicts_payload, prepare_batch, sector_priority  # noqa: E402


class TestOSM(unittest.TestCase):
    def test_overpass_query_format(self):
        q = build_overpass_query(30.2672, -97.7431, 2500)
        self.assertIn("around:2500,30.267200,-97.743100", q)
        self.assertIn("shop|amenity|craft|office|healthcare|tourism|leisure", q)

    def test_normalize_filters_noise_and_chains(self):
        bench = {"type": "node", "id": 1, "lat": 1.0, "lon": 2.0, "tags": {"name": "Park Bench", "amenity": "bench"}}
        self.assertIsNone(normalize_osm_element(bench))

        chain = {
            "type": "node",
            "id": 2,
            "lat": 1.0,
            "lon": 2.0,
            "tags": {"name": "Mega Burger", "amenity": "fast_food", "brand:wikidata": "Q12345"},
        }
        self.assertIsNone(normalize_osm_element(chain, include_chains=False))
        kept_chain = normalize_osm_element(chain, include_chains=True)
        self.assertIsNotNone(kept_chain)
        self.assertEqual(kept_chain["id"], "osm:node/2")

        barber = {
            "type": "way",
            "id": 99,
            "center": {"lat": 30.26, "lon": -97.74},
            "tags": {
                "name": "Classic Cuts",
                "shop": "hairdresser",
                "addr:street": "Congress Ave",
                "addr:housenumber": "100",
                "contact:instagram": "@classiccuts",
                "website": "classiccuts.example",
            },
        }
        place = normalize_osm_element(barber)
        self.assertEqual(place["id"], "osm:way/99")
        self.assertEqual(place["primaryType"], "hair_salon")
        self.assertEqual(place["websiteUri"], "https://classiccuts.example")
        self.assertEqual(place["osm"]["contact:instagram"], "@classiccuts")

    def test_overpass_mirror_rotation(self):
        calls: list[str] = []

        def fake_post(url, data, headers, timeout):
            calls.append(url)
            if len(calls) == 1:
                return 502, {}
            return 200, {
                "elements": [
                    {
                        "type": "node",
                        "id": 10,
                        "lat": 30.26,
                        "lon": -97.74,
                        "tags": {"name": "Local Dental", "amenity": "dentist"},
                    }
                ]
            }

        places = sweep_overpass(30.26, -97.74, 1000, post=fake_post, waits=(0,), sleep=lambda _: None)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(places), 1)
        self.assertEqual(places[0]["primaryType"], "dentist")

    def test_geocode_nominatim(self):
        def fake_get(url, headers, timeout):
            return 200, [{"display_name": "Austin, Texas, USA", "lat": "30.2672", "lon": "-97.7431", "type": "city"}]

        res = geocode_nominatim("Austin, TX", get=fake_get)
        self.assertEqual(len(res), 1)
        self.assertAlmostEqual(res[0]["lat"], 30.2672)

        with self.assertRaises(DiscoveryError):
            geocode_nominatim("Nowhere", get=lambda u, h, t: (503, {}))


class TestQuadtree(unittest.TestCase):
    def test_tiles_and_splits(self):
        self.assertEqual(len(initial_tiles(30.0, -97.0, 400)), 1)
        self.assertGreater(len(initial_tiles(30.0, -97.0, 2000)), 1)
        children = split_tile(30.0, -97.0, 500.0)
        self.assertEqual(len(children), 4)
        self.assertAlmostEqual(children[0][2], 500.0 / (2 ** 0.5), places=2)
        self.assertGreater(estimate_calls(2000), 10)

    def test_sweep_splits_and_resumes(self):
        call_num = 0

        def fake_nearby(lat, lng, r):
            nonlocal call_num
            call_num += 1
            if call_num == 1:
                # Return 20 places to force a quad-split
                return [
                    {"id": f"g:{i}", "location": {"latitude": lat, "longitude": lng}}
                    for i in range(20)
                ]
            if call_num == 2:
                raise PlacesError("Daily quota reached")
            return [{"id": f"g:child-{call_num}", "location": {"latitude": lat, "longitude": lng}}]

        found1, state1 = sweep_circle(30.0, -97.0, 400.0, fake_nearby, error_type=PlacesError)
        self.assertEqual(len(found1), 20)
        self.assertEqual(state1["splits"], 1)
        self.assertIn("stopped", state1)
        self.assertEqual(state1["left"], 4)

        found2, state2 = sweep_circle(
            30.0,
            -97.0,
            400.0,
            fake_nearby,
            error_type=PlacesError,
            queue=state1["queue"],
            counters=state1,
        )
        self.assertEqual(len(found2), 4)
        self.assertNotIn("stopped", state2)
        self.assertAlmostEqual(distance_m((30.0, -97.0), (30.0, -97.0)), 0.0)


class TestPlacesClient(unittest.TestCase):
    def test_key_sent_in_header_not_url(self):
        captured: list[tuple[str, str, dict]] = []
        skus: list[str] = []

        def fake_http(method, url, *, headers, body=None, timeout=30):
            captured.append((method, url, headers))
            if "searchText" in url:
                return 200, {"places": [{"id": "ChIJ123"}]}
            if "runPagespeed" in url:
                return 200, {"lighthouseResult": {"categories": {"performance": {"score": 0.42}}}}
            return 200, {"id": "ChIJ123", "websiteUri": "https://example.org", "rating": 4.7, "userRatingCount": 140}

        client = PlacesClient(api_key="TEST_SECRET_KEY", lang="pt", region="BR", on_call=skus.append, http_fn=fake_http)
        gid = client.find_id("Studio A", "Main St", -23.5, -46.6)
        self.assertEqual(gid, "ChIJ123")
        det = client.details(gid)
        self.assertEqual(det["rating"], 4.7)
        ps = client.pagespeed_mobile("https://example.org")
        self.assertEqual(ps, 42)
        self.assertEqual(skus, ["text_ids", "details_enterprise"])
        for _method, url, headers in captured:
            self.assertNotIn("TEST_SECRET_KEY", url)
            self.assertEqual(headers.get("X-Goog-Api-Key"), "TEST_SECRET_KEY")


class TestPlatformsAndScoring(unittest.TestCase):
    def test_platform_fingerprinting(self):
        html = """
        <html><head><meta name="viewport" content="width=device-width"></head>
        <body>
          <a href="https://booksy.com/en-us/123">Book Now</a>
          <a href="https://instagram.com/mybarber">IG</a>
          <a href="https://wa.me/15551234567">WhatsApp</a>
          <p>Contact hello@mybarber.example or ignore photo@2x.png</p>
        </body></html>
        """
        info = inspect_html(html)
        names = [p["name"] for p in info["platforms"]]
        self.assertIn("Booksy", names)
        self.assertEqual(info["social"]["instagram"], "https://instagram.com/mybarber")
        self.assertTrue(info["whatsapp"])
        self.assertEqual(info["emails"], ["hello@mybarber.example"])

    def test_ssrf_blocks_private_and_metadata(self):
        for bad in (
            "http://127.0.0.1/admin",
            "http://localhost:8000/",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.5/",
            "http://192.168.1.1/",
            "file:///etc/passwd",
        ):
            ok, _reason = validate_public_http_url(bad, resolve_dns=False)
            self.assertFalse(ok, f"Expected SSRF block for {bad}")

    def test_social_only_and_redirect_detection(self):
        self.assertTrue(is_social_only_url("https://www.instagram.com/demo"))
        self.assertTrue(is_social_only_url("https://linktr.ee/demo"))
        res = check_site("https://demo.example", fetch_fn=lambda u: (200, "https://instagram.com/demo", ""))
        self.assertTrue(res["social_only"])

    def test_deterministic_scoring_and_osm_safeguard(self):
        # OSM lead without verified website must NOT falsely score no_website (+45)
        osm_place = {"id": "osm:node/1", "types": ["barber_shop"], "osm": {"contact:instagram": "@x"}}
        unverified_score, unverified_codes = score_lead(osm_place, {"has_site": False}, website_verified=False)
        self.assertIn("website_unverified", unverified_codes)
        self.assertNotIn("no_website", unverified_codes)
        self.assertEqual(unverified_score, 15)  # instagram only

        # Verified no-website + instagram + strong reviews + booking vertical = capped at 100
        hot_place = {
            "id": "g:1",
            "types": ["barber_shop"],
            "rating": 4.8,
            "userRatingCount": 180,
            "osm": {"contact:instagram": "@hotcut"},
        }
        hot_score, hot_codes = score_lead(hot_place, {"has_site": False}, website_verified=True)
        self.assertEqual(hot_score, 100)
        self.assertEqual(set(hot_codes), {"no_website", "instagram", "strong_reviews", "no_booking"})

        # Closed business always scores 0
        closed_score, closed_codes = score_lead({"businessStatus": "CLOSED_PERMANENTLY"}, {"has_site": False})
        self.assertEqual(closed_score, 0)
        self.assertEqual(closed_codes, ["closed"])

        self.assertTrue(booking_matters(["dentist"]))
        self.assertEqual(visit_window(["restaurant"]), ("16:30", "19:30"))
        self.assertIsNone(visit_window(["barber_shop"]))


class TestTriageAndRoute(unittest.TestCase):
    def test_triage_priority_and_validation(self):
        places = [
            {"id": "1", "displayName": {"text": "Generic Store"}, "types": ["shop_clothes"]},
            {"id": "2", "displayName": {"text": "Prime Barber"}, "types": ["barber_shop"]},
            {"id": "3", "displayName": {"text": "Bistro Sun"}, "types": ["restaurant"]},
        ]
        self.assertEqual(sector_priority(places[1]), 3)
        self.assertEqual(sector_priority(places[2]), 2)
        self.assertEqual(sector_priority(places[0]), 1)

        batch = prepare_batch(places, batch_size=25)
        self.assertEqual([b["id"] for b in batch], ["2", "3", "1"])

        raw = """```json
        {"items": [
          {"id": "2", "keep": true, "sector_label": "barber shop", "fit": 92, "reason": "Appointment driven", "offer": "booking_automation"},
          {"id": "1", "keep": false, "sector_label": "retail", "fit": 25, "reason": "Generic retail", "offer": "landing_page"}
        ]}
        ```"""
        parsed = parse_verdicts_payload(raw)
        verdicts = normalize_verdicts(parsed, allowed_offers={"booking_automation", "landing_page"}, fit_min=60)
        self.assertEqual(len(verdicts), 2)
        self.assertTrue(verdicts[0]["keep"])
        self.assertEqual(verdicts[0]["sector"], "barber_shop")
        self.assertFalse(verdicts[1]["keep"])
        self.assertEqual(verdicts[1]["fit"], 0)

    def test_route_respects_quiet_window_and_hours(self):
        # Monday 2026-12-14 -> weekday() = 0 -> Google day = 1
        depart = datetime(2026, 12, 14, 10, 0)
        barber_hours = {"periods": [{"open": {"day": 1, "hour": 9, "minute": 0}, "close": {"day": 1, "hour": 19, "minute": 0}}]}
        self.assertTrue(is_open_at(barber_hours, depart))
        self.assertFalse(is_open_at(barber_hours, datetime(2026, 12, 14, 20, 0)))

        candidates = [
            {"id": 1, "name": "Bistro Lunch", "lat": 30.268, "lng": -97.743, "hours": barber_hours, "window": ("16:30", "19:30")},
            {"id": 2, "name": "Morning Barber", "lat": 30.269, "lng": -97.742, "hours": barber_hours, "window": None},
        ]
        result = plan_route(candidates, (30.267, -97.743), depart, mode="walk", end="19:30")
        self.assertEqual([s["id"] for s in result["stops"]], [2, 1])
        self.assertEqual(result["stops"][1]["arrive"], "16:30")
        self.assertIn("google.com/maps/dir", result["maps_url"])


class TestStoreAndCLI(unittest.TestCase):
    def test_end_to_end_store_ttl_and_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            store = LeadStore(db_path)
            scan_id = store.create_scan(label="Demo Town", source="osm", lat=30.26, lng=-97.74, radius_m=2000)
            lead_id, is_new = store.upsert_place(
                {
                    "id": "osm:node/77",
                    "displayName": {"text": "Glow Salon"},
                    "formattedAddress": "10 Main St",
                    "location": {"latitude": 30.261, "longitude": -97.741},
                    "types": ["beauty_salon"],
                    "businessStatus": "OPERATIONAL",
                    "osm": {"contact:instagram": "@glowsalon"},
                },
                scan_id=scan_id,
            )
            self.assertTrue(is_new)

            # Triage via CLI
            verdicts_file = Path(tmp) / "verdicts.json"
            verdicts_file.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "osm:node/77",
                                "keep": True,
                                "sector_label": "beauty salon",
                                "fit": 88,
                                "reason": "Independent salon driven by bookings",
                                "offer": "booking_automation",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            rc = leads_hunter.main(["--db", str(db_path), "triage-apply", "--input", str(verdicts_file)])
            self.assertEqual(rc, 0)

            # Verify no website via CLI -> score should jump to 75 (45 + 15 ig + 15 no_booking)
            rc = leads_hunter.main(["--db", str(db_path), "verify-lead", "--lead-id", str(lead_id), "--no-website"])
            self.assertEqual(rc, 0)
            lead = store.get_lead(lead_id)
            self.assertEqual(lead["score"], 75)
            self.assertEqual(lead["instagram"], "@glowsalon")

            # Export CSV & Markdown
            csv_out = Path(tmp) / "out.csv"
            md_out = Path(tmp) / "out.md"
            self.assertEqual(
                leads_hunter.main(["--db", str(db_path), "export", "--format", "csv", "--out", str(csv_out)]), 0
            )
            self.assertEqual(
                leads_hunter.main(["--db", str(db_path), "export", "--format", "markdown", "--out", str(md_out)]), 0
            )
            self.assertIn("Glow Salon", csv_out.read_text(encoding="utf-8"))
            self.assertIn("OpenStreetMap", md_out.read_text(encoding="utf-8"))

            # Simulate expired cache (>30 days) -> purge drops place_cache while keeping place_id & score
            old_ts = (datetime.now(timezone.utc) - timedelta(days=35)).strftime("%Y-%m-%dT%H:%M:%SZ")
            with store.connect() as conn:
                conn.execute("UPDATE leads SET cached_at = ? WHERE id = ?", (old_ts, lead_id))
            purged = store.purge_expired_cache(days=30)
            self.assertEqual(purged, 1)
            expired_lead = store.get_lead(lead_id)
            self.assertTrue(expired_lead["cache_expired"])
            self.assertEqual(expired_lead["place_id"], "osm:node/77")
            self.assertEqual(expired_lead["score"], 75)


if __name__ == "__main__":
    unittest.main()
