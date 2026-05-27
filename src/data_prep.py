from __future__ import annotations

from pathlib import Path
import csv
import json
from collections import defaultdict
from typing import Any

import requests


PORTS_GEOJSON_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
    "ne_10m_ports.geojson"
)
COUNTRIES_GEOJSON_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
    "ne_110m_admin_0_countries.geojson"
)

# Curated coastal US ports used as targets.
US_PORTS = [
    ("New York", "USNYC", 40.6840, -74.0062),
    ("Norfolk", "USORF", 36.8508, -76.2859),
    ("Miami", "USMIA", 25.7781, -80.1794),
    ("Houston", "USHOU", 29.7300, -95.2650),
    ("New Orleans", "USMSY", 29.9511, -90.0715),
    ("Los Angeles", "USLAX", 33.7405, -118.2728),
    ("Long Beach", "USLGB", 33.7542, -118.2167),
    ("Seattle", "USSEA", 47.6062, -122.3321),
    ("Oakland", "USOAK", 37.8044, -122.2712),
    ("Honolulu", "USHNL", 21.3069, -157.8583),
]


def _pick(props: dict[str, Any], keys: list[str], default: Any = "") -> Any:
    for key in keys:
        value = props.get(key)
        if value not in (None, ""):
            return value
    return default


def _download_ports_geojson(raw_dir: Path) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / "ne_10m_ports.geojson"
    if path.exists():
        return path
    response = requests.get(PORTS_GEOJSON_URL, timeout=90)
    response.raise_for_status()
    path.write_bytes(response.content)
    return path


def _download_countries_geojson(raw_dir: Path) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / "ne_110m_admin_0_countries.geojson"
    if path.exists():
        return path
    response = requests.get(COUNTRIES_GEOJSON_URL, timeout=90)
    response.raise_for_status()
    path.write_bytes(response.content)
    return path


def _point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersects = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _point_in_polygon(lon: float, lat: float, polygon: list[list[list[float]]]) -> bool:
    if not polygon:
        return False
    if not _point_in_ring(lon, lat, polygon[0]):
        return False
    for hole in polygon[1:]:
        if _point_in_ring(lon, lat, hole):
            return False
    return True


def _load_country_shapes(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    shapes: list[dict[str, Any]] = []
    for feature in payload.get("features", []):
        props = feature.get("properties", {})
        geom = feature.get("geometry", {})
        geom_type = geom.get("type")
        coords = geom.get("coordinates", [])
        iso3 = str(_pick(props, ["ADM0_A3", "ISO_A3", "SOV_A3"], "")).strip()
        if len(iso3) != 3 or iso3 in {"-99", "ATA"}:
            continue
        country_name = str(_pick(props, ["ADMIN", "NAME_EN", "NAME_LONG"], iso3))
        if geom_type == "Polygon":
            polygons = [coords]
        elif geom_type == "MultiPolygon":
            polygons = coords
        else:
            continue
        shapes.append({"iso3": iso3, "country_name": country_name, "polygons": polygons})
    return shapes


def _load_ports(path: Path, country_shapes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for feature in payload.get("features", []):
        props = feature.get("properties", {})
        geom = feature.get("geometry", {})
        coords = geom.get("coordinates", [])
        if not coords or len(coords) < 2:
            continue
        lon = float(coords[0])
        lat = float(coords[1])
        iso3 = ""
        country_name = ""
        for shape in country_shapes:
            for polygon in shape["polygons"]:
                if _point_in_polygon(lon, lat, polygon):
                    iso3 = str(shape["iso3"])
                    country_name = str(shape["country_name"])
                    break
            if iso3:
                break
        if not iso3:
            continue
        rows.append(
            {
                "iso3": iso3,
                "country_name": country_name,
                "port_name": str(_pick(props, ["name", "name_en"], "Unnamed Port")),
                "port_code": str(_pick(props, ["locode"], "")),
                "lat": lat,
                "lon": lon,
                "scalerank": float(_pick(props, ["scalerank", "natlscale"], 99.0)),
            }
        )
    return rows


def prepare_input_files(input_dir: Path, raw_dir: Path, country_count: int = 140) -> dict[str, Path]:
    input_dir.mkdir(parents=True, exist_ok=True)
    ports_geojson = _download_ports_geojson(raw_dir)
    countries_geojson = _download_countries_geojson(raw_dir)
    country_shapes = _load_country_shapes(countries_geojson)
    ports = _load_ports(ports_geojson, country_shapes)
    if not ports:
        raise RuntimeError("No ports loaded from Natural Earth dataset.")

    by_country: dict[str, list[dict[str, Any]]] = defaultdict(list)
    country_name_by_iso3: dict[str, str] = {
        shape["iso3"]: str(shape["country_name"]) for shape in country_shapes
    }
    for port in ports:
        by_country[port["iso3"]].append(port)
        if port["iso3"] not in country_name_by_iso3:
            country_name_by_iso3[port["iso3"]] = str(port["country_name"])

    country_codes = sorted(country_name_by_iso3.keys())
    if country_count > 0:
        country_codes = country_codes[:country_count]

    countries_path = input_dir / "countries.csv"
    with countries_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["iso3", "country_name"])
        for iso3 in country_codes:
            writer.writerow([iso3, country_name_by_iso3.get(iso3, iso3)])

    country_ports_path = input_dir / "country_to_ports.csv"
    with country_ports_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "iso3",
                "country_name",
                "port_name",
                "port_code",
                "lat",
                "lon",
                "no_sea_access",
                "scalerank",
            ]
        )
        for iso3 in country_codes:
            country_ports = sorted(
                by_country.get(iso3, []),
                key=lambda item: (item["scalerank"], item["port_name"]),
            )
            if not country_ports:
                writer.writerow([iso3, country_name_by_iso3.get(iso3, iso3), "", "", "", "", "true", ""])
                continue
            best = country_ports[0]
            writer.writerow(
                [
                    iso3,
                    best["country_name"],
                    best["port_name"],
                    best["port_code"],
                    f"{best['lat']:.6f}",
                    f"{best['lon']:.6f}",
                    "false",
                    f"{best['scalerank']:.2f}",
                ]
            )

    us_ports_path = input_dir / "us_ports.csv"
    with us_ports_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["iso3", "port_name", "port_code", "lat", "lon"])
        for port_name, port_code, lat, lon in US_PORTS:
            writer.writerow(["USA", port_name, port_code, f"{lat:.6f}", f"{lon:.6f}"])

    return {
        "ports_geojson": ports_geojson,
        "countries_geojson": countries_geojson,
        "countries": countries_path,
        "country_to_ports": country_ports_path,
        "us_ports": us_ports_path,
    }
