"""Greedy time-windowed field-visit route planner for local prospecting.

Simulates the real clock starting from `(start_lat, start_lng)` at `depart`:
- Evaluates walking (4.5 km/h) or driving (22 km/h + 5 min parking) travel times
  using Haversine distance * 1.3 street detour factor.
- Respects structured Google `regularOpeningHours.periods` (including overnight
  cross-midnight shifts).
- Respects hospitality quiet-afternoon visit windows (e.g., 16:30-19:30 for
  restaurants/cafes/bars) so field visits avoid peak lunch/dinner rushes.
- Always picks the next reachable stop with the earliest valid arrival time
  (breaking ties by shortest distance) up to MAX_STOPS (10, matching Google
  Maps multi-waypoint URL limits).
"""

from __future__ import annotations

import math
from datetime import datetime, time, timedelta
from typing import Any
from urllib.parse import quote

SPEED_KMH: dict[str, float] = {"walk": 4.5, "car": 22.0}
PARKING_MINUTES: dict[str, int] = {"walk": 0, "car": 5}
DETOUR_FACTOR = 1.3
DEFAULT_VISIT_MINUTES = 20
MAX_STOPS = 10
STEP_MINUTES = 15
WEEK_MINUTES = 7 * 24 * 60


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 6371.0 * 2.0 * math.asin(min(1.0, math.sqrt(h)))


def is_open_at(hours: dict[str, Any] | None, when: datetime) -> bool | None:
    """Check Google `regularOpeningHours` at local `when`; returns None if periods are unknown."""
    periods = (hours or {}).get("periods")
    if not periods:
        return None
    # Google day index: 0 = Sunday, 1 = Monday ... 6 = Saturday.
    minute = ((when.weekday() + 1) % 7) * 1440 + when.hour * 60 + when.minute
    for period in periods:
        start = period.get("open") or {}
        end = period.get("close")
        if end is None:
            return True  # Open 24 hours
        begin = int(start.get("day", 0)) * 1440 + int(start.get("hour", 0)) * 60 + int(start.get("minute", 0))
        until = int(end.get("day", 0)) * 1440 + int(end.get("hour", 0)) * 60 + int(end.get("minute", 0))
        if until <= begin:
            until += WEEK_MINUTES
        if begin <= minute < until or begin <= minute + WEEK_MINUTES < until:
            return True
    return False


def _parse_clock(value: str) -> time:
    hour_s, min_s = value.strip().split(":")
    return time(int(hour_s), int(min_s))


def _fits_window(stop: dict[str, Any], when: datetime, visit_min: int) -> bool:
    window = stop.get("window")
    if window:
        begin = datetime.combine(when.date(), _parse_clock(window[0]), tzinfo=when.tzinfo)
        finish = datetime.combine(when.date(), _parse_clock(window[1]), tzinfo=when.tzinfo)
        if not (begin <= when and when + timedelta(minutes=visit_min) <= finish):
            return False
    return (
        is_open_at(stop.get("hours"), when) is not False
        and is_open_at(stop.get("hours"), when + timedelta(minutes=max(1, visit_min - 1))) is not False
    )


def _first_valid_arrival(
    stop: dict[str, Any],
    arrive: datetime,
    limit: datetime,
    visit_min: int,
) -> datetime | None:
    when = arrive
    if stop.get("window"):
        win_start = datetime.combine(arrive.date(), _parse_clock(stop["window"][0]), tzinfo=arrive.tzinfo)
        when = max(arrive, win_start)
    while when + timedelta(minutes=visit_min) <= limit:
        if _fits_window(stop, when, visit_min):
            return when
        when += timedelta(minutes=STEP_MINUTES)
    return None


def build_maps_url(start: tuple[float, float], stops: list[dict[str, Any]], mode: str) -> str:
    """Build a mobile-friendly Google Maps multi-waypoint directions URL."""
    if not stops:
        return ""
    points = [f"{s['lat']},{s['lng']}" for s in stops]
    travel = "driving" if mode == "car" else "walking"
    url = (
        f"https://www.google.com/maps/dir/?api=1"
        f"&origin={start[0]},{start[1]}"
        f"&destination={points[-1]}"
        f"&travelmode={travel}"
    )
    if len(points) > 1:
        url += "&waypoints=" + quote("|".join(points[:-1]), safe=",")
    return url


def plan_route(
    candidates: list[dict[str, Any]],
    start: tuple[float, float],
    depart: datetime,
    *,
    mode: str = "walk",
    end: str = "19:30",
    max_stops: int = MAX_STOPS,
    visit_min: int = DEFAULT_VISIT_MINUTES,
) -> dict[str, Any]:
    """Order candidate visits chronologically into a feasible daily route."""
    mode = mode if mode in SPEED_KMH else "walk"
    limit = datetime.combine(depart.date(), _parse_clock(end), tzinfo=depart.tzinfo)
    remaining = [c for c in candidates if c.get("lat") is not None and c.get("lng") is not None]
    position = start
    clock = depart
    stops: list[dict[str, Any]] = []

    while remaining and len(stops) < max_stops:
        best: dict[str, Any] | None = None
        for lead in remaining:
            km = distance_km(position, (float(lead["lat"]), float(lead["lng"]))) * DETOUR_FACTOR
            travel_min = (km / SPEED_KMH[mode]) * 60.0 + PARKING_MINUTES[mode]
            arrive = clock + timedelta(minutes=travel_min)
            when = _first_valid_arrival(lead, arrive, limit, visit_min)
            if when is not None and (best is None or (when, km) < (best["when"], best["km"])):
                best = {"lead": lead, "when": when, "km": km, "travel": travel_min, "arrive": arrive}
        if best is None:
            break
        lead = best["lead"]
        when = best["when"]
        stops.append(
            {
                "id": lead["id"],
                "name": lead["name"],
                "lat": float(lead["lat"]),
                "lng": float(lead["lng"]),
                "arrive": when.strftime("%H:%M"),
                "km": round(best["km"], 2),
                "travel_minutes": round(best["travel"]),
                "wait_minutes": round((when - best["arrive"]).total_seconds() / 60.0),
                "hours_known": is_open_at(lead.get("hours"), when) is not None,
            }
        )
        remaining.remove(lead)
        position = (float(lead["lat"]), float(lead["lng"]))
        clock = when + timedelta(minutes=visit_min)

    chosen_ids = {s["id"] for s in stops}
    skipped = []
    for lead in candidates:
        if lead["id"] in chosen_ids:
            continue
        if lead.get("lat") is None or lead.get("lng") is None:
            reason = "missing coordinates (refresh place cache)"
        elif len(stops) >= max_stops:
            reason = f"deferred to another day (max {max_stops} stops reached)"
        elif lead.get("window"):
            reason = f"closed or outside quiet window {lead['window'][0]}-{lead['window'][1]} before {end}"
        else:
            reason = f"closed during route window before {end}"
        skipped.append({"id": lead["id"], "name": lead.get("name", ""), "reason": reason})

    return {
        "start": {"lat": start[0], "lng": start[1]},
        "depart": depart.strftime("%H:%M"),
        "end": end,
        "mode": mode,
        "stops": stops,
        "skipped": skipped,
        "finish": clock.strftime("%H:%M") if stops else None,
        "maps_url": build_maps_url(start, stops, mode),
    }
