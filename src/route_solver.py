from __future__ import annotations

from pathlib import Path
from collections import defaultdict
import csv
import json
from typing import Any

import searoute as sr

def _compute_real_searoute(
    origin_lon: float,
    origin_lat: float,
    destination_lon: float,
    destination_lat: float,
) -> dict[str, Any]:
    route = sr.searoute(
        origin=[origin_lon, origin_lat],
        destination=[destination_lon, destination_lat],
        units="km",
        append_orig_dest=True,
    )
    return {
        "distance_km": float(route["properties"]["length"]),
        "geometry": route["geometry"],
    }


def compute_shortest_routes_to_usa(
    countries_path: Path,
    country_ports_path: Path,
    us_ports_path: Path,
    output_csv_path: Path,
    output_geojson_path: Path,
) -> tuple[list[dict[str, str]], dict[str, object]]:
    with countries_path.open(encoding="utf-8") as handle:
        countries = list(csv.DictReader(handle))
    with country_ports_path.open(encoding="utf-8") as handle:
        country_ports = list(csv.DictReader(handle))
    with us_ports_path.open(encoding="utf-8") as handle:
        us_ports = list(csv.DictReader(handle))

    by_country: dict[str, list[dict[str, str]]] = defaultdict(list)
    for port in country_ports:
        by_country[port["iso3"]].append(port)

    results: list[dict[str, str]] = []
    features: list[dict[str, object]] = []

    for country in countries:
        iso3 = country["iso3"]
        country_name = country["country_name"]
        candidates = [p for p in by_country.get(iso3, []) if p["no_sea_access"] == "false"]
        if not candidates:
            results.append(
                {
                    "iso3": iso3,
                    "country_name": country_name,
                    "origin_port_name": "",
                    "origin_port_code": "",
                    "origin_lat": "",
                    "origin_lon": "",
                    "us_port_name": "",
                    "us_port_code": "",
                    "us_lat": "",
                    "us_lon": "",
                    "distance_km": "",
                    "status": "no_sea_access_or_no_port",
                }
            )
            continue

        best_result: dict[str, str] | None = None
        best_geometry: dict[str, Any] | None = None

        for origin in candidates:
            origin_lat = float(origin["lat"])
            origin_lon = float(origin["lon"])
            for us_port in us_ports:
                us_lat = float(us_port["lat"])
                us_lon = float(us_port["lon"])
                try:
                    route_data = _compute_real_searoute(
                        origin_lon=origin_lon,
                        origin_lat=origin_lat,
                        destination_lon=us_lon,
                        destination_lat=us_lat,
                    )
                except Exception:
                    continue
                distance_km = route_data["distance_km"]

                if best_result is None or distance_km < float(best_result["distance_km"]):
                    best_result = {
                        "iso3": iso3,
                        "country_name": country_name,
                        "origin_port_name": origin["port_name"],
                        "origin_port_code": origin["port_code"],
                        "origin_lat": f"{origin_lat:.6f}",
                        "origin_lon": f"{origin_lon:.6f}",
                        "us_port_name": us_port["port_name"],
                        "us_port_code": us_port["port_code"],
                        "us_lat": f"{us_lat:.6f}",
                        "us_lon": f"{us_lon:.6f}",
                        "distance_km": f"{distance_km:.2f}",
                        "status": "ok",
                    }
                    best_geometry = route_data["geometry"]

        if best_result is None:
            results.append(
                {
                    "iso3": iso3,
                    "country_name": country_name,
                    "origin_port_name": "",
                    "origin_port_code": "",
                    "origin_lat": "",
                    "origin_lon": "",
                    "us_port_name": "",
                    "us_port_code": "",
                    "us_lat": "",
                    "us_lon": "",
                    "distance_km": "",
                    "status": "route_not_found",
                }
            )
            continue

        results.append(best_result)
        if best_geometry is None:
            continue
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "iso3": best_result["iso3"],
                    "country_name": best_result["country_name"],
                    "origin_port_name": best_result["origin_port_name"],
                    "us_port_name": best_result["us_port_name"],
                    "distance_km": float(best_result["distance_km"]),
                },
                "geometry": best_geometry,
            }
        )

    output_csv_path.parent.mkdir(parents=True, exist_ok=True)
    with output_csv_path.open("w", encoding="utf-8", newline="") as handle:
        fieldnames = [
            "iso3",
            "country_name",
            "origin_port_name",
            "origin_port_code",
            "origin_lat",
            "origin_lon",
            "us_port_name",
            "us_port_code",
            "us_lat",
            "us_lon",
            "distance_km",
            "status",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    feature_collection: dict[str, object] = {"type": "FeatureCollection", "features": features}
    output_geojson_path.parent.mkdir(parents=True, exist_ok=True)
    output_geojson_path.write_text(json.dumps(feature_collection), encoding="utf-8")
    return results, feature_collection
