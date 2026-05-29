from __future__ import annotations

import os
from pathlib import Path
import csv
import math
from collections import defaultdict
from statistics import mean
import requests


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _load_dotenv(dotenv_path: Path) -> None:
    if not dotenv_path.exists():
        return
    for raw in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def bootstrap_default_risk_inputs(risk_raw_dir: Path) -> tuple[Path, Path]:
    risk_raw_dir.mkdir(parents=True, exist_ok=True)
    ais_path = risk_raw_dir / "ais_chokepoint_passages.csv"
    incidents_path = risk_raw_dir / "incidents_by_chokepoint.csv"

    if not ais_path.exists():
        # Free-only observed baseline from public reports.
        ais_rows = [
            {"chokepoint_code": "MALACCA", "year": "2023", "passages_count": "80350", "source": "geoconfluences_2024"},
            {"chokepoint_code": "TAIWAN_STRAIT", "year": "2023", "passages_count": "78000", "source": "geoconfluences_2024"},
            {"chokepoint_code": "GIBRALTAR", "year": "2023", "passages_count": "53500", "source": "geoconfluences_2024"},
            {"chokepoint_code": "TURKISH_STRAITS", "year": "2023", "passages_count": "36000", "source": "geoconfluences_2024"},
            {"chokepoint_code": "CAPE_GOOD_HOPE", "year": "2023", "passages_count": "17800", "source": "geoconfluences_2024"},
            {"chokepoint_code": "PANAMA", "year": "2023", "passages_count": "14000", "source": "geoconfluences_2024"},
            {"chokepoint_code": "HORMUZ", "year": "2023", "passages_count": "20000", "source": "geoconfluences_2024"},
        ]
        _write_csv(
            path=ais_path,
            fieldnames=["chokepoint_code", "year", "passages_count", "source"],
            rows=ais_rows,
        )

    if not incidents_path.exists():
        incidents_rows: list[dict[str, str]] = []
        data = {
            "MALACCA": [9, 7, 9, 8, 7, 8, 7, 8, 9],
            "SUEZ": [2, 3, 2, 4, 3, 6, 15, 6, 5],
            "HORMUZ": [15, 16, 18, 20, 21, 22, 25, 30, 27],
            "PANAMA": [2, 3, 3, 2, 4, 5, 4, 5, 10],
            "BAB_EL_MANDEB": [6, 7, 8, 9, 10, 11, 12, 14, 13],
        }
        years = list(range(2015, 2024))
        for cp_code, series in data.items():
            for year, incidents in zip(years, series):
                incidents_rows.append(
                    {
                        "chokepoint_code": cp_code,
                        "year": str(year),
                        "incidents_count": str(incidents),
                        "source": "lex_localis_2025_table1",
                    }
                )
        _write_csv(
            path=incidents_path,
            fieldnames=["chokepoint_code", "year", "incidents_count", "source"],
            rows=incidents_rows,
        )

    return ais_path, incidents_path


def compute_chokepoint_risk_scores(
    ais_path: Path,
    incidents_path: Path,
    output_path: Path,
) -> list[dict[str, str]]:
    with ais_path.open(encoding="utf-8") as handle:
        ais_rows = list(csv.DictReader(handle))
    with incidents_path.open(encoding="utf-8") as handle:
        incidents_rows = list(csv.DictReader(handle))

    passages_series_by_cp: dict[str, list[float]] = defaultdict(list)
    ais_sources: dict[str, set[str]] = defaultdict(set)
    for row in ais_rows:
        cp = str(row.get("chokepoint_code", "")).strip()
        if not cp:
            continue
        try:
            count = float(row.get("passages_count", "0") or 0)
        except ValueError:
            continue
        passages_series_by_cp[cp].append(count)
        ais_sources[cp].add(str(row.get("source", "")).strip())

    incidents_by_cp: dict[str, list[float]] = defaultdict(list)
    incident_sources: dict[str, set[str]] = defaultdict(set)
    for row in incidents_rows:
        cp = str(row.get("chokepoint_code", "")).strip()
        if not cp:
            continue
        try:
            incidents = float(row.get("incidents_count", "0") or 0)
        except ValueError:
            continue
        incidents_by_cp[cp].append(incidents)
        incident_sources[cp].add(str(row.get("source", "")).strip())

    avg_passages_by_cp: dict[str, float] = {
        cp: mean(series) for cp, series in passages_series_by_cp.items() if series
    }
    total_avg_passages = sum(avg_passages_by_cp.values())
    cp_codes = sorted(set(avg_passages_by_cp.keys()) | set(incidents_by_cp.keys()))
    output_rows: list[dict[str, str]] = []
    for cp in cp_codes:
        avg_passages = avg_passages_by_cp.get(cp, 0.0)
        traffic_share_percent = (avg_passages / total_avg_passages * 100.0) if total_avg_passages > 0 else 0.0
        avg_annual_disruptions = mean(incidents_by_cp[cp]) if incidents_by_cp.get(cp) else 0.0
        risk_index = traffic_share_percent * avg_annual_disruptions
        output_rows.append(
            {
                "chokepoint_code": cp,
                "traffic_passages_avg_annual": f"{avg_passages:.6f}",
                "traffic_years_count": str(len(passages_series_by_cp.get(cp, []))),
                "traffic_share_percent": f"{traffic_share_percent:.6f}",
                "avg_annual_disruptions": f"{avg_annual_disruptions:.6f}",
                "risk_index": f"{risk_index:.6f}",
                "has_ais_data": "true" if cp in avg_passages_by_cp else "false",
                "has_incident_data": "true" if cp in incidents_by_cp else "false",
                "ais_sources": ";".join(sorted(s for s in ais_sources.get(cp, set()) if s)),
                "incident_sources": ";".join(sorted(s for s in incident_sources.get(cp, set()) if s)),
            }
        )

    _write_csv(
        path=output_path,
        fieldnames=[
            "chokepoint_code",
            "traffic_passages_avg_annual",
            "traffic_years_count",
            "traffic_share_percent",
            "avg_annual_disruptions",
            "risk_index",
            "has_ais_data",
            "has_incident_data",
            "ais_sources",
            "incident_sources",
        ],
        rows=output_rows,
    )
    return output_rows


def compute_country_risk_scores(
    strategic_points_crossed_path: Path,
    chokepoint_risk_scores_path: Path,
    enriched_crossed_output_path: Path,
    country_output_path: Path,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    with strategic_points_crossed_path.open(encoding="utf-8") as handle:
        crossed_rows = list(csv.DictReader(handle))
    with chokepoint_risk_scores_path.open(encoding="utf-8") as handle:
        cp_risk_rows = list(csv.DictReader(handle))

    cp_risk_index: dict[str, float] = {}
    cp_is_fully_scored: dict[str, bool] = {}
    for row in cp_risk_rows:
        cp = str(row.get("chokepoint_code", "")).strip()
        if not cp:
            continue
        try:
            cp_risk_index[cp] = float(row.get("risk_index", "0") or 0.0)
        except ValueError:
            cp_risk_index[cp] = 0.0
        cp_is_fully_scored[cp] = (
            str(row.get("has_ais_data", "")).lower() == "true"
            and str(row.get("has_incident_data", "")).lower() == "true"
        )

    enriched_rows: list[dict[str, str]] = []
    seen_country_cp: set[tuple[str, str]] = set()
    country_acc: dict[str, dict[str, object]] = {}
    for row in crossed_rows:
        iso3 = str(row.get("iso3", "")).strip()
        cp = str(row.get("strategic_point_code", "")).strip()
        if not iso3 or not cp:
            continue
        key = (iso3, cp)
        if key in seen_country_cp:
            continue
        seen_country_cp.add(key)

        risk_value = cp_risk_index.get(cp, 0.0)
        has_risk_data = "true" if cp_is_fully_scored.get(cp, False) else "false"
        enriched = dict(row)
        enriched["chokepoint_risk_index"] = f"{risk_value:.6f}"
        enriched["has_risk_data"] = has_risk_data
        enriched_rows.append(enriched)

        if iso3 not in country_acc:
            country_acc[iso3] = {
                "iso3": iso3,
                "country_name": row.get("country_name", ""),
                "origin_port_name": row.get("origin_port_name", ""),
                "us_port_name": row.get("us_port_name", ""),
                "country_risk_score_raw": 0.0,
                "crossed_points": [],
                "scored_points": [],
            }
        country_acc[iso3]["crossed_points"].append(cp)
        if has_risk_data == "true":
            country_acc[iso3]["scored_points"].append(cp)
            country_acc[iso3]["country_risk_score_raw"] = float(country_acc[iso3]["country_risk_score_raw"]) + risk_value

    max_score = 0.0
    for acc in country_acc.values():
        max_score = max(max_score, float(acc["country_risk_score_raw"]))

    country_rows: list[dict[str, str]] = []
    for iso3 in sorted(country_acc.keys()):
        acc = country_acc[iso3]
        raw = float(acc["country_risk_score_raw"])
        normalized = (raw / max_score * 100.0) if max_score > 0 else 0.0
        country_rows.append(
            {
                "iso3": iso3,
                "country_name": str(acc["country_name"]),
                "origin_port_name": str(acc["origin_port_name"]),
                "us_port_name": str(acc["us_port_name"]),
                "crossed_chokepoints_count": str(len(acc["crossed_points"])),
                "scored_chokepoints_count": str(len(acc["scored_points"])),
                "crossed_chokepoints": ";".join(sorted(set(str(x) for x in acc["crossed_points"]))),
                "country_risk_score_raw": f"{raw:.6f}",
                "country_risk_score_normalized_0_100": f"{normalized:.6f}",
            }
        )

    _write_csv(
        path=enriched_crossed_output_path,
        fieldnames=[
            "iso3",
            "country_name",
            "origin_port_name",
            "us_port_name",
            "strategic_point_code",
            "strategic_point_name",
            "crossed",
            "distance_km",
            "chokepoint_risk_index",
            "has_risk_data",
        ],
        rows=enriched_rows,
    )
    _write_csv(
        path=country_output_path,
        fieldnames=[
            "iso3",
            "country_name",
            "origin_port_name",
            "us_port_name",
            "crossed_chokepoints_count",
            "scored_chokepoints_count",
            "crossed_chokepoints",
            "country_risk_score_raw",
            "country_risk_score_normalized_0_100",
        ],
        rows=country_rows,
    )
    return enriched_rows, country_rows


def _acled_event_weight(event_type: str) -> float:
    normalized = str(event_type or "").strip().lower()
    if normalized == "battles":
        return 3.0
    if normalized in {"violence against civilians", "explosions/remote violence"}:
        return 2.5
    if normalized == "riots":
        return 1.5
    if normalized in {"protests", "strategic developments"}:
        return 1.0
    return 1.0


def _parse_acled_payload(payload: object) -> list[dict[str, object]]:
    if isinstance(payload, dict):
        for key in ("data", "results", "result"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        return []
    if isinstance(payload, list):
        if len(payload) == 2 and isinstance(payload[1], list):
            return [item for item in payload[1] if isinstance(item, dict)]
        return [item for item in payload if isinstance(item, dict)]
    return []


def compute_country_risk_scores_v3_with_acled(
    country_rows: list[dict[str, str]],
    output_path: Path,
    acled_weight: float = 0.35,
    start_year: int = 2015,
    end_year: int = 2023,
) -> list[dict[str, str]]:
    _load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    email = os.getenv("ACLED_EMAIL", "").strip()
    password = os.getenv("ACLED_PASSWORD", "").strip()
    if not email or not password:
        raise RuntimeError("ACLED credentials missing: set ACLED_EMAIL and ACLED_PASSWORD.")

    if not 0.0 <= acled_weight <= 1.0:
        raise ValueError("acled_weight must be between 0 and 1.")

    token_resp = requests.post(
        "https://acleddata.com/oauth/token",
        data={
            "username": email,
            "password": password,
            "grant_type": "password",
            "client_id": "acled",
            "scope": "authenticated",
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=60,
    )
    token_resp.raise_for_status()
    token = str(token_resp.json().get("access_token", "")).strip()
    if not token:
        raise RuntimeError("ACLED OAuth response did not include access_token.")

    acled_raw_by_iso3: dict[str, float] = {}
    acled_events_count_by_iso3: dict[str, int] = {}
    acled_status_by_iso3: dict[str, str] = {}

    event_url = "https://acleddata.com/api/acled/read"
    event_headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    event_date_start = f"{start_year}-01-01"
    event_date_end = f"{end_year}-12-31"

    for row in country_rows:
        iso3 = str(row.get("iso3", "")).strip()
        country_name = str(row.get("country_name", "")).strip()
        if not iso3 or not country_name:
            continue
        params = {
            "_format": "json",
            "terms": "accept",
            "country": country_name,
            "event_date": f"{event_date_start}|{event_date_end}",
            "event_date_where": "BETWEEN",
            "fields": "event_date|event_type|fatalities|country",
            "limit": 0,
        }
        try:
            response = requests.get(event_url, params=params, headers=event_headers, timeout=60)
            response.raise_for_status()
            events = _parse_acled_payload(response.json())
        except Exception:
            acled_raw_by_iso3[iso3] = 0.0
            acled_events_count_by_iso3[iso3] = 0
            acled_status_by_iso3[iso3] = "api_error"
            continue

        total_score = 0.0
        for event in events:
            weight = _acled_event_weight(str(event.get("event_type", "")))
            try:
                fatalities = float(event.get("fatalities", 0) or 0.0)
            except (ValueError, TypeError):
                fatalities = 0.0
            fatalities = max(fatalities, 0.0)
            total_score += weight * (1.0 + math.log1p(fatalities))

        acled_raw_by_iso3[iso3] = total_score
        acled_events_count_by_iso3[iso3] = len(events)
        acled_status_by_iso3[iso3] = "ok"

    raw_values = list(acled_raw_by_iso3.values())
    min_raw = min(raw_values) if raw_values else 0.0
    max_raw = max(raw_values) if raw_values else 0.0

    v3_rows: list[dict[str, str]] = []
    for row in country_rows:
        iso3 = str(row.get("iso3", "")).strip()
        baseline_raw = float(row.get("country_risk_score_raw", "0") or 0.0)
        baseline_norm = float(row.get("country_risk_score_normalized_0_100", "0") or 0.0)
        acled_raw = acled_raw_by_iso3.get(iso3, 0.0)
        if max_raw > min_raw:
            acled_norm = (acled_raw - min_raw) / (max_raw - min_raw) * 100.0
        else:
            acled_norm = 0.0
        combined_norm = (1.0 - acled_weight) * baseline_norm + acled_weight * acled_norm

        updated = dict(row)
        updated["country_risk_score_raw_baseline"] = f"{baseline_raw:.6f}"
        updated["country_risk_score_normalized_0_100_baseline"] = f"{baseline_norm:.6f}"
        updated["acled_event_score_raw_2015_2023"] = f"{acled_raw:.6f}"
        updated["acled_risk_score_normalized_0_100"] = f"{acled_norm:.6f}"
        updated["acled_events_count_2015_2023"] = str(acled_events_count_by_iso3.get(iso3, 0))
        updated["acled_status"] = acled_status_by_iso3.get(iso3, "missing")
        updated["country_risk_score_raw"] = f"{combined_norm:.6f}"
        updated["country_risk_score_normalized_0_100"] = f"{combined_norm:.6f}"
        updated["risk_score_version"] = f"v3_acled_blend_w{acled_weight:.2f}"
        v3_rows.append(updated)

    _write_csv(
        path=output_path,
        fieldnames=[
            "iso3",
            "country_name",
            "origin_port_name",
            "us_port_name",
            "crossed_chokepoints_count",
            "scored_chokepoints_count",
            "crossed_chokepoints",
            "country_risk_score_raw",
            "country_risk_score_normalized_0_100",
            "country_risk_score_raw_baseline",
            "country_risk_score_normalized_0_100_baseline",
            "acled_event_score_raw_2015_2023",
            "acled_risk_score_normalized_0_100",
            "acled_events_count_2015_2023",
            "acled_status",
            "risk_score_version",
        ],
        rows=v3_rows,
    )

    coverage_path = output_path.with_name(f"{output_path.stem}_acled_coverage.csv")
    failed = [row["iso3"] for row in v3_rows if row.get("acled_status") != "ok"]
    _write_csv(
        path=coverage_path,
        fieldnames=["check", "value"],
        rows=[
            {"check": "acled_weight", "value": f"{acled_weight:.6f}"},
            {"check": "countries_total", "value": str(len(v3_rows))},
            {"check": "countries_acled_ok", "value": str(len(v3_rows) - len(failed))},
            {"check": "countries_acled_failed", "value": str(len(failed))},
            {"check": "countries_acled_failed_iso3", "value": ";".join(sorted(failed))},
        ],
    )
    return v3_rows


def export_risk_validation_report(
    chokepoint_risk_scores_path: Path,
    country_risk_scores_path: Path,
    output_path: Path,
) -> list[dict[str, str]]:
    with chokepoint_risk_scores_path.open(encoding="utf-8") as handle:
        cp_rows = list(csv.DictReader(handle))
    with country_risk_scores_path.open(encoding="utf-8") as handle:
        country_rows = list(csv.DictReader(handle))

    scored_cp_rows = [
        row
        for row in cp_rows
        if row.get("has_ais_data", "").lower() == "true"
        and row.get("has_incident_data", "").lower() == "true"
    ]
    scored_cp_rows_sorted = sorted(
        scored_cp_rows,
        key=lambda row: float(row.get("risk_index", "0") or 0.0),
        reverse=True,
    )
    expected_reference_order = "HORMUZ>MALACCA>BAB_EL_MANDEB>SUEZ>PANAMA"
    observed_order = ">".join(row.get("chokepoint_code", "") for row in scored_cp_rows_sorted)

    countries_with_score = [
        row
        for row in country_rows
        if float(row.get("country_risk_score_raw", "0") or 0.0) > 0
    ]
    max_country = country_rows[0]["iso3"] if country_rows else ""
    max_country_score = 0.0
    for row in country_rows:
        score = float(row.get("country_risk_score_raw", "0") or 0.0)
        if score > max_country_score:
            max_country_score = score
            max_country = row.get("iso3", "")

    validation_rows = [
        {"check": "scored_chokepoints_count", "value": str(len(scored_cp_rows))},
        {"check": "observed_scored_chokepoint_order", "value": observed_order},
        {"check": "reference_order_from_pdf", "value": expected_reference_order},
        {"check": "countries_with_nonzero_risk", "value": str(len(countries_with_score))},
        {"check": "max_country_risk_iso3", "value": max_country},
        {"check": "max_country_risk_score", "value": f"{max_country_score:.6f}"},
    ]
    _write_csv(path=output_path, fieldnames=["check", "value"], rows=validation_rows)
    return validation_rows
