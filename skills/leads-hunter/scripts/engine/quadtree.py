"""Recursive quad-tile circle coverage for bounded Nearby Search APIs.

Google Places Nearby Search returns at most 20 places per request. To ensure
complete coverage in dense urban areas without wasting API calls in sparse zones:
1. Cover the target circle with an inscribed square grid of circles (radius TILE_M).
2. Skip grid cells that lie completely outside the target circle.
3. Whenever a tile returns MAX_RESULTS (20) places, split it into 4 quarter tiles
   centered at (+/- r/2, +/- r/2) with radius r / sqrt(2), down to MIN_TILE_M.
4. Persist remaining queue & counters whenever an upstream error/quota cap stops
   the sweep so it can resume later without repeating calls.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

TILE_M = 500.0
MIN_TILE_M = 60.0
MAX_RESULTS = 20
EARTH_M = 6_371_000.0
DENSE_FACTOR = 5  # Empirical average calls per initial 500m tile in dense city centers.


def offset_coords(lat: float, lng: float, north_m: float, east_m: float) -> tuple[float, float]:
    """Offset (lat, lng) by north_m and east_m meters on a spherical Earth."""
    dlat = math.degrees(north_m / EARTH_M)
    cos_lat = max(1e-6, math.cos(math.radians(lat)))
    dlng = math.degrees(east_m / (EARTH_M * cos_lat))
    return lat + dlat, lng + dlng


def distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Haversine distance in meters between two (lat, lng) pairs."""
    lat1, lng1 = math.radians(a[0]), math.radians(a[1])
    lat2, lng2 = math.radians(b[0]), math.radians(b[1])
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2.0 * EARTH_M * math.asin(min(1.0, math.sqrt(h)))


def initial_tiles(lat: float, lng: float, radius_m: float, tile_m: float = TILE_M) -> list[tuple[float, float, float]]:
    """Generate covering (lat, lng, radius_m) tiles for a target circle."""
    if radius_m <= tile_m:
        return [(lat, lng, float(radius_m))]
    step = tile_m * math.sqrt(2.0)  # Side of the square inscribed in a circle of radius tile_m.
    count = math.ceil(2.0 * radius_m / step)
    start = -step * (count - 1) / 2.0
    found: list[tuple[float, float, float]] = []
    for i in range(count):
        for j in range(count):
            north = start + i * step
            east = start + j * step
            near_n = max(abs(north) - step / 2.0, 0.0)
            near_e = max(abs(east) - step / 2.0, 0.0)
            if math.hypot(near_n, near_e) <= radius_m:
                t_lat, t_lng = offset_coords(lat, lng, north, east)
                found.append((t_lat, t_lng, float(tile_m)))
    return found


def split_tile(lat: float, lng: float, radius_m: float) -> list[tuple[float, float, float]]:
    """Split a saturated circle into four overlapping quarter-circles of radius r / sqrt(2)."""
    child_r = radius_m / math.sqrt(2.0)
    return [
        (*offset_coords(lat, lng, n * radius_m / 2.0, e * radius_m / 2.0), child_r)
        for n in (-1, 1)
        for e in (-1, 1)
    ]


def estimate_calls(radius_m: float, tile_m: float = TILE_M) -> int:
    """Estimate Nearby Search calls expected for a dense urban circle of radius_m."""
    return len(initial_tiles(0.0, 0.0, radius_m, tile_m=tile_m)) * DENSE_FACTOR


def sweep_circle(
    lat: float,
    lng: float,
    radius_m: float,
    nearby_fn: Callable[[float, float, float], list[dict[str, Any]]],
    *,
    error_type: type[Exception] = RuntimeError,
    progress_fn: Callable[[dict[str, Any]], None] | None = None,
    queue: list[list[float]] | list[tuple[float, float, float]] | None = None,
    counters: dict[str, Any] | None = None,
    max_calls: int | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Recursively sweep a circle, returning ({place_id: place}, state)."""
    work: list[tuple[float, float, float]] = (
        [(float(t[0]), float(t[1]), float(t[2])) for t in queue]
        if queue is not None
        else initial_tiles(lat, lng, radius_m)
    )
    found: dict[str, dict[str, Any]] = {}
    state: dict[str, Any] = {
        "tiles": len(work),
        "calls": 0,
        "found": 0,
        "splits": 0,
    }
    if counters:
        for key in ("tiles", "calls", "found", "splits"):
            if key in counters:
                state[key] = int(counters[key])
    base_found = state["found"]
    state["queue"] = []

    calls_this_run = 0
    while work:
        if max_calls is not None and calls_this_run >= max_calls:
            state["stopped"] = f"Reached max_calls limit ({max_calls}); resume to continue."
            state["queue"] = [list(t) for t in work]
            state["left"] = len(work)
            if progress_fn:
                progress_fn(state)
            break

        t_lat, t_lng, t_radius = work[0]
        try:
            places = nearby_fn(t_lat, t_lng, t_radius)
        except error_type as err:
            state["stopped"] = str(err)
            state["queue"] = [list(t) for t in work]
            state["left"] = len(work)
            if progress_fn:
                progress_fn(state)
            break

        work.pop(0)
        calls_this_run += 1
        state["calls"] += 1

        for place in places:
            loc = place.get("location") or {}
            p_lat, p_lng = loc.get("latitude"), loc.get("longitude")
            if place.get("id") and p_lat is not None and p_lng is not None:
                if distance_m((lat, lng), (float(p_lat), float(p_lng))) <= radius_m:
                    found.setdefault(str(place["id"]), place)

        if len(places) >= MAX_RESULTS and (t_radius / math.sqrt(2.0)) >= MIN_TILE_M:
            children = split_tile(t_lat, t_lng, t_radius)
            work.extend(children)
            state["tiles"] += len(children)
            state["splits"] += 1

        state["found"] = base_found + len(found)
        if progress_fn:
            progress_fn(state)

    return found, state
