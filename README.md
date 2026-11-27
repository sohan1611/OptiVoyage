# OptiVoyage

**Inventory optimization for TBO.com** — Team CodeSageX, TBO.com VoyageHack 4.0.

Given a maximum budget, OptiVoyage recommends which hotel and flight inventory to pre-buy, for which destinations and travel weeks, how many units, and at what selling price, so that risk-adjusted profit is as high as possible.

> Status: prototype in active development (prototype round 26 Nov – 24 Dec 2026; Grand Finale 8 Jan 2027). Results shown by the prototype come from a simulated market until TBO.com data is connected.

## How it works

1. **Market Twin** — a seeded simulator of bookings, searches, sell-outs, cancellations, supplier rates and allotment offers for 36 destinations, with hidden ground truth for honest evaluation.
2. **Demand intelligence** — demand hidden by sell-outs is recovered, then forecast as calibrated distributions (Prophet seasonality, LightGBM quantile models, conformal calibration).
3. **Decisions** — a fast budget allocator for what-if questions and an exact portfolio optimizer that maximizes expected profit minus a CVaR penalty within the budget, plus pricing, buy-timing and risk analysis.
4. **Console** — a web app that turns all of this into a buy plan: what, where, when, how many, at what price, with expected profit, risk and the reasons behind each line.

## Results (simulated market)

Full dataset: 36 destinations, 540 products and 3.13 million bookings. Six peak seasons from Diwali 2024 to summer 2026, a ₹5 Cr maximum budget per season, and profit realized against hidden true demand.

| Strategy | Realized profit, 6 seasons | Share of perfect-foresight profit |
| --- | --- | --- |
| OptiVoyage | ₹5.65 Cr | 59.9% |
| Newsvendor benchmark | ₹5.75 Cr | 61.0% |
| Buy last year's volume | ₹1.63 Cr | 17.3% |
| Proportional split | ₹0.74 Cr | 7.8% |
| Perfect foresight (upper bound) | ₹9.43 Cr | 100% |

The demand forecaster's error (WAPE) is 10.5%, against 38.7% for a seasonal-naive baseline, and 78.5% of actual demand falls inside its 80% interval. OptiVoyage earns about 3.5× the last-year rule and beats both history-based rules in every season. Both model-based strategies plan with a sale price learned from past seasons. OptiVoyage is on par with the newsvendor benchmark (1.7% lower in total, three seasons each). It trades a little expected profit for a better worst case: across 10,000 simulated demand scenarios per season, its average profit in the worst 5% is ₹1.2–1.5 lakh higher than the benchmark's in all six seasons. It also adds purchase timing, pricing and live re-planning. Details are in section 13 of the [architecture document](docs/OptiVoyage_Architecture.pdf).

## Repository structure

```
optivoyage/
├── engine/                  Python package `optivoyage` (no web or database dependencies)
│   ├── src/optivoyage/
│   │   ├── domain/          entities, enums, ISO-week helpers
│   │   ├── config/          simulation settings and presets (tiny, small, full)
│   │   ├── contracts/       pandera schemas for every canonical table
│   │   ├── twin/            Market Twin simulator (catalog, calendar, demand, bookings, rates)
│   │   ├── data/            dataset store (Parquet, manifests, DuckDB views)
│   │   ├── features/        point-in-time feature store
│   │   ├── demand/          unconstraining and forecasting
│   │   ├── scenarios/       correlated demand scenarios
│   │   ├── opportunity/     candidate scoring
│   │   ├── optimize/        newsvendor, budget allocation, portfolio optimization
│   │   ├── pricing/  risk/  ops/  backtest/  pipeline/
│   │   └── cli.py           `optivoyage` command-line interface
│   └── tests/               mirrors the package layout (twin/, data/, features/, …)
├── api/                     FastAPI service `optivoyage_api`
│   ├── src/optivoyage_api/
│   └── tests/
├── web/                     React + TypeScript console (Vite, Tailwind, TanStack, ECharts)
│   └── src/                 app/, pages/, components/, api/, mocks/, lib/, styles/
├── docs/
│   ├── adr/                 architecture decision records
│   └── api/                 OpenAPI contract shared by the API and the web app
├── docker/                  container images and nginx configuration
├── scripts/                 setup and verification scripts (PowerShell)
├── compose.yaml             local stack: web, API, PostgreSQL
└── artifacts/               generated datasets and models (not versioned)
```

## Getting started (Windows, PowerShell 7)

```powershell
pwsh scripts/setup.ps1                                   # Python venv + dependencies, web dependencies
.venv\Scripts\python.exe -m optivoyage catalog --preset small
.venv\Scripts\python.exe -m optivoyage data generate --preset small
.venv\Scripts\python.exe -m optivoyage features build --preset small
pnpm -C web dev                                          # console at http://localhost:5173 (mock API by default)
pwsh scripts/verify.ps1                                  # lint, types, tests and builds for everything
```

Set `VITE_API_MOCKS=false` to point the console at the real API on port 8000.

## Run with Docker

With Docker Engine and the Compose plugin installed, run from the repository root:

```sh
docker compose up --build --wait --wait-timeout 600
```

Open http://localhost:8080 for the console (mocks disabled) or http://localhost:8000/api/docs for API documentation. The first startup generates the small dataset and prepares the planning context, which can take several minutes. Services start after their dependencies pass health checks.

PostgreSQL data and API artifacts persist in the named `postgres_data` and `api_data` volumes. The API image also supports standalone use with SQLite at `/data/optivoyage.db`; Compose selects PostgreSQL instead. Mount a volume at `/data` when running the API image directly.

Run `docker compose down` to stop the stack while keeping data. The included database credentials are for local development.

## Cloud deployment

Deploy the API on Render and the console on Vercel (or Render static hosting). Follow the [deployment guide](docs/deploy.md) for private-repository access, baked artifacts, environment variables, resource sizing and smoke tests.

## Technology

Python 3.14 · pandas · NumPy · DuckDB · pandera · LightGBM · Prophet · SciPy/HiGHS · OR-Tools · FastAPI · SQLAlchemy · PostgreSQL · React 19 · TypeScript · Vite · Tailwind CSS · TanStack · ECharts · Docker.

## Team CodeSageX

- Sohan Mandal
- Arkadyuti Kumar
- Samanway Chowdhury
- Soumyaraj Nandy
