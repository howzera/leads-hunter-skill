"""Local SQLite store for Leads Hunter sweeps, triage, enrichment, and exports.

Compliance rules enforced at the storage layer:
- Only `place_id` and user-owned records (status, notes, triage, website audit,
  deterministic score, sector studies) persist indefinitely.
- Cached Google Places fields (`place_cache`) carry a `cached_at` timestamp and
  are automatically purged after `CACHE_DAYS = 30` (maximum allowed window).
- Monthly Google Places SKU counters track free-tier consumption transparently.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .places import FREE_MONTHLY_QUOTAS
from .scoring import describe_signals, score_lead

CACHE_DAYS = 30
VALID_STATUSES: tuple[str, ...] = (
    "new",
    "qualified",
    "proposal_ready",
    "contacted",
    "negotiating",
    "won",
    "lost",
)
OPEN_STATUSES: tuple[str, ...] = ("new", "qualified", "proposal_ready", "contacted", "negotiating")
DEFAULT_ROUTE_STATUSES: tuple[str, ...] = ("qualified", "proposal_ready", "negotiating")
PENDING_SECTOR = "pending"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'osm',
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    radius_m INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    progress_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL DEFAULT 'osm',
    scan_id INTEGER,
    sector TEXT NOT NULL DEFAULT 'pending',
    sector_label TEXT NOT NULL DEFAULT '',
    fit INTEGER,
    fit_reason TEXT NOT NULL DEFAULT '',
    recommended_offer TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',
    score INTEGER,
    signals_json TEXT NOT NULL DEFAULT '[]',
    website_verified INTEGER NOT NULL DEFAULT 0,
    place_cache_json TEXT NOT NULL DEFAULT '{}',
    site_audit_json TEXT NOT NULL DEFAULT '{}',
    dossier_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT NOT NULL DEFAULT '',
    followup_date TEXT,
    cached_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (scan_id) REFERENCES scans(id)
);

CREATE TABLE IF NOT EXISTS sector_studies (
    slug TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    study_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_leads_scan_fit ON leads(scan_id, fit);
CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(status);
CREATE INDEX IF NOT EXISTS idx_leads_sector ON leads(sector);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cache_cutoff(days: int = CACHE_DAYS) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


class LeadStore:
    """Self-contained SQLite repository for a local Leads Hunter workspace."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # ---- Settings & Monthly SKU Quota Tracking ----

    def get_setting(self, key: str, default: str = "") -> str:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def _usage_key(self) -> str:
        return f"places_usage_{datetime.now(timezone.utc):%Y-%m}"

    def record_sku_call(self, sku: str) -> None:
        used = json.loads(self.get_setting(self._usage_key(), "{}") or "{}")
        used[sku] = int(used.get(sku, 0)) + 1
        self.set_setting(self._usage_key(), json.dumps(used))

    def sku_usage(self) -> dict[str, dict[str, int]]:
        used = json.loads(self.get_setting(self._usage_key(), "{}") or "{}")
        return {
            sku: {"used": int(used.get(sku, 0)), "free_monthly": free}
            for sku, free in FREE_MONTHLY_QUOTAS.items()
        }

    # ---- Scans ----

    def create_scan(self, *, label: str, source: str, lat: float, lng: float, radius_m: int) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO scans (label, source, lat, lng, radius_m, status, progress_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'running', '{}', ?)",
                (label.strip()[:120], source, float(lat), float(lng), int(radius_m), utc_now()),
            )
            return int(cur.lastrowid)

    def update_scan(self, scan_id: int, *, status: str | None = None, progress: dict[str, Any] | None = None) -> None:
        with self.connect() as conn:
            if status and progress is not None:
                finished = utc_now() if status in ("done", "partial", "failed") else None
                conn.execute(
                    "UPDATE scans SET status = ?, progress_json = ?, finished_at = COALESCE(?, finished_at) WHERE id = ?",
                    (status, json.dumps(progress, ensure_ascii=False), finished, scan_id),
                )
            elif progress is not None:
                conn.execute(
                    "UPDATE scans SET progress_json = ? WHERE id = ?",
                    (json.dumps(progress, ensure_ascii=False), scan_id),
                )
            elif status:
                finished = utc_now() if status in ("done", "partial", "failed") else None
                conn.execute(
                    "UPDATE scans SET status = ?, finished_at = COALESCE(?, finished_at) WHERE id = ?",
                    (status, finished, scan_id),
                )

    def get_scan(self, scan_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "label": row["label"],
            "source": row["source"],
            "lat": row["lat"],
            "lng": row["lng"],
            "radius_m": row["radius_m"],
            "status": row["status"],
            "progress": json.loads(row["progress_json"] or "{}"),
            "created_at": row["created_at"],
            "finished_at": row["finished_at"],
        }

    # ---- Leads Upsert, Triage, Enrichment & Scoring ----

    def upsert_place(
        self,
        place: dict[str, Any],
        *,
        scan_id: int | None = None,
        source: str | None = None,
        website_verified: bool | None = None,
    ) -> tuple[int, bool]:
        """Insert or refresh a place. Returns (lead_id, is_new)."""
        now = utc_now()
        place_id = str(place["id"])
        inferred_source = source or ("osm" if place_id.startswith("osm:") else "google")
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id, place_cache_json, website_verified FROM leads WHERE place_id = ?",
                (place_id,),
            ).fetchone()
            if row:
                merged = json.loads(row["place_cache_json"] or "{}") | place
                verified = int(row["website_verified"])
                if website_verified is True:
                    verified = 1
                conn.execute(
                    "UPDATE leads SET place_cache_json = ?, cached_at = ?, scan_id = COALESCE(scan_id, ?), "
                    "website_verified = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(merged, ensure_ascii=False), now, scan_id, verified, now, row["id"]),
                )
                return int(row["id"]), False

            verified_int = 1 if (website_verified is True or inferred_source == "google" and "websiteUri" in place) else 0
            cur = conn.execute(
                "INSERT INTO leads (place_id, source, scan_id, sector, place_cache_json, website_verified, "
                "cached_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    place_id,
                    inferred_source,
                    scan_id,
                    PENDING_SECTOR,
                    json.dumps(place, ensure_ascii=False),
                    verified_int,
                    now,
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid), True

    def known_triaged_place_ids(self) -> set[str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT place_id FROM leads WHERE fit IS NOT NULL").fetchall()
        return {str(r["place_id"]) for r in rows}

    def untriaged_places(self, *, scan_id: int | None = None) -> list[dict[str, Any]]:
        cutoff = cache_cutoff()
        sql = "SELECT place_id, place_cache_json FROM leads WHERE fit IS NULL AND cached_at >= ?"
        args: list[Any] = [cutoff]
        if scan_id is not None:
            sql += " AND scan_id = ?"
            args.append(scan_id)
        with self.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [json.loads(r["place_cache_json"] or "{}") | {"id": r["place_id"]} for r in rows]

    def apply_triage_verdicts(self, verdicts: list[dict[str, Any]], *, fit_min: int = 60) -> dict[str, Any]:
        now = utc_now()
        updated = 0
        kept_ids: list[int] = []
        with self.connect() as conn:
            for item in verdicts:
                fit = int(item["fit"]) if item["keep"] else 0
                is_kept = 1 if (item["keep"] and fit >= fit_min) else 0
                cur = conn.execute(
                    "UPDATE leads SET sector = ?, sector_label = ?, fit = ?, fit_reason = ?, "
                    "recommended_offer = ?, status = CASE WHEN ? = 1 AND status = 'new' THEN 'qualified' ELSE status END, "
                    "updated_at = ? WHERE place_id = ?",
                    (
                        item["sector"],
                        item["sector_label"],
                        fit,
                        item["reason"],
                        item["offer"],
                        is_kept,
                        now,
                        item["id"],
                    ),
                )
                if cur.rowcount:
                    updated += 1
                    if is_kept:
                        r = conn.execute("SELECT id FROM leads WHERE place_id = ?", (item["id"],)).fetchone()
                        if r:
                            kept_ids.append(int(r["id"]))
        return {"updated": updated, "kept": len(kept_ids), "kept_lead_ids": kept_ids}

    def save_enrichment(
        self,
        lead_id: int,
        *,
        place_updates: dict[str, Any] | None = None,
        site_audit: dict[str, Any] | None = None,
        website_verified: bool | None = None,
        google_id: str | None = None,
        trust_osm_no_site: bool = False,
    ) -> dict[str, Any] | None:
        now = utc_now()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
            if not row:
                return None
            place = json.loads(row["place_cache_json"] or "{}")
            if place_updates:
                merged_osm = (place.get("osm") or {}) | (place_updates.get("osm") or {})
                place = place | place_updates
                if merged_osm:
                    place["osm"] = merged_osm
            site = json.loads(row["site_audit_json"] or "{}")
            if site_audit is not None:
                site = site_audit
            dossier = json.loads(row["dossier_json"] or "{}")
            if google_id is not None:
                dossier["google_id"] = google_id
            dossier["enriched_at"] = now

            verified = bool(row["website_verified"])
            if website_verified is True:
                verified = True
            elif website_verified is False:
                verified = False

            eff_verified = verified or trust_osm_no_site or bool(site.get("has_site"))
            score_val, codes = score_lead(place, site, website_verified=eff_verified)

            conn.execute(
                "UPDATE leads SET place_cache_json = ?, site_audit_json = ?, dossier_json = ?, "
                "website_verified = ?, score = ?, signals_json = ?, cached_at = COALESCE(cached_at, ?), "
                "updated_at = ? WHERE id = ?",
                (
                    json.dumps(place, ensure_ascii=False),
                    json.dumps(site, ensure_ascii=False),
                    json.dumps(dossier, ensure_ascii=False),
                    1 if verified else 0,
                    score_val,
                    json.dumps(codes),
                    now,
                    now,
                    lead_id,
                ),
            )
        return self.get_lead(lead_id)

    def purge_expired_cache(self, days: int = CACHE_DAYS) -> int:
        """Drop cached Places fields older than CACHE_DAYS while keeping place_id & user-owned data."""
        cutoff = cache_cutoff(days)
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE leads SET place_cache_json = '{}', cached_at = NULL "
                "WHERE cached_at IS NOT NULL AND cached_at < ?",
                (cutoff,),
            )
            return int(cur.rowcount)

    # ---- Queries & Exports ----

    def _hydrate(self, row: sqlite3.Row) -> dict[str, Any]:
        cutoff = cache_cutoff()
        fresh = bool(row["cached_at"]) and row["cached_at"] >= cutoff
        place = json.loads(row["place_cache_json"] or "{}") if fresh else {}
        site = json.loads(row["site_audit_json"] or "{}")
        dossier = json.loads(row["dossier_json"] or "{}")
        codes = json.loads(row["signals_json"] or "[]")
        loc = place.get("location") or {}
        hours = place.get("regularOpeningHours") or {}
        return {
            "id": row["id"],
            "place_id": row["place_id"],
            "source": row["source"],
            "scan_id": row["scan_id"],
            "name": (place.get("displayName") or {}).get("text") or "",
            "sector": row["sector"],
            "sector_label": row["sector_label"] or row["sector"],
            "fit": row["fit"],
            "fit_reason": row["fit_reason"],
            "recommended_offer": row["recommended_offer"],
            "status": row["status"],
            "score": row["score"],
            "signals": describe_signals(codes),
            "signal_codes": codes,
            "website_verified": bool(row["website_verified"]),
            "address": place.get("formattedAddress") or "",
            "lat": loc.get("latitude"),
            "lng": loc.get("longitude"),
            "types": place.get("types") or [],
            "maps_url": place.get("googleMapsUri") or "",
            "website": place.get("websiteUri") or "",
            "phone": place.get("nationalPhoneNumber") or "",
            "rating": place.get("rating"),
            "reviews": place.get("userRatingCount"),
            "reservable": place.get("reservable"),
            "business_status": place.get("businessStatus") or "",
            "opening_hours": hours,
            "instagram": (
                ((site.get("found") or {}).get("social") or {}).get("instagram")
                or (site.get("social_url") if site.get("social_only") and "instagram.com" in (site.get("social_url") or "").lower() else "")
                or (place.get("osm") or {}).get("contact:instagram")
                or (place.get("osm") or {}).get("instagram")
                or ""
            ),
            "site_audit": site,
            "dossier": dossier,
            "notes": row["notes"],
            "followup_date": row["followup_date"],
            "cache_expired": not fresh,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_lead(self, lead_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return self._hydrate(row) if row else None

    def list_leads(
        self,
        *,
        scan_id: int | None = None,
        status: str | None = None,
        statuses: tuple[str, ...] | None = None,
        sector: str | None = None,
        fit_min: int | None = None,
        min_score: int | None = None,
        unenriched_only: bool = False,
        include_discarded: bool = False,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        self.purge_expired_cache()
        clauses = ["1 = 1"]
        args: list[Any] = []
        if scan_id is not None:
            clauses.append("scan_id = ?")
            args.append(scan_id)
        if status:
            clauses.append("status = ?")
            args.append(status)
        elif statuses:
            placeholders = ", ".join("?" * len(statuses))
            clauses.append(f"status IN ({placeholders})")
            args.extend(statuses)
        if sector:
            clauses.append("sector = ?")
            args.append(sector)
        if fit_min is not None:
            clauses.append("fit >= ?")
            args.append(fit_min)
        if min_score is not None:
            clauses.append("score >= ?")
            args.append(min_score)
        if unenriched_only:
            clauses.append("site_audit_json = '{}'")
        if not include_discarded:
            clauses.append("(fit IS NULL OR fit > 0)")

        sql = (
            f"SELECT * FROM leads WHERE {' AND '.join(clauses)} "
            "ORDER BY fit IS NULL, fit DESC, score IS NULL, score DESC, id ASC"
        )
        if limit is not None:
            sql += " LIMIT ?"
            args.append(int(limit))
        with self.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [self._hydrate(r) for r in rows]

    def set_status(self, lead_id: int, status: str, *, note: str | None = None, followup_date: str | None = None) -> dict[str, Any] | None:
        if status not in VALID_STATUSES:
            raise ValueError(f"Invalid status '{status}'. Allowed: {', '.join(VALID_STATUSES)}")
        now = utc_now()
        with self.connect() as conn:
            row = conn.execute("SELECT notes FROM leads WHERE id = ?", (lead_id,)).fetchone()
            if not row:
                return None
            new_notes = row["notes"]
            if note:
                new_notes = (new_notes + "\n" + note.strip()).strip() if new_notes else note.strip()
            conn.execute(
                "UPDATE leads SET status = ?, notes = ?, followup_date = COALESCE(?, followup_date), updated_at = ? WHERE id = ?",
                (status, new_notes[:4000], followup_date, now, lead_id),
            )
        return self.get_lead(lead_id)

    def stats(self) -> dict[str, Any]:
        self.purge_expired_cache()
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
            pending = conn.execute("SELECT COUNT(*) FROM leads WHERE fit IS NULL").fetchone()[0]
            discarded = conn.execute("SELECT COUNT(*) FROM leads WHERE fit = 0").fetchone()[0]
            qualified = conn.execute("SELECT COUNT(*) FROM leads WHERE fit > 0").fetchone()[0]
            enriched = conn.execute("SELECT COUNT(*) FROM leads WHERE site_audit_json != '{}'").fetchone()[0]
            by_status = {
                r["status"]: r["n"]
                for r in conn.execute("SELECT status, COUNT(*) AS n FROM leads WHERE fit IS NULL OR fit > 0 GROUP BY status")
            }
            sectors = [
                {"sector": r["sector"], "label": r["label"] or r["sector"], "count": r["n"]}
                for r in conn.execute(
                    "SELECT sector, MAX(sector_label) AS label, COUNT(*) AS n "
                    "FROM leads WHERE fit > 0 GROUP BY sector ORDER BY n DESC LIMIT 25"
                )
            ]
            scans = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, label, source, lat, lng, radius_m, status, created_at, finished_at "
                    "FROM scans ORDER BY id DESC LIMIT 10"
                )
            ]
        return {
            "totals": {
                "all": total,
                "pending_triage": pending,
                "qualified": qualified,
                "discarded": discarded,
                "enriched": enriched,
            },
            "by_status": {s: by_status.get(s, 0) for s in VALID_STATUSES},
            "top_sectors": sectors,
            "recent_scans": scans,
            "google_sku_usage": self.sku_usage(),
            "attribution": "Map data © OpenStreetMap contributors (ODbL) when sourced from Overpass/Nominatim.",
        }

    def export_csv(self, leads: list[dict[str, Any]]) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "place_id",
                "name",
                "sector",
                "fit",
                "score",
                "status",
                "recommended_offer",
                "signals",
                "website",
                "website_verified",
                "phone",
                "rating",
                "reviews",
                "platforms",
                "social_instagram",
                "whatsapp_link",
                "emails",
                "address",
                "maps_url",
                "fit_reason",
            ]
        )
        for lead in leads:
            found = (lead.get("site_audit") or {}).get("found") or {}
            platforms = ", ".join(f"{p['name']} ({p['kind']})" for p in found.get("platforms") or [])
            ig = lead.get("instagram") or ""
            writer.writerow(
                [
                    lead["id"],
                    lead["place_id"],
                    lead["name"],
                    lead["sector_label"],
                    lead["fit"] if lead["fit"] is not None else "",
                    lead["score"] if lead["score"] is not None else "",
                    lead["status"],
                    lead["recommended_offer"],
                    ", ".join(lead["signal_codes"]),
                    lead["website"],
                    "yes" if lead["website_verified"] else "no",
                    lead["phone"],
                    lead["rating"] if lead["rating"] is not None else "",
                    lead["reviews"] if lead["reviews"] is not None else "",
                    platforms,
                    ig,
                    "yes" if found.get("whatsapp") else "no",
                    ", ".join(found.get("emails") or []),
                    lead["address"],
                    lead["maps_url"],
                    lead["fit_reason"],
                ]
            )
        return buf.getvalue()

    def export_markdown(self, leads: list[dict[str, Any]]) -> str:
        lines = [
            "# Leads Hunter Report",
            "",
            f"- Generated: `{utc_now()}`",
            f"- Total leads listed: **{len(leads)}**",
            "- Map data attribution: `© OpenStreetMap contributors (ODbL)` (when sourced from OSM)",
            "",
            "| # | Business | Sector | Fit | Score | Signals | Website | Offer |",
            "|---:|---|---|---:|---:|---|---|---|",
        ]
        for lead in leads:
            name = (lead["name"] or f"Lead #{lead['id']}").replace("|", "/")
            sector = (lead["sector_label"] or "").replace("|", "/")
            fit = lead["fit"] if lead["fit"] is not None else "—"
            sc = lead["score"] if lead["score"] is not None else "—"
            sigs = ", ".join(lead["signal_codes"]) or "—"
            web = lead["website"] or ("*(unverified OSM)*" if not lead["website_verified"] else "*(none)*")
            offer = lead["recommended_offer"] or "—"
            lines.append(f"| {lead['id']} | {name} | {sector} | {fit} | {sc} | `{sigs}` | {web} | `{offer}` |")
        lines.append("")
        return "\n".join(lines)
