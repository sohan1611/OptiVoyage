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

The full dataset covers 36 destinations, 540 products and 3.13 million bookings. For each of six peak seasons from Diwali 2024 to summer 2026, the backtest makes its decision 12 weeks before the first travel Monday, with a ₹5 Cr maximum budget per season.

| Strategy | Realized profit, 6 seasons | Share of perfect-foresight profit |
| --- | --- | --- |
| OptiVoyage | ₹5.72 Cr | 67.1% |
| Newsvendor benchmark | ₹5.67 Cr | 66.4% |
| Buy last year's volume | ₹2.47 Cr | 29.0% |
| Proportional split | ₹2.47 Cr | 28.9% |
| Perfect foresight (upper bound) | ₹8.53 Cr | 100% |

The demand forecaster's error (WAPE) is 10.5%, against 38.7% for a seasonal-naive baseline, and 78.5% of actual demand falls inside its 80% interval. OptiVoyage earns about 2.3× the last-year rule and beats both history-based rules in every season. Both model-based strategies plan with a sale price learned from past seasons. OptiVoyage earns 1.0% more than newsvendor overall and leads it in three of six seasons. Across 10,000 simulated demand scenarios per season, OptiVoyage's average profit in the worst 5% is ₹1.58–2.60 lakh higher than the benchmark's in all six seasons. It also adds purchase timing, pricing and live re-planning. Details are in section 13 of the [architecture document](docs/OptiVoyage_Architecture.pdf).

Methodology note (30 November 2026): every strategy may buy only supplier offers that are still open at the decision week; an offer expires seven days after it is quoted. Results published before 30 November 2026 also counted offers whose buying deadline had already passed, which inflated every strategy's profit.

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
│   ├── api/                 OpenAPI contract shared by the API and the web app
│   └── audit-followup.md    review findings mapped to changes and tests (see also audit-brief.md)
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

## Assistant (optional)

Set `OPTIVOYAGE_ASSISTANT_1_URL`, `OPTIVOYAGE_ASSISTANT_1_MODEL`, and
`OPTIVOYAGE_ASSISTANT_1_KEY` in the API deployment environment. Set the corresponding
`OPTIVOYAGE_ASSISTANT_2_*` variables to enable fallback. Each URL is the base URL for a
chat endpoint that accepts function tools at `/chat/completions`. The Assistant sends
conversation context and compact results from read-only inventory lookups to the configured endpoint.

By default, each client can send 6 chats per UTC minute and 60 per UTC day. The server can
make 300 endpoint calls per UTC day, including tool rounds and fallback attempts. These
in-memory counters reset on restart. The timeout, tool round limit, reply token limit and
rate limits can be configured with the `OPTIVOYAGE_ASSISTANT_*` settings in `.env.example`.

## Technology

Python 3.14 · pandas · NumPy · DuckDB · pandera · LightGBM · Prophet · SciPy/HiGHS · OR-Tools · FastAPI · SQLAlchemy · PostgreSQL · React 19 · TypeScript · Vite · Tailwind CSS · TanStack · ECharts · Docker.

## Team CodeSageX

- Sohan Mandal
