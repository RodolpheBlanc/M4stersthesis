# Méthodologie ACLED

- Fréquence: mensuelle, 2015-01 à 2023-12.
- Baseline: risque pays statique pondéré par parts d'import PET (`weighted_country_risk_monthly.csv`).
- Variante ACLED: score mensuel pays construit depuis l'API ACLED, puis pondéré par parts d'import PET.
- Score événement ACLED: `weight(event_type) * (1 + log(1 + fatalities))`.
- Normalisation ACLED: min-max 0-100 par pays sur la période.
- Corrélations exportées pour baseline + suffixe `_acled` pour la variante ACLED.
- Auth ACLED requise: `ACLED_EMAIL` + `ACLED_PASSWORD` (OAuth).
