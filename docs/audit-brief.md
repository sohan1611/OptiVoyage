# OptiVoyage independent audit brief

**Author** Team CodeSageX

**Repository revision** `2d1de91cb10b4d0b38eae5171c0ecc11107f30a2`

## 1. Purpose

OptiVoyage helps travel inventory buyers, revenue managers, and risk analysts decide which hotel room-night and flight seat allotments to pre-buy, for which destinations and travel weeks, in what quantities, when to buy, and at what selling price. Buyers set a maximum spend. The prototype forecasts demand, produces a feasible buy plan, estimates profit and downside, and lets users rehearse adjustments as bookings arrive. The exact allocator scores portfolios by expected profit minus a weighted conditional value at risk (CVaR) of loss.

The prototype uses a simulated market for its published results. It has no live TBO.com feeds, real supplier ordering, production identity or hosting, or conversational copilot. Demo hosting and optional public-data experiments are described below.

## 2. System overview

| Component | Responsibility |
| --- | --- |
| `engine/` | Python CLI and domain logic for simulated or imported datasets, forecasting, planning, pricing, risk, and evaluation. |
| `api/` | FastAPI adapter, in-process jobs with server-sent events (SSE), SQLAlchemy persistence and Alembic migrations. |
| `web/` | React console using a typed client generated from the OpenAPI contract. Local development can use mock responses. |
| `docker/`, `compose.yaml`, `render.yaml`, `web/vercel.json` | Docker images and local PostgreSQL stack, Render Docker API, and Vercel or Render static console configuration. |
| `.github/workflows/ci.yml` | Linux checks for Python, web, mocked browser flows, and builds of both container images. |

The Market Twin generates bookings, cancellations, searches, quotes, offers, events, and other market signals from seeded inputs. A Parquet store separates observable facts from hidden truth. The engine reconstructs demand censored by sell-outs, builds point-in-time features, fits quantile forecasts, and derives remaining demand, offer economics, and correlated scenarios. Allocation, pricing and risk calculations consume those inputs. The API returns plans and analyses to the console and stores plans, frontiers, finished backtests, and simulation sessions.

Non-oracle decisions use only observable facts available at the decision cutoff, including catalog, known calendar and visible offers for future travel. Seasonal decisions use event history strictly before the decision Monday. Observed-only `DatasetStore` instances reject hidden-table reads. Hidden realized demand, simulator parameters and future event paths are available through explicit evaluation access for recovery scoring, realized strategy evaluation, and hindsight optimization. Live Ops uses a separate reveal boundary that reads hidden inputs internally and exposes only the current simulated week's events to the session. Planners, forecasters, response fitting and operational policies must have no direct access to those hidden inputs. Start the source review in `engine/src/optivoyage/data/store.py`, `engine/src/optivoyage/backtest/point_in_time.py`, and `engine/src/optivoyage/ops/market.py`. [Architecture overview](adr/0001-architecture-overview.md) · [Observable data contract](data/dataset-schema.md)

## 3. Audit environment

Use Linux, WSL, or the Docker images. Linux CI is the reference. Smart App Control on the team's Windows machine has blocked mypy's `librt`, DuckDB, and an OR-Tools DLL. For the native setup use Python 3.14, uv, Node.js 26 and pnpm 11.9.0. Local Playwright uses Microsoft Edge. The CI Playwright image supplies Chromium. Docker checks require Docker Engine and Compose.

Run from the repository root in a POSIX shell. The `ov` function below abbreviates the engine CLI. `AUDIT_ROOT` holds disposable datasets and reports.

```sh
uv sync --frozen --all-packages --all-extras
pnpm -C web install --frozen-lockfile
AUDIT_ROOT=$(mktemp -d)
ov() { uv run --frozen python -m optivoyage "$@"; }
ov --help
ov data generate --preset tiny --root "$AUDIT_ROOT"
ov data info --preset tiny --root "$AUDIT_ROOT"
```

| Preset | Destinations | Hotel / flight products | Observed booking rows | Generation time¹ | Seasonal backtest reference² |
| --- | ---: | ---: | ---: | ---: | --- |
| `tiny` | 5 | 10 / 5 | 44,535 | ~0.6 s | ~15 s |
| `small` | 12 | 96 / 24 | 528,000 | ~1.4 s | ~7 min |
| `full` | 36 | 432 / 108 | 3,134,160 | ~6.6 s | ~54 min |

¹ Single local seed-7 generation per preset, using the manifest's simulation time before persistence. ² Historical timings, with different hardware and workloads. Tiny and small are the earlier normal-profile container measurements in `docs/deploy.md`. Full is the 12-week strategy CLI run recorded in `artifacts/reports/full-run-lead12-2026-11-28.log` (3,234.5 s). The first Compose startup also prepares planning artifacts and can take several minutes.

| Check | Command or trigger |
| --- | --- |
| Python fast, engine and API | `uv run --frozen pytest -q -m 'not slow'` |
| Python slow, engine and API | `uv run --frozen pytest -q -m slow` |
| Python lint, format, types | `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .`, `uv run --frozen mypy` |
| PostgreSQL migration test | Set `OPTIVOYAGE_TEST_POSTGRES_URL` to a disposable PostgreSQL database using the `postgresql+psycopg` driver, then run `uv run --frozen pytest -q api/tests/test_persistence.py`. The PostgreSQL test skips when the variable is unset. |
| Web unit, lint, types, build | `pnpm -C web test`, `pnpm -C web lint`, `pnpm -C web typecheck`, `pnpm -C web build` |
| Browser with mocked API | `pnpm -C web e2e`. Covers the main flow, accessibility, mobile layout and browser errors. |
| Browser with local API | `pnpm -C web e2e:live`. Starts Vite on port 4173 and a tiny simulated-data API on port 8000 with a baseline forecaster and temporary SQLite. Keep both ports free. |
| CI | Open a pull request against `main` in an audit fork or inspect the matching GitHub Actions run. CI also triggers on pushes to `main`. It runs the fast Python suite, web checks, mocked Playwright and unbaked Docker builds. Run slow, live-browser, and baked capacity checks separately. |

For a local real-API browser check, run `docker compose up --build --wait --wait-timeout 600`. Open the [console](http://localhost:8080/) and [API documentation](http://localhost:8000/api/docs). Compose uses PostgreSQL and the `postgres_data` and `api_data` volumes. Follow the [deployment guide](deploy.md) for a baked free-image capacity run and cross-origin smoke checks.

To check Model Lab and forecast drivers against an evaluated model, use the native stack. Train the bundle, start the API, and start Vite in a second terminal. The console is at `http://localhost:5173`. Running `pnpm -C web dev` alone uses mock responses by default.

```sh
ov forecast train --preset tiny --root "$AUDIT_ROOT" --backend fourier --n-jobs 4
OPTIVOYAGE_PRESET=tiny OPTIVOYAGE_FORECASTER=lightgbm OPTIVOYAGE_ARTIFACTS_DIR="$AUDIT_ROOT" \
  OPTIVOYAGE_DATABASE_URL="sqlite:///$AUDIT_ROOT/audit.db" uv run --frozen python -m optivoyage_api
# Second terminal, at the repository root
VITE_API_MOCKS=false pnpm -C web dev
```

The demo is deployed on Render's free plan with the free profile (F-22): console at `https://optivoyage-web.onrender.com` and API health at `https://optivoyage-api.onrender.com/api/v1/health`. Both answered on 29 November 2026. Render redeploys automatically after CI passes on `main`, so the deployed revision can be newer than the one this brief describes. The Vercel address in the deployment guide is an alternative static-hosting example, not the live demo. Render Free sleeps after 15 idle minutes and can take roughly a minute to cold-start. [Render free-plan documentation](https://render.com/docs/free)

## 4. Expected functions

Relative API paths below use `/api/v1`. Use `/api/docs` to see request bodies and call the endpoints. Monetary amounts are in INR and ISO weeks use their Monday dates. Invoke public-data modules with `uv run --frozen python -m` followed by the module name and its arguments. Evidence paths are repository-relative. Run a Python test file with `uv run --frozen pytest -q <file>` or a web test file with `pnpm -C web test <path-relative-to-web>`.

### Engine and data

| ID | Area | Function | Entry point | Expected behaviour | How to verify | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| F-01 | Data | Generate and inspect datasets | `catalog`, `twin`, `data generate`, `data info`, `data list` | Seeded presets produce the expected catalog, observable/hidden partition and manifest. Generation reuses a complete dataset by default. Info and list inspect existing data. | Run the setup commands and repeat generation. Use `ov catalog --preset tiny`, `ov twin --preset tiny` and `ov data list --root "$AUDIT_ROOT"`. Compare the catalog and manifest to §3. | `engine/tests/data/test_data_store.py`, `engine/tests/twin/test_twin_simulator.py` |
| F-02 | Data | Validate and import observations | `data validate`, `data import`, `data info`; `bootstrap` or strategy backtest with `--dataset` | Validate schema, keys, references and dates, and show per-product coverage. Errors make validation exit 1. A valid mapping produces a named observable-only dataset atomically, with source provenance. An imported dataset can be selected for planning in the normal API profile. | Set `AUDIT_MAP` to a mapping for your source tables using the [mapping example](data/mapping.example.yaml). Run `ov data validate --mapping "$AUDIT_MAP"`, `ov data import --mapping "$AUDIT_MAP" --name audit-import --root "$AUDIT_ROOT"`, then `ov data info --preset audit-import --root "$AUDIT_ROOT"`. The test fixture exercises valid, invalid and repeated imports. | `engine/tests/data/test_importing.py`, `api/tests/test_dataset_selection.py`, [dataset contract](data/dataset-schema.md) |
| F-03 | Public data | Hotel Booking Demand | `optivoyage.data.public.hotel_bookings` | Aggregate Portuguese reservations into observable tables with explicit synthetic supply and provenance. Holidays require an opt-in. | Run the adapter tests and follow the dated download, preparation and evaluation steps in the guide. Inspect the generated mapping and provenance. | `engine/tests/data/public/test_hotel_bookings.py`, [hotel observations](data/public-datasets.md) |
| F-04 | Public data | DGCA traffic | `optivoyage.data.public.dgca_evaluate` | Prepare observed Indian route traffic for monthly forecast evaluation; retain provenance and report data-quality treatment. | Run the DGCA tests and replay preparation on receipted inputs using the mapping guide. | `engine/tests/data/public/test_dgca.py`, `engine/tests/data/public/test_dgca_evaluate.py`, [DGCA mapping](data/mappings/dgca.md) |
| F-05 | Public data | OpenFlights | `optivoyage.data.public.dgca_evaluate --openflights` | Opt in to joining route geography to the DGCA panel for comparison. Default runs do not use the added features. | Run the catalog tests and inspect join coverage and unmatched airports in the opt-in report. | `engine/tests/data/public/test_openflights.py`, [OpenFlights evaluation](data/public-datasets.md#round-4-openflights-domestic-route-catalog) |
| F-06 | Public data | US DB1B fares | `optivoyage.data.public.db1b`, `optivoyage.data.public.db1b_evaluate` | Clean and aggregate US paid fare observations for a descriptive comparison. | Run the adapter tests and compare aggregation and receipts using the guide's replay. | `engine/tests/data/public/test_db1b.py`, [public-data guide](data/public-datasets.md) |
| F-07 | Public data | Inside Airbnb calendars | `optivoyage.data.public.inside_airbnb`, `optivoyage.data.public.inside_airbnb_evaluate` | Prepare calendar observations and calculate unavailability and pickup proxies for a separate evaluation. | Run the adapter and evaluation tests and compare matched listings and calendar dates in the replay. | `engine/tests/data/public/test_inside_airbnb.py`, `engine/tests/data/public/test_inside_airbnb_evaluate.py`, [public-data guide](data/public-datasets.md) |
| F-08 | Demand | Unconstraining and features | `demand unconstrain`, `features build` | Recover completed-stay demand hidden by sell-outs using search evidence or a censored-count fallback; features respect their cutoffs. Simulator truth is used for recovery scoring. | Run `ov demand unconstrain --preset tiny --root "$AUDIT_ROOT"` and `ov features build --preset tiny --root "$AUDIT_ROOT"`. Run the small recovery tests for both methods. | `engine/tests/demand/test_unconstrain_validation.py`, `engine/tests/features/test_features_modeling.py` |
| F-09 | Demand | Train, backtest and explain forecasts | `forecast train`, `forecast backtest`; M2 item and metrics endpoints | Both CLI commands register a LightGBM quantile bundle and use rolling-origin evaluation against seasonal naive and moving average. On reconstructed demand, report weighted absolute percentage error (WAPE) for the median, pinball loss, P10–P90 interval coverage and segment metrics. Report hidden-truth WAPE separately. Item explanations show week-specific drivers when available. | Run `ov forecast train --preset tiny --root "$AUDIT_ROOT" --backend fourier --n-jobs 4`; substitute `forecast backtest` to exercise its entry point. Request a forecastable product and horizon week through F-19. | `engine/tests/demand/test_forecast_backtest.py`, `engine/tests/demand/test_forecast_models.py`, `api/tests/test_intelligence.py` |
| F-10 | Demand | Remaining demand and pickup | Planning engine; Live Ops pickup | Quantify demand still to arrive after the purchase decision using visible bookings and cancellations and completed-stay history. Keep ordered, nonnegative quantiles. Forecast views retain total-demand forecasts. Weekly pickup uses newly revealed activity. | Run the cited tests and advance a saved plan in Live Ops. Check that existing bookings inform forecasts without being credited as sales of the new plan. | `engine/tests/demand/test_remaining.py`, `engine/tests/demand/test_booking_remaining.py`, `engine/tests/pipeline/test_planning.py`, `engine/tests/ops/test_session.py` |
| F-11 | Economics | Offer economics and sale-price calibration | Planning and strategy backtest | Use visible offer terms, market prices, and costs and salvage in INR per unit. The default sale-price calibration uses paid prices from completed, visible stays, weighted by units; it preserves the cost, salvage and market reference. | Run the economics, sale-price and API planning tests. Change future prices in a fixture and check earlier calibration stays fixed. | `engine/tests/optimize/test_economics.py`, `engine/tests/optimize/test_sale_price.py`, `api/tests/test_plans.py` |
| F-12 | Allocation | Fast, exact and efficient frontier | `POST /plans`, `POST /plans/frontier` | Fast uses greedy allocation. Exact uses a scenario mixed-integer linear program (MILP) with loss CVaR and feasible-incumbent safeguards. Both enforce budget, destination and supplier shares of budget, available units, lot multiples and minimums. Frontier points sweep risk weights and optional budgets, link to saved plans, and use held-out scenario evaluation. | Run the feasibility, MILP/enumeration and frontier tests. Submit both modes at the same budget, then retrieve the frontier and compare spend, expected profit and risk across points. | `engine/tests/optimize/test_greedy.py`, `engine/tests/optimize/test_milp.py`, `engine/tests/optimize/test_frontier.py`, `engine/tests/pipeline/test_planning.py` |
| F-13 | Pricing | Price response and markdowns | `GET /pricing/{product_id}` | Fit booking conversion from completed visible funnels. Beyond observed support the default conservative tail steepens the response when the fit supports it. Search stays within 0.70×–1.40× of the market reference. Show a recommended price and markdown ladder where applicable. | Select a product and travel week. Check response continuity at the fitted edge and guardrails for recommendations and cumulative Live Ops repricing. | `engine/tests/pricing/test_response.py`, `engine/tests/pricing/test_curve.py`, `engine/tests/ops/test_actions.py` |
| F-14 | Purchase timing | Buy now or wait | `GET /timing/{product_id}` | Compare expected profit across purchase weeks using observed cost and offer-availability curves and the current offer's expiry. Report the recommended purchase week. | Run the timing tests for rising/falling costs, availability and expiry. Inspect Timing for a product and travel week. | `engine/tests/pricing/test_timing.py`, `engine/tests/pipeline/test_pricing.py`, `api/tests/test_m3.py` |
| F-15 | Risk | Monte Carlo, VaR, CVaR and stress | `POST /risk/simulate`, `GET /risk/stress-tests` | Simulate a saved plan with an explicit seed and produce profit distribution, loss probability, VaR/CVaR and tail contributions. Use shared baseline draws for paired stresses. | Submit `plan_id` and `seed`, check deterministic histogram and additive contributions, then repeat in the normal profile with stress IDs from the catalogue. | `engine/tests/risk/test_montecarlo.py`, `engine/tests/risk/test_stress.py`, `api/tests/test_m3.py` |
| F-16 | Evaluation | Seasonal strategy backtest | `backtest strategies`; M4 reports | Compare last-year volume, proportional split, newsvendor greedy, OptiVoyage and perfect foresight. Refit as of each decision, 12 weeks before the first travel Monday by default. Every strategy shares the realized post-decision yardstick and season budget. The oracle has hindsight and provides an upper bound. | Run `ov backtest strategies --preset tiny --root "$AUDIT_ROOT" --output "$AUDIT_ROOT/tiny-backtest.json"`. Inspect `request`, `results`, `summary`, `generated_at`, and `simulated`. Rows include spend, profit, ROI, sell-through, unsold cost/units, lost sales and nullable loss CVaR. Run F-36 for the six-season case. | `engine/tests/backtest/test_backtest.py`, `engine/tests/backtest/test_seasons.py`, `docs/api/openapi-v1.yaml` |
| F-17 | Operations | Weekly reveal and actions | Live Ops and M4 session endpoints | Advance in whole weeks, update pickup and projected stock, and raise pickup lag/surge, release deadline or unsold stock alerts. Apply valid reprice, release, resale, top-up or hold actions. Compare managed profit with the same starting plan untouched through the same clock. | Start from a saved plan with an explicit seed. Advance, accept a current alert if present, check pickup and timeline, then reload. In fixtures, check that stale/invalid actions leave state unchanged. | `engine/tests/ops/test_no_peek.py`, `engine/tests/ops/test_actions.py`, `engine/tests/ops/test_session.py`, `engine/tests/ops/test_performance.py` |

### API and deployment

| ID | Area | Function | Entry point | Expected behaviour | How to verify | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| F-18 | API M1 | Health, metadata, catalog and fast plan | `GET /health`, `/meta`, `/catalog/destinations`, `/catalog/products`; `POST /plans`; `GET /plans/{plan_id}` | Health shows service and engine versions. Metadata describes the active dataset. Product listing supports pagination and filters. Valid fast requests return 201 and a retrievable plan. Invalid requests return structured problems. | Post `{"budget":50000000}`. Fetch the returned plan and restart against the same database to check the saved lines and audit record. Run API contract parity. | `api/tests/test_health.py`, `api/tests/test_plans.py`, `api/tests/test_persistence.py`, `api/tests/test_contract.py` |
| F-19 | API M2 | Demand and opportunity intelligence | `GET /forecasts/heatmap`, `/forecasts/items/{product_id}`, `/opportunities`, `/models/metrics` | Return destination/week demand and item history, quantiles and drivers; filter and page ranked opportunities; serve genuine persisted evaluation where present. Requests use observed-only inputs. Missing evaluations return an actionable problem. | Use a bootstrapped LightGBM dataset for metrics and drivers. Compare responses to engine output and test invalid IDs. | `api/tests/test_intelligence.py`, `api/tests/deploy/test_free_profile.py` |
| F-20 | API M3 | Jobs, frontier, risk, pricing and timing | Exact `POST /plans`, `POST /plans/frontier`, `GET /plans/frontier/{frontier_id}`, `GET`/`DELETE /jobs/{job_id}`, `GET /jobs/{job_id}/events`, F-13–F-15 | Exact and frontier submissions return 202 with status and event URLs. Polling reports the terminal result ID; SSE streams progress and ends on completion. Cancellation is cooperative and discards uncommitted results. Saved frontier and plan IDs survive a restart with durable storage. Job records are process-bound. | Follow the returned URLs, read SSE with `curl -N`, fetch the result, and cancel a separate unfinished job. Check risk, price and timing bodies against OpenAPI. | `api/tests/test_m3.py`, `api/tests/deploy/test_startup.py`, `docs/api/openapi-v1.yaml` |
| F-21 | API M4 | Reports and persisted operations | `POST /backtests`, `GET /backtests/latest`, `/backtests/{backtest_id}`; `POST /sim/sessions`, `GET /sim/sessions/{session_id}`; relative to the session, `POST /advance`, `POST /actions`, `GET /pickup`, `/alerts`, `/timeline` | Normal hosting queues supported backtests and rejects unsupported seasons before queueing. Finished reports and sessions persist across restart with durable storage. Session calls keep clock, alerts, actions, and the untouched comparison consistent. | Run the cited tests. Submit `{"budget":50000000,"seed":7}` to use the dataset's supported seasons, then retrieve by job result ID and latest. Advance a session, apply a current action, restart and fetch the same session. | `api/tests/test_m4.py`, `docs/api/openapi-v1.yaml` |
| F-22 | Deploy | Free-profile behaviour | Render blueprint and baked tiny image | Start from baked LightGBM artifacts. Serve matching default frontier, explanations, metrics and latest comparison. Allow fast/exact plans and baseline risk with up to 10,000 draws. Reject fresh backtests, custom frontier, unbaked explanations and stressed/oversized risk with actionable 503s; bound concurrent heavy compute. | Run the free-profile tests and Linux capacity harness at 512 MB and 0.1 CPU as documented. Submit the default frontier with `{"budget":50000000}`, then change the budget to check the limit. | `api/tests/deploy/test_free_profile.py`, `docker/measure_api.py`, [deployment guide](deploy.md#reproduce-and-confirm-capacity) |
| F-23 | Deploy | Startup, health and routing | Compose stack, API health, web `/healthz`, console deep links | Compose orders startup by health and keeps named volumes. The API allows configured browser origins. The Nginx proxy streams SSE without buffering and serves direct SPA routes on refresh. | Start Compose (§3), run `curl --fail http://localhost:8000/api/v1/health` and query `/meta` for dataset readiness. Check `http://localhost:8080/healthz` and refresh `/app/optimizer` on the web origin. Follow the guide's CORS, SSE and cache smoke tests against assigned demo origins. | `compose.yaml`, `docker/nginx.conf`, `api/tests/deploy/test_startup.py`, [deployment smoke tests](deploy.md#smoke-tests) |

### Console

Use the normal API for the full workflow, including stresses and fresh backtests. Screen tests use fixtures. The live browser suite uses generated data through the local API.

| ID | Area | Function | Entry point | Expected behaviour | How to verify | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| F-24 | Web | Landing | `/` | Introduces the workflow and links to the console. | Open the console from the landing page using keyboard and mobile navigation. | `web/src/pages/landing.test.tsx`, `web/e2e/mobile.spec.ts` |
| F-25 | Web | Command Center | `/app/command-center`; `/app` redirects here | Default fast plan, editable budget, KPIs, allocation and destination map, buy lines with details, CSV export and print. | Change budget, inspect a line, export CSV and compare quantities and raw INR; preview print. | `web/src/pages/command-center.test.tsx`, `web/e2e/golden-path.spec.ts` |
| F-26 | Web | Opportunities | `/app/opportunities` | Ranked rows, summary, destination/kind/minimum score filters, sorting, paging and offer details. | Combine filters, sort and open a row with the keyboard. | `web/src/pages/opportunities.test.tsx` |
| F-27 | Web | Optimizer Studio | `/app/optimizer` | Budget and risk controls, fast plan, exact progress and cancellation, portfolio comparison and selectable frontier points. | Run exact and frontier, select a linked plan, and cancel a separate job. | `web/src/pages/optimizer.test.tsx`, `web/e2e/live/live-api.spec.ts` |
| F-28 | Web | Demand Explorer | `/app/demand` | Destination/week heatmap, product history and quantiles, selected-week drivers and recovered-demand context. | Select a heatmap cell, choose a product and click a forecast week. | `web/src/pages/demand.test.tsx`, `web/e2e/live/live-api.spec.ts` |
| F-29 | Web | Model Lab | `/app/model-lab` | Reported forecast accuracy, baseline comparison, recovery, calibration and breakdowns by decision lead and destination type. | Use an evaluated bundle; switch segment tables and charts. | `web/src/pages/model-lab.test.tsx` |
| F-30 | Web | Risk Lab | `/app/risk` | Plan selection, baseline profit distribution and risk metrics, contributions, and stress comparisons when supported. | Run baseline and select shocks in the normal profile. Compare the view to the response. | `web/src/pages/risk.test.tsx`, `web/e2e/live/live-api.spec.ts` |
| F-31 | Web | Pricing & Timing | `/app/pricing` | Product and travel week selectors, price response and markdowns, and buy/wait guidance. | Change both selectors and check the price and timing results update. | `web/src/pages/pricing.test.tsx`, `web/e2e/live/live-api.spec.ts` |
| F-32 | Web | Live Ops | `/app/live-ops` | Start, step or play a session, show pickup, alerts, action history and managed/untouched KPIs. Restore the selected session from its URL. | Step forward, accept or dismiss an alert if present, inspect the timeline, and reload. | `web/src/pages/live-ops.test.tsx`, `web/e2e/live/operations.spec.ts` |
| F-33 | Web | Proof | `/app/proof` | Label the report simulated and show strategy totals, season comparisons, oracle share and bottom-tail results where available. Fresh comparisons show job progress on normal hosting and a hosting limit on free. | Open the latest report, then run or cancel a fresh comparison on normal hosting. Compare rows to that API's report. | `web/src/pages/proof.test.tsx`, `web/e2e/live/operations.spec.ts` |
| F-34 | Web | Settings | `/app/settings` | Show placeholder panels for proposed settings. Saving planning preferences on this screen is unimplemented. | Open Settings and check the placeholder panels. | `web/src/pages/settings.tsx`, `web/e2e/console-errors.spec.ts` |
| F-35 | Web | Unknown routes | An unknown route | Show a link back to Command Center. | Open an unknown URL and follow the return link. | `web/src/app/router.tsx`, `web/src/pages/not-found.tsx` |

### Published-results reproduction (F-36)

| ID | Area | Function | Entry point | Expected behaviour | How to verify | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| F-36 | Results | Reproduce published full-preset results | Full-preset CLI and archived report | Six seasons, five strategies, 12-week decision, seed 7 and ₹5 Cr per season. The published display values agree with the report. | Run the commands and comparisons below. | `artifacts/reports/backtest-full.json`, `README.md`, [architecture document §13](OptiVoyage_Architecture.pdf) |

`artifacts/` is gitignored. Team CodeSageX supplies the archived `artifacts/reports/backtest-full.json` with this brief, outside the repository checkout. The reference file's SHA-256 is `19e2dc11ea73c11fa5d3f26a6f603e4a084094b37c766a5c5b43b6ac51904039`. Keep the reproduced copy in `AUDIT_ROOT`. Run the strategy comparison and the separately measured total-demand forecast evaluation as follows.

```sh
ov data generate --preset full --root "$AUDIT_ROOT"
ov data info --preset full --root "$AUDIT_ROOT"
ov backtest strategies --preset full --root "$AUDIT_ROOT" --seed 7 --budget 50000000 \
  --risk-aversion 0.5 --decision-lead-weeks 12 --output "$AUDIT_ROOT/backtest-full.json"
ov forecast backtest --preset full --root "$AUDIT_ROOT" --backend fourier --n-jobs 4
```

Expect 30 strategy/season rows for Diwali 2024, Christmas 2024, summer 2025, Diwali 2025, Christmas 2025 and summer 2026. Compare the reproduced `request`, `results` and `summary` with the archived report, keeping unrounded INR values in the comparison. Check summary totals by summing each strategy's six `realized_profit` values and dividing by the oracle total for the share.

| Strategy ID | Published total | Share of oracle |
| --- | ---: | ---: |
| `optivoyage` | ₹5.72 Cr | 67.1% |
| `newsvendor_greedy` | ₹5.67 Cr | 66.4% |
| `naive_last_year` | ₹2.47 Cr | 29.0% |
| `proportional` | ₹2.47 Cr | 28.9% |
| `oracle` | ₹8.53 Cr | 100% |

OptiVoyage earns about 2.3× the last-year rule, 1.0% more than newsvendor overall (leading it in three of six seasons), and beats both history-based strategies in every season. Negate `cvar_95` to express the average profit in the worst 5% of modeled outcomes. With 10,000 scenario draws per season, OptiVoyage's advantage over newsvendor on this measure is ₹1.58–2.60 lakh across the six seasons. Since 30 November 2026 strategies buy only offers still open at the decision week; the archived pre-change report is `artifacts/reports/backtest-full-pre-expiry-2026-11-30.json`.

The full preset has 36 destinations, 540 products and 3.13 million observed booking rows. The README's separate forecast figures are 10.5% WAPE versus 38.7% seasonal-naive WAPE and 78.5% empirical P10–P90 coverage. Use the manifest for dataset counts and the registered forecast evaluation for forecast metrics.

## 5. Cross-system invariants

| ID | Invariant | Named coverage and gaps |
| --- | --- | --- |
| I-01 | Earlier decisions are independent of hidden truth and later observations. | `engine/tests/data/test_data_store.py::test_data_leakage_guard`, `engine/tests/features/test_features_modeling.py::test_features_point_in_time`, `engine/tests/backtest/test_backtest.py::test_no_leakage_after_the_decision_date`, `engine/tests/ops/test_no_peek.py::test_hidden_access_is_confined_to_reveal` and `test_unrevealed_rows_do_not_affect_current_state`, and `engine/tests/backtest/test_backtest.py::test_future_and_hidden_mutations_change_evaluation_only`, which mutates later observed rows and every hidden table, confirms all strategy decisions are unchanged and confirms realized evaluation does change. The same test compares forecast rows, drivers and plan lines after perturbation. A restored Live Ops session serves its saved state without opening hidden market tables. `engine/tests/demand/test_forecast_models.py::test_registry_rejects_future_training_cutoff` covers model eligibility and fallback. |
| I-02 | Fixed seeds reproduce numerical outcomes and deterministic event order under the same configuration. | `engine/tests/twin/test_twin_simulator.py::test_determinism_and_stream_isolation`, `engine/tests/backtest/test_backtest.py::test_determinism`, `engine/tests/ops/test_session.py::test_clock_determinism_and_static`, `engine/tests/risk/test_montecarlo.py::test_seed_determinism_and_freshness`. |
| I-03 | Planned spend respects budget and caps; quantities respect offer availability, lots and minimums. | `engine/tests/optimize/test_greedy.py::test_random_feasibility`, `engine/tests/optimize/test_milp.py::test_milp_random_invariants`, `engine/tests/pipeline/test_planning.py::test_exact_plan_respects_caps_reports_risk_and_is_deterministic`, `engine/tests/backtest/test_backtest.py::test_every_strategy_is_feasible`. |
| I-04 | Recommended and cumulative operational prices stay within the applicable guardrails. | `engine/tests/pricing/test_curve.py::test_conservative_tail_keeps_guardrails_and_lot_capacity`, `engine/tests/ops/test_actions.py::test_cumulative_price_bound`. |
| I-05 | Experimental settings have no effect while disabled; default-equivalence claims are checked at the same revision, preset and clock. | `engine/tests/backtest/test_backtest.py::test_eight_week_output_is_byte_identical_with_long_lead_pickup` covers the inactive lead range, and `test_tiny_preset_numeric_regression` covers the tiny default report numerically. Historical byte comparisons for hotel pace and pricing are recorded in `artifacts/reports/hotel-pace-decision-lead.json` and `artifacts/reports/pricing-extrapolation.json`. `engine/tests/test_opt_in_equivalence.py` lists every experimental switch on the backtest request and the simulator configuration, fails when a new switch is added without being listed, and checks that each switch set to its published default equals omitting it (request serialization at 8, 12 and 15 weeks, dataset configuration hash, and regenerated tiny data). |
| I-06 | The planner and evaluator share acquisition, sales, cancellations and salvage accounting on the same basis. | `engine/tests/pipeline/test_planning.py::test_plan_accounting` and `test_small_plan_matches_no_action_live_ops`, `engine/tests/optimize/test_evaluation.py::test_evaluation_accounting_and_destination_aggregates`, `engine/tests/backtest/test_backtest.py::test_accounting_identities`. |
| I-07 | Money is INR; costs and prices quoted per unit are multiplied once by quantities. Currency metadata denotes exposure. | `engine/tests/optimize/test_economics.py::test_observed_economics`, `engine/tests/optimize/test_sale_price.py::test_paid_prices_use_units_and_the_correct_cutoff`, `engine/tests/pipeline/test_planning.py::test_plan_accounting`. |
| I-08 | Published strategy figures equal the archived full 12-week report after rounding. | `scripts/check-published-results.py` and `engine/tests/test_published_results.py` compare every README table figure and results claim with `artifacts/reports/backtest-full.json` using the README's rounding, and check the 30 strategy-season rows and the oracle denominator. The test skips when the archived report is not present in the checkout, so run the script before publishing. `engine/tests/backtest/test_backtest.py::test_contract_mapping` covers serialization. |
| I-09 | Quotes remain orderable through their expiry week. Drafting an expired quote yields an invalid line, and approval or submission refuses it. | `engine/tests/domain/test_time.py::test_expiry_monday_is_orderable_through_sunday`, `api/tests/test_access.py::test_expired_plan_draft_and_pending_order_cannot_be_ordered`. |
| I-10 | An interrupted computation is retriable. A completed computation replays its saved result by key. | `api/tests/test_jobs.py::test_interrupted_job_replays_failure_and_retries_once` checks restart, tenant-scoped reads, terminal events and one result commit. |
| I-11 | Procurement transitions and operational actions preserve state on refused or replayed mutations. | `api/tests/test_access.py::test_order_submit_and_approve_replay_and_cancel_rules`, `api/tests/test_m4.py::test_action_with_pre_advance_version_preserves_state_ledger_and_budget`, `engine/tests/ops/test_actions.py::test_topups_enforce_cumulative_gross_budget_and_preview`. |
| I-12 | Private operational records are scoped to the account workspace. | `api/tests/test_accounts.py::test_account_tenants_cannot_read_or_mutate_private_workflows` covers plans, orders, sessions, backtests and audit entries. |
| I-13 | Free-profile restrictions return the reason advertised by metadata. | `api/tests/deploy/test_free_profile.py::test_free_restrictions_match_every_advertised_capability`. |

## 6. Known limitations and open items

| Item | Status |
| --- | --- |
| Benchmark and external validity | Results are simulated. OptiVoyage earns 1.0% more than newsvendor in total and leads in three of six seasons. Its average profit in the worst 5% of modeled outcomes is better in all six. The strategy backtest does not isolate gains from recommended-price curves, timing or operational actions. |
| Forecast calibration | The full figures are pooled total-demand metrics. Tiny's exact 12-week total-demand WAPE is 17.39% in the Fourier replay recorded in `artifacts/reports/flight-fare-realism.json`, above 15%. Coverage is empirical. Remaining-demand pickup has separate diagnostics. [Public evaluation notes](data/public-datasets.md#flight-fare-realism) |
| Opt-in settings | Empirical hotel pace (`dynamics.hotel_lead_profile: empirical`) is off; presets use gamma timing. Long-lead pickup blend (`--long-lead-pickup` on the strategy CLI) is off and is gated to 12–15 weeks for both decision and stay lead. The earlier price extrapolation (`OPTIVOYAGE_PRICE_EXTRAPOLATION=baseline`) is off; the conservative tail is the API default. Point-in-time sale-price calibration is on. [Calibration experiments](data/public-datasets.md) · [Pricing assumptions](data/dataset-schema.md#pricing-beyond-observed-markups) |
| Public-data realism | Comparable Indian data for flight-quote dispersion, distance slope and seasonality was unavailable. DGCA supplies traffic and aggregate utilization evidence; US DB1B mixes paid fares and lacks aligned fare classes and booking leads. Portuguese hotel supply, terms and capacity are proxies, with a fixed EUR-to-INR conversion. Inside Airbnb calendar unavailability may include blocked dates. These experiments do not validate real procurement profit. [Public datasets](data/public-datasets.md) · [DGCA source limits](data/mappings/dgca-availability.md) |
| Imports and history | Sparse past stays and absent searches, FX or cancellations limit calibration and risk. Imports have no hidden ground truth; observed accepted bookings can remain censored. Check provenance and the as-of date. The API uses supported fixed seasons; the CLI also supports explicit eligible windows via `--season`. [Dataset contract](data/dataset-schema.md) |
| Runtime and hosting | Exact solves can retain a feasible incumbent or fall back. Timing varies by workload. Production uses Postgres when `OPTIVOYAGE_DATABASE_URL` is set. The free profile serves a small baked demo and its local SQLite fallback can lose records when the host replaces the filesystem. Accounts and workspace roles are available with `OPTIVOYAGE_AUTH_MODE=accounts`, with optional Google sign-in. Procurement approvals record simulated decisions. Job status persists in the configured database. Incomplete jobs become interrupted after restart and can be submitted again. Supplier feed integration and production monitoring remain open. Recheck the free image's Linux capacity after rebuilding it. [Deployment guide](deploy.md) · [Architecture document](OptiVoyage_Architecture.pdf) |

## 7. Requested audit deliverable

Return a Markdown file named `audit-findings.md`. Record the audited commit, environment, selected presets and any checks blocked by missing inputs or infrastructure. Use one entry per finding, ordered by severity.

| Severity | Definition |
| --- | --- |
| Critical | Core results cannot be trusted or a core workflow is unusable, for example hidden-truth leakage that invalidates the published evaluation or systematic budget violations. |
| High | A core function fails or can produce materially incorrect decisions or lose committed results under supported use. |
| Medium | A bounded correctness or reliability issue affects a supported case, with limited impact or an available workaround. |
| Low | A minor usability, maintainability, documentation or test coverage issue with little direct effect on decisions. |

```markdown
## Summary

| ID | Severity | Area | Function or invariant | Finding | Rough effort |
| --- | --- | --- | --- | --- | --- |
| A-01 | <severity> | <area> | <F-xx or I-xx> | <one-line finding> | <estimate and assumptions> |

## A-01 — <finding title>

- **Severity** <Critical, High, Medium or Low>
- **Area** <component or workflow>
- **Related IDs** <F-xx and/or I-xx>
- **Finding** <observed problem and impact>
- **Evidence** <file:line, exact command and relevant output>
- **Expected versus actual** <expected behaviour and what occurred>
- **Recommended fix** <specific change and how to verify it>
- **Rough effort** <hours or days, with assumptions>

### Reproduction steps

1. <Environment, preset, seed and inputs>
2. <Commands or screen actions in order>
3. <Output or state that demonstrates the finding>

## Checked and found working

| Function or invariant | Check run | Observed result |
| --- | --- | --- |
| <F-xx or I-xx> | <command, test or screen action> | <result and evidence> |
```
