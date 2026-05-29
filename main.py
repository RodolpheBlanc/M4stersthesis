from __future__ import annotations

from pathlib import Path

from src.data_prep import prepare_input_files
from src.route_solver import compute_shortest_routes_to_usa
from src.reporting import build_interactive_map, validate_results
from src.strategic_points import export_strategic_points_crossed
from src.risk_scoring import (
    bootstrap_default_risk_inputs,
    compute_chokepoint_risk_scores,
    compute_country_risk_scores,
    compute_country_risk_scores_v3_with_acled,
    export_risk_validation_report,
)


def run_pipeline() -> None:
    root = Path(__file__).resolve().parent
    input_dir = root / "data" / "input"
    output_dir = root / "data" / "output"
    raw_dir = root / "data" / "raw"

    prepared = prepare_input_files(input_dir=input_dir, raw_dir=raw_dir, country_count=0)

    routes_csv_path = output_dir / "shortest_routes_to_usa.csv"
    routes_geojson_path = output_dir / "routes.geojson"
    validation_path = output_dir / "validation_report.csv"
    map_output_path = output_dir / "routes_map.html"
    strategic_points_path = output_dir / "strategic_points_crossed.csv"
    strategic_summary_path = output_dir / "strategic_points_summary.csv"
    risk_raw_dir = raw_dir / "risk"
    chokepoint_risk_scores_path = output_dir / "chokepoint_risk_scores.csv"
    country_risk_scores_path = output_dir / "country_risk_scores.csv"
    country_risk_scores_v3_path = output_dir / "country_risk_scores_v3_acled.csv"
    risk_validation_path = output_dir / "risk_validation_report.csv"

    results_rows, _ = compute_shortest_routes_to_usa(
        countries_path=prepared["countries"],
        country_ports_path=prepared["country_to_ports"],
        us_ports_path=prepared["us_ports"],
        output_csv_path=routes_csv_path,
        output_geojson_path=routes_geojson_path,
    )

    validate_results(results_rows=results_rows, validation_path=validation_path)
    build_interactive_map(
        results_rows=results_rows,
        routes_geojson_path=routes_geojson_path,
        map_output_path=map_output_path,
        max_routes_on_map=80,
    )
    export_strategic_points_crossed(
        routes_geojson_path=routes_geojson_path,
        routes_csv_path=routes_csv_path,
        output_path=strategic_points_path,
        summary_path=strategic_summary_path,
    )
    ais_path, incidents_path = bootstrap_default_risk_inputs(risk_raw_dir=risk_raw_dir)
    compute_chokepoint_risk_scores(
        ais_path=ais_path,
        incidents_path=incidents_path,
        output_path=chokepoint_risk_scores_path,
    )
    _, country_rows = compute_country_risk_scores(
        strategic_points_crossed_path=strategic_points_path,
        chokepoint_risk_scores_path=chokepoint_risk_scores_path,
        enriched_crossed_output_path=strategic_points_path,
        country_output_path=country_risk_scores_path,
    )
    try:
        compute_country_risk_scores_v3_with_acled(
            country_rows=country_rows,
            output_path=country_risk_scores_v3_path,
            acled_weight=0.35,
            start_year=2015,
            end_year=2023,
        )
        print(f"Output ACLED v3 country risk scores CSV: {country_risk_scores_v3_path}")
    except Exception as exc:
        print(f"Skipped ACLED v3 country risk scoring: {exc}")
    export_risk_validation_report(
        chokepoint_risk_scores_path=chokepoint_risk_scores_path,
        country_risk_scores_path=country_risk_scores_path,
        output_path=risk_validation_path,
    )

    print("Pipeline completed.")
    print(f"Input countries file: {prepared['countries']}")
    print(f"Input country to ports file: {prepared['country_to_ports']}")
    print(f"Input US ports file: {prepared['us_ports']}")
    print(f"Output routes CSV: {routes_csv_path}")
    print(f"Output routes GeoJSON: {routes_geojson_path}")
    print(f"Output validation report: {validation_path}")
    print(f"Output map HTML: {map_output_path}")
    print(f"Output strategic points CSV: {strategic_points_path}")
    print(f"Output strategic summary CSV: {strategic_summary_path}")
    print(f"Output chokepoint risk scores CSV: {chokepoint_risk_scores_path}")
    print(f"Output country risk scores CSV: {country_risk_scores_path}")
    print(f"Output risk validation report CSV: {risk_validation_path}")


if __name__ == "__main__":
    run_pipeline()
