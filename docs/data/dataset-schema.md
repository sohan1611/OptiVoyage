# Observable dataset contract

This is the public store contract used by modeling, demand reconstruction,
pricing, risk scenarios, planning and seasonal backtests. It is derived from
`optivoyage.contracts`, `features/modeling.py`, `demand/remaining.py`,
`optimize/economics.py`, `pricing/`, `backtest/` and `ops/forecast.py`.
Imports use the same `catalog/*.parquet`, `observed/*.parquet` and
`manifest.json` layout as generated datasets. They never need hidden tables.

All money is **INR rupees per room-night or seat**, including international
products; currency codes describe FX exposure and do not trigger conversion.
Counts are whole `int64` units; money and ratios are `float64`. Strings are
UTF-8. `bool` accepts true/false or 1/0. Dates are timezone-naive
`datetime64[ns]`; every `week` or `*_week` is a midnight Monday, representing
an ISO week. Event start/end dates can be any calendar day. IDs are lowercase
letters/digits separated by hyphens or underscores. Zero event rows are valid.

## Tables and keys

Every column listed below must exist after mapping, including nullable columns.
Only fields marked `?` may contain nulls. Required tables must be mapped and
nonempty. Optional tables may be omitted; imports persist typed empty versions
and issue warnings. An omitted or absent event row means zero arrivals, not
proof that reporting was complete. Do not use incomplete logs as zero demand.

| Table | Required mapping | Unique key | Purpose |
| --- | --- | --- | --- |
| destinations | Yes | destination_id | Segments, calendar scope, currency exposure |
| suppliers | Yes | supplier_id | Supplier grouping and contract metadata |
| products | Yes | product_id | Product attributes, capacity, lot bounds |
| calendar_events | No | event_id | Known calendar regressors; Diwali season lookup |
| allotment_offers | Yes | offer_id **and** (product_id, travel_week, offer_week) | Available procurement choices |
| searches | No | (product_id, search_week, stay_week) | Intent, sold-out exposure, search unconstraining |
| bookings | Yes | (product_id, booking_week, stay_week) | Gross accepted arrivals, training and realized outcomes |
| cancellations | No | (product_id, cancel_week, stay_week) | Net on-books, retention and realized cancellations |
| rate_quotes | Yes | (product_id, quote_week, stay_week) | Market-relative pricing and offer economics |
| fx_rates | No | (currency, week) | FX changes and scenario exposure |
| trend_index | No | (destination_id, week) | Intent level and four-week change |

`products.destination_id` and `trend_index.destination_id` reference
destinations; `products.supplier_id` references suppliers. All fact product IDs
reference products. Calendar `scope_value` references a destination ID when
scope is `destination`, and a destination region when scope is `region`.

### destinations

| Column | Type / units | Constraint |
| --- | --- | --- |
| destination_id | string | Unique ID |
| name, country, airport | string | Required labels and airport code |
| region | string | north_india, west_india, south_india, east_india, northeast_india, islands_india, middle_east, southeast_asia, south_asia, central_asia |
| dest_type | string | beach, hill, heritage, spiritual, city, island, backwater, desert |
| lat, lon | float64 / degrees | [-90,90], [-180,180] |
| currency | string | FX exposure code, e.g. INR, AED, THB |
| seasonality_profile | string | A supported profile from `twin/seasonality.py`; static compatibility metadata |
| demand_index | float64 / relative index | >0; static compatibility metadata |
| growth_rate | float64 / annual fraction | Static compatibility metadata |
| price_level | float64 / relative index | >0; static compatibility metadata |
| is_international | bool | Feature segment |

Compatibility metadata is still required by the store's strict dimension
contract even where the current observed pipeline does not consume it. It can
be supplied through explicit constants. Imported destination IDs are unrestricted
by the simulator's curated destination list; region/type/profile categories
remain governed by the contracts.

### suppliers

| Column | Type / units | Constraint |
| --- | --- | --- |
| supplier_id | string | Unique ID |
| name | string | Required label |
| kind | string | hotel_group, airline |
| release_days | int64 / days before travel | >=0 |
| refund_share | float64 / fraction | [0,1] |
| payment_terms | string | prepaid, deferred |
| currency | string | Currency code; monetary columns are already INR |

Supplier defaults are metadata. Each offer carries the effective release and
refund terms used by the planner.

### products

| Column | Type / units | Constraint |
| --- | --- | --- |
| product_id | string | Unique ID |
| kind | string | hotel_room, flight_block |
| destination_id, supplier_id | string | Foreign keys |
| name | string | Required label |
| star_band? | nullable Int64 / stars | 3..5; required for hotels, null for flights |
| room_type? | string | standard, deluxe; required for hotels, null for flights |
| origin? | string | Nonempty airport for flights; null for hotels |
| capacity | int64 / units per stay week | >0; used as censoring proxy without search exposure |
| base_rate | float64 / INR per unit | >0 |
| lot_size | int64 / units | >=1 |
| min_units | int64 / units | >=0; offers supply effective minimums |

### calendar_events

| Column | Type / units | Constraint |
| --- | --- | --- |
| event_id | string | Unique ID |
| name | string | Diwali windows require the name Diwali (case-insensitive) |
| kind | string | national_holiday, festival, long_weekend, school_vacation, destination_event |
| start_date, end_date | datetime64[ns] / inclusive days | start_date <= end_date |
| scope | string | all, region, destination |
| scope_value? | string | Required and nonempty for region/destination scopes |
| intensity | float64 / relative effect | [-1,3] |

### Observable facts

| Table | Columns and types beyond the key | Units / constraints |
| --- | --- | --- |
| allotment_offers | offer_id:string, product_id:string, travel_week:datetime, offer_week:datetime, unit_cost:float64, block_size:int64, min_units:int64, available_units:int64, release_days:int64, refund_share:float64 | Cost >0 INR/unit; block >0; min/available >=0 units; release >=0 days; refund [0,1]; offer_week <= travel_week |
| searches | product_id:string, search_week:datetime, stay_week:datetime, searches:int64, sold_out_searches:int64 | Both counts >=0; sold_out_searches <= searches; search_week <= stay_week |
| bookings | product_id:string, booking_week:datetime, stay_week:datetime, units:int64, avg_price:float64 | Gross accepted units >=0; weighted average actual INR/unit >=0; booking_week <= stay_week |
| cancellations | product_id:string, cancel_week:datetime, stay_week:datetime, units:int64 | Cancelled units >=0; cancel_week <= stay_week |
| rate_quotes | product_id:string, quote_week:datetime, stay_week:datetime, market_rate:float64 | INR/unit >0; quote_week <= stay_week |
| fx_rates | currency:string, week:datetime, inr_per_unit:float64 | INR per foreign currency unit >0; use 1 for INR |
| trend_index | destination_id:string, week:datetime, index:float64 | Nonnegative relative intent index |

Aggregate raw transactions to these keys before mapping. Duplicate rows are
errors, not implicitly summed. Cancellations are separate positive counts;
do not encode them as negative bookings. Room-night/seat semantics must be
consistent across bookings, capacity, offers and prices. The importer does not
explode multi-night reservations or convert row-dependent currencies.

## Time coverage and feature history

The mapping explicitly sets `history_start < as_of < horizon_end`. Weekly
boundaries are their containing Mondays. All observed event weeks must be at
or before the as-of Monday, with stay/travel weeks within the declared interval.
Event weeks can precede history_start when observing early bookings for the
first stay. `max_lead_weeks` defaults to 26 and must cover every observed lead.
No future observations should be included as if known today.

| Consumer / feature | History requirement and missing-data behavior |
| --- | --- |
| Quantile fit | >=20 completed stay weeks; last 8 weeks calibrate, preceding 10% of development weeks validate |
| Bootstrap / registered six-origin evaluation | >=64 declared weekly stay buckets through as_of: oldest origin is 44 weeks before as_of and needs >=20 weeks; validation rejects shorter declared history |
| Pace and on-books | Accepted/cancelled events through decision; last-two-week pace compares decision with decision minus 2 weeks; missing events count as zero |
| Search intent / sold-out share / look-to-book | Search events through decision, matched to product and stay; missing denominators leave NaN; missing search tables invoke booking/capacity-based EM reconstruction |
| Trailing booked means | Full 4, 8, 12 completed weekly buckets strictly before decision; shorter histories leave NaN |
| Same week / same lead last year | Matched stay and decision shifted 52 weeks; unavailable prior-year values leave NaN |
| Year-over-year trailing 8-week ratio | Prior 8-week window shifted 52 weeks: about 60 weeks before decision; unavailable history or zero denominator leaves NaN |
| Trend level / change | Latest visible index and latest visible index at decision minus 4 weeks; no match leaves NaN |
| FX ratio | Latest visible FX and latest visible FX 12 weeks earlier; INR ratio is 1; missing foreign history leaves NaN |
| Rate / offer features | Latest quote and latest eligible offer observed by decision; quote and offer must share product/stay for buying candidates; offer release deadline still applies |
| Pickup / retention / cancellation | Completed observed booking/cancellation curves, pooled with fallback segments; explicit full lead histories improve reliability |
| Price response and price support | Matched completed booking/quote observations with price variation; constant prices cannot identify actionable price elasticity/support |
| Calendar | Known inclusive event windows; no historical demand required; empty calendar yields neutral event features |
| Seasonal strategy backtest | Decision defaults to 12 weeks before the first travel Monday. Full prior year: every travel week minus 52 weeks must be >=history_start; also >=26 weeks before the decision, decision <=as_of, travel end <=horizon_end |

Coverage diagnostics include event/stay date ranges per product and table,
observed completed stay-week counts and history versus feature requirements.
Sparse histories warn even if the declared interval is sufficient; callers
must establish whether absent rows really mean zero. For planning, include
current offers and visible quotes for the desired future travel weeks.
Optional missing FX/trends imply neutral scenario fallbacks or missing features;
provide FX history for meaningful foreign-currency risk. Missing cancellations
mean zero recorded cancellations. Missing searches reduce censoring evidence.

Season identifiers are currently the fixed supported 2024–2026 windows in
`backtest/models.py`; importing later dates does not create new season IDs.

### Pricing beyond observed markups

The pricing endpoint applies a price response to the remaining-demand
distribution and recommends a retail price for a fixed lot. The plan's
selling-price anchor is the visible market quote times the base markup
and the point-in-time sale-price calibration. The allocation optimizer
and risk simulation use that anchor. The seasonal backtest buys against
the same economics and scores bought units at realized booked prices.
Its buying and scoring paths do not call the recommended-price curve.

The live operations comparison applies accepted repricing instructions
to future bookings and compares realized cash against an untouched copy
of the purchase plan. The conditional price replay isolates pricing at
fixed lots and fixed INR prices. It integrates weekly binomial bookings
and cancellations over the original twin search and quote paths, then
repeats with the decision quote held fixed. Only evaluation opens the
future paths and simulated market response. The price policy fits on
public search, booking and quote rows.

The seed-7 horizon comparison at 20 November 2026 uses every offered
product/week in the calibration fixture, including zero-quantity rows.
Equality to the 0.70× and 1.40× endpoints uses relative tolerance `1e-6`. Quantities
are identical across pricing policies. The comparison judges realized
pricing value by the forward operations comparison as well as the
conditional replay. The replay holds market search and quote paths
fixed and places no portfolio budget on the sum of independently priced
lots.

| Baseline | Rows | Ceiling | Floor | Interior | Ceiling elasticity (median) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tiny | 170 | 108 (63.53%) | 42 (24.71%) | 20 (11.76%) | −2.508 |
| Small | 1,453 | 1,067 (73.43%) | 267 (18.38%) | 119 (8.19%) | −2.511 |

The 81.3% small A8 ceiling share from the seasonal sale-price experiment
uses season-specific decision snapshots. The 73.4% here is for the
single November pricing horizon. The historical markup support below
uses completed, quote-matched booking rows before funnel exclusions.

| Preset | Kind | Price rows | P95 | P99 | Maximum |
| --- | --- | ---: | ---: | ---: | ---: |
| Tiny | Hotel | 26,460 | 1.1796× | 1.2095× | 1.2615× |
| Tiny | Flight | 13,230 | 1.1776× | 1.2108× | 1.2775× |
| Small | Hotel | 391,392 | 1.1671× | 1.1970× | 1.2920× |
| Small | Flight | 97,848 | 1.1818× | 1.2105× | 1.2873× |

The two candidates use the same historical support edge per product
kind. Estimate the unweighted P99 of log markups on the eligible
observed search, booking and quote funnel, then convert it back to a
markup inside the guardrails. For this fit a stay Monday must precede
the decision week. The cap candidate ends its price search at that
edge. The conservative tail keeps the full 0.70×–1.40× search and the
existing conversion through the edge. Past it, the logit continues
with the steeper of the fitted body slope and a conservative
upper-quartile slope. The upper-quartile slope is fitted with product
intercepts and the existing kind prior. Subtract 1.645 times its
profile-information standard error for a one-sided 95% Wald adjustment.
The additional penalty in the logit grows with log distance past
support. If upper-tail information is insufficient, use the body
response. The pooling, percentiles and confidence level were set
from observed history before replay.

| Preset | Kind | Funnel support edge | Conservative slope bound |
| --- | --- | ---: | ---: |
| Tiny | Hotel | 1.2091× | −3.369 |
| Tiny | Flight | 1.2119× | −3.916 |
| Small | Hotel | 1.1970× | −3.183 |
| Small | Flight | 1.2100× | −3.416 |

The twin-price optimum is scanned in 0.01× increments through 2.00×
for evaluation. The above / at / below counts classify that optimum
against 1.40× among each policy's 1.40× recommendations. The replay
P&L sums all priced rows, including zero-quantity rows.

| Preset | Policy | At ceiling | At floor | Interior | Original-quote replay, ₹ lakh | Frozen-quote replay, ₹ lakh | Above / at / below, original | Above / at / below, frozen |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tiny | Baseline | 108 | 42 | 20 | 118.53 | 105.96 | 49 / 7 / 52 | 37 / 4 / 67 |
| Tiny | Support cap | 0 | 42 | 128 | 93.15 | 93.65 | — | — |
| Tiny | Conservative tail | 52 | 42 | 76 | 126.37 | 118.59 | 34 / 2 / 16 | 22 / 3 / 27 |
| Small | Baseline | 1,067 | 267 | 119 | 1,862.96 | 1,527.29 | 586 / 34 / 447 | 390 / 33 / 644 |
| Small | Support cap | 0 | 267 | 1,186 | 1,272.54 | 1,282.46 | — | — |
| Small | Conservative tail | 654 | 267 | 532 | 1,905.64 | 1,616.09 | 429 / 21 / 204 | 280 / 24 / 350 |

At the remaining ceiling rows the conservative median elasticity is
−3.307 on tiny and −3.129 on small. Among *all* positive quantities,
the fixed-lot twin classifications above / at / below are 53 / 7 / 68
on tiny and 629 / 34 / 523 on small with original quotes. On frozen
quotes they are 42 / 4 / 82 and 429 / 33 / 724, respectively.
Policies share these classifications because they share their lots.

The 1.45× sensitivity uses the baseline's ceiling cohort. It is an
evaluation outside the production guardrail.

| Preset / path | P&L at 1.40×, ₹ lakh | P&L at 1.45×, ₹ lakh | Delta, ₹ lakh | Rows where 1.45× wins |
| --- | ---: | ---: | ---: | ---: |
| Tiny / original | 105.09 | 98.29 | −6.80 | 45 / 108 |
| Tiny / frozen | 93.82 | 78.03 | −15.79 | 33 / 108 |
| Small / original | 1,712.49 | 1,632.55 | −79.94 | 528 / 1,067 |
| Small / frozen | 1,375.25 | 1,121.33 | −253.92 | 326 / 1,067 |

The operations comparison uses the same starting plans and common
simulation seeds. The six established small cases are seeds 7, 11 and 13
at ₹5 Cr and ₹50 Cr. Tiny adds the two budgets at seed 7. Operations
already restricts its recommended reprices using destination/kind
P05–P95 evidence, so the pricing changes are smaller there.

| Preset | Policy | Managed, ₹ lakh | Untouched, ₹ lakh | Managed wins |
| --- | --- | ---: | ---: | ---: |
| Tiny | Baseline | 105.43 | 69.40 | 2 / 2 |
| Tiny | Support cap | 105.43 | 69.40 | 2 / 2 |
| Tiny | Conservative tail | 105.43 | 69.40 | 2 / 2 |
| Small | Baseline | 2,365.27 | 1,683.37 | 6 / 6 |
| Small | Support cap | 2,365.44 | 1,683.37 | 6 / 6 |
| Small | Conservative tail | 2,365.36 | 1,683.37 | 6 / 6 |

HTTP timings use the same in-process API route and a loaded forecasting
context. First call includes fitting the price response. The second
column measures new product/week calls after the fit. The last column
uses repeat calls from the response cache. The replay retains every
candidate. Small HTTP timings use the 1,332 rows accepted by the route,
and 121 Port Blair rows with underscore product IDs use the engine
directly because the existing HTTP validator rejects those IDs.

| Preset | Policy | First call, ms | New-call median, ms | Cached median, ms |
| --- | --- | ---: | ---: | ---: |
| Tiny | Baseline | 93.30 | 5.24 | 1.86 |
| Tiny | Support cap | 92.17 | 5.08 | 1.91 |
| Tiny | Conservative tail | 88.02 | 5.28 | 1.83 |
| Small | Baseline | 1,994.79 | 9.18 | 3.42 |
| Small | Support cap | 1,719.44 | 8.09 | 3.15 |
| Small | Conservative tail | 1,613.34 | 7.04 | 2.74 |

The conservative tail is the default. It increased original-path
replay P&L by ₹7.83 lakh on tiny and ₹42.68 lakh on small, increased
frozen-path P&L on both, and preserved all eight operations wins.
The support cap reduced replay P&L on both paths and was discarded.
Set `OPTIVOYAGE_PRICE_EXTRAPOLATION=baseline` to use the previous
response in either API profile.

Twin calibration measures 45.01% ceilings and 14.11% waits under the
new default. The wait bound still holds. The ceiling bound was
re-pinned to 40–50% after the measured replay gains. Expected fast-plan
ROI is 18.75%, unchanged by this pricing curve and higher than the
pre-sale-calibration reference. The old 10–15% band was re-pinned to
17–20% for the earlier sale-price calibration.

Tiny's complete A8 JSON reports are byte-identical before and after
adoption for both fixed and data-driven windows. The two policies
also produced identical complete per-window JSON for all 28 small
A8 windows, with zero calls to either the recommendation curve or
the response fitter. Every small realized outcome matched the previous
A8 replay across all five strategies.

[Machine-readable replay, operations, timings and byte checks](../../artifacts/reports/pricing-extrapolation.json)

## Real-data truth and live operations

Seasonal backtest truth is **accepted bookings arriving at or after the decision
week, minus cancellations arriving in the same window, clipped at zero**. The
window is inclusive of the decision Monday; inputs for seasonal decisions are
strictly earlier. Revenue uses those arrivals' weighted average actual price,
falling back to the candidate selling price when no units arrived. Earlier
bookings do not enter the remaining-demand ceiling. Every buying strategy and
the hindsight oracle share this realized window.

Real bookings are **censored when inventory sold out**: lost demand was never
accepted. Reported realized profit and oracle comparisons are conditional on
observed arrivals, not estimates of unconstrained market opportunity. Search
exposure (`sold_out_searches`) supports training reconstruction; without it,
capacity-based EM is a proxy, not observed truth. Forecast rolling evaluation
scores observable reconstructed completed demand; hidden ground-truth metrics
remain unavailable for imports.

Live market execution remains **synthetic-only**. `ops/market.py` needs hidden
`product_params` conversion/elasticity and `future_bookings`,
`future_cancellations`, `future_rate_quotes`, `future_allotment_offers`. Real
imports do not invent these facts. Planning, price diagnostics, retraining and
historical backtests use public data; attempting hidden simulation reads on an
import produces a clear synthetic-only error.

## Mapping and commands

See [mapping.example.yaml](mapping.example.yaml). Paths/globs resolve relative
to the mapping file; files are concatenated in sorted path order. CSV and
Parquet can be used per table. Unknown mapping options and table names fail
validation. Transformations run in this order:

1. Rename source columns to canonical names (duplicate output names fail).
2. Add constant columns or fill existing nulls. Constants do not overwrite values.
3. Apply value maps; unmapped values remain for contract validation.
4. Parse date columns with their explicit `strptime` format (default ISO8601).
5. Multiply numeric columns by positive finite `scale` factors. Convert to INR
   and whole canonical units here, e.g. paise ×0.01. Fractional counts fail.

Extra source columns warn and are dropped. Missing columns, bad types, required
nulls, duplicate keys, negative quantities/prices, invalid categories/dates,
dangling foreign keys and insufficient declared training history are errors.
`data validate` exits 1 on errors and 0 on warnings alone. Import validates again
before writing. Named publication is atomic; unchanged content is reused, while
changed content requires a new name. The manifest contains a SHA-256 content
fingerprint, normalized mapping, source file paths/hashes, clock and row counts.

```powershell
optivoyage data validate --mapping .\data\mapping.yaml
optivoyage data import --mapping .\data\mapping.yaml --name customer-v1 --root C:\ov-data
optivoyage data list --root C:\ov-data
optivoyage bootstrap --dataset customer-v1 --root C:\ov-data
$env:OPTIVOYAGE_ARTIFACTS_DIR = 'C:\ov-data'
$env:OPTIVOYAGE_DATASET = 'customer-v1'
Remove-Item Env:OPTIVOYAGE_PRESET -ErrorAction SilentlyContinue
python -m optivoyage_api
```

`OPTIVOYAGE_DATASET` and explicitly configured `OPTIVOYAGE_PRESET` are mutually
exclusive (including values loaded from dotenv). With neither, the existing
small preset default is unchanged. Imported API startup never generates data
or trains; absent data or a missing registered forecaster produces an error
with preparation commands. Explicit `OPTIVOYAGE_FORECASTER=baseline` allows
untrained baseline planning. Preset bootstrap remains unchanged. Reuse of an
existing model is automatic; use a new dataset name for revised training data.

The import equivalence test exports all tiny public tables with renamed columns,
day-first dates and paise prices, bootstraps real quantile models with a portable
Fourier backend, compares feature tables and whole-unit plan allocations, then
runs a short seasonal backtest. Monetary tolerance is relative 1e-8 / absolute
1e-6 INR; no hidden tables are imported.
