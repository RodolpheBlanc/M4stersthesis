#!/usr/bin/env python3
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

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
    month = month_map[month_txt]
    year = int(year_txt)
    return pd.Timestamp(year=year, month=month, day=1)


def zscore(series: pd.Series) -> pd.Series:
    std = series.std(ddof=0)
    if std == 0 or np.isnan(std):
        return pd.Series(np.nan, index=series.index)
    return (series - series.mean()) / std


def normalize_country_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def build_country_risk_weighted() -> pd.DataFrame:
    risk_df = pd.read_csv(RISK_CSV)
    risk_df["country_key"] = risk_df["country_name"].map(normalize_country_name)
    risk_map = dict(
        zip(
            risk_df["country_key"],
            risk_df["country_risk_score_normalized_0_100"],
        )
    )

    alias_map = {
        "united republic of tanzania": "tanzania",
        "turkey": "turkiye",
        "myanmar": "burma",
        "northern cyprus": "cyprus",
        "somaliland": "somalia",
        "south africa": "south africa",
        "united arab emirates": "united arab emirates",
    }
    for src, dst in alias_map.items():
        if src in risk_map:
            risk_map[dst] = risk_map[src]

    pet_df = pd.read_csv(PET_CSV, sep=";", header=2, encoding="latin1")
    pet_df = pet_df.rename(columns={pet_df.columns[0]: "Date"})
    pet_df["Date"] = pet_df["Date"].map(parse_fr_month)
    pet_df = pet_df[(pet_df["Date"] >= START_DATE) & (pet_df["Date"] <= END_DATE)].copy()

    country_columns: Dict[str, str] = {}
    for col in pet_df.columns:
        m = re.match(
            r"U\.S\. Imports from (.+) of Crude Oil and Petroleum Products",
            str(col),
        )
        if m:
            country_name = m.group(1).strip()
            country_columns[normalize_country_name(country_name)] = col

    selected_pairs: List[tuple[str, str]] = []
    missing_risk_countries: List[str] = []
    for country_key in sorted(set(risk_df["country_key"])):
        if country_key in country_columns:
            selected_pairs.append((country_key, country_columns[country_key]))
        elif country_key in alias_map and alias_map[country_key] in country_columns:
            selected_pairs.append((country_key, country_columns[alias_map[country_key]]))
        else:
            missing_risk_countries.append(country_key)

    if not selected_pairs:
        raise RuntimeError("No common countries between risk file and PET import file.")

    selected_cols = [c for _, c in selected_pairs]
    imports = pet_df[selected_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0)
    imports = imports.clip(lower=0)

    risk_values = np.array([float(risk_map[k]) for k, _ in selected_pairs], dtype=float)

    totals = imports.sum(axis=1)
    weighted = np.where(
        totals.to_numpy() > 0,
        (imports.to_numpy() * risk_values).sum(axis=1) / totals.to_numpy(),
        np.nan,
    )

    out = pd.DataFrame({"Date": pet_df["Date"], "risques P.nev": weighted})
    out.to_csv(OUT_DIR / "weighted_country_risk_monthly.csv", index=False)

    coverage = pd.DataFrame(
        {
            "matched_country_count": [len(selected_pairs)],
            "missing_country_count": [len(missing_risk_countries)],
            "missing_country_keys": [";".join(missing_risk_countries)],
        }
    )
    coverage.to_csv(OUT_DIR / "weighted_country_risk_coverage.csv", index=False)

    return out


def fetch_corruption_series(country_code: str = "USA") -> pd.DataFrame:
    # World Bank - annual corruption score (0-100 scale).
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

    if not items:
        raise RuntimeError("No annual corruption data found for 2015-2023.")

    yearly = pd.DataFrame(items).sort_values("year")
    monthly = pd.DataFrame(
        {
            "Date": pd.date_range(START_DATE, END_DATE, freq="MS"),
        }
    )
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
    for c in keep_cols[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[(df["Date"] >= START_DATE) & (df["Date"] <= END_DATE)].sort_values("Date")
    return df


def fill_debt_quarterly_to_monthly(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    # Copy each quarterly observation to the next 2 months.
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
            val = matrix.iloc[i, j]
            ax.text(j, i, f"{val:.2f}", ha="center", va="center", color="black")
    ax.set_title(title)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(fig_path, dpi=180)
    plt.close(fig)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    base = load_base_dataframe()

    risk_monthly = build_country_risk_weighted()
    corruption_monthly = fetch_corruption_series(country_code="USA")
    ppi_monthly = build_ppi_monthly_variation()

    merged = base.merge(risk_monthly, on="Date", how="left", suffixes=("", "_newrisk"))
    merged["risques P.nev"] = merged["risques P.nev_newrisk"]
    merged = merged.drop(columns=["risques P.nev_newrisk"])

    merged = merged.merge(corruption_monthly, on="Date", how="left", suffixes=("", "_newcorr"))
    merged["Id.Corruption"] = merged["Id.Corruption_newcorr"]
    merged = merged.drop(columns=["Id.Corruption_newcorr"])

    merged = merged.merge(ppi_monthly, on="Date", how="left", suffixes=("", "_newppi"))
    merged["Inflation PPI.E"] = merged["Inflation PPI.E_newppi"]
    merged = merged.drop(columns=["Inflation PPI.E_newppi"])

    merged = fill_debt_quarterly_to_monthly(merged)
    merged.to_csv(OUT_DIR / "monthly_dataset_ready.csv", index=False)

    groups = [
        GroupConfig(
            name="Rouges",
            columns=["GPR", "GPI", "Id.Corruption"],
            csv_name="corr_rouges.csv",
            fig_name="heatmap_corr_rouges.png",
        ),
        GroupConfig(
            name="Bleus",
            columns=["Inflation PPI.E", "Taux directeurs", "dette%PIB"],
            csv_name="corr_bleus.csv",
            fig_name="heatmap_corr_bleus.png",
        ),
        GroupConfig(
            name="Verts",
            columns=["Fossile%/TT", "risques P.nev", "(prod-besoin)/prod"],
            csv_name="corr_verts.csv",
            fig_name="heatmap_corr_verts.png",
        ),
    ]

    for group in groups:
        corr = correlation_matrix(merged, group.columns)
        corr.to_csv(OUT_DIR / group.csv_name)
        save_heatmap(corr, f"Matrice de corrélation - {group.name}", FIG_DIR / group.fig_name)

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

    aggregate_df.to_csv(OUT_DIR / "aggregate_series.csv", index=False)
    agg_corr = correlation_matrix(
        aggregate_df,
        ["Agregat_politique", "Agregat_logistique", "Agregat_fin_nationale"],
    )
    agg_corr.to_csv(OUT_DIR / "corr_aggregats.csv")
    save_heatmap(
        agg_corr,
        "Matrice de corrélation - Agrégats",
        FIG_DIR / "heatmap_corr_aggregats.png",
    )

    with (OUT_DIR / "README_methodo.md").open("w", encoding="utf-8") as f:
        f.write(
            "# Méthodologie\n\n"
            "- Fréquence de travail: mensuelle (2015-01 à 2023-12).\n"
            "- `risques P.nev`: moyenne pondérée mensuelle des scores pays par part d'imports pétrochimiques U.S.\n"
            "  pour les pays présents dans `country_risk_scores.csv`.\n"
            "- `Id.Corruption`: API World Bank (indicateur `CC.EST`, annuel), répété sur les 12 mois de l'année.\n"
            "  (priorité à `GOV_WGI_CC.SC` en 0-100).\n"
            "- `Inflation PPI.E`: variation mensuelle en pourcentage de `WPU056` (`pct_change(1) * 100`).\n"
            "- `dette%PIB`: série trimestrielle convertie mensuelle via copie sur 3 mois (forward-fill limité à 2).\n"
            "- Corrélations: Pearson.\n"
            "- Agrégats: moyenne des z-scores au sein de chaque bloc (politique, logistique, finance nationale).\n"
        )

    print("Build complete.")
    print(f"Dataset: {OUT_DIR / 'monthly_dataset_ready.csv'}")
    print(f"Matrices: {OUT_DIR}")
    print(f"Heatmaps: {FIG_DIR}")


if __name__ == "__main__":
    main()
