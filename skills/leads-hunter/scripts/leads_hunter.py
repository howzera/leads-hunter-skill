#!/usr/bin/env python3
"""Leads Hunter CLI — zero-dependency local B2B lead discovery, audit, scoring & route engine.

Subcommands:
  geocode       Resolve a city/area name to coordinates via OpenStreetMap Nominatim.
  estimate      Estimate API calls before running a sweep (0 for OSM, quadtree for Google).
  sweep         Discover businesses inside a radius (free OSM Overpass or Google Places).
  triage-batch  Export the next priority-ordered batch (default 25) for LLM qualification.
  triage-apply  Validate and persist LLM JSON verdicts into the local SQLite database.
  enrich        Audit qualified leads (optional Google Place Details + SSRF-safe site audit + PageSpeed + score).
  verify-lead   Record verified public facts (website/no-website/Instagram/rating) & recompute score.
  route         Plan a time-windowed walking/driving field-visit route with Google Maps link.
  export        Export ranked leads to JSON, CSV, or Markdown.
  status        Show pipeline funnel counts, top sectors, and monthly Google SKU usage.
  set-status    Update a lead's CRM status, notes, or follow-up date.
  purge-expired Drop cached place fields older than 30 days (ToS compliance).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from engine.osm import DiscoveryError, geocode_nominatim, sweep_overpass  # noqa: E402
from engine.places import PlacesClient, PlacesError  # noqa: E402
from engine.quadtree import estimate_calls, sweep_circle  # noqa: E402
from engine.route import plan_route  # noqa: E402
from engine.scoring import check_site, visit_window  # noqa: E402
from engine.store import DEFAULT_ROUTE_STATUSES, LeadStore  # noqa: E402
from engine.triage import (  # noqa: E402
    DEFAULT_BATCH_SIZE,
    DEFAULT_FIT_MIN,
    normalize_verdicts,
    parse_verdicts_payload,
    prepare_batch,
)

DEFAULT_DB = "./leads_hunter.db"


def _emit(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _load_profile(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cmd_geocode(args: argparse.Namespace) -> int:
    try:
        matches = geocode_nominatim(args.query, limit=args.limit)
    except DiscoveryError as err:
        _emit({"ok": False, "error": str(err)})
        return 1
    _emit({"ok": True, "query": args.query, "results": matches, "attribution": "© OpenStreetMap contributors"})
    return 0


def cmd_estimate(args: argparse.Namespace) -> int:
    if args.source == "osm":
        _emit(
            {
                "ok": True,
                "source": "osm",
                "radius_m": args.radius,
                "estimated_google_calls": 0,
                "notes": "Single free Overpass API query with mirror rotation; zero Google quota used.",
            }
        )
        return 0
    calls = estimate_calls(args.radius)
    store = LeadStore(args.db)
    usage = store.sku_usage()
    used = usage["nearby_pro"]["used"]
    free = usage["nearby_pro"]["free_monthly"]
    left = max(0, free - used)
    _emit(
        {
            "ok": True,
            "source": "google",
            "radius_m": args.radius,
            "estimated_google_calls": calls,
            "nearby_pro_used": used,
            "nearby_pro_free_left": left,
            "exceeds_free_tier": calls > left,
        }
    )
    return 0


def cmd_sweep(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    resume_scan = store.get_scan(args.resume) if args.resume else None
    if args.resume and not resume_scan:
        _emit({"ok": False, "error": f"Scan #{args.resume} not found."})
        return 2

    if resume_scan:
        lat, lng, radius_m = resume_scan["lat"], resume_scan["lng"], resume_scan["radius_m"]
        source = resume_scan["source"]
        label = resume_scan["label"]
        scan_id = int(resume_scan["id"])
    else:
        lat, lng = args.lat, args.lng
        label = args.label or ""
        if (lat is None or lng is None) and args.query:
            try:
                hits = geocode_nominatim(args.query, limit=1)
            except DiscoveryError as err:
                _emit({"ok": False, "error": str(err)})
                return 1
            if not hits:
                _emit({"ok": False, "error": f"Could not geocode '{args.query}'."})
                return 2
            lat, lng = hits[0]["lat"], hits[0]["lng"]
            label = label or hits[0]["display_name"].split(",")[0]
        if lat is None or lng is None:
            _emit({"ok": False, "error": "Provide either --query 'City, Country' or both --lat and --lng."})
            return 2
        radius_m = max(100, min(25_000, int(args.radius)))
        source = args.source
        scan_id = store.create_scan(label=label, source=source, lat=lat, lng=lng, radius_m=radius_m)

    new_count = 0
    found_places: list[dict[str, Any]] = []
    progress: dict[str, Any] = {}
    status = "done"

    if source == "osm":
        try:
            found_places = sweep_overpass(lat, lng, radius_m, include_chains=args.include_chains)
            progress = {"source": "osm", "calls": 1, "found": len(found_places)}
        except DiscoveryError as err:
            store.update_scan(scan_id, status="failed", progress={"error": str(err)})
            _emit({"ok": False, "scan_id": scan_id, "error": str(err)})
            return 1
    else:
        places_client = PlacesClient(lang=args.lang, region=args.region, on_call=store.record_sku_call)
        if not places_client.configured:
            store.update_scan(scan_id, status="failed", progress={"error": "Missing GOOGLE_PLACES_API_KEY"})
            _emit({"ok": False, "scan_id": scan_id, "error": "Missing GOOGLE_PLACES_API_KEY environment variable."})
            return 2
        before = resume_scan["progress"] if resume_scan else {}
        found_map, progress = sweep_circle(
            lat,
            lng,
            radius_m,
            places_client.nearby,
            error_type=PlacesError,
            queue=before.get("queue") if resume_scan else None,
            counters=before if resume_scan else None,
            max_calls=args.max_calls,
        )
        found_places = list(found_map.values())
        if progress.get("stopped"):
            status = "partial" if found_places or progress.get("left") else "failed"

    for place in found_places:
        _, is_new = store.upsert_place(place, scan_id=scan_id, source=source)
        if is_new:
            new_count += 1

    progress["new"] = new_count
    store.update_scan(scan_id, status=status, progress=progress)

    untriaged = store.untriaged_places(scan_id=scan_id)
    _emit(
        {
            "ok": status != "failed",
            "scan_id": scan_id,
            "label": label,
            "source": source,
            "lat": lat,
            "lng": lng,
            "radius_m": radius_m,
            "status": status,
            "found": len(found_places),
            "new_leads": new_count,
            "pending_triage": len(untriaged),
            "progress": {k: v for k, v in progress.items() if k != "queue"},
            "attribution": "© OpenStreetMap contributors (ODbL)" if source == "osm" else "Google Places API",
        }
    )
    return 0 if status != "failed" else 1


def cmd_triage_batch(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    places = store.untriaged_places(scan_id=args.scan_id)
    batch = prepare_batch(places, batch_size=args.batch_size)
    profile = _load_profile(args.profile)
    _emit(
        {
            "ok": True,
            "scan_id": args.scan_id,
            "total_pending": len(places),
            "batch_count": len(batch),
            "fit_min": int(profile.get("fit_min", args.fit_min)),
            "allowed_offers": profile.get("offers", []),
            "items": batch,
            "note": (
                "Evaluate each item by business sector, name, and commercial fit ONLY "
                "(do not assume missing website from OSM tags). Return JSON {\"items\": [...]} "
                "and pass it to `triage-apply`."
            ),
        }
    )
    return 0


def cmd_triage_apply(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    if args.stdin:
        raw = sys.stdin.read()
    elif args.input:
        raw = Path(args.input).read_text(encoding="utf-8")
    else:
        _emit({"ok": False, "error": "Provide --input <verdicts.json> or --stdin."})
        return 2

    try:
        parsed_items = parse_verdicts_payload(raw)
    except (json.JSONDecodeError, ValueError) as err:
        _emit({"ok": False, "error": f"Invalid JSON verdicts: {err}"})
        return 2

    profile = _load_profile(args.profile)
    offers_list = profile.get("offers") or []
    allowed_offers = {str(o["id"] if isinstance(o, dict) else o) for o in offers_list} if offers_list else None
    default_offer = next(iter(allowed_offers), "custom") if allowed_offers else "custom"
    fit_min = int(profile.get("fit_min", args.fit_min))

    normalized = normalize_verdicts(
        parsed_items,
        allowed_offers=allowed_offers,
        fit_min=fit_min,
        default_offer=default_offer,
    )
    summary = store.apply_triage_verdicts(normalized, fit_min=fit_min)
    remaining = len(store.untriaged_places(scan_id=args.scan_id))
    _emit({"ok": True, **summary, "remaining_pending": remaining, "fit_min": fit_min})
    return 0


def cmd_enrich(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    if args.lead_id is not None:
        lead = store.get_lead(args.lead_id)
        targets = [lead] if lead else []
    else:
        targets = store.list_leads(
            scan_id=args.scan_id,
            fit_min=args.fit_min,
            unenriched_only=not args.force,
            limit=args.limit,
        )

    places_client = PlacesClient(lang=args.lang, region=args.region, on_call=store.record_sku_call)
    use_google = bool(args.google_details and places_client.configured)
    google_errors: list[str] = []
    results: list[dict[str, Any]] = []

    for lead in targets:
        place_updates: dict[str, Any] = {}
        google_id: str | None = (lead.get("dossier") or {}).get("google_id")
        website_verified = bool(lead.get("website_verified"))

        if use_google:
            try:
                if lead["place_id"].startswith("osm:"):
                    if google_id is None and lead["name"] and lead["lat"] is not None:
                        google_id = places_client.find_id(lead["name"], lead["address"], lead["lat"], lead["lng"]) or ""
                    if google_id:
                        details = places_client.details(google_id)
                        place_updates = {k: v for k, v in details.items() if k != "id"}
                        website_verified = True
                else:
                    details = places_client.details(lead["place_id"])
                    place_updates = {k: v for k, v in details.items() if k != "id"}
                    website_verified = True
            except PlacesError as err:
                google_errors.append(str(err))
                use_google = False  # Stop burning quota/errors if Google rejects calls.

        website_url = place_updates.get("websiteUri") or lead.get("website") or ""
        site_audit = check_site(website_url)
        if args.pagespeed and site_audit.get("has_site") and not site_audit.get("social_only") and not site_audit.get("down"):
            speed = places_client.pagespeed_mobile(site_audit.get("final_url") or website_url)
            if speed is not None:
                site_audit["pagespeed"] = speed

        updated = store.save_enrichment(
            lead["id"],
            place_updates=place_updates or None,
            site_audit=site_audit,
            website_verified=website_verified or bool(site_audit.get("has_site")),
            google_id=google_id,
            trust_osm_no_site=args.trust_osm_no_site,
        )
        if updated:
            results.append(
                {
                    "id": updated["id"],
                    "name": updated["name"],
                    "fit": updated["fit"],
                    "score": updated["score"],
                    "signals": updated["signal_codes"],
                    "website": updated["website"],
                    "website_verified": updated["website_verified"],
                }
            )

    _emit(
        {
            "ok": True,
            "enriched": len(results),
            "google_details_used": bool(args.google_details and places_client.configured),
            "google_errors": google_errors,
            "leads": results,
            "google_sku_usage": store.sku_usage(),
        }
    )
    return 0


def cmd_verify_lead(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    lead = store.get_lead(args.lead_id)
    if not lead:
        _emit({"ok": False, "error": f"Lead #{args.lead_id} not found."})
        return 2

    place_updates: dict[str, Any] = {}
    if args.website:
        place_updates["websiteUri"] = args.website
    elif args.no_website:
        place_updates["websiteUri"] = ""
    if args.phone:
        place_updates["nationalPhoneNumber"] = args.phone
    if args.rating is not None:
        place_updates["rating"] = float(args.rating)
    if args.reviews is not None:
        place_updates["userRatingCount"] = int(args.reviews)
    if args.instagram:
        place_updates["osm"] = {"contact:instagram": args.instagram}

    target_url = place_updates.get("websiteUri", lead.get("website") or "")
    site_audit = check_site(target_url) if target_url else {"has_site": False}
    if args.pagespeed and site_audit.get("has_site") and not site_audit.get("social_only") and not site_audit.get("down"):
        client = PlacesClient()
        speed = client.pagespeed_mobile(site_audit.get("final_url") or target_url)
        if speed is not None:
            site_audit["pagespeed"] = speed

    updated = store.save_enrichment(
        args.lead_id,
        place_updates=place_updates or None,
        site_audit=site_audit,
        website_verified=bool(args.website or args.no_website or lead["website_verified"]),
    )
    _emit({"ok": True, "lead": updated})
    return 0


def cmd_route(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    statuses = tuple(s.strip() for s in args.statuses.split(",") if s.strip()) if args.statuses else DEFAULT_ROUTE_STATUSES
    leads = store.list_leads(statuses=statuses, fit_min=args.fit_min, min_score=args.min_score)
    candidates = [
        {
            "id": l["id"],
            "name": l["name"] or f"Lead #{l['id']}",
            "lat": l["lat"],
            "lng": l["lng"],
            "hours": l["opening_hours"],
            "window": visit_window(l["types"]),
        }
        for l in leads
        if l["business_status"] not in ("CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY")
    ]
    day = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else datetime.now().date()
    hour, minute = (int(p) for p in args.depart.split(":"))
    depart_dt = datetime(day.year, day.month, day.day, hour, minute)
    plan = plan_route(
        candidates,
        (args.lat, args.lng),
        depart_dt,
        mode=args.mode,
        end=args.end,
        max_stops=args.max_stops,
        visit_min=args.visit_min,
    )
    _emit({"ok": True, **plan})
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    leads = store.list_leads(
        scan_id=args.scan_id,
        status=args.status,
        sector=args.sector,
        fit_min=args.fit_min,
        min_score=args.min_score,
        include_discarded=args.include_discarded,
        limit=args.limit,
    )
    if args.format == "csv":
        content = store.export_csv(leads)
    elif args.format == "markdown":
        content = store.export_markdown(leads)
    else:
        content = json.dumps(
            {
                "count": len(leads),
                "attribution": "© OpenStreetMap contributors (ODbL) when sourced from OSM",
                "leads": leads,
            },
            ensure_ascii=False,
            indent=2,
        )

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        _emit({"ok": True, "format": args.format, "count": len(leads), "out": str(out_path.resolve())})
    else:
        print(content)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    _emit({"ok": True, **store.stats()})
    return 0


def cmd_set_status(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    try:
        updated = store.set_status(args.lead_id, args.status, note=args.note, followup_date=args.followup)
    except ValueError as err:
        _emit({"ok": False, "error": str(err)})
        return 2
    if not updated:
        _emit({"ok": False, "error": f"Lead #{args.lead_id} not found."})
        return 2
    _emit({"ok": True, "lead": updated})
    return 0


def cmd_purge_expired(args: argparse.Namespace) -> int:
    store = LeadStore(args.db)
    purged = store.purge_expired_cache(days=args.days)
    _emit({"ok": True, "purged_place_caches": purged, "ttl_days": args.days})
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="leads_hunter", description="Universal local B2B lead discovery & scoring CLI.")
    ap.add_argument("--db", default=DEFAULT_DB, help=f"Path to SQLite workspace DB (default: {DEFAULT_DB})")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("geocode", help="Geocode a city or region via free OpenStreetMap Nominatim")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=5)
    p.set_defaults(func=cmd_geocode)

    p = sub.add_parser("estimate", help="Estimate Google API calls before sweeping")
    p.add_argument("--radius", type=int, required=True)
    p.add_argument("--source", choices=("osm", "google"), default="osm")
    p.set_defaults(func=cmd_estimate)

    p = sub.add_parser("sweep", help="Sweep a geographic circle for local businesses")
    p.add_argument("--query", help="City/neighborhood name (auto-geocoded via Nominatim)")
    p.add_argument("--lat", type=float)
    p.add_argument("--lng", type=float)
    p.add_argument("--radius", type=int, default=2000, help="Radius in meters (default: 2000)")
    p.add_argument("--source", choices=("osm", "google"), default="osm")
    p.add_argument("--label", default="")
    p.add_argument("--include-chains", action="store_true", help="Keep OSM brand:wikidata major chains")
    p.add_argument("--lang", default="en")
    p.add_argument("--region", default="")
    p.add_argument("--resume", type=int, help="Resume an interrupted Google quadtree scan ID")
    p.add_argument("--max-calls", type=int, help="Cap Google Nearby Search calls for this run")
    p.set_defaults(func=cmd_sweep)

    p = sub.add_parser("triage-batch", help="Get the next priority-ordered batch for LLM qualification")
    p.add_argument("--scan-id", type=int)
    p.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    p.add_argument("--fit-min", type=int, default=DEFAULT_FIT_MIN)
    p.add_argument("--profile", help="Optional path to seller profile.json")
    p.set_defaults(func=cmd_triage_batch)

    p = sub.add_parser("triage-apply", help="Persist validated LLM triage verdicts")
    p.add_argument("--input", help="Path to JSON file containing {\"items\": [...]}")
    p.add_argument("--stdin", action="store_true", help="Read JSON verdicts from stdin")
    p.add_argument("--scan-id", type=int)
    p.add_argument("--fit-min", type=int, default=DEFAULT_FIT_MIN)
    p.add_argument("--profile", help="Optional path to seller profile.json")
    p.set_defaults(func=cmd_triage_apply)

    p = sub.add_parser("enrich", help="Audit websites, run optional Google Details / PageSpeed, and score")
    p.add_argument("--scan-id", type=int)
    p.add_argument("--lead-id", type=int)
    p.add_argument("--fit-min", type=int, default=DEFAULT_FIT_MIN)
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--force", action="store_true", help="Re-audit already enriched leads")
    p.add_argument("--google-details", action="store_true", help="Call Google Places IDs-only + Enterprise Details")
    p.add_argument("--pagespeed", action="store_true", help="Measure mobile PageSpeed Insights score")
    p.add_argument("--trust-osm-no-site", action="store_true", help="Treat missing OSM website tag as verified no_website")
    p.add_argument("--lang", default="en")
    p.add_argument("--region", default="")
    p.set_defaults(func=cmd_enrich)

    p = sub.add_parser("verify-lead", help="Record verified public facts for a lead and recompute score")
    p.add_argument("--lead-id", type=int, required=True)
    p.add_argument("--website", help="Verified business website URL")
    p.add_argument("--no-website", action="store_true", help="Explicitly confirm the business has no website")
    p.add_argument("--instagram", help="Verified public Instagram URL or @handle")
    p.add_argument("--phone", help="Verified public phone number")
    p.add_argument("--rating", type=float)
    p.add_argument("--reviews", type=int)
    p.add_argument("--pagespeed", action="store_true")
    p.set_defaults(func=cmd_verify_lead)

    p = sub.add_parser("route", help="Plan a time-windowed field-visit route")
    p.add_argument("--lat", type=float, required=True)
    p.add_argument("--lng", type=float, required=True)
    p.add_argument("--depart", default="09:30")
    p.add_argument("--end", default="19:30")
    p.add_argument("--date", help="YYYY-MM-DD (default: today)")
    p.add_argument("--mode", choices=("walk", "car"), default="walk")
    p.add_argument("--visit-min", type=int, default=20)
    p.add_argument("--max-stops", type=int, default=10)
    p.add_argument("--statuses", default="")
    p.add_argument("--fit-min", type=int)
    p.add_argument("--min-score", type=int)
    p.set_defaults(func=cmd_route)

    p = sub.add_parser("export", help="Export leads to JSON, CSV, or Markdown")
    p.add_argument("--format", choices=("json", "csv", "markdown"), default="markdown")
    p.add_argument("--scan-id", type=int)
    p.add_argument("--status")
    p.add_argument("--sector")
    p.add_argument("--fit-min", type=int)
    p.add_argument("--min-score", type=int)
    p.add_argument("--include-discarded", action="store_true")
    p.add_argument("--limit", type=int)
    p.add_argument("--out", help="Output file path (prints to stdout if omitted)")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("status", help="Show funnel totals, sectors, and monthly Google SKU usage")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("set-status", help="Update lead status, notes, or follow-up date")
    p.add_argument("--lead-id", type=int, required=True)
    p.add_argument("--status", required=True)
    p.add_argument("--note")
    p.add_argument("--followup", help="YYYY-MM-DD")
    p.set_defaults(func=cmd_set_status)

    p = sub.add_parser("purge-expired", help="Purge cached Places data older than N days (default 30)")
    p.add_argument("--days", type=int, default=30)
    p.set_defaults(func=cmd_purge_expired)

    return ap


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
