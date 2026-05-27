from __future__ import annotations

from pathlib import Path
import argparse
import csv
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from collections import defaultdict
from typing import Iterable

import requests

from src.strategic_points import DEFAULT_CHOKEPOINTS


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _download_file(url: str, output_path: Path, timeout_seconds: int = 90) -> bool:
    try:
        response = requests.get(url, timeout=timeout_seconds)
        response.raise_for_status()
    except Exception:
        return False
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(response.content)
    return True


def _extract_pdf_text(pdf_path: Path) -> str:
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tmp:
        tmp_txt_path = Path(tmp.name)
    try:
        subprocess.run(
            ["pdftotext", "-layout", str(pdf_path), str(tmp_txt_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        return tmp_txt_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""
    finally:
        if tmp_txt_path.exists():
            tmp_txt_path.unlink()


def _chokepoint_name_map() -> dict[str, str]:
    return {cp.code: cp.name for cp in DEFAULT_CHOKEPOINTS}


def bootstrap_free_sources_catalog(risk_dir: Path) -> Path:
    catalog_path = risk_dir / "free_sources_catalog.csv"
    rows = [
        {
            "chokepoint_code": "SUEZ",
            "metric": "traffic_passages",
            "source_name": "Suez Canal Authority Navigation Reports",
            "source_url": "https://www.suezcanal.gov.eg/English/Downloads/pages/default.aspx?folder=Navigation+Reports%2FAnnual+Reports%E2%80%8B%E2%80%8B%E2%80%8B",
            "extraction_hint": "Use yearly vessel transits from official SCA annual reports.",
            "confidence": "high",
        },
        {
            "chokepoint_code": "BAB_EL_MANDEB",
            "metric": "traffic_passages",
            "source_name": "IMF PortWatch",
            "source_url": "https://portwatch.imf.org/",
            "extraction_hint": "Aggregate daily/weekly transit calls to yearly values.",
            "confidence": "medium",
        },
        {
            "chokepoint_code": "GIBRALTAR",
            "metric": "incidents_count",
            "source_name": "IMB Piracy & Armed Robbery Reports",
            "source_url": "https://www.icc-ccs.org/reports",
            "extraction_hint": "Map incident locations around Strait of Gibraltar by year.",
            "confidence": "medium",
        },
        {
            "chokepoint_code": "TURKISH_STRAITS",
            "metric": "incidents_count",
            "source_name": "IMO GISIS + IMB cross-check",
            "source_url": "https://gisis.imo.org/",
            "extraction_hint": "Filter incidents in Bosphorus + Dardanelles area, then yearly aggregate.",
            "confidence": "medium",
        },
        {
            "chokepoint_code": "CAPE_GOOD_HOPE",
            "metric": "incidents_count",
            "source_name": "IMB regional incidents + South Africa maritime safety reports",
            "source_url": "https://www.icc-ccs.org/reports",
            "extraction_hint": "Use incidents near Cape route / South African southern approach.",
            "confidence": "low",
        },
        {
            "chokepoint_code": "TAIWAN_STRAIT",
            "metric": "incidents_count",
            "source_name": "ReCAAP + public maritime security reports",
            "source_url": "https://www.recaap.org/",
            "extraction_hint": "Map incidents to Taiwan Strait corridor by year.",
            "confidence": "medium",
        },
    ]
    _write_csv(
        path=catalog_path,
        fieldnames=[
            "chokepoint_code",
            "metric",
            "source_name",
            "source_url",
            "extraction_hint",
            "confidence",
        ],
        rows=rows,
    )
    return catalog_path


def generate_missing_templates(risk_dir: Path, start_year: int = 2015, end_year: int = 2023) -> tuple[Path, Path]:
    chokepoints = _chokepoint_name_map()
    years = [str(year) for year in range(start_year, end_year + 1)]

    ais_path = risk_dir / "ais_chokepoint_passages.csv"
    incidents_path = risk_dir / "incidents_by_chokepoint.csv"
    ais_rows = _read_csv(ais_path)
    incidents_rows = _read_csv(incidents_path)

    existing_ais = {(row.get("chokepoint_code", ""), row.get("year", "")) for row in ais_rows}
    existing_incidents = {(row.get("chokepoint_code", ""), row.get("year", "")) for row in incidents_rows}

    ais_missing: list[dict[str, str]] = []
    incidents_missing: list[dict[str, str]] = []
    for cp_code, cp_name in chokepoints.items():
        for year in years:
            if (cp_code, year) not in existing_ais:
                ais_missing.append(
                    {
                        "chokepoint_code": cp_code,
                        "chokepoint_name": cp_name,
                        "year": year,
                        "passages_count": "",
                        "source": "",
                        "source_url": "",
                        "confidence": "",
                        "notes": "",
                    }
                )
            if (cp_code, year) not in existing_incidents:
                incidents_missing.append(
                    {
                        "chokepoint_code": cp_code,
                        "chokepoint_name": cp_name,
                        "year": year,
                        "incidents_count": "",
                        "source": "",
                        "source_url": "",
                        "confidence": "",
                        "notes": "",
                    }
                )

    ais_missing_path = risk_dir / "ais_missing_template.csv"
    incidents_missing_path = risk_dir / "incidents_missing_template.csv"
    _write_csv(
        path=ais_missing_path,
        fieldnames=[
            "chokepoint_code",
            "chokepoint_name",
            "year",
            "passages_count",
            "source",
            "source_url",
            "confidence",
            "notes",
        ],
        rows=ais_missing,
    )
    _write_csv(
        path=incidents_missing_path,
        fieldnames=[
            "chokepoint_code",
            "chokepoint_name",
            "year",
            "incidents_count",
            "source",
            "source_url",
            "confidence",
            "notes",
        ],
        rows=incidents_missing,
    )
    return ais_missing_path, incidents_missing_path


def merge_completed_templates(risk_dir: Path) -> tuple[Path, Path]:
    ais_main_path = risk_dir / "ais_chokepoint_passages.csv"
    incidents_main_path = risk_dir / "incidents_by_chokepoint.csv"
    ais_filled_path = risk_dir / "ais_missing_filled.csv"
    incidents_filled_path = risk_dir / "incidents_missing_filled.csv"

    ais_main = _read_csv(ais_main_path)
    incidents_main = _read_csv(incidents_main_path)
    ais_filled = _read_csv(ais_filled_path)
    incidents_filled = _read_csv(incidents_filled_path)

    def _merge(
        existing: list[dict[str, str]],
        additions: list[dict[str, str]],
        value_field: str,
    ) -> list[dict[str, str]]:
        merged_by_key: dict[tuple[str, str], dict[str, str]] = {}
        for row in existing:
            key = (row.get("chokepoint_code", ""), row.get("year", ""))
            merged_by_key[key] = {
                "chokepoint_code": row.get("chokepoint_code", ""),
                "year": row.get("year", ""),
                value_field: row.get(value_field, ""),
                "source": row.get("source", ""),
            }
        for row in additions:
            value = row.get(value_field, "").strip()
            if not value:
                continue
            key = (row.get("chokepoint_code", ""), row.get("year", ""))
            merged_by_key[key] = {
                "chokepoint_code": row.get("chokepoint_code", ""),
                "year": row.get("year", ""),
                value_field: value,
                "source": row.get("source", "").strip(),
            }
        return [
            merged_by_key[key]
            for key in sorted(merged_by_key.keys(), key=lambda item: (item[0], item[1]))
        ]

    merged_ais = _merge(existing=ais_main, additions=ais_filled, value_field="passages_count")
    merged_incidents = _merge(
        existing=incidents_main,
        additions=incidents_filled,
        value_field="incidents_count",
    )

    _write_csv(
        path=ais_main_path,
        fieldnames=["chokepoint_code", "year", "passages_count", "source"],
        rows=merged_ais,
    )
    _write_csv(
        path=incidents_main_path,
        fieldnames=["chokepoint_code", "year", "incidents_count", "source"],
        rows=merged_incidents,
    )
    return ais_main_path, incidents_main_path


def auto_fetch_suez_annual_transits(
    risk_dir: Path,
    start_year: int = 2015,
    end_year: int = 2023,
) -> list[dict[str, str]]:
    # Official SCA annual report links use year-based PDFs in this folder.
    # We parse the historical table and extract vessel counts.
    base = (
        "https://www.suezcanal.gov.eg/English/Downloads/DownloadsDocLibrary/"
        "Navigation%20Reports/Annual%20Reports%E2%80%8B%E2%80%8B%E2%80%8B"
    )
    pdf_url = f"{base}/{end_year + 2}.pdf"  # usually latest report carries historical timeseries
    local_pdf = risk_dir / f"suez_{end_year + 2}_annual_report.pdf"
    if not _download_file(pdf_url, local_pdf):
        # fallback to a nearby year if naming changed
        fallback_url = f"{base}/{end_year + 1}.pdf"
        if not _download_file(fallback_url, local_pdf):
            return []

    text = _extract_pdf_text(local_pdf)
    if not text:
        return []

    rows: list[dict[str, str]] = []
    year_to_vessels: dict[int, int] = {}
    pattern = re.compile(
        r"\b(19\d{2}|20\d{2})\s+([0-9]{1,3}(?:,[0-9]{3})?)\s+[0-9]{1,3}(?:\.[0-9]+)?\s+[0-9,]{3,}",
        re.MULTILINE,
    )
    for match in pattern.finditer(text):
        year = int(match.group(1))
        if year < start_year or year > end_year:
            continue
        vessels = int(match.group(2).replace(",", ""))
        year_to_vessels[year] = vessels

    for year in range(start_year, end_year + 1):
        if year not in year_to_vessels:
            continue
        rows.append(
            {
                "chokepoint_code": "SUEZ",
                "year": str(year),
                "passages_count": str(year_to_vessels[year]),
                "source": "suez_canal_authority_annual_report_auto",
            }
        )
    return rows


def auto_fetch_imb_incidents_best_effort(
    risk_dir: Path,
    start_year: int = 2015,
    end_year: int = 2023,
) -> list[dict[str, str]]:
    # Best effort parser: IMB annual PDFs are semi-structured and vary by year.
    # This function only ingests rows when explicit chokepoint labels are parseable.
    reports_base = "https://www.icc-ccs.org/reports"
    local_dir = risk_dir / "imb_reports"
    local_dir.mkdir(parents=True, exist_ok=True)

    inferred_rows: list[dict[str, str]] = []
    # Several IMB naming conventions exist; try common patterns.
    for year in range(start_year, end_year + 1):
        candidate_urls = [
            f"{reports_base}/{year}_Annual_IMB_Piracy_and_Armed_Robbery_Report_live.pdf",
            f"https://www.icc-ccs.org/wp-content/uploads/{year+1}/01/{year}-Jan-Dec-IMB-Piracy-and-Armed-Robbery-Report.pdf",
        ]
        local_pdf = local_dir / f"imb_{year}.pdf"
        downloaded = False
        for url in candidate_urls:
            if _download_file(url, local_pdf, timeout_seconds=60):
                downloaded = True
                break
        if not downloaded:
            continue

        text = _extract_pdf_text(local_pdf)
        if not text:
            continue

        # Explicitly parse only if chokepoint is directly named with a nearby count.
        regex_map = {
            "TAIWAN_STRAIT": r"Taiwan\s+Strait\s+([0-9]{1,3})",
            "GIBRALTAR": r"Gibraltar\s+([0-9]{1,3})",
            "TURKISH_STRAITS": r"(?:Bosphorus|Dardanelles|Turkish\s+Straits)\s+([0-9]{1,3})",
            "CAPE_GOOD_HOPE": r"Cape\s+of\s+Good\s+Hope\s+([0-9]{1,3})",
        }
        for cp_code, regex in regex_map.items():
            match = re.search(regex, text, flags=re.IGNORECASE)
            if not match:
                continue
            count = int(match.group(1))
            inferred_rows.append(
                {
                    "chokepoint_code": cp_code,
                    "year": str(year),
                    "incidents_count": str(count),
                    "source": "imb_annual_report_auto",
                }
            )
    return inferred_rows


def auto_fetch_taiwan_incidents_portwatch_disruptions(
    start_year: int = 2015,
    end_year: int = 2023,
) -> list[dict[str, str]]:
    query_url = (
        "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
        "disruptions_ExportFeatures/FeatureServer/15/query"
    )
    # Use broad Taiwan keyword matching on event name/description.
    where = (
        "(eventname LIKE '%Taiwan%' OR eventname LIKE '%taiwan%' "
        "OR htmldescri LIKE '%Taiwan%' OR htmldescri LIKE '%taiwan%')"
    )
    params = {
        "where": where,
        "outFields": "year,eventname,eventid",
        "returnGeometry": "false",
        "f": "json",
    }
    try:
        response = requests.get(query_url, params=params, timeout=60)
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return []

    features = payload.get("features", [])
    if not features:
        return []

    annual_counts: dict[int, int] = defaultdict(int)
    for feature in features:
        attrs = feature.get("attributes", {})
        raw_year = attrs.get("year")
        if raw_year is None:
            continue
        # ArcGIS stores date-like fields as epoch ms.
        try:
            year_int = int(str(raw_year)[:4])
            if raw_year > 10_000_000_000:  # likely epoch milliseconds
                year_int = datetime.fromtimestamp(raw_year / 1000, timezone.utc).year
        except Exception:
            continue
        if year_int < start_year or year_int > end_year:
            continue
        annual_counts[year_int] += 1

    rows: list[dict[str, str]] = []
    for year in range(start_year, end_year + 1):
        if year not in annual_counts:
            continue
        rows.append(
            {
                "chokepoint_code": "TAIWAN_STRAIT",
                "year": str(year),
                "incidents_count": str(annual_counts[year]),
                "source": "portwatch_disruptions_auto",
            }
        )
    return rows


def auto_fetch_bab_el_mandeb_portwatch(
    start_year: int = 2015,
    end_year: int = 2023,
) -> list[dict[str, str]]:
    # Public ArcGIS layer used by the PortWatch chokepoint monitor.
    # chokepoint4 corresponds to Bab el-Mandeb in the PortWatch hub pages.
    query_url = (
        "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
        "Daily_Chokepoints_Data/FeatureServer/0/query"
    )
    params = {
        "where": f"portid='chokepoint4' AND year>={start_year} AND year<={end_year}",
        "outFields": "year,n_total",
        "returnGeometry": "false",
        "f": "json",
    }
    try:
        response = requests.get(query_url, params=params, timeout=60)
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return []

    features = payload.get("features", [])
    if not features:
        return []

    annual_totals: dict[int, float] = defaultdict(float)
    for feature in features:
        attrs = feature.get("attributes", {})
        year = attrs.get("year")
        n_total = attrs.get("n_total")
        if year is None or n_total is None:
            continue
        try:
            year_int = int(year)
            n_total_float = float(n_total)
        except (ValueError, TypeError):
            continue
        if year_int < start_year or year_int > end_year:
            continue
        annual_totals[year_int] += n_total_float

    rows: list[dict[str, str]] = []
    for year in range(start_year, end_year + 1):
        if year not in annual_totals:
            continue
        rows.append(
            {
                "chokepoint_code": "BAB_EL_MANDEB",
                "year": str(year),
                "passages_count": str(int(round(annual_totals[year]))),
                "source": "portwatch_daily_chokepoints_data_auto",
            }
        )
    return rows


def auto_fetch_free_observed_data(
    risk_dir: Path,
    start_year: int = 2015,
    end_year: int = 2023,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    ais_rows = auto_fetch_suez_annual_transits(
        risk_dir=risk_dir,
        start_year=start_year,
        end_year=end_year,
    )
    ais_rows.extend(
        auto_fetch_bab_el_mandeb_portwatch(
            start_year=start_year,
            end_year=end_year,
        )
    )
    incidents_rows = auto_fetch_imb_incidents_best_effort(
        risk_dir=risk_dir,
        start_year=start_year,
        end_year=end_year,
    )
    incidents_rows.extend(
        auto_fetch_taiwan_incidents_portwatch_disruptions(
            start_year=start_year,
            end_year=end_year,
        )
    )
    return ais_rows, incidents_rows


def merge_auto_observed_data(
    risk_dir: Path,
    ais_auto_rows: list[dict[str, str]],
    incidents_auto_rows: list[dict[str, str]],
) -> tuple[Path, Path]:
    ais_main_path = risk_dir / "ais_chokepoint_passages.csv"
    incidents_main_path = risk_dir / "incidents_by_chokepoint.csv"

    ais_existing = _read_csv(ais_main_path)
    incidents_existing = _read_csv(incidents_main_path)

    def _merge_rows(
        existing: list[dict[str, str]],
        additions: list[dict[str, str]],
        value_field: str,
    ) -> list[dict[str, str]]:
        merged: dict[tuple[str, str], dict[str, str]] = {}
        for row in existing:
            key = (row.get("chokepoint_code", ""), row.get("year", ""))
            merged[key] = {
                "chokepoint_code": row.get("chokepoint_code", ""),
                "year": row.get("year", ""),
                value_field: row.get(value_field, ""),
                "source": row.get("source", ""),
            }
        for row in additions:
            key = (row.get("chokepoint_code", ""), row.get("year", ""))
            value = row.get(value_field, "")
            if not key[0] or not key[1] or not value:
                continue
            # overwrite only when no existing value or existing source is empty
            if key not in merged or not merged[key].get(value_field):
                merged[key] = {
                    "chokepoint_code": key[0],
                    "year": key[1],
                    value_field: value,
                    "source": row.get("source", ""),
                }
        return [merged[k] for k in sorted(merged.keys(), key=lambda item: (item[0], item[1]))]

    merged_ais = _merge_rows(ais_existing, ais_auto_rows, "passages_count")
    merged_incidents = _merge_rows(incidents_existing, incidents_auto_rows, "incidents_count")

    _write_csv(
        path=ais_main_path,
        fieldnames=["chokepoint_code", "year", "passages_count", "source"],
        rows=merged_ais,
    )
    _write_csv(
        path=incidents_main_path,
        fieldnames=["chokepoint_code", "year", "incidents_count", "source"],
        rows=merged_incidents,
    )
    return ais_main_path, incidents_main_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Semi-auto free-source risk data ingestion helper")
    parser.add_argument("--risk-dir", default="data/raw/risk", help="Risk raw data directory")
    parser.add_argument("--start-year", type=int, default=2015, help="Template start year")
    parser.add_argument("--end-year", type=int, default=2023, help="Template end year")
    parser.add_argument(
        "--apply-filled",
        action="store_true",
        help="Merge ais_missing_filled.csv and incidents_missing_filled.csv into main files",
    )
    parser.add_argument(
        "--auto-fetch",
        action="store_true",
        help="Try maximum free observed auto-ingestion (SCA + IMB best effort)",
    )
    args = parser.parse_args()

    risk_dir = Path(args.risk_dir).resolve()
    catalog_path = bootstrap_free_sources_catalog(risk_dir)
    ais_missing_path, incidents_missing_path = generate_missing_templates(
        risk_dir=risk_dir,
        start_year=args.start_year,
        end_year=args.end_year,
    )

    print(f"Free sources catalog: {catalog_path}")
    print(f"AIS missing template: {ais_missing_path}")
    print(f"Incidents missing template: {incidents_missing_path}")

    if args.auto_fetch:
        ais_auto_rows, incidents_auto_rows = auto_fetch_free_observed_data(
            risk_dir=risk_dir,
            start_year=args.start_year,
            end_year=args.end_year,
        )
        ais_main, incidents_main = merge_auto_observed_data(
            risk_dir=risk_dir,
            ais_auto_rows=ais_auto_rows,
            incidents_auto_rows=incidents_auto_rows,
        )
        print(f"Auto-fetched AIS rows: {len(ais_auto_rows)}")
        print(f"Auto-fetched incident rows: {len(incidents_auto_rows)}")
        print(f"Merged auto AIS data into: {ais_main}")
        print(f"Merged auto incidents data into: {incidents_main}")

    if args.apply_filled:
        ais_main, incidents_main = merge_completed_templates(risk_dir)
        print(f"Merged AIS data into: {ais_main}")
        print(f"Merged incidents data into: {incidents_main}")


if __name__ == "__main__":
    main()
