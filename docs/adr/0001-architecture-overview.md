# ADR 0001: OptiVoyage architecture overview

- Status: accepted (2026-11-20)
- Deciders: Team CodeSageX

## Context
TBO.com needs a decision-support system that, given a maximum budget, recommends which hotel and flight inventory to pre-buy, when, how many units, and at what selling price, maximizing risk-adjusted profit under uncertain demand, price changes, cancellations and unsold-stock risk. The prototype must be demoable offline at the Grand Finale and must prove its value against simple baselines.

## Decision
1. **Engine-first core.** All data science and optimization lives in a framework-free Python package (`engine/`, import name `optivoyage`). The FastAPI service (`api/`) and the React SPA (`web/`) are thin adapters. The engine never imports web or database libraries.
2. **Market Twin.** A seeded simulator generates realistic bookings, searches, sell-outs, cancellations, supplier rates and allotment offers for about 36 destinations, and keeps hidden ground truth. Real TBO data plugs in through the same pandera-validated canonical schema.
3. **Distributions, not point forecasts.** Prophet destination seasonality feeds global LightGBM quantile models; conformalized quantile regression calibrates intervals. Demand lost to sell-outs is unconstrained before training.
4. **Risk-adjusted optimization.** Objective = E[profit] − λ·CVaR_α over correlated scenarios (Gaussian copula). A greedy Lagrangian allocator serves interactive what-ifs in milliseconds; a scenario MILP (HiGHS via SciPy, OR-Tools cross-check) produces final plans. Every plan is re-evaluated on fresh out-of-sample scenarios.
5. **Closed loop.** A live-ops twin advances the clock, re-forecasts from pickup and recommends reprice / release / resell / top-up actions.
6. **Typed contract.** The API's OpenAPI schema generates the web client's TypeScript types.
7. **Offline-safe demo.** Bundled fonts and GeoJSON, precomputed artifacts, one-command start via docker compose.

## Consequences
- The engine can be tested, benchmarked and backtested without the API or UI.
- Synthetic data lets us measure forecast accuracy and decision quality against ground truth, but results must be presented as simulated until TBO data is available.
- Two solve speeds mean two code paths (greedy and MILP); property tests keep them consistent (budget and caps never violated; MILP ≥ greedy on its own objective).
