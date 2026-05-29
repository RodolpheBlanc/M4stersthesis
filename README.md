# Maritime Shortest Route to USA

This project computes, for each available country in the Natural Earth countries dataset, the shortest maritime route toward the best (closest) available US port.

## What is included

- `main.py`: end-to-end pipeline execution.
- `src/data_prep.py`: downloads and parses real port data (Natural Earth) and prepares input files.
- `src/route_solver.py`: computes maritime shortest routes with `searoute`.
- `src/reporting.py`: validation report + HTML preview.
- `src/strategic_points.py`: detects traversed maritime chokepoints from route geometries.
- `src/risk_scoring.py`: ingests chokepoint traffic/incidents and computes chokepoint + country risk scores.

## Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

or

```bash
python3 main.py
```

## Outputs

- `data/output/shortest_routes_to_usa.csv`
- `data/output/routes.geojson`
- `data/output/validation_report.csv`
- `data/output/routes_map.html`
- `data/output/strategic_points_crossed.csv`
- `data/output/strategic_points_summary.csv`
- `data/output/chokepoint_risk_scores.csv`
- `data/output/country_risk_scores.csv`
- `data/output/country_risk_scores_v3_acled.csv` (optional, generated when `ACLED_EMAIL` and `ACLED_PASSWORD` are set)
- `data/output/risk_validation_report.csv`

## Input files

Generated automatically in `data/input/`:

- `countries.csv`: all available countries from Natural Earth (ISO-3 + country name).
- `country_to_ports.csv`: top-ranked real port per country from Natural Earth ports.
- `us_ports.csv`: curated list of major US ports.

## Data ingestion (sources and methods)

### 1) Routing data (countries, ports, maritime path)

- **Countries + ports source**: Natural Earth GeoJSON.
  - Ports: [Natural Earth 10m Ports](https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_10m_ports.geojson)
  - Countries: Natural Earth admin boundaries (downloaded by `src/data_prep.py`)
- **Method**:
  - `src/data_prep.py` downloads/caches raw GeoJSON in `data/raw/`
  - assigns each port to an ISO3 country with point-in-polygon
  - builds `data/input/countries.csv`, `data/input/country_to_ports.csv`, `data/input/us_ports.csv`
- **Routing engine**: [searoute](https://pypi.org/project/searoute/) in `src/route_solver.py` for shortest maritime route and distance.

### 2) Risk model baseline

- **Methodology document**: `data/raw/GEOPOLITICAL_RISKS_IN_MARITIME_SHIPPING_CHALLENGES.pdf`
- **Formula implemented**:
  - `risk_index = traffic_share_percent * avg_annual_disruptions`
  - country score = sum of crossed chokepoint `risk_index` values.
- **V3 extension (optional ACLED blend)**:
  - Baseline country score (0-100) blended with ACLED conflict pressure (2015-2023, 0-100).
  - `country_risk_v3 = (1 - w) * baseline + w * acled`, default `w=0.35`.

### 3) Canonical risk input files

Stored in `data/raw/risk/`:

- `ais_chokepoint_passages.csv`: yearly passages per chokepoint (`chokepoint_code, year, passages_count, source`)
- `incidents_by_chokepoint.csv`: yearly incidents per chokepoint (`chokepoint_code, year, incidents_count, source`)

These two files are the only direct inputs used by `src/risk_scoring.py`.

### 4) Free-source ingestion helper (`src/risk_data_ingest.py`)

Run helper to create source catalog + missing templates:

```bash
.venv/bin/python -m src.risk_data_ingest
```

This generates:

- `data/raw/risk/free_sources_catalog.csv` (candidate sources and extraction hints)
- `data/raw/risk/ais_missing_template.csv`
- `data/raw/risk/incidents_missing_template.csv`

Run automatic free observed ingestion (best effort):

```bash
.venv/bin/python -m src.risk_data_ingest --auto-fetch
```

Auto-fetch currently includes:

- **SUEZ traffic**: Suez Canal Authority annual reports PDF parsing (`source=suez_canal_authority_annual_report_auto`)
- **BAB_EL_MANDEB traffic**: IMF PortWatch ArcGIS `Daily_Chokepoints_Data` aggregation by year (`source=portwatch_daily_chokepoints_data_auto`)
- **TAIWAN_STRAIT incidents**: IMF PortWatch ArcGIS `disruptions_ExportFeatures` filtered on Taiwan keywords, then yearly count (`source=portwatch_disruptions_auto`)
- **Incidents best effort (IMB)**: yearly PDF parsing only when chokepoint label + count is explicit (`source=imb_annual_report_auto`)

Merge behavior for `--auto-fetch`:

- fills only missing `(chokepoint_code, year)` values in canonical files
- does not overwrite existing non-empty values
- keeps traceability via the `source` column.

### 5) Manual completion flow for missing values

After filling values, save as:

- `data/raw/risk/ais_missing_filled.csv`
- `data/raw/risk/incidents_missing_filled.csv`

Then merge into canonical files:

```bash
.venv/bin/python -m src.risk_data_ingest --apply-filled
```

Merge behavior for `--apply-filled`:

- overwrites existing `(chokepoint_code, year)` values only when a non-empty filled value is provided
- keeps untouched rows unchanged
- writes back canonical files sorted by `(chokepoint_code, year)`.

### 6) Coverage and strict mode

- A chokepoint contributes to final country score only if both traffic and incident data exist.
- `data/output/strategic_points_crossed.csv` exposes this with `has_risk_data`.
- In strict free-only mode, no manual/derived incident estimates are injected; missing observations remain unscored.

## Notes

- The first run requires internet access to download dependencies and the ports dataset.
- Then the ports GeoJSON is cached in `data/raw/ne_10m_ports.geojson`.
