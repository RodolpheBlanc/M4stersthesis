# Méthodologie

- Fréquence de travail: mensuelle (2015-01 à 2023-12).
- `risques P.nev`: moyenne pondérée mensuelle des scores pays par part d'imports pétrochimiques U.S.
  pour les pays présents dans `country_risk_scores.csv`.
- `Id.Corruption`: API World Bank (indicateur `CC.EST`, annuel), répété sur les 12 mois de l'année.
  (priorité à `GOV_WGI_CC.SC` en 0-100).
- `Inflation PPI.E`: variation mensuelle en pourcentage de `WPU056` (`pct_change(1) * 100`).
- `dette%PIB`: série trimestrielle convertie mensuelle via copie sur 3 mois (forward-fill limité à 2).
- Corrélations: Pearson.
- Agrégats: moyenne des z-scores au sein de chaque bloc (politique, logistique, finance nationale).
