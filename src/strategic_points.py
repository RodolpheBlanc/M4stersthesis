from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import csv
import json
from collections import Counter
from typing import Any


@dataclass(frozen=True)
class Chokepoint:
    code: str
    name: str
    min_lon: float
    max_lon: float
    min_lat: float
    max_lat: float


DEFAULT_CHOKEPOINTS: tuple[Chokepoint, ...] = (
    Chokepoint("PANAMA", "Panama Canal", -80.2, -79.4, 8.7, 9.8),
    Chokepoint("SUEZ", "Suez Canal", 32.0, 32.8, 29.7, 31.4),
    Chokepoint("GIBRALTAR", "Strait of Gibraltar", -6.2, -4.8, 35.7, 36.3),
    Chokepoint("MALACCA", "Strait of Malacca", 98.5, 104.5, 0.7, 6.0),
    Chokepoint("BAB_EL_MANDEB", "Bab el-Mandeb", 42.0, 43.8, 12.0, 13.8),
    Chokepoint("HORMUZ", "Strait of Hormuz", 55.8, 57.6, 25.0, 27.0),
    Chokepoint("TURKISH_STRAITS", "Turkish Straits", 25.8, 29.5, 39.8, 41.4),
    Chokepoint("CAPE_GOOD_HOPE", "Cape of Good Hope", 17.6, 19.2, -35.3, -33.5),
    Chokepoint("TAIWAN_STRAIT", "Taiwan Strait", 117.0, 122.5, 21.0, 26.5),
)


def _is_point_in_bbox(lon: float, lat: float, cp: Chokepoint) -> bool:
    return cp.min_lon <= lon <= cp.max_lon and cp.min_lat <= lat <= cp.max_lat


def _orientation(px: float, py: float, qx: float, qy: float, rx: float, ry: float) -> float:
    return (qy - py) * (rx - qx) - (qx - px) * (ry - qy)


def _on_segment(px: float, py: float, qx: float, qy: float, rx: float, ry: float) -> bool:
    return (
        min(px, rx) <= qx <= max(px, rx)
        and min(py, ry) <= qy <= max(py, ry)
    )


def _segments_intersect(
    p1: tuple[float, float],
    p2: tuple[float, float],
    q1: tuple[float, float],
    q2: tuple[float, float],
) -> bool:
    p1x, p1y = p1
    p2x, p2y = p2
    q1x, q1y = q1
    q2x, q2y = q2

    o1 = _orientation(p1x, p1y, p2x, p2y, q1x, q1y)
    o2 = _orientation(p1x, p1y, p2x, p2y, q2x, q2y)
    o3 = _orientation(q1x, q1y, q2x, q2y, p1x, p1y)
    o4 = _orientation(q1x, q1y, q2x, q2y, p2x, p2y)

    if (o1 > 0 > o2 or o1 < 0 < o2) and (o3 > 0 > o4 or o3 < 0 < o4):
        return True

    if o1 == 0 and _on_segment(p1x, p1y, q1x, q1y, p2x, p2y):
        return True
    if o2 == 0 and _on_segment(p1x, p1y, q2x, q2y, p2x, p2y):
        return True
    if o3 == 0 and _on_segment(q1x, q1y, p1x, p1y, q2x, q2y):
        return True
    if o4 == 0 and _on_segment(q1x, q1y, p2x, p2y, q2x, q2y):
        return True
    return False


def _segment_intersects_bbox(
    start: tuple[float, float],
    end: tuple[float, float],
    cp: Chokepoint,
) -> bool:
    s_lon, s_lat = start
    e_lon, e_lat = end
    if _is_point_in_bbox(s_lon, s_lat, cp) or _is_point_in_bbox(e_lon, e_lat, cp):
        return True

    if (
        max(s_lon, e_lon) < cp.min_lon
        or min(s_lon, e_lon) > cp.max_lon
        or max(s_lat, e_lat) < cp.min_lat
        or min(s_lat, e_lat) > cp.max_lat
    ):
        return False

    top_left = (cp.min_lon, cp.max_lat)
    top_right = (cp.max_lon, cp.max_lat)
    bottom_left = (cp.min_lon, cp.min_lat)
    bottom_right = (cp.max_lon, cp.min_lat)
    bbox_edges = (
        (top_left, top_right),
        (top_right, bottom_right),
        (bottom_right, bottom_left),
        (bottom_left, top_left),
    )
    for edge_start, edge_end in bbox_edges:
        if _segments_intersect(start, end, edge_start, edge_end):
            return True
    return False


def _extract_linestring_points(geometry: dict[str, Any]) -> list[tuple[float, float]]:
    geometry_type = geometry.get("type")
    coords = geometry.get("coordinates", [])
    if geometry_type == "LineString":
        return [(float(c[0]), float(c[1])) for c in coords if len(c) >= 2]
    if geometry_type == "MultiLineString":
        points: list[tuple[float, float]] = []
        for line in coords:
            points.extend((float(c[0]), float(c[1])) for c in line if len(c) >= 2)
        return points
    return []


def detect_chokepoints_crossed(
    geometry: dict[str, Any],
    chokepoints: tuple[Chokepoint, ...] = DEFAULT_CHOKEPOINTS,
) -> list[Chokepoint]:
    points = _extract_linestring_points(geometry)
    if len(points) < 2:
        return []
    found_codes: set[str] = set()
    found: list[Chokepoint] = []
    for cp in chokepoints:
        for i in range(len(points) - 1):
            if _segment_intersects_bbox(points[i], points[i + 1], cp):
                if cp.code not in found_codes:
                    found.append(cp)
                    found_codes.add(cp.code)
                break
    return found


def export_strategic_points_crossed(
    routes_geojson_path: Path,
    routes_csv_path: Path,
    output_path: Path,
    summary_path: Path,
    chokepoints: tuple[Chokepoint, ...] = DEFAULT_CHOKEPOINTS,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    payload = json.loads(routes_geojson_path.read_text(encoding="utf-8"))
    features = payload.get("features", [])

    with routes_csv_path.open(encoding="utf-8") as handle:
        route_rows = list(csv.DictReader(handle))
    routes_by_iso3 = {row["iso3"]: row for row in route_rows if row.get("iso3")}

    output_rows: list[dict[str, str]] = []
    counter: Counter[str] = Counter()
    for feature in features:
        props = feature.get("properties", {})
        iso3 = str(props.get("iso3", "")).strip()
        if not iso3:
            continue
        route_row = routes_by_iso3.get(iso3)
        if not route_row:
            continue

        crossed_points = detect_chokepoints_crossed(feature.get("geometry", {}), chokepoints=chokepoints)
        for cp in crossed_points:
            output_rows.append(
                {
                    "iso3": iso3,
                    "country_name": route_row.get("country_name", ""),
                    "origin_port_name": route_row.get("origin_port_name", ""),
                    "us_port_name": route_row.get("us_port_name", ""),
                    "strategic_point_code": cp.code,
                    "strategic_point_name": cp.name,
                    "crossed": "true",
                    "distance_km": route_row.get("distance_km", ""),
                }
            )
            counter[cp.code] += 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        fieldnames = [
            "iso3",
            "country_name",
            "origin_port_name",
            "us_port_name",
            "strategic_point_code",
            "strategic_point_name",
            "crossed",
            "distance_km",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(output_rows)

    summary_rows = [
        {"strategic_point_code": cp.code, "strategic_point_name": cp.name, "crossings_count": str(counter.get(cp.code, 0))}
        for cp in chokepoints
    ]
    with summary_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["strategic_point_code", "strategic_point_name", "crossings_count"],
        )
        writer.writeheader()
        writer.writerows(summary_rows)

    return output_rows, summary_rows
