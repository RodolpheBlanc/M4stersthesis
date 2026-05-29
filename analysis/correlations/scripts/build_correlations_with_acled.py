#!/usr/bin/env python3
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests


ROOT = Path(__file__).resolve().parents[3]
DATA_COR = ROOT / "data_cor"
OUT_DIR = ROOT / "analysis" / "correlations" / "output"
FIG_DIR = ROOT / "analysis" / "correlations" / "figures"

TEST_XLSX = DATA_COR / "Test d'indépendance.xlsx"
RISK_CSV = DATA_COR / "country_risk_scores.csv"
PET_CSV = DATA_COR / "PET_MOVE_IMPCUS_A2_NUS_EP00_IM0_MBBL_M.csv"
PPI_CSV = DATA_COR / "WPU056.csv"

START_DATE = pd.Timestamp("2015-01-01")
END_DATE = pd.Timestamp("2023-12-01")
MONTH_INDEX = pd.date_range(START_DATE, END_DATE, freq="MS")

ACLED_OAUTH_TOKEN_URL = "https://acleddata.com/oauth/token"
ACLED_OAUTH_BASE_URL = "https://acleddata.com/api/acled/read"

COUNTRY_ALIASES = {
    "united republic of tanzania": "tanzania",
    "turkey": "turkiye",
    "myanmar": "burma",
    "northern cyprus": "cyprus",
    "somaliland": "somalia",
}


def parse_fr_month(value: str) -> pd.Timestamp:
    month_map = {
        "janv": 1,
        "fevr": 2,
        "févr": 2,
        "mars": 3,
        "avr": 4,
        "mai": 5,
        "juin": 6,
        "juil": 7,
        "aout": 8,
        "août": 8,
        "sept": 9,
        "oct": 10,
        "nov": 11,
        "dec": 12,
        "déc": 12,
    }
    normalized = str(value).strip().lower().replace(".", "")
    if "-" not in normalized:
        return pd.NaT
    month_txt, year_txt = normalized.split("-", 1)
    if month_txt not in month_map:
        return pd.NaT
    return pd.Timestamp(year=int(year_txt), month=month_map[month_txt], day=1)


def zscore(series: pd.Series) -> pd.Series:
    std = series.std(ddof=0)
    if std == 0 or np.isnan(std):
        return pd.Series(np.nan, index=series.index)
    return (series - series.mean()) / std


def normalize_country_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


def load_dotenv_file(dotenv_path: Path) -> None:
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


def load_risk_reference() -> pd.DataFrame:
    risk_df = pd.read_csv(RISK_CSV).copy()
    risk_df["country_key"] = risk_df["country_name"].map(normalize_country_name)
    return risk_df[
        ["iso3", "country_name", "country_key", "country_risk_score_normalized_0_100"]
    ].drop_duplicates(subset=["country_key"])


def load_pet_import_matrix(
    risk_ref: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, List[str], List[Tuple[str, str]]]:
    pet_df = pd.read_csv(PET_CSV, sep=";", header=2, encoding="latin1")
    pet_df = pet_df.rename(columns={pet_df.columns[0]: "Date"})
    pet_df["Date"] = pet_df["Date"].map(parse_fr_month)
    pet_df = pet_df[(pet_df["Date"] >= START_DATE) & (pet_df["Date"] <= END_DATE)].copy()
    pet_df = pet_df.sort_values("Date")

    country_columns: Dict[str, str] = {}
    for col in pet_df.columns:
        m = re.match(
            r"U\.S\. Imports from (.+) of Crude Oil and Petroleum Products",
            str(col),
        )
        if m:
            country_columns[normalize_country_name(m.group(1).strip())] = col

    selected_pairs: List[Tuple[str, str]] = []
    missing_countries: List[str] = []

    for country_key in sorted(set(risk_ref["country_key"])):
        if country_key in country_columns:
            selected_pairs.append((country_key, country_columns[country_key]))
            continue
        alias = COUNTRY_ALIASES.get(country_key)
        if alias and alias in country_columns:
            selected_pairs.append((country_key, country_columns[alias]))
            continue
        missing_countries.append(country_key)

    if not selected_pairs:
        raise RuntimeError("No country overlap between PET imports and risk reference.")

    selected_cols = [col for _, col in selected_pairs]
    imports = pet_df[selected_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0)
    imports = imports.clip(lower=0.0)
    imports.columns = [country_key for country_key, _ in selected_pairs]

    dates = pd.DataFrame({"Date": pet_df["Date"]}).reset_index(drop=True)
    imports = imports.reset_index(drop=True)
    return dates, imports, missing_countries, selected_pairs


def weighted_from_imports_and_risk_matrix(
    imports: pd.DataFrame,
    risk_matrix: pd.DataFrame,
) -> pd.Series:
    aligned_risk = risk_matrix.reindex(index=imports.index, columns=imports.columns)
    numer = (imports * aligned_risk).sum(axis=1, min_count=1)
    denom = imports.where(aligned_risk.notna(), 0.0).sum(axis=1)
    values = np.where(denom > 0, numer / denom, np.nan)
    return pd.Series(values, index=imports.index)


def build_static_weighted_risk(
    risk_ref: pd.DataFrame,
    dates: pd.DataFrame,
    imports: pd.DataFrame,
    missing_pet: List[str],
) -> pd.DataFrame:
    static_scores = dict(
        zip(
            risk_ref["country_key"],
            risk_ref["country_risk_score_normalized_0_100"],
        )
    )
    risk_row = pd.Series(static_scores, index=imports.columns, dtype=float)
    risk_matrix = pd.DataFrame(
        np.tile(risk_row.to_numpy(), (len(imports), 1)),
        columns=imports.columns,
        index=imports.index,
    )
    weighted = weighted_from_imports_and_risk_matrix(imports, risk_matrix)
    out = dates.copy()
    out["risques P.nev"] = weighted
    out.to_csv(OUT_DIR / "weighted_country_risk_monthly.csv", index=False)
    pd.DataFrame(
        {
            "matched_country_count": [imports.shape[1]],
            "missing_country_count": [len(missing_pet)],
            "missing_country_keys": [";".join(missing_pet)],
        }
    ).to_csv(OUT_DIR / "weighted_country_risk_coverage.csv", index=False)
    return out


def acled_event_weight(event_type: str) -> float:
    event = str(event_type).lower().strip()
    if event == "battles":
        return 3.0
    if event in {"violence against civilians", "explosions/remote violence"}:
        return 2.5
    if event == "riots":
        return 1.5
    if event in {"protests", "strategic developments"}:
        return 1.0
    return 1.0


def parse_acled_payload(payload: object) -> List[dict]:
    if isinstance(payload, dict):
        for key in ("data", "results", "result"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
        return []
    if isinstance(payload, list):
        # Some endpoints return [meta, data]
        if len(payload) == 2 and isinstance(payload[1], list):
            return payload[1]
        if all(isinstance(item, dict) for item in payload):
            return payload
    return []


def build_acled_auth_context() -> Tuple[Dict[str, str], Dict[str, str]]:
    acled_email = os.getenv("ACLED_EMAIL")
    acled_password = os.getenv("ACLED_PASSWORD")
    if acled_email and acled_password:
        token_resp = requests.post(
            ACLED_OAUTH_TOKEN_URL,
            data={
                "username": acled_email,
                "password": acled_password,
                "grant_type": "password",
                "client_id": "acled",
                "scope": "authenticated",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=60,
        )
        token_resp.raise_for_status()
        token_payload = token_resp.json()
        access = token_payload.get("access_token")
        if not access:
            raise RuntimeError("ACLED OAuth succeeded but no access_token was returned.")
        headers = {"Authorization": f"Bearer {access}"}
        params = {"_format": "json"}
        return headers, params

    raise RuntimeError(
        "ACLED credentials missing. Set ACLED_EMAIL and ACLED_PASSWORD."
    )


def fetch_acled_country_monthly_scores(
    risk_ref: pd.DataFrame,
) -> Tuple[pd.DataFrame | None, List[str]]:
    try:
        auth_headers, auth_params = build_acled_auth_context()
    except Exception as exc:
        print(str(exc))
        return None, []

    all_rows: List[pd.DataFrame] = []
    failed_countries: List[str] = []

    for row in risk_ref.itertuples(index=False):
        params = {
            **auth_params,
            "terms": "accept",
            "country": row.country_name,
            "event_date": f"{START_DATE.date()}|{END_DATE.date()}",
            "event_date_where": "BETWEEN",
            "fields": "event_date|event_type|fatalities|country",
            "limit": 0,
        }
        try:
            resp = requests.get(ACLED_OAUTH_BASE_URL, params=params, headers=auth_headers, timeout=60)
            resp.raise_for_status()
            events = parse_acled_payload(resp.json())
        except Exception:
            failed_countries.append(row.country_key)
            continue

        events_df = pd.DataFrame(events)
        if events_df.empty:
            monthly = pd.DataFrame({"Date": MONTH_INDEX})
            monthly["acled_event_score_raw"] = 0.0
        else:
            events_df["Date"] = pd.to_datetime(
                events_df.get("event_date"), errors="coerce"
            )
            events_df = events_df.dropna(subset=["Date"]).copy()
            events_df["Date"] = events_df["Date"].dt.to_period("M").dt.to_timestamp()
            events_df["fatalities"] = pd.to_numeric(
                events_df.get("fatalities"), errors="coerce"
            ).fillna(0.0)
            events_df["etype_weight"] = events_df.get("event_type").map(acled_event_weight)
            events_df["event_score"] = events_df["etype_weight"] * (
                1.0 + np.log1p(events_df["fatalities"].clip(lower=0.0))
            )
            monthly = (
                events_df.groupby("Date", as_index=False)["event_score"]
                .sum()
                .rename(columns={"event_score": "acled_event_score_raw"})
            )
            monthly = pd.DataFrame({"Date": MONTH_INDEX}).merge(monthly, on="Date", how="left")
            monthly["acled_event_score_raw"] = monthly["acled_event_score_raw"].fillna(0.0)

        min_raw = monthly["acled_event_score_raw"].min()
        max_raw = monthly["acled_event_score_raw"].max()
        if max_raw > min_raw:
            monthly["acled_risk_score_0_100"] = (
                100.0 * (monthly["acled_event_score_raw"] - min_raw) / (max_raw - min_raw)
            )
        else:
            monthly["acled_risk_score_0_100"] = 0.0

        monthly["country_key"] = row.country_key
        monthly["iso3"] = row.iso3
        monthly["country_name"] = row.country_name
        all_rows.append(monthly)

    if not all_rows:
        raise RuntimeError("ACLED requests failed for all countries.")

    country_monthly = pd.concat(all_rows, ignore_index=True)
    country_monthly.to_csv(OUT_DIR / "acled_country_monthly_risk.csv", index=False)

    pd.DataFrame(
        {
            "api_failed_country_count": [len(failed_countries)],
            "api_failed_country_keys": [";".join(sorted(set(failed_countries)))],
        }
    ).to_csv(OUT_DIR / "acled_api_coverage.csv", index=False)

    return country_monthly, failed_countries


def build_acled_weighted_risk(
    dates: pd.DataFrame,
    imports: pd.DataFrame,
    selected_pairs: List[Tuple[str, str]],
    acled_country_monthly: pd.DataFrame | None,
) -> pd.DataFrame | None:
    if acled_country_monthly is None:
        return None

    pivot = acled_country_monthly.pivot(
        index="Date", columns="country_key", values="acled_risk_score_0_100"
    ).sort_index()

    # Align to PET date rows.
    pivot = pivot.reindex(pd.DatetimeIndex(dates["Date"]))
    pivot = pivot.reset_index(drop=True)

    risk_matrix = pivot.reindex(columns=imports.columns)
    weighted = weighted_from_imports_and_risk_matrix(imports, risk_matrix)

    out = dates.copy()
    out["risques P.nev"] = weighted
    out.to_csv(OUT_DIR / "weighted_country_risk_monthly_acled.csv", index=False)

    countries_without_acled = [
        country_key
        for country_key, _ in selected_pairs
        if country_key not in set(acled_country_monthly["country_key"])
    ]
    pd.DataFrame(
        {
            "matched_country_count": [imports.shape[1]],
            "countries_with_acled_data": [acled_country_monthly["country_key"].nunique()],
            "countries_without_acled_data_count": [len(countries_without_acled)],
            "countries_without_acled_data": [";".join(countries_without_acled)],
        }
    ).to_csv(OUT_DIR / "weighted_country_risk_coverage_acled.csv", index=False)
    return out


def fetch_corruption_series(country_code: str = "USA") -> pd.DataFrame:
    candidate_urls = [
        f"https://api.worldbank.org/v2/country/{country_code}/indicator/GOV_WGI_CC.SC?format=json&per_page=1000",
        f"https://api.worldbank.org/v2/sources/3/country/{country_code}/indicator/CC.EST?format=json&per_page=1000",
    ]
    rows = None
    for url in candidate_urls:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        payload = response.json()
        if (
            isinstance(payload, list)
            and len(payload) >= 2
            and isinstance(payload[1], list)
            and payload[1]
        ):
            rows = payload[1]
            break
    if rows is None:
        raise RuntimeError("Could not fetch corruption annual data from World Bank API.")

    items = []
    for row in rows:
        year = row.get("date")
        value = row.get("value")
        if value is None:
            continue
        year_int = int(year)
        if 2015 <= year_int <= 2023:
            items.append({"year": year_int, "Id.Corruption": float(value)})

    yearly = pd.DataFrame(items).sort_values("year")
    monthly = pd.DataFrame({"Date": MONTH_INDEX})
    monthly["year"] = monthly["Date"].dt.year
    monthly = monthly.merge(yearly, on="year", how="left").drop(columns=["year"])
    monthly.to_csv(OUT_DIR / "corruption_monthly_from_api.csv", index=False)
    return monthly


def build_ppi_monthly_variation() -> pd.DataFrame:
    ppi_df = pd.read_csv(PPI_CSV)
    ppi_df["Date"] = pd.to_datetime(ppi_df["observation_date"])
    ppi_df["WPU056"] = pd.to_numeric(ppi_df["WPU056"], errors="coerce")
    ppi_df = ppi_df.sort_values("Date")
    ppi_df["Inflation PPI.E"] = ppi_df["WPU056"].pct_change(1) * 100.0
    ppi_df = ppi_df[(ppi_df["Date"] >= START_DATE) & (ppi_df["Date"] <= END_DATE)]
    out = ppi_df[["Date", "Inflation PPI.E"]].copy()
    out.to_csv(OUT_DIR / "ppi_monthly_variation.csv", index=False)
    return out


def load_base_dataframe() -> pd.DataFrame:
    df = pd.read_excel(TEST_XLSX, sheet_name="Tests", header=5)
    keep_cols = [
        "Date",
        "GPI",
        "Id.Corruption",
        "GPR",
        "Fossile%/TT",
        "risques P.nev",
        "(prod-besoin)/prod",
        "Inflation PPI.E",
        "Taux directeurs",
        "dette%PIB",
    ]
    df = df[keep_cols].copy()
    df["Date"] = pd.to_datetime(df["Date"])
    for col in keep_cols[1:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df[(df["Date"] >= START_DATE) & (df["Date"] <= END_DATE)].sort_values("Date")


def fill_debt_quarterly_to_monthly(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["dette%PIB"] = out["dette%PIB"].ffill(limit=2)
    return out


@dataclass
class GroupConfig:
    name: str
    columns: List[str]
    csv_name: str
    fig_name: str


def correlation_matrix(df: pd.DataFrame, cols: List[str]) -> pd.DataFrame:
    return df[cols].corr(method="pearson")


def save_heatmap(matrix: pd.DataFrame, title: str, fig_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(matrix.to_numpy(), cmap="coolwarm", vmin=-1, vmax=1)
    ax.set_xticks(range(len(matrix.columns)))
    ax.set_yticks(range(len(matrix.index)))
    ax.set_xticklabels(matrix.columns, rotation=45, ha="right")
    ax.set_yticklabels(matrix.index)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            ax.text(j, i, f"{matrix.iloc[i, j]:.2f}", ha="center", va="center", color="black")
    ax.set_title(title)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(fig_path, dpi=180)
    plt.close(fig)


def run_correlation_exports(merged: pd.DataFrame, suffix: str = "") -> None:
    dataset_name = "monthly_dataset_ready.csv" if not suffix else f"monthly_dataset_ready{suffix}.csv"
    merged.to_csv(OUT_DIR / dataset_name, index=False)

    groups = [
        GroupConfig("Rouges", ["GPR", "GPI", "Id.Corruption"], "corr_rouges.csv", "heatmap_corr_rouges.png"),
        GroupConfig(
            "Bleus",
            ["Inflation PPI.E", "Taux directeurs", "dette%PIB"],
            "corr_bleus.csv",
            "heatmap_corr_bleus.png",
        ),
        GroupConfig(
            "Verts",
            ["Fossile%/TT", "risques P.nev", "(prod-besoin)/prod"],
            "corr_verts.csv",
            "heatmap_corr_verts.png",
        ),
    ]

    for group in groups:
        corr = correlation_matrix(merged, group.columns)
        csv_name = group.csv_name if not suffix else group.csv_name.replace(".csv", f"{suffix}.csv")
        fig_name = group.fig_name if not suffix else group.fig_name.replace(".png", f"{suffix}.png")
        corr.to_csv(OUT_DIR / csv_name)
        save_heatmap(corr, f"Matrice de corrélation - {group.name}{suffix}", FIG_DIR / fig_name)

    aggregate_df = pd.DataFrame({"Date": merged["Date"]})
    aggregate_df["Agregat_politique"] = (
        zscore(merged["GPR"]) + zscore(merged["GPI"]) + zscore(merged["Id.Corruption"])
    ) / 3.0
    aggregate_df["Agregat_logistique"] = (
        zscore(merged["Fossile%/TT"])
        + zscore(merged["risques P.nev"])
        + zscore(merged["(prod-besoin)/prod"])
    ) / 3.0
    aggregate_df["Agregat_fin_nationale"] = (
        zscore(merged["Inflation PPI.E"])
        + zscore(merged["Taux directeurs"])
        + zscore(merged["dette%PIB"])
    ) / 3.0

    agg_name = "aggregate_series.csv" if not suffix else f"aggregate_series{suffix}.csv"
    corr_name = "corr_aggregats.csv" if not suffix else f"corr_aggregats{suffix}.csv"
    fig_name = "heatmap_corr_aggregats.png" if not suffix else f"heatmap_corr_aggregats{suffix}.png"
    aggregate_df.to_csv(OUT_DIR / agg_name, index=False)
    agg_corr = correlation_matrix(
        aggregate_df,
        ["Agregat_politique", "Agregat_logistique", "Agregat_fin_nationale"],
    )
    agg_corr.to_csv(OUT_DIR / corr_name)
    save_heatmap(agg_corr, f"Matrice de corrélation - Agrégats{suffix}", FIG_DIR / fig_name)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    load_dotenv_file(ROOT / ".env")

    base = load_base_dataframe()
    risk_ref = load_risk_reference()
    dates, imports, missing_pet, selected_pairs = load_pet_import_matrix(risk_ref)

    static_risk = build_static_weighted_risk(risk_ref, dates, imports, missing_pet)
    corruption_monthly = fetch_corruption_series(country_code="USA")
    ppi_monthly = build_ppi_monthly_variation()

    merged_static = base.merge(static_risk, on="Date", how="left", suffixes=("", "_newrisk"))
    merged_static["risques P.nev"] = merged_static["risques P.nev_newrisk"]
    merged_static = merged_static.drop(columns=["risques P.nev_newrisk"])
    merged_static = merged_static.merge(corruption_monthly, on="Date", how="left", suffixes=("", "_newcorr"))
    merged_static["Id.Corruption"] = merged_static["Id.Corruption_newcorr"]
    merged_static = merged_static.drop(columns=["Id.Corruption_newcorr"])
    merged_static = merged_static.merge(ppi_monthly, on="Date", how="left", suffixes=("", "_newppi"))
    merged_static["Inflation PPI.E"] = merged_static["Inflation PPI.E_newppi"]
    merged_static = merged_static.drop(columns=["Inflation PPI.E_newppi"])
    merged_static = fill_debt_quarterly_to_monthly(merged_static)

    run_correlation_exports(merged_static, suffix="")

    acled_country_monthly, _failed_countries = fetch_acled_country_monthly_scores(risk_ref)
    acled_weighted = build_acled_weighted_risk(dates, imports, selected_pairs, acled_country_monthly)

    if acled_weighted is not None:
        merged_acled = base.merge(acled_weighted, on="Date", how="left", suffixes=("", "_newrisk"))
        merged_acled["risques P.nev"] = merged_acled["risques P.nev_newrisk"]
        merged_acled = merged_acled.drop(columns=["risques P.nev_newrisk"])
        merged_acled = merged_acled.merge(corruption_monthly, on="Date", how="left", suffixes=("", "_newcorr"))
        merged_acled["Id.Corruption"] = merged_acled["Id.Corruption_newcorr"]
        merged_acled = merged_acled.drop(columns=["Id.Corruption_newcorr"])
        merged_acled = merged_acled.merge(ppi_monthly, on="Date", how="left", suffixes=("", "_newppi"))
        merged_acled["Inflation PPI.E"] = merged_acled["Inflation PPI.E_newppi"]
        merged_acled = merged_acled.drop(columns=["Inflation PPI.E_newppi"])
        merged_acled = fill_debt_quarterly_to_monthly(merged_acled)
        run_correlation_exports(merged_acled, suffix="_acled")

        comparison = merged_static[["Date", "risques P.nev"]].rename(
            columns={"risques P.nev": "risk_baseline_static"}
        )
        comparison = comparison.merge(
            merged_acled[["Date", "risques P.nev"]].rename(columns={"risques P.nev": "risk_acled"}),
            on="Date",
            how="left",
        )
        comparison.to_csv(OUT_DIR / "risk_series_comparison_static_vs_acled.csv", index=False)

    with (OUT_DIR / "README_methodo_acled.md").open("w", encoding="utf-8") as f:
        f.write(
            "# Méthodologie ACLED\n\n"
            "- Fréquence: mensuelle, 2015-01 à 2023-12.\n"
            "- Baseline: risque pays statique pondéré par parts d'import PET (`weighted_country_risk_monthly.csv`).\n"
            "- Variante ACLED: score mensuel pays construit depuis l'API ACLED, puis pondéré par parts d'import PET.\n"
            "- Score événement ACLED: `weight(event_type) * (1 + log(1 + fatalities))`.\n"
            "- Normalisation ACLED: min-max 0-100 par pays sur la période.\n"
            "- Corrélations exportées pour baseline + suffixe `_acled` pour la variante ACLED.\n"
            "- Auth ACLED requise: `ACLED_EMAIL` + `ACLED_PASSWORD` (OAuth).\n"
        )

    print("Build complete (baseline + ACLED if credentials provided).")
    print(f"Outputs: {OUT_DIR}")
    print(f"Figures: {FIG_DIR}")


if __name__ == "__main__":
    main()
