# India domestic passenger traffic

Measured 2026-11-26. This continues and supersedes the acquisition stop recorded
in [the initial availability audit](dgca-availability.md), after authorization
for the official portal's configured asset host.

## Sources and coverage

Source: Directorate General of Civil Aviation, Government of India.
The [official portal](https://www.dgca.gov.in/digigov-portal/) lists annual
operator/Total Domestic workbooks and monthly domestic city-pair reports.
Only files linked from those pages were downloaded, from
`public-prd-dgca.s3.ap-south-1.amazonaws.com`. No mirrors were used.

- **94 consecutive months, January 2019–October 2026**; no missing months.
- **102 traffic files / 13,456,493 bytes**: 92 monthly XLSX, two monthly PDF,
  and eight annual Total Domestic XLSX workbooks.
- 17 additional catalogue responses, plus the seven responses retained during
  the initial audit. All retained source responses total **13,690,078 bytes**,
  well below the 150,000,000-byte cap. Generated receipts are additional small
  local files; the raw folder was approximately 14 MB at verification.
- **106,157 directional route-month rows, 3,701 distinct directional labels**.
  A label is a published city/airport string, not a verified airport identifier.

`artifacts/public-data/raw/dgca/SOURCES.md` records every response's URL,
retrieval date, SHA-256 and byte length. Traffic receipts also record the
official portal page and resolved S3 URL. `inventory.json` records all listed
months and the two XLSX 403 responses. For May 2021 and May 2024, the portal's
PDF alternative was used successfully. Catalogue HTML comments are ignored;
unpublished November/December 2026 placeholder rows are not treated as data.

The [DGCA copyright policy](https://www.dgca.gov.in/digigov-portal/jsp/dgca/footerLink/WebsitePolicy.jsp)
allows accurate reproduction with prominent source acknowledgement and
restrictions on misleading/derogatory use; third-party copyright is excluded.
A separate Government Open Data License grant was not verified.

## Mapping and quality

`dgca.py` reads cached XLSX values through standard-library ZIP/XML handling.
The two PDFs use the already-installed **Xpdf pdftotext 4.06**, in `-raw`
mode. The layout-mode extraction misaligns some rows and is not used.
No package or executable was installed. Preparation on another machine needs
`pdftotext` on PATH when using the two PDF alternatives. No renderer was
available here; PDF parsing is checked through contiguous serial numbers,
unambiguous city-label splits and exact passenger-total conservation.

| Raw field | Tidy field / treatment |
| --- | --- |
| Portal month, checked against report title | `month`, first calendar day |
| CITY 1 / CITY 2, passengers TO CITY 2 | `origin` / `destination`, directional `series`, `passengers` |
| Passengers FROM CITY 2 | Reverse directional row |
| Passenger counts, IN NUMBER | `passengers`, nonnegative int64 persons |
| Missing city-pair capacity fields | `seats`, `asks`, `load_factor` remain null |
| Total Domestic passenger counts | Separate national scheduled-domestic monthly table |
| Total Domestic available seat/passenger kilometres, IN THOUSAND | `asks` / `rpk`, float64 kilometres, multiplied by 1,000 |
| Total Domestic passenger load factor, IN % | `load_factor`, fraction, divided by 100; checked against RPK/ASK |
| S3 Last-Modified, with ETag matching file MD5 | `available_on`, no earlier than month completion |

Every monthly route sum equals its own report's published total exactly.
The separate Total Domestic workbooks disagree in six months; these values
are retained and flagged, without rescaling routes:

| Month | City-pair sum | Total Domestic | Difference | Relative difference |
| --- | ---: | ---: | ---: | ---: |
| 2020-06 | 1,976,228 | 1,979,472 | −3,244 | −0.1639% |
| 2020-07 | 2,101,122 | 2,102,854 | −1,732 | −0.0824% |
| 2020-08 | 2,824,787 | 2,826,148 | −1,361 | −0.0482% |
| 2024-08 | 13,130,447 | 13,130,699 | −252 | −0.0019% |
| 2025-01 | 14,609,644 | 14,702,387 | −92,743 | −0.6308% |
| 2025-02 | 14,042,640 | 14,118,495 | −75,855 | −0.5373% |

All normalization rules and manual interventions:

1. Uppercase city strings and collapse whitespace. Preserve spelling changes
   and airport qualifiers; no speculative airport alias map is applied.
2. Interpret **2,432 passenger dash cells** as zero, conditional on exact
   reconciliation with the source total. Blank numeric cells are rejected.
3. Round **501 floating-point residue cells** only within 0.000001 persons of
   an integer. Substantive fractional counts are rejected.
4. Accept TOTAL/TOTALS in either passenger column, text or numeric serials,
   and formatting-only cells outside the table. Passenger units stay persons
   across all reports; an unknown unit/header causes an error.
5. Sum **27 duplicate directional rows** after label normalization: one in
   January 2025 and 26 in December 2025. Preserve total passenger mass.
6. Preserve the January 2025 published Hyderabad-to-Hyderabad anomaly
   (two raw directional rows, two passengers after aggregation) in the tidy
   observations; exclude self-routes from forecasting.
7. **One manual PDF extraction fix:** May 2021 row 103 has
   `BIDAR AIRPORT, KARNATAKA465` without a separator. Insert the separator
   before the published count 465. No passenger value is changed.

Per-file counts, all 94 total comparisons, source failures and units are in
`artifacts/public-data/canonical/dgca/quality.json`. Missing route/month rows
remain missing, rather than inferred zero traffic. Route entry/exit and the
2026 label changes therefore affect evaluation coverage.

## Monthly evaluation

The weekly forecasting entry point assumes weekly pickup/canonical inventory
tables and cannot honestly consume monthly traffic counts. The monthly
driver reuses the existing LightGBM quantile defaults, log-demand approach
and seed 7. It fits pooled direct 1/2/3-month forecasts, sharing information
across route series, with visible recent-demand scale, lags, target month,
days per month, trend and categorical route. Settings are fixed: 150 rounds,
31 leaves, minimum 80 observations per leaf, one CPU thread. No held-out
metric was used to tune these settings.

Training labels and every historical lag are masked by the corresponding
file-version timestamp and decision month end. ETags were checked against
the downloaded bytes before storing Last-Modified. **S3 timestamps are a
publication proxy, not proof of historical public release or portal-link
availability.** Earlier overwritten vintages and initial release dates are
unverified, so this is a version-aware retrospective evaluation with strict
temporal masking, not a fully audited historical publication replay.

COVID **2020–2021 is excluded from targets and all demand lags**, while the
raw observations remain available for quality checks. The shutdown/recovery
regime is outside this normal-demand benchmark; no interpolation bridges it.
These scores do not establish performance during another shutdown.

Quarterly expanding origins are requested from December 2023 through July
2026. Eight are scored: June/September/December 2024, March/June/September
2025, and March/June 2026. December 2023 and March 2024 have fewer than 24
usable non-COVID training months. December 2025 has no route with a source
version available within the previous three months; it is also skipped.
Each scored origin predicts the following three calendar months.

There are **26,806 scored rows per model, 2,000 directional labels, 24 target
months between July 2024 and September 2026**, representing **94.50% of the
passengers in those target-month city-pair reports**. January–March 2026
has no scored origin. Of 32,532 candidate forecasts at the scored origins,
5,726 have no matching published future route row and are not scored.
Their forecasts are retained in `predictions.parquet` alongside the scored
rows, for **32,532 prospective forecasts per model**.
This exclusion can understate error from route closure. Unseen routes are
not retrospectively inserted into an earlier origin's candidate set.

Seasonal naive uses the same route/target month a year earlier when visible;
otherwise it uses the latest visible observation among the preceding three
months (4,338 fallback rows). Moving average uses the available observations
in those three calendar slots. Baseline intervals are empirical P10/P90 log
residuals from earlier visible training examples, separately by horizon.
LightGBM reports its raw sorted quantiles, without fitting calibration to
the scored folds. WAPE is passenger-weighted; interval coverage is row-weighted.

| Model | Overall WAPE | H1 WAPE | H2 WAPE | H3 WAPE | Overall P10–P90 coverage |
| --- | ---: | ---: | ---: | ---: | ---: |
| LightGBM, without festivals | **15.89%** | 14.96% | 16.62% | 16.07% | 65.67% |
| LightGBM, with festivals | 16.10% | 15.26% | 16.76% | 16.27% | 65.47% |
| Seasonal naive, with fallback | 18.24% | 17.81% | 18.65% | 18.25% | 80.00% |
| Moving average | 17.20% | 16.11% | 17.39% | 18.10% | 78.71% |

| Model | H1 coverage | H2 coverage | H3 coverage |
| --- | ---: | ---: | ---: |
| LightGBM, without festivals | 68.05% | 65.29% | 63.64% |
| LightGBM, with festivals | 67.50% | 65.18% | 63.72% |
| Seasonal naive, with fallback | 80.14% | 80.52% | 79.36% |
| Moving average | 79.58% | 78.39% | 78.14% |

The provided India calendar is aggregated into named, target-month intensity
features, including its available Diwali, Holi, Dussehra and national-day
entries. It increases WAPE by **0.21 percentage points**, worsening all three
horizons, so it is **not retained in the selected monthly feature set**.
The original CSV and existing dataset defaults are unchanged. This ablation
is exploratory feature selection, not an independent confirmation of the
selected configuration. The 65.7% LightGBM coverage also shows its intervals
need separate calibration before a risk-sensitive decision application.

## Market Twin seasonality

The `small` preset, seed 7, has **14 domestic flight-block products**.
Its expected pre-capacity demand is reconstructed using the simulator's
same random streams, seasonality, events, growth and shocks. Weekly expected
passenger mass is split evenly over seven days to align calendar months.
Whole simulated years 2024–2026 are normalized separately to annual-mean
monthly indices and then averaged. DGCA uses whole non-COVID years
2019 and 2022–2025; incomplete 2026 is excluded from the real seasonal index.

Before domestic-flight calibration, correlation was **0.6028** and mean
absolute deviation was **0.19234 index units**
(annual monthly mean = 1). This is a national scheduled-traffic comparison
against a selected leisure-heavy route portfolio, not a matched-route fit.

| Month | DGCA index | Twin index before | Applied flight-only multiplier |
| --- | ---: | ---: | ---: |
| Jan | 0.938 | 1.298 | 0.723 |
| Feb | 0.920 | 0.999 | 0.922 |
| Mar | 1.011 | 1.018 | 0.993 |
| Apr | 0.994 | 0.861 | 1.154 |
| May | 1.042 | 0.962 | 1.083 |
| Jun | 0.994 | 0.874 | 1.137 |
| Jul | 0.952 | 0.610 | 1.560 |
| Aug | 0.971 | 0.686 | 1.415 |
| Sep | 0.962 | 0.767 | 1.255 |
| Oct | 1.031 | 1.088 | 0.948 |
| Nov | 1.075 | 1.234 | 0.871 |
| Dec | 1.110 | 1.603 | 0.693 |

The packaged presets set `DynamicsConfig.domestic_flight_monthly_multipliers`
to these twelve rounded `DGCA_index / twin_index` factors. The source sample
is January 2019–October 2026 excluding 2020–2021; only complete years enter
the seasonal index. Each stay week's factor averages the factors for its
seven calendar days, including month boundaries. It multiplies domestic
flight expected pre-capacity demand after destination seasonality, events,
growth and shocks. Hotels and international flight demand retain their
original profiles and expected demand.

For each domestic flight product and year of the stay-week Monday, divide
the adjusted demand by `sum(original * weekly_factor) / sum(original)`.
This preserves each product's annual expected volume, including the
available weeks of partial boundary years. It does not preserve realized
bookings, which also depend on gamma noise, conversion and capacity. Shared
price-seasonality and lead-time profiles are unchanged. Calibrated presets
have new configuration hashes, so regenerate their datasets and baked
responses. Configurations loaded from older manifests retain neutral factors
and their original hashes.

The fresh weekly reconstruction with identical seed/streams measures
**correlation 0.9894161** and **MAD 0.00822883** (target correlation ≥ 0.9).
Monthly indices after calibration, January–December, are
`0.951476, 0.918341, 1.015076, 0.986460, 1.042197, 0.990171,
0.933085, 0.967819, 0.947987, 1.041782, 1.079917, 1.125691`.
Rounding, weekly/monthly boundary allocation and annual normalization explain
the residual gap. This is a descriptive fit to the same national seasonal
reference used to derive the factors, not an independent holdout or matched
route validation. See [paired preset measurements](../public-datasets.md#domestic-flight-seasonality-calibration-2026-11-26)
for regenerated forecast and strategy results.

The offline evaluator's `twin` section now measures the calibrated preset.
Its `proposed_monthly_multiplier` field is the residual ratio against that
preset. The table above records the factors actually used by the presets.

The optional partially synthetic import/backtest is skipped: weekly pickup,
fares, capacity and supplier terms would still be predominantly synthetic.
The monthly real-data forecast evaluation is the supported result.

## Reproduction and verification

```powershell
# Network: only the two authorized source hosts; explicit retrieval date.
.venv\Scripts\python.exe -m optivoyage.data.public.dgca_evaluate --download-on 2026-11-26
# Offline: reuse receipted bytes, prepare tidy tables and repeat the evaluation.
.venv\Scripts\python.exe -m optivoyage.data.public.dgca_evaluate
.venv\Scripts\python.exe -m ruff check --no-cache engine/src/optivoyage/data/public engine/tests/data/public
.venv\Scripts\python.exe -m ruff format --check --no-cache engine/src/optivoyage/data/public engine/tests/data/public
.venv\Scripts\python.exe -m pytest -q -m "not slow" engine/tests/data
```

The command accepts `--raw`, `--canonical` and `--output` paths. Outputs are
gitignored under `artifacts/public-data/`: tidy city pairs, national totals,
quality checks, per-row forecast quantiles and `reports/dgca/evaluation.json`.
Download reuse checks receipts; changed files require explicit review and a
fresh source root rather than silently overwriting observations. All tests
use synthetic XLSX/PDF-text samples and mocked network responses.

Verification on this machine: **19 new tests pass; the full non-slow data
suite passes 84 tests with one deselected**. Ruff lint and format checks pass.
The CLI help path and all 126 retained source hashes/byte lengths were also
checked. Mypy is left for independent verification. The scored metrics are
identical after retaining forecasts for candidates without observed targets.
