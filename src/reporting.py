from __future__ import annotations

from pathlib import Path
import csv
import json
from statistics import median


def validate_results(results_rows: list[dict[str, str]], validation_path: Path) -> list[dict[str, str]]:
    ok_rows = [row for row in results_rows if row["status"] == "ok" and row["distance_km"]]
    distances = [float(row["distance_km"]) for row in ok_rows]

    summary_rows: list[dict[str, str]] = [
        {"check": "total_rows", "value": str(len(results_rows))},
        {"check": "ok_routes", "value": str(len(ok_rows))},
        {"check": "failed_routes", "value": str(len(results_rows) - len(ok_rows))},
    ]
    if distances:
        summary_rows.extend(
            [
                {"check": "min_distance_km", "value": f"{min(distances):.2f}"},
                {"check": "median_distance_km", "value": f"{median(distances):.2f}"},
                {"check": "max_distance_km", "value": f"{max(distances):.2f}"},
            ]
        )
    else:
        summary_rows.extend(
            [
                {"check": "min_distance_km", "value": ""},
                {"check": "median_distance_km", "value": ""},
                {"check": "max_distance_km", "value": ""},
            ]
        )

    validation_path.parent.mkdir(parents=True, exist_ok=True)
    with validation_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["check", "value"])
        writer.writeheader()
        writer.writerows(summary_rows)
    return summary_rows


def build_interactive_map(
    results_rows: list[dict[str, str]],
    routes_geojson_path: Path,
    map_output_path: Path,
    max_routes_on_map: int = 80,
) -> None:
    if not routes_geojson_path.exists():
        return

    payload = json.loads(routes_geojson_path.read_text(encoding="utf-8"))
    features = list(payload.get("features", []))
    features = sorted(
        features,
        key=lambda f: f.get("properties", {}).get("distance_km", float("inf")),
    )[:max_routes_on_map]
    issue_rows = [row for row in results_rows if row["status"] != "ok"][:20]

    html_lines = [
        "<!doctype html>",
        "<html><head><meta charset='utf-8'><title>Maritime Routes</title></head><body>",
        "<h1>Shortest Maritime Routes to USA</h1>",
        "<p>Route features exported in routes.geojson (preview below).</p>",
        "<h2>Top computed routes</h2>",
        "<ul>",
    ]
    for feature in features[:30]:
        props = feature.get("properties", {})
        html_lines.append(
            "<li>"
            f"{props.get('country_name', 'N/A')} -> {props.get('us_port_name', 'N/A')} "
            f"({props.get('distance_km', 'N/A')} km)"
            "</li>"
        )
    html_lines.extend(["</ul>", "<h2>Data quality notes</h2>", "<ul>"])
    if issue_rows:
        for row in issue_rows:
            html_lines.append(f"<li>{row.get('iso3', 'N/A')}: {row['status']}</li>")
    else:
        html_lines.append("<li>No issues detected.</li>")
    html_lines.extend(["</ul>", "</body></html>"])

    map_output_path.parent.mkdir(parents=True, exist_ok=True)
    map_output_path.write_text("\n".join(html_lines), encoding="utf-8")
