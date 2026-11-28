# Public hotel observations

The `hotels-public` import trains the existing LightGBM quantile forecaster on
Portuguese hotel reservation observations. Procurement supply is simulated.
The original dates are preserved. The registered forecast evaluation and all
five buying strategies run on four eligible historical peak windows in
2016–2017. Existing simulation presets retain their original six season IDs
and window definitions.

## Sources, licensing and download receipt

**Hotel Booking Demand:** Nuno Antonio, Ana de Almeida and Luís Nunes,
“Hotel booking demand datasets”, *Data in Brief* **22** (2019), 41–49,
[doi:10.1016/j.dib.2018.11.126](https://doi.org/10.1016/j.dib.2018.11.126).
The dataset is licensed under
[Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/).
The adaptation consists of filtering, expanding stays into room-nights,
aggregating weeks, converting EUR to INR, and adding simulated procurement.
Original observations are credited to the authors; this adaptation does not
imply their endorsement.

The approved distribution is the
[TidyTuesday CSV](https://raw.githubusercontent.com/rfordatascience/tidytuesday/master/data/2020/2020-02-11/hotels.csv),
whose [data dictionary](https://github.com/rfordatascience/tidytuesday/blob/master/data/2020/2020-02-11/readme.md)
describes the reservation fields. It contains 119,390 reservations for an
anonymous resort hotel in the Algarve and an anonymous city hotel in Lisbon,
with arrival dates from 1 July 2015 to 31 August 2017.

| Receipt | Value |
| --- | --- |
| Download date | 2026-11-25 |
| Size | 16,855,599 bytes (16.86 MB, decimal) |
| SHA-256 | `7c2ae42a7353905ea136e5c2287f17c92c5435826598bfbb8491c6f0c7b1fc06` |
| Raw path | `artifacts/public-data/raw/hotel-bookings/hotels.csv` |
| Receipts | `SOURCES.md` and `source.json` beside the CSV |

The downloader only fetches that HTTPS URL, rejects redirects outside its raw
GitHub host, and bounds the total raw directory to 300,000,000 bytes, including
space reserved for receipts. Existing downloads are checked against their
receipt. Raw content is read as data and is never executed.

**US BTS T-100 Domestic Segment (All Carriers): skipped.** The
[official download page](https://transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ=GEE&QO_fu146_anzr=)
was inspected on 2026-11-25. It presents interactive geography, year, period
and field selectors, including a prezipped-file checkbox, rather than a direct
annual data URL. No noninteractive annual download was obtained. The most
recent complete calendar years would be 2024 and 2025. No alternate host or
mirror was used; no T-100 bytes, flight adapter, flight import or flight report
were produced. T-100 is a US federal public-domain source; cite the US
Department of Transportation, Bureau of Transportation Statistics, TranStats,
*T-100 Domestic Segment (All Carriers)* if that optional import is added later.
Any weekly booking allocation and distance-based fares derived from it must
be labelled partially synthetic; monthly passengers/seats do not provide
booking dates or fares.

## Observation conversion

`python -m optivoyage.data.public.hotel_bookings` exposes `download` and
`prepare`. The adapter emits canonical Parquets, `mapping.yaml`,
`adr-statistics.parquet` and `provenance.json`. The checked-in mapping is
[mappings/hotel-bookings.yaml](mappings/hotel-bookings.yaml); the contract is
[dataset-schema.md](dataset-schema.md).

- Destinations retain the location distinction: `algarve` and `lisbon`, country
  Portugal, beach/city types, approximate regional coordinates and FAO/LIS
  airport annotations. They do not identify the hotels' exact sites.
- Products retain **hotel × original reserved room code**, for example
  `algarve-a` and `lisbon-d`. Hotel/code pairs with fewer than **100 retained
  reservations** are dropped, without merging. The threshold is applied after
  invalid-price/zero-night/date filtering. `algarve-b`, `algarve-l` and
  `lisbon-c` account for 20 dropped records in this run.
- Each reservation is assumed to represent one room. Expand its recorded
  weekend plus weekday nights into daily room-nights, assigning each night to
  its own Monday stay week. A Sunday-to-Tuesday stay therefore contributes to
  two different stay weeks. Guest counts are not multiplied into room units.
- Infer the booking day as arrival date minus `lead_time` days. Aggregate
  gross room-nights, including canceled reservations, by product, booking
  Monday and stay Monday. Preserve the room-night-weighted observed ADR as
  `avg_price`; counts are int64 and money is float64.
- Cancellations are separate positive room-night counts for `is_canceled=1`,
  dated by `reservation_status_date`. A cancellation applies to each reserved
  stay night's week. Status changes after the observation cutoff are not
  visible. Cancellations before booking exclude that reservation; cancellation
  events after their stay week cannot fit the contract and are omitted and
  counted, never moved to an earlier week. The latter count is zero here.
- `rate_quotes` contains the same actual weighted ADR at each product ×
  booking week × stay week, dated to the inferred booking week. This is a
  **transaction-derived rate proxy**, not an independent market quote feed.
  Full-stay-week mean, median, minimum and maximum ADR statistics are saved
  separately and never backdated into earlier quote snapshots.
- Every monetary field is INR, using the fixed assumption **1 EUR = ₹90**;
  the contract's `currency=EUR` denotes exposure and does not convert amounts.
  No historical FX series, price noise, missing-price fills or synthetic
  reservation demand is introduced. Nonfinite, zero and negative ADR records
  are excluded, so the positive-price subset is the modeled population.

The clock is `history_start=2015-07-06`, `as_of=2017-08-27` (Sunday),
`horizon_end=2017-09-04`. The initial partial arrival week is excluded. The
engine treats the containing as-of Monday as a completed training week, so
using Sunday 27 August includes the last complete arrival week, starting
21 August, and keeps the incomplete 28 August week out of training/evaluation.
Only bookings/status events on or before the explicit cutoff are observed.
Previously booked future nights remain available through the horizon, but
arrivals after 31 August are absent and future occupancy is incomplete.
Nights outside the declared interval are excluded. The static mapping allows
120 lead weeks; the generated mapping records the observed maximum of 105,
which accommodates unusually early real reservations without clipping them.

## Simulated supply and compatibility metadata

Every assumption below is recorded with its value/formula in the canonical
`provenance.json`. The evaluation command verifies canonical table hashes
against the import manifest, copies this metadata to the imported dataset's
`public-provenance.json`, and embeds it in the final report. The existing
import manifest independently retains canonical source hashes, mapping,
clock and row counts. Its format is unchanged.

**Region placeholder:** `middle_east` is the schema-required shared region label for Portugal; renaming that label preserves results, while changing group membership can affect scenario correlation/CVaR and risk-aware allocations (each reported peak contains just one destination).

| Table / columns | Assumption or derivation |
| --- | --- |
| `destinations.region` | `middle_east`, a required schema compatibility placeholder: there is no Europe enum. **Portugal is not in the Middle East.** Region analyses using this value are not geographic evidence. |
| `destinations.seasonality_profile` | `europe_summer`, supported static metadata; learned seasonality uses observations. |
| `destinations.demand_index`, `price_level`, `growth_rate`, `is_international`, `currency` | `1`, `1`, `0`, `true`, `EUR`; annotations, not measured demand drivers. IDs/names/types/coordinates/airports are location annotations. |
| All `suppliers` columns | One synthetic supplier per hotel; location-derived ID and name, `kind=hotel_group`, `release_days=14`, `refund_share=0.50`, `payment_terms=prepaid`, `currency=EUR`. No real supplier identity or contract terms are available. |
| `products.product_id`, `name`, `kind`, `destination_id`, `supplier_id` | Slugs and labels from hotel/reserved code; `kind=hotel_room`; references to the annotated location and synthetic supplier. |
| `products.star_band`, `room_type`, `origin` | `4`, `standard`, null. Required compatibility values: stars and room quality are unknown. Original room codes remain in product IDs/names; no code is interpreted as a quality rank. |
| `products.capacity` | `ceil(1.20 × maximum observed gross room-nights in a stay week)` per product, using the retained sample; a capacity proxy, not actual room stock. |
| `products.base_rate`, `lot_size`, `min_units` | Room-night-weighted observed ADR × 90; `1`; `0`. Base-rate metadata is derived from the full retained sample. |
| `allotment_offers.product_id`, `travel_week`, `offer_week`, `offer_id` | Synthetic candidate snapshots for observed product/stay pairs at leads `20,18,16,14,12,10,8,6,4,2` weeks, matching the Market Twin default timing. IDs combine product/travel/offer dates. |
| `allotment_offers.unit_cost` | Latest observed ADR for the same product/stay at or before the offer snapshot × `0.75`, a fixed 25% wholesale margin. No future ADR is used to set an earlier offer's cost. |
| `allotment_offers.available_units` | `max(1, floor(product.capacity × 0.30))`, a deterministic 30% offer share; snapshots are alternative capacities, not additive inventory. |
| `allotment_offers.block_size`, `min_units`, `release_days`, `refund_share` | `1`, `0`, `14`, `0.50`. Availability and release/refund terms are all simulated. |

There is no simulated offer probability, price variation or random selection.
Seed 7 is explicit and passed through the importer/model pipeline. Offer
snapshots without a visible positive real price are omitted (2,333 here).
Searches, calendar events, trends and FX are typed empty tables with importer
warnings. No hidden simulation tables are created.

## Re-run from the repository root

Use the signed project interpreter. These commands create new generated files
only under the approved artifact directories. `prepare` refuses an existing
output directory; for an independent repeat, choose a fresh output/root and
use its generated mapping. Identical named imports reuse existing content;
changed content requires a new name or root.

```powershell
.venv\Scripts\python.exe -m optivoyage.data.public.hotel_bookings download --downloaded-on 2026-11-25
.venv\Scripts\python.exe -m optivoyage.data.public.hotel_bookings prepare
.venv\Scripts\python.exe -m optivoyage data validate --mapping docs/data/mappings/hotel-bookings.yaml
.venv\Scripts\python.exe -m optivoyage data import --mapping docs/data/mappings/hotel-bookings.yaml --name hotels-public --root artifacts/public-data/seasonal
.venv\Scripts\python.exe -m optivoyage data list --root artifacts/public-data/seasonal
.venv\Scripts\python.exe -m optivoyage bootstrap --dataset hotels-public --root artifacts/public-data/seasonal
.venv\Scripts\python.exe -m optivoyage.data.public.evaluate --root artifacts/public-data/seasonal
```

The evaluation module reads the registered model's existing six-origin report
and calls the existing seasonal comparison for every supported season. It
writes `artifacts/reports/public-hotels.json`, including each realized result's
`share_of_oracle` (a fraction; multiply by 100 for percent). When no completed
season qualifies it records `status=unavailable` with an explicit history or
coverage reason. A zero-profit oracle has an undefined per-season share,
recorded as null rather than a fabricated percentage.

The standalone strategy CLI supports imported datasets and repeatable explicit
windows; ISO start/end dates are inclusive **Monday travel-week labels**.
Without `--season`, imports use the calendar/peak discovery rule below;
presets use exactly their existing identifiers, dates and decision clocks.

```powershell
.venv\Scripts\python.exe -m optivoyage backtest strategies --dataset hotels-public --root artifacts/public-data/seasonal --budget 48971157.53
.venv\Scripts\python.exe -m optivoyage backtest strategies --dataset hotels-public --root artifacts/public-data/seasonal --budget 48971157.53 --season summer-2016:2016-08-22:2016-09-12 --season summer-2017:2017-07-31:2017-08-21
```

An explicit window covers the full catalog. Auto-discovered destination peaks
restrict candidates to that destination. Both routes refit from strictly
pre-decision observations and use the same five strategies, budget, lot bounds,
availability and concentration caps. Optional `--output PATH` saves the raw
standalone strategy report; the public evaluation command adds the accepted
forecast/provenance and per-season oracle shares.

For a fresh run on a machine where Prophet/Stan cannot execute, the portable
training command is below. Run it after import and before bootstrap; bootstrap
then reuses the registered LightGBM model. `--train` trains only when there is
no usable registered model. Fourier and Prophet results can differ, so the
report and model manifest identify the actual run.

```powershell
.venv\Scripts\python.exe -m optivoyage.data.public.evaluate --root artifacts/public-data/seasonal --train
.venv\Scripts\python.exe -m optivoyage bootstrap --dataset hotels-public --root artifacts/public-data/seasonal
```

To repeat the same conversion without overwriting existing generated files:

```powershell
.venv\Scripts\python.exe -m optivoyage.data.public.hotel_bookings prepare --output artifacts/public-data/canonical/hotels-repeat
.venv\Scripts\python.exe -m optivoyage data validate --mapping artifacts/public-data/canonical/hotels-repeat/mapping.yaml
.venv\Scripts\python.exe -m optivoyage data import --mapping artifacts/public-data/canonical/hotels-repeat/mapping.yaml --name hotels-public --root artifacts/public-data/repeat
.venv\Scripts\python.exe -m optivoyage bootstrap --dataset hotels-public --root artifacts/public-data/repeat
.venv\Scripts\python.exe -m optivoyage.data.public.evaluate --root artifacts/public-data/repeat --canonical artifacts/public-data/canonical/hotels-repeat --output artifacts/reports/public-hotels-repeat.json
```

The static mapping intentionally uses a conservative 120-week lead limit;
the generated mapping uses the exact maximum, so the two mapping fingerprints
can differ although the canonical table bytes and modeled observations agree.

## Measured run: 2026-11-25

The current dataset is
`artifacts/public-data/seasonal/datasets/hotels-public`, content hash
`2cf205f96929c431ed567ec5d68725d0e0f3405dcaedcdf944e82fbb65f554a6`.
The model is `b3f50470d109`, using LightGBM 4.7 and the actual Prophet
seasonality backend for both destinations. Bootstrap completed with 24
planning candidates. No compiled-package block prevented training.

| Imported table / measure | Count |
| --- | ---: |
| Raw reservations | 119,390 |
| Retained reservations before stay-interval clipping | 117,380 |
| Gross room-nights | 404,999 |
| Recorded canceled room-nights through cutoff | 153,393 |
| Destinations / synthetic suppliers / products | 2 / 2 / 13 |
| Weekly booking rows | 23,443 |
| Weekly cancellation rows | 12,636 |
| Transaction-derived quote rows | 23,443 |
| Simulated offer rows | 12,057 |
| Searches / events / trends / FX rows | 0 / 0 / 0 / 0 |

Exclusions are sequential, so they do not double-count records: 1,960
nonpositive/missing ADR records, 30 bookings made after the cutoff, and 20
rare-room records. Zero-night, missing-room and cancellation-before-booking
filters remove zero additional records in that order. Another 935 room-nights
are outside the stay interval; reservations can straddle that boundary.

Six eight-week-spaced forecast origins are 2016-10-17, 2016-12-12,
2017-02-06, 2017-04-03, 2017-05-29 and 2017-07-24, for decision leads
4/8/12 weeks. The pooled evaluation contains 1,716 product/stay/lead/origin
rows, with repeated items across folds as defined by the existing evaluator.

| Forecaster | WAPE | P10–P90 coverage | Evaluation rows |
| --- | ---: | ---: | ---: |
| LightGBM quantiles + conformal calibration | 15.92% | 79.84% | 1,716 |
| Seasonal naive | 61.68% | 86.19% | 1,716 |
| Eight-week moving average | 34.67% | 84.50% | 1,716 |

These ratios score the engine's observable reconstructed **gross** completed
room-night target. They are not demand or profit measurements against hidden
unconstrained truth. Search exposure is absent and the synthetic capacity
exceeds observed peaks, so the reconstruction generally retains observed
accepted demand. Ground-truth metrics remain null in the JSON report.

The dataset-scaled budget is **₹48,971,157.53 per strategy/season**, calculated
as `0.50 × 4 × 0.75 × median completed-week gross observed revenue`: half
of four median weeks' gross demand at the assumed wholesale cost ratio.
The scale uses the full retained sample and is a scenario assumption.

Imported datasets use dated/scoped `calendar_events` when present. Otherwise,
for each destination and year, enumerate contiguous **four-week** windows and
choose the largest gross booking-unit total in the corresponding window
**52 weeks earlier**; ties choose the earliest date. Prior-year demand is
already completed before the eight-week buying decision. No target-year demand
magnitude chooses the window. Coverage filters require an observed row for
each destination/week in both windows, a full prior year within declared
history, at least 26 history weeks before the decision, and all travel outcomes
completed by the source cutoff. These coverage checks use the final source's
availability and therefore still condition the benchmark's sample selection.

Calendar/explicit windows obey the same date/history gates; event dates are
normalized to their containing Mondays and event destination/region scopes
restrict candidates. The hotel import has no calendar events, so the fallback
selects the following four seasons. Travel bounds below are Monday labels;
the last stay week includes the following Sunday.

| Season | Travel Mondays (inclusive) | Decision Monday | Destination |
| --- | --- | --- | --- |
| `peak-algarve-2016` | 2016-08-22 – 2016-09-12 | 2016-06-27 | Algarve |
| `peak-lisbon-2016` | 2016-09-12 – 2016-10-03 | 2016-07-18 | Lisbon |
| `peak-lisbon-2017` | 2017-06-12 – 2017-07-03 | 2017-04-17 | Lisbon |
| `peak-algarve-2017` | 2017-07-31 – 2017-08-21 | 2017-06-05 | Algarve |

Every strategy receives the same ₹48,971,157.53 budget per window, a 25%
destination spend cap and a 20% supplier cap. Each scoped window contains one
hotel and synthetic supplier, making the effective supplier ceiling
₹9,794,231.51; unused budget is permitted. Fits use Fourier seasonality, one
CPU thread, seed 7 and strictly pre-decision observations. OptiVoyage uses
256 optimization scenarios and the existing 0.5 risk aversion; independent
10,000-scenario draws estimate reported loss CVaR. Realized profit uses actual
post-decision accepted bookings minus recorded cancellations, clipped at zero,
actual room-night ADR, and the existing simulated refund/resale salvage rules.

The following two tables retain the original decision-chain benchmark, before
the net-arrival correction described below. The current JSON preserves these
results under `strategy_backtest_before`; `strategy_backtest` contains the
corrected run.

| Season | Strategy | Original realized profit (INR) | % of season oracle |
| --- | --- | ---: | ---: |
| Algarve 2016 | `naive_last_year` | 1,170,001.95 | 34.05% |
| Algarve 2016 | `proportional` | 992,950.84 | 28.90% |
| Algarve 2016 | `newsvendor_greedy` | 1,032,648.50 | 30.06% |
| Algarve 2016 | `optivoyage` | 1,314,513.48 | 38.26% |
| Algarve 2016 | `oracle` | 3,435,639.03 | 100.00% |
| Lisbon 2016 | `naive_last_year` | 4,328,834.87 | 72.42% |
| Lisbon 2016 | `proportional` | 4,128,746.57 | 69.07% |
| Lisbon 2016 | `newsvendor_greedy` | 2,012,650.61 | 33.67% |
| Lisbon 2016 | `optivoyage` | 3,081,782.65 | 51.56% |
| Lisbon 2016 | `oracle` | 5,977,247.95 | 100.00% |
| Lisbon 2017 | `naive_last_year` | 1,177,316.58 | 37.23% |
| Lisbon 2017 | `proportional` | 1,160,441.56 | 36.70% |
| Lisbon 2017 | `newsvendor_greedy` | -1,152,207.17 | -36.43% |
| Lisbon 2017 | `optivoyage` | -538,531.83 | -17.03% |
| Lisbon 2017 | `oracle` | 3,162,365.19 | 100.00% |
| Algarve 2017 | `naive_last_year` | 1,849,666.85 | 57.50% |
| Algarve 2017 | `proportional` | 1,994,685.82 | 62.01% |
| Algarve 2017 | `newsvendor_greedy` | 646,665.48 | 20.10% |
| Algarve 2017 | `optivoyage` | 793,776.80 | 24.68% |
| Algarve 2017 | `oracle` | 3,216,804.94 | 100.00% |

| Strategy | Total realized profit (INR) | % of total oracle |
| --- | ---: | ---: |
| `naive_last_year` | 8,525,820.25 | 53.99% |
| `proportional` | 8,276,824.79 | 52.41% |
| `newsvendor_greedy` | 2,539,757.42 | 16.08% |
| `optivoyage` | 4,651,541.09 | 29.45% |
| `oracle` | 15,792,057.11 | 100.00% |

Historical buying outperforms the forecast-based strategies in the original
run. Better gross-demand WAPE does not establish better remaining-inventory
profit: cancellations, price assumptions and simulated supply/salvage also
affect the decision. The original negative Lisbon 2017 profits are preserved
alongside the corrected positive results. All spend/ROI/sell-through/unsold/
lost-sales/CVaR fields remain in JSON.

Earlier generated exploratory output under `artifacts/public-data/datasets/`
and `canonical/hotels/` uses an incomplete final observation week and is
superseded. The earlier `complete-weeks` import became inaccessible in a later
filesystem session. Re-importing the same canonical bytes under `seasonal`
preserved the content hash, model version and forecast metrics exactly. The
report and commands above select `seasonal` and `hotels-complete` explicitly.

## Decision-chain diagnosis and correction

The 15.92% WAPE is a **gross completed-demand** forecast score on six different
rolling origins. It does not score the net demand still arriving after an
eight-week buying decision, nor the earliest summer 2016 buying origin. The
original pickup adapter calibrated ratios against seasonal/trailing gross
proxies and then applied those ratios to LightGBM forecasts. Those bases have
different errors; the resulting remaining-demand estimates were badly biased
on this transaction-only source, particularly on individual reserved codes.

The diagnosis saves **every product/travel-week/strategy row**, including all
seven point-in-time quantiles, net on-books, actual subsequent gross/net units,
actual ADR, assumed price, cost, retention, offered inventory, quantities,
over-/under-buying, sales contribution and unsold loss:

- `artifacts/reports/public-hotels-decision-before.json` and `.parquet` retain
  the original implementation's audit, captured before changing decisions.
- `artifacts/reports/public-hotels-decision-after.json` and `.parquet` retain
  the corrected audit. These contain the same source hash and buying windows.
- `artifacts/reports/public-hotels-capacity-ablation.json` isolates removal of
  the extra booking-survival capacity haircut, keeping old forecasts/prices.

The post-decision net target is the existing benchmark definition: accepted
arrivals at/after the decision minus cancellation events in that window,
clipped at zero **per product/week**. Cancellations can belong to older
reservations, so net/gross below is not a newly acquired cohort's survival
probability. Aggregated canonical tables do not preserve reservation links.

| Season | Actual net / subsequent gross units | Remaining median: before → after | Remaining WAPE: before → after | P10–P90 coverage: before → after |
| --- | ---: | ---: | ---: | ---: |
| Algarve 2016 | 760 / 1,651 | 2,824 → 474 | 279.85% → 66.44% | 70.37% → 88.89% |
| Lisbon 2016 | 1,657 / 3,819 | 2,913 → 749 | 109.05% → 65.13% | 75.00% → 85.00% |
| Lisbon 2017 | 865 / 2,656 | 4,404 → 549 | 410.29% → 40.35% | 47.83% → 86.96% |
| Algarve 2017 | 860 / 2,194 | 2,337 → 610 | 176.15% → 41.86% | 67.86% → 75.00% |

For example, original Algarve 2016 room D had a remaining median of 1,127
against 107 realized net units, while room A had 334 realized units but only
218 purchased. Lisbon 2017 room E had a median of 546 against 29 realized,
and 138 of its 167 purchased units went unsold. Algarve 2017 room C had a
median of 435 against just 2 realized units, leaving 43 of 45 purchases unsold.
The error changes the allocation mix, rather than merely scaling total spend.

Realized profit decomposes exactly into
`sold × (actual ADR − buy cost) − unsold × (buy cost − salvage)`.
The original OptiVoyage-minus-last-year gaps below separate those two terms;
money is INR lakh and positive values favor OptiVoyage.

| Season | Sold-unit contribution gap | Unsold-loss saving | Total profit gap |
| --- | ---: | ---: | ---: |
| Algarve 2016 | +0.43 | +1.01 | +1.45 |
| Lisbon 2016 | −9.46 | −3.01 | −12.47 |
| Lisbon 2017 | −9.12 | −8.04 | −17.16 |
| Algarve 2017 | −5.22 | −5.34 | −10.56 |

Prices are a secondary error. On the original OptiVoyage portfolio's sold
units, assumed prices exceeded actual ADR by 8.1% in Algarve 2016 and 18.5%
in Algarve 2017, were 2.0% below actual ADR in Lisbon 2016, and 2.2% above in
Lisbon 2017. Purchase-weighted buy cost versus sales-weighted actual ADR was
₹11,620/₹16,486, ₹7,671/₹11,438, ₹9,761/₹12,538 and ₹13,678/₹19,029
respectively. Weights differ because unsold purchases have no realized sale.
No purchased positive-demand row had cost above realized price in the first
three windows; 32 purchased units did in Algarve 2017. Costs therefore do not
explain the broad losses by themselves: profitable oracle portfolios exist in
all four windows under the identical simulated offers and constraints.

The nominal ₹489.71 lakh budget has an effective **₹97.94 lakh** supplier cap
in each single-destination window. Original OptiVoyage spent ₹97.66–97.90
lakh, nearly exhausting that effective limit. Neither the 25% synthetic
margin, 120% peak-capacity proxy, 30% allotment share, offer timing, selling
markup, salvage rules nor risk aversion was changed to improve the results.
This keeps before/after comparisons on exactly the same inventory and prices.

### General engine changes

Reservation-only datasets now train seven LightGBM/conformal quantiles
**directly on post-decision net arrivals**, using the planner's realized unit
definition. They use completed pre-decision cohorts, an earlier validation
split and the last eight completed weeks for uncertainty calibration. Product
identity distinguishes anonymous reserved codes without inventing quality.
No current-season realized demand or price enters fitting or selection.

Historical predictors exclude their decision week's transactions when the
buying decision is at the start of that week. This avoids training with part
of the very pickup being predicted. Live weekly planning instead treats its
as-of bucket as observed and predicts strictly subsequent arrivals. Tests
cover both cutoff conventions, cancellations of older reservations and
perturbation of all post-decision outcomes.

To check tree extrapolation, a second candidate scales labels by visible net
on-books plus the trailing eight-week gross mean (floored at one unit). A
strictly earlier origin scores raw/scaled candidates on eight completed weeks
using count-unit pinball loss; then the selected specification is refitted.
That validation selects **raw counts in all four hotel windows**. Scale/model
selection never sees the current windows' profits, so the scaled candidate
was not forced into use to improve this benchmark.

Net arrivals already deduct cancellations. Reservation-only planning now
limits sales by the physical units purchased, without additionally shrinking
that reusable inventory by a market-cohort survival estimate. The original
mean retention haircuts were 0.817, 0.694, 0.690 and 0.816, but the evaluator
scores `min(net arrivals, purchased units)`. Removing only this mismatch with
the old forecasts increases total profit merely from ₹46.52 to ₹46.97 lakh
and still loses ₹3.24 lakh in Lisbon 2017. It is not the main explanation;
the forecast target mismatch dominates. Actual blocked/unrecoverable inventory
would need explicit operational evidence before adding a second capacity loss.

Search-supported datasets retain their existing censoring-aware pickup and
cohort-retention path. This is a data-availability rule, independent of dataset
names, geography or evaluation seasons. Consequently the existing preset
decisions can be checked against the same fixed numeric regressions.

### Before/after outcomes

Money is INR lakh. Last-year, proportional and oracle results are unchanged.

| Season | Last-year profit | Greedy before → after | OptiVoyage before → after | OptiVoyage after / oracle |
| --- | ---: | ---: | ---: | ---: |
| Algarve 2016 | 11.70 | 10.33 → 13.35 | 13.15 → 9.52 | 27.72% |
| Lisbon 2016 | 43.29 | 20.13 → 32.22 | 30.82 → 16.96 | 28.38% |
| Lisbon 2017 | 11.77 | −11.52 → 13.91 | −5.39 → 4.09 | 12.94% |
| Algarve 2017 | 18.50 | 6.47 → 23.12 | 7.94 → 21.20 | 65.89% |
| **Total** | **85.26** | **25.40 → 82.60** | **46.52 → 51.78** | **32.79%** |

| Season | OptiVoyage units bought: before → after | Unsold: before → after | New sold / unfilled net units | New spend (INR lakh) |
| --- | ---: | ---: | ---: | ---: |
| Algarve 2016 | 842 → 326 | 328 → 89 | 237 / 523 | 39.98 |
| Lisbon 2016 | 1,276 → 505 | 294 → 40 | 465 / 1,192 | 39.65 |
| Lisbon 2017 | 1,003 → 144 | 518 → 8 | 136 / 729 | 15.29 |
| Algarve 2017 | 714 → 646 | 356 → 170 | 476 / 384 | 90.16 |

Unfilled units above count every candidate row, including products with zero
purchases; the API-compatible `lost_sales_units` field counts stocked rows
only. Across all seasons, purchases fall from 3,835 to 1,621 and unsold units
from 1,496 to 307. The remaining gap is predominantly conservative buying and
foregone sales, with much of the effective budget left unused.

The corrected model also assigns substantially more downside to the historical
portfolio than to the risk-aware portfolio. These are **forecast-model loss
CVaR estimates**, not observed tail-risk measurements from four seasons; a
negative loss CVaR means even the sampled worst tail is profitable.

| Season | Last-year modeled loss CVaR (INR lakh) | OptiVoyage modeled loss CVaR (INR lakh) |
| --- | ---: | ---: |
| Algarve 2016 | 25.79 | 3.91 |
| Lisbon 2016 | 25.66 | 5.62 |
| Lisbon 2017 | 35.38 | 2.58 |
| Algarve 2017 | 6.48 | −2.30 |

This explains the optimizer's abstention under the unchanged risk penalty,
but does not establish that these downside estimates are calibrated. A
profit-only comparison and an unvalidated modeled-risk comparison cannot
substitute for more paired, out-of-sample decision outcomes.

**The full acceptance target is not met.** Every corrected season is positive,
but mean OptiVoyage profit is ₹12.94 lakh versus last-year's ₹21.31 lakh.
The corrected greedy policy is much closer at ₹20.65 lakh, but this does not
justify dropping the specified risk penalty or relabelling the benchmark as
OptiVoyage. Net-arrival histories are short and noisy, paired net-demand tail
dependencies are not calibrated, and price/salvage/cost exposure still uses
assumptions. Credible further improvement needs more comparable completed
cohorts, paired out-of-sample net-demand residuals, reservation-linked
cancellations, independent price observations and real supplier/release/refund
terms. These results do not prove the target impossible; they show it was
not achieved under the stated unchanged assumptions. No risk or supply
parameters were optimized against these four realized seasons.

This table records the original hotel pickup experiment on presets before
[domestic flight calibration](#domestic-flight-seasonality-calibration-2026-11-26).

| Preset / season | OptiVoyage before (INR lakh) | After (INR lakh) |
| --- | ---: | ---: |
| tiny / summer 2026 | 14.34 | 14.34 |
| small / summer 2025 | 72.79 | 72.79 |
| small / Diwali 2025 | 73.56 | 73.56 |
| small / Christmas 2025 | 23.21 | 23.21 |
| small / summer 2026 | 88.49 | 88.49 |

The numeric regressions compare both spend and profit for **all five
strategies**, not just these rounded OptiVoyage values.

Re-run the current diagnosis and corrected report with:

```powershell
.venv\Scripts\python.exe -m optivoyage.data.public.diagnose --output artifacts/reports/public-hotels-decision-after.json
.venv\Scripts\python.exe -m optivoyage.data.public.evaluate --root artifacts/public-data/seasonal
.venv\Scripts\python.exe -m ruff check engine
.venv\Scripts\python.exe -m ruff format --check engine
.venv\Scripts\python.exe -m pytest -q -m "not slow" engine/tests
.venv\Scripts\python.exe -m pytest -q -m slow engine/tests/backtest
```

The original audit is historical evidence and should not be overwritten by a
run of the corrected implementation. Repeated public report runs retain the
original `strategy_backtest_before` section when the source hash is unchanged.

## Limitations and verification

Portugal's two properties do not establish transfer performance for India,
other hotels or flights. There are only about two years of seasonal history;
Prophet warns that some fold fits have fewer than 730 days. Reservation ADR
and room codes are final extracts, so booking-time price/code availability
is an assumption if later amendments occurred. Synthetic supplier terms,
room quality and region labels cannot support real procurement claims.

The rare-product selection, peak capacity and base-rate metadata use the full
retained sample, including observations after early fold decisions. Although
offer costs and event features use visible timestamps, this retrospective
catalog construction can leak scale/selection into rolling results. Treat
the results as an adapter demonstration, not a fully prospective benchmark.

Accepted reservations are censored by unknown hotel availability: rejected
or lost demand is absent. Dropping invalid/zero ADR excludes some otherwise
real demand. Missing search logs and inferred capacity cannot identify true
sell-outs. Missing future arrivals, last-status snapshots and absent events
or FX impose additional limits. Live market simulation needs hidden synthetic
tables and is unavailable for this import.

Offline tests use tiny reservation-shaped samples, exercise week-crossing
room-nights, weighted money conservation, cancellation timestamps, rarity,
cutoffs, visible-price supply, deterministic Parquet output, download budgets
and source receipts, plus the real validate/import path. No network is used
in tests.

```powershell
.venv\Scripts\python.exe -m ruff check engine/src/optivoyage/data/public engine/tests/data/public
.venv\Scripts\python.exe -m ruff format --check engine/src/optivoyage/data/public engine/tests/data/public
.venv\Scripts\python.exe -m mypy --no-incremental engine/src/optivoyage/data/public
.venv\Scripts\python.exe -m pytest -q engine/tests/data/public
.venv\Scripts\python.exe -m pytest -q -m "not slow" engine/tests/data
.venv\Scripts\python.exe -m pytest -q -m "not slow" engine/tests/backtest engine/tests/data
.venv\Scripts\python.exe -m pytest -q -m slow engine/tests/backtest
```

If the shared pytest temporary directory is inaccessible, use a fresh
`--basetemp "$env:TEMP\ov-public-<unique-suffix>"` outside the repository.
Never reuse a directory holding other files: pytest clears its explicit
temporary root.

## Measured run: 2026-11-26 (risk levels and holiday calendars)

Same four seasons (windows replayed with `--season NAME:START:END:DESTINATION`), budget ₹4.90 Cr per season, seed 7, decision 8 weeks before travel. Profit in ₹ lakh; CVaR 95 is the plan's own modeled tail loss (positive = loss).

| Strategy | Algarve 2016 | Lisbon 2016 | Lisbon 2017 | Algarve 2017 | Total | Unsold | Lost sales | Mean CVaR 95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Last year | 11.70 | 43.29 | 11.77 | 18.50 | 85.26 | 968 | 1,077 | 23.33 |
| Proportional | 9.93 | 41.29 | 11.60 | 19.95 | 82.77 | 1,113 | 1,075 | 23.63 |
| Newsvendor greedy | 13.35 | 32.22 | 13.91 | 23.12 | 82.60 | 565 | 1,797 | 12.55 |
| **OptiVoyage, risk 0** | **14.10** | 31.26 | **14.90** | **23.23** | 83.49 | 534 | 1,801 | **12.32** |
| OptiVoyage, risk 0.25 | 12.74 | 23.57 | 7.48 | 23.37 | 67.16 | 350 | 2,297 | 6.16 |
| OptiVoyage, risk 0.5 | 9.52 | 16.96 | 4.09 | 21.20 | 51.77 | 307 | 2,725 | 2.45 |
| Oracle | 34.36 | 59.77 | 31.62 | 32.17 | 157.92 | 0 | 57 | 0.00 |

Conclusion: at risk aversion 0, OptiVoyage earns within 2% of "buy last year's volume" in total, beats it in three of four seasons, and carries about half its modeled tail loss (₹12.3 vs ₹23.3 lakh). Raising risk aversion buys less, cutting unsold rooms and tail loss further at a clear profit cost. For stable hotel demand, risk 0 to 0.25 is the sensible range; the frontier screen lets the buyer choose.

### Round 2: holiday calendars (rolled back)

`python -m optivoyage.data.public.hotel_bookings prepare --with-calendar` adds Portuguese national holidays, Lisbon (district 11) and Faro (district 08) municipal holidays, and Monday/Friday long weekends as `calendar_events` (dates from python-holidays 0.109). India festivals for 2015–2027 (Diwali, Holi, Dussehra, Eid al-Fitr, Christmas and national days) are in `engine/src/optivoyage/data/public/calendars/india_festivals.csv` for India datasets; Diwali and Holi dates were checked against the published dates.

| Run | Gross WAPE | Lead 4 / 8 / 12 WAPE | P10–P90 coverage | OptiVoyage total profit, risk 0 |
|---|---:|---:|---:|---:|
| Without calendar | 17.20% | 14.4 / 17.1 / 18.3% | 80.7% | 83.49 L |
| With calendar | 18.84% | 16.8 / 18.4 / 19.9% | 80.6% | 83.68 L |

Holidays made forecasts worse at every lead and left profit flat (within noise), so the calendar stays opt-in and off by default for this dataset. Likely reason: two years of history give each holiday one or two training examples, and these hotels' demand is driven more by season than by single holidays. Re-test when longer histories or India data arrive.

## Round 3: India domestic air traffic — acquisition blocked

On 2026-11-26, the official DGCA catalogue exposed monthly Air Traffic PDFs
through September 2026, operator/Total Domestic tables in PDF and XLSX, and
domestic city-pair PDF/XLSX listings for January–December 2019 and
January–October 2026. The year index includes 2019–2026; continuous monthly
coverage and report contents have not been verified.

Catalogue JSON can be retrieved through the portal's public content POST.
Report downloads resolve through the portal's configured S3 hostname,
`public-prd-dgca.s3.ap-south-1.amazonaws.com`, outside the approved
`dgca.gov.in` source host. Representative PDF/XLSX paths on `www.dgca.gov.in`
returned 404. Acquisition stopped at this boundary, with no mirror or S3
requests and **0 traffic files / 0 traffic bytes** downloaded.

Seven catalogue/script responses (**88,039 bytes**) and dated SHA-256 receipts
are preserved under `artifacts/public-data/raw/dgca/`. See
[DGCA source availability](mappings/dgca-availability.md) for exact pages,
formats, request reproduction details, copyright terms and the blocked
evaluation table. Government provenance does not establish a separate
Government Open Data License grant.

Monthly forecast WAPE/coverage with and without India festivals, COVID shock
treatment, and Market Twin correlation/deviation remain unmeasured. No
adapter or parser dependency was introduced, no festival or twin parameter
was changed, and no partially synthetic dataset was imported. Proceeding
requires an approved report-serving URL or authorization covering the
portal's configured asset host; historical release/revision availability
also needs verification for a strictly point-in-time evaluation.

### Round 3 continuation: DGCA city pairs acquired and evaluated

The configured official S3 asset host was subsequently authorized. The
initial blocked acquisition section above is historical; current results
are documented in [the DGCA mapping and measured evaluation](mappings/dgca.md).

Downloaded **102 traffic files / 13,456,493 bytes**, covering **94 consecutive
months, January 2019–October 2026**: 92 monthly XLSX, two PDF alternatives
for XLSX links returning 403, and eight annual Total Domestic workbooks.
The tidy table contains **106,157 directional route-month observations**
and **3,701 directional labels**. No month is missing. Every monthly route
sum matches its own published total; six differences against the separate
national totals are retained and listed in the mapping. Every source has
dated SHA-256/size receipts; traffic files record both portal and S3 URLs.

On identical rows at eight expanding monthly decision origins, with 1/2/3
month horizons and COVID 2020–2021 excluded from both targets and lags:

| Model | Overall WAPE | H1 / H2 / H3 WAPE | P10–P90 coverage |
| --- | ---: | ---: | ---: |
| LightGBM, without India festivals | **15.89%** | 14.96 / 16.62 / 16.07% | 65.67% |
| LightGBM, with India festivals | 16.10% | 15.26 / 16.76 / 16.27% | 65.47% |
| Seasonal naive, with visible-history fallback | 18.24% | 17.81 / 18.65 / 18.25% | 80.00% |
| Moving average | 17.20% | 16.11 / 17.39 / 18.10% | 78.71% |

Festival features worsen WAPE at every horizon and are not retained in the
selected monthly feature set. The provided CSV is unchanged. LightGBM's
raw intervals under-cover the nominal 80%, despite better point accuracy.

There are 26,806 scored rows per model over 24 target months, July 2024 to
September 2026, covering 94.50% of passenger volume in those reports.
Unseen routes, unmatched future route rows and source-version delays limit
coverage; January–March 2026 has no scored origin. Every training target
and lag respects the decision cutoff and ETag-verified S3 Last-Modified.
Those timestamps are a publication proxy: initial public release/link dates
and earlier overwritten vintages remain unverified. These scores are a
version-aware retrospective test, not a fully audited publication replay.

The original `small` twin's 14 domestic flight products gave monthly-index
correlation **0.6028** with DGCA and mean absolute deviation **0.19234**.
Applying the mapping's domestic-flight-only multipliers, including **1.560 in
July** and **0.693 in December**, raises correlation to **0.9894** and reduces
mean absolute deviation to **0.00823**. The comparison is national traffic
versus a selected leisure-heavy portfolio. See the
[paired preset measurements](#domestic-flight-seasonality-calibration-2026-11-26).

The optional weekly import/backtest was skipped because booking timing,
fares and supplier terms would remain mostly synthetic. No dependency was
added; the two PDFs use the installed Xpdf `pdftotext` 4.06. Offline tests
cover report shapes, totals, unit changes, temporal masking and receipts.

## Interval calibration measurement: 2026-11-26

The small-preset numbers in this section record the dataset used for the
interval correction study. See the [calibrated preset results](#domestic-flight-seasonality-calibration-2026-11-26)
for the later domestic flight seasonality change.

The monthly DGCA evaluator and the weekly registered forecaster are different
training paths. The registered name `lightgbm_quantile_cqr` describes the weekly
model: it reserves the last **eight completed stay weeks** for split CQR, the
preceding 10% of development weeks for early stopping, and earlier weeks for
trees and seasonality. It estimates signed finite-sample corrections in
**log1p demand units**, pooling products and decision leads. Calibration targets
never fit the trees; rolling-origin training reconstructs targets using only
origin-visible observations. The holdout is recent, rather than old, although
eight weeks provide limited seasonal diversity and repeated leads share the
same product/stay outcome. It has 312 calibration rows / 104 unique hotel
product-stays, and 2,880 rows / 960 unique small-preset product-stays per fold.
These row counts are not independent sample counts. Fold reports now expose
both counts, calibration dates and signed log corrections.

DGCA previously used **raw three-quantile monthly trees with no conformal
calibration at all**. Importing the weekly tree defaults did not apply the
weekly CQR step. Its 65.67% coverage therefore does not establish failure of
the existing weekly calibration. Under-coverage occurs at every monthly
horizon, scale decade and calendar quarter. Both tails miss too often:
20.52% of observations fall below P10 and 13.81% exceed P90. Of all misses,
59.77% are below and 40.23% above; this suggests both insufficient width and
some overprediction. Quarter-level tail direction reverses: Q3 predominantly
misses below P10, while Q1/Q4 predominantly miss above P90. Widening can
improve coverage without correcting that seasonal point-forecast bias.

### Point-in-time monthly correction

1. Retain the original production trees, full available training history,
   round count, features and P50. At each origin, select the six most recent
   **completed target months with version-visible labels** from training.
2. Fit separate auxiliary P10/P50/P90 trees on an earlier prefix whose target
   months, originating months and source availability all precede the earliest
   calibration origin. Exclude every horizon of each calibration target month
   from this prefix. Auxiliary predictions on the recent block are out of
   sample. Later calibration rows can use features visible at their own
   historical decisions; no future label enters those features.
3. For each row, compute the signed score
   `max(log1p(P10) - log1p(y), log1p(y) - log1p(P90))`.
   Take order statistic `ceil((n + 1) * 0.8)`, capped at `n`, by horizon and
   fixed predicted-scale decade `floor(log10(1 + P50))`. A group needs **100
   rows**; otherwise use its horizon pool, then the overall calibration pool.
   Group identity uses predicted P50, never the observed future outcome.
   Log residuals make the correction proportional to demand scale instead
   of imposing one passenger-count expansion on routes of very different sizes.
4. Subtract/add the correction to the production log bounds. Signed scores
   permit shrinkage when needed; project the lower and upper bounds around
   the original median, convert back to nonnegative counts and retain P50
   exactly. Save raw bounds alongside corrected bounds for paired comparison.

The six-month window and 100-row rule were fixed before scoring this change;
neither settings nor corrections were selected using evaluation-fold losses,
coverage or profits. Earlier evaluation targets can become ordinary completed,
version-visible history at later decisions. An outcome never calibrates its
own forecast. Festival and nonfestival models use identical splits and rules.
Auxiliary-prefix timestamps, calibration dates/counts and each group's
correction/count are included in the monthly JSON report. The eight measured
origins have **9,620–20,904** calibration rows, with 12–18 retained
horizon/fallback groups in the nonfestival model; the smallest retained group
has 101 rows. Pooling fallback is logged. Large row counts do not remove shared
route/month shocks, and corrections transferred from earlier auxiliary trees
to later production trees have no exact exchangeability guarantee.

The weekly calibration is retained because both weekly datasets already meet
the pooled acceptance band. Changing its pooling would also affect the
separately fitted net-arrival models used by procurement. The diagnostics
below expose its weaker subgroups without selecting new weekly parameters
from those evaluation results.

### Paired forecast results

Independent before/after runs use identical observations, seed 7 and folds.
Weekly runs use Fourier seasonality, four fit threads and default tree rounds.
The hotel dataset is the original complete-week, no-calendar import at
`artifacts/public-data/seasonal/datasets/hotels-public`, content hash
`2cf205f96929c431ed567ec5d68725d0e0f3405dcaedcdf944e82fbb65f554a6`.
The monthly run uses the documented version-aware DGCA canonical observations,
150 rounds, one thread, no festivals, and the original eight eligible origins.

Pinball below averages **P10/P50/P90** losses and divides by mean actual
demand, so all three datasets use the same definition. Mean width is in
passengers per route-month for DGCA and demand units per product-week for
weekly datasets. Coverage is row-weighted; WAPE is demand-weighted. Repeated
item/lead/origin rows retain their established evaluation weights.

| Dataset (scored rows) | Coverage before → after | P50 WAPE before → after | Normalized pinball before → after | Mean width before → after |
| --- | ---: | ---: | ---: | ---: |
| DGCA (26,806) | 65.67% → **79.50%** | 15.8894% → 15.8894% | 0.053910 → 0.053561 | 4,646.56 → 6,659.06 |
| Hotels-public (1,716) | 80.71% → **80.71%** | 17.1961% → 17.1961% | 0.058962 → 0.058962 | 178.24 → 178.24 |
| Small preset (15,840) | 78.19% → **78.19%** | 10.1894% → 10.1894% | 0.034764 → 0.034764 | 60.31 → 60.31 |

All pooled coverages meet **76–84%**; WAPE changes by **0.0000 percentage
points**, within the ±0.2-point limit. The existing weekly seven-quantile
normalized pinball metric remains 0.054222 for hotels and 0.032042 for small.
The festival DGCA ablation also reaches 79.57% coverage with its P50 unchanged;
the original calendar selection conclusion is unchanged. All prospective
monthly P50 values, including unscored candidates and both baselines, match
the baseline exactly.

| Dataset / horizon | Rows | Coverage before → after |
| --- | ---: | ---: |
| DGCA / 1 month | 9,036 | 68.05% → 79.97% |
| DGCA / 2 months | 8,876 | 65.29% → 78.86% |
| DGCA / 3 months | 8,894 | 63.64% → 79.67% |
| Hotels / 4 weeks | 312 | 83.01% → 83.01% |
| Hotels / 8 weeks | 572 | 79.20% → 79.20% |
| Hotels / 12 weeks | 832 | 80.89% → 80.89% |
| Small / 4 weeks | 2,880 | 84.93% → 84.93% |
| Small / 8 weeks | 5,280 | 78.45% → 78.45% |
| Small / 12 weeks | 7,680 | 75.48% → 75.48% |

Scale group `k` means `10**k <= 1 + predicted P50 < 10**(k+1)` in each
dataset's own units. These fixed bands distinguish small and large products
without using later outcomes to label a series.

| Dataset / scale group k | Rows | Coverage before → after |
| --- | ---: | ---: |
| DGCA / 0 | 113 | 73.45% → 76.11% |
| DGCA / 1 | 490 | 70.00% → 78.78% |
| DGCA / 2 | 4,685 | 65.12% → 78.85% |
| DGCA / 3 | 14,122 | 65.00% → 79.05% |
| DGCA / 4 | 6,995 | 67.16% → 80.59% |
| DGCA / 5 | 401 | 62.34% → 86.28% |
| Hotels / 0 | 99 | 85.86% → 85.86% |
| Hotels / 1 | 908 | 78.08% → 78.08% |
| Hotels / 2 | 605 | 84.79% → 84.79% |
| Hotels / 3 | 104 | 75.00% → 75.00% |
| Small / 0 | 1 | 0.00% → 0.00% |
| Small / 1 | 5,676 | 77.20% → 77.20% |
| Small / 2 | 10,163 | 78.75% → 78.75% |

Seasons here are **target calendar quarters**, not the procurement peak
windows. Very small groups do not support precise conditional conclusions.

| Dataset / quarter | Rows | Coverage before → after |
| --- | ---: | ---: |
| DGCA / Q1 | 3,348 | 64.81% → 76.43% |
| DGCA / Q2 | 5,958 | 66.63% → 80.14% |
| DGCA / Q3 | 10,556 | 64.90% → 77.83% |
| DGCA / Q4 | 6,944 | 66.43% → 82.98% |
| Hotels / Q1 | 494 | 77.33% → 77.33% |
| Hotels / Q2 | 546 | 82.60% → 82.60% |
| Hotels / Q3 | 312 | 83.33% → 83.33% |
| Hotels / Q4 | 364 | 80.22% → 80.22% |
| Small / Q1 | 3,840 | 77.99% → 77.99% |
| Small / Q2 | 4,320 | 79.54% → 79.54% |
| Small / Q3 | 5,040 | 77.74% → 77.74% |
| Small / Q4 | 2,640 | 77.12% → 77.12% |

| Dataset | Below P10, all rows, before → after | Above P90, all rows, before → after | Below / above share of misses, before → after |
| --- | ---: | ---: | ---: |
| DGCA | 20.52% → 13.34% | 13.81% → 7.16% | 59.77 / 40.23% → 65.07 / 34.93% |
| Hotels | 8.22% → 8.22% | 11.07% → 11.07% | 42.60 / 57.40% → 42.60 / 57.40% |
| Small | 8.72% → 8.72% | 13.09% → 13.09% | 40.00 / 60.00% → 40.00 / 60.00% |

Calibration meets the pooled requirement without eliminating conditional
miscalibration: the largest DGCA routes over-cover, and small-preset lead 12
and the largest hotel group still under-cover. Symmetric log CQR preserves
point estimates and does not force each tail to 10%. No additional adjustment
was selected using these subgroup scores.

To regenerate forecast diagnostics without writing generated data or models
inside the repository, run from its root:

```powershell
$measurementRoot = Join-Path $env:TEMP ("ov-intervals-" + [guid]::NewGuid().ToString("N"))
@'
import json
import sys
from pathlib import Path
from optivoyage.data.store import DatasetStore, ensure_dataset
from optivoyage.data.public.dgca_evaluate import evaluate
from optivoyage.demand.backtest import run_backtest

output = Path(sys.argv[1])
output.mkdir(parents=True)
evaluate(Path("artifacts/public-data/canonical/dgca"), output / "dgca")
stores = {
    "hotels": DatasetStore.open(Path("artifacts/public-data/seasonal"), "hotels-public"),
    "small": ensure_dataset("small", output),
}
for name, store in stores.items():
    report = run_backtest(store, model_options={"backend": "fourier", "n_jobs": 4})
    (output / f"{name}.json").write_text(json.dumps(report.to_dict(), indent=2))
    report.predictions.to_parquet(output / f"{name}.parquet", index=False)
'@ | .venv\Scripts\python.exe - "$measurementRoot"
```

The monthly report contains both `raw_interval_diagnostics` and corrected
`interval_diagnostics`. The weekly report contains `interval_diagnostics`;
the public-hotel wrapper also exposes it as `forecast_interval_diagnostics`.
For previously registered reports without these fields the wrapper emits
null rather than inferring missing scores. The existing seven-quantile
pinball field retains its definition.

### Procurement profit regression

Independent before/after runs refit at each decision with Fourier seasonality
and seed 7, using the original supplier/economic/risk assumptions. Hotel
windows are the four dated destination-scoped `--season` windows listed above,
with **risk aversion 0** and budget **₹48,971,157.53 per season**. Small uses
its four supported preset seasons, budget **₹50,000,000 per season**, and risk
0 for the paired comparison below. Every full per-season result record,
including spend, realized profit, inventory counts and modeled CVaR, matches
exactly before/after. Profit loss is **0.00%**, within the 1% limit.

| Dataset / season | OptiVoyage profit before (INR lakh) | After (INR lakh) |
| --- | ---: | ---: |
| Hotels / Algarve 2016 | 14.0998 | 14.0998 |
| Hotels / Lisbon 2016 | 31.2577 | 31.2577 |
| Hotels / Lisbon 2017 | 14.8968 | 14.8968 |
| Hotels / Algarve 2017 | 23.2290 | 23.2290 |
| **Hotels total** | **83.4833** | **83.4833** |
| Small / summer 2025 | 72.0689 | 72.0689 |
| Small / Diwali 2025 | 67.6187 | 67.6187 |
| Small / Christmas 2025 | 24.3404 | 24.3404 |
| Small / summer 2026 | 86.0688 | 86.0688 |
| **Small total, risk 0** | **250.0968** | **250.0968** |

For example, replay the destination-scoped hotel comparison with generated
output outside the repository:

```powershell
.venv\Scripts\python.exe -m optivoyage backtest strategies --dataset hotels-public --root artifacts/public-data/seasonal --budget 48971157.53 --risk-aversion 0 --seed 7 --season peak-algarve-2016:2016-08-22:2016-09-12:algarve --season peak-lisbon-2016:2016-09-12:2016-10-03:lisbon --season peak-lisbon-2017:2017-06-12:2017-07-03:lisbon --season peak-algarve-2017:2017-07-31:2017-08-21:algarve --output "$measurementRoot\hotels-profit.json"
.venv\Scripts\python.exe -m optivoyage backtest strategies --preset small --root "$measurementRoot" --budget 50000000 --risk-aversion 0 --seed 7 --output "$measurementRoot\small-profit.json"
```

Monthly DGCA changes do not enter the weekly procurement path. Public-hotel
procurement additionally uses direct net-arrival forecasts; the small preset
uses its existing pickup profiles. Their weekly CQR implementation and all
forecast quantiles remain unchanged, verified with exact DataFrame comparisons
on both independent forecast reruns. This regression establishes preservation
of existing decisions, rather than evidence about procurement using monthly
DGCA intervals.

The existing small-preset regression at the default **risk aversion 0.5**
also passes its pre-existing pinned profit and spend checks for **all five
strategies** in every season. Its OptiVoyage profits are:

| Small preset / season, risk 0.5 | Before (INR lakh) | After (INR lakh) |
| --- | ---: | ---: |
| Summer 2025 | 72.7924 | 72.7924 |
| Diwali 2025 | 73.5614 | 73.5614 |
| Christmas 2025 | 23.2136 | 23.2136 |
| Summer 2026 | 88.4882 | 88.4882 |
| **Total** | **258.0556** | **258.0556** |

### Verification

Repository-wide Ruff lint and format checks pass. The engine non-slow suite
passes **814 tests** (41 slow tests deselected); the selected forecaster and
backtest slow suite passes **3 tests**, including small-preset accuracy and
coverage, full-preset training and the pinned small-preset strategy regression.
Focused calibration/diagnostic/temporal-isolation tests pass **10 tests**.
The shared default pytest temporary directory was inaccessible; fresh explicit
temporary directories outside the repository resolved the fixture errors.
Mypy remains a separate review check.

```powershell
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m pytest -q -m "not slow" engine/tests --basetemp "$env:TEMP\ov-interval-fast-$([guid]::NewGuid().ToString('N'))"
.venv\Scripts\python.exe -m pytest -q -m slow engine/tests/demand/test_forecast_models.py engine/tests/demand/test_forecast_backtest.py engine/tests/backtest --basetemp "$env:TEMP\ov-interval-slow-$([guid]::NewGuid().ToString('N'))"
```

## Domestic flight seasonality calibration (2026-11-26)

The bundled presets apply the [DGCA monthly factors](mappings/dgca.md#market-twin-seasonality)
to domestic flight demand, averaging the factors over the seven days in each
stay week. Each product retains its total expected pre-capacity volume within
each year of the stay-week Monday. Hotel and international-flight demand
profiles are unchanged.

| Small domestic-flight seasonal index vs DGCA | Before | After |
| --- | ---: | ---: |
| Pearson correlation | 0.6028231 | 0.9894161 |
| Mean absolute deviation (index units) | 0.19233744 | 0.00822883 |

The comparison uses the 14 domestic flight products in the seed-7 small
preset. Weekly expected volume is split uniformly across days before
aggregating to months. Simulated years 2024–2026 and DGCA years 2019 and
2022–2025 are normalized separately to annual monthly means of one. The
correlation exceeds 0.9 on the national reference used to derive the factors.

Both presets were regenerated with seed 7. The weekly rolling-origin
forecaster uses Fourier seasonality, four fit threads, default LightGBM
rounds and the same folds and reconstructed demand target in both runs.

| Preset (scored rows) | P50 WAPE before | After | P10–P90 coverage before | After |
| --- | ---: | ---: | ---: | ---: |
| Tiny (1,980) | 15.1287% | 14.6072% | 77.6263% | 78.0303% |
| Small (15,840) | 10.1894% | 10.3567% | 78.1881% | 77.9672% |

The five-strategy backtests use the same ₹5 Cr budget per strategy and season,
risk aversion 0.5, seed 7, and the same point-in-time decision windows.
Numbers below are realized profit in INR lakh. Each cell shows before → after.

| Preset / season | Last year | Proportional | Newsvendor greedy | OptiVoyage | Oracle |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tiny / Summer 2026 | −21.9560 → −20.4346 | −32.9915 → −31.0775 | 16.6136 → 15.8223 | 14.3356 → 14.5782 | 35.4752 → 36.4865 |
| Small / Summer 2025 | 50.0199 → 50.8614 | 45.3642 → 46.0707 | 71.2707 → 74.3448 | 72.7924 → 74.4455 | 127.0753 → 126.0858 |
| Small / Diwali 2025 | 59.8128 → 57.5499 | 61.9863 → 58.9440 | 68.0716 → 77.8105 | 73.5614 → 78.6707 | 121.1612 → 121.3933 |
| Small / Christmas 2025 | 44.1382 → 42.1666 | 31.3056 → 31.0164 | 31.4874 → 26.2113 | 23.2136 → 30.3396 | 121.6665 → 118.1523 |
| Small / Summer 2026 | 53.0827 → 52.0487 | 44.6604 → 43.3553 | 86.8843 → 84.1827 | 88.4882 → 89.1346 | 134.5069 → 139.0326 |
| **Small total** | **207.0536 → 202.6266** | **183.3165 → 179.3864** | **257.7140 → 262.5494** | **258.0556 → 272.5903** | **504.4100 → 504.6639** |

Tiny OptiVoyage profit rose 1.69%, and small OptiVoyage profit rose 5.63%.
Both forecast coverage measurements remain within 76–84%. The paired
results describe how each strategy responds to the reshaped simulated market.

For a paired rerun, use a fresh temporary root and set the twelve factors to
one for the baseline only. The model and strategy reports use the same
datasets within each phase.

```powershell
$measurementRoot = Join-Path $env:TEMP ("ov-flight-seasonality-" + [guid]::NewGuid().ToString("N"))
@'
import json
import sys
from pathlib import Path
from optivoyage.backtest import BacktestRequest, run_backtest as run_strategies, supported_seasons
from optivoyage.config import load_preset
from optivoyage.data.store import ensure_dataset
from optivoyage.demand.backtest import run_backtest as run_forecast

root = Path(sys.argv[1])
for preset in ("tiny", "small"):
    calibrated = load_preset(preset)
    baseline = calibrated.model_copy(update={"dynamics": calibrated.dynamics.model_copy(
        update={"domestic_flight_monthly_multipliers": (1.0,) * 12}
    )})
    for phase, config in (("before", baseline), ("after", calibrated)):
        store = ensure_dataset(config, root / phase)
        forecast = run_forecast(store, model_options={"backend": "fourier", "n_jobs": 4})
        request = BacktestRequest(budget=50_000_000, risk_aversion=0.5, seed=7,
                                  seasons=supported_seasons(store))
        strategies = run_strategies(store, request)
        for name, report in (("forecast", forecast), ("strategies", strategies)):
            (root / f"{phase}-{preset}-{name}.json").write_text(
                json.dumps(report.to_dict(), indent=2), encoding="utf-8"
            )
'@ | .venv\Scripts\python.exe - "$measurementRoot"
```

## Round 4: OpenFlights domestic route catalog

The [OpenFlights Airport Database and OpenFlights/Airline Route Mapper Route Database](https://openflights.org/data)
are published under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
with individual contents under the [Database Contents License](https://opendatacommons.org/licenses/dbcl/1-0/).
Downloaded both files on **2026-11-26** into `artifacts/public-data/openflights/`.
The directory contains `SOURCES.md` and a JSON receipt per file with the URL,
retrieval date, bytes, SHA-256, license and attribution.

| Source | Bytes | SHA-256 |
| --- | ---: | --- |
| [airports.dat](https://raw.githubusercontent.com/jpatokal/openflights/master/data/airports.dat) | 1,127,225 | `9387cdb38df5bd664da823f8ccb69fdd9b33a1888f5b7cca09c34a3cd9ff59f9` |
| [routes.dat](https://raw.githubusercontent.com/jpatokal/openflights/master/data/routes.dat) | 2,377,148 | `bd373706238134f619c624c606dccc74c05c2582a977c489c81de501735f2390` |

The catalog contains **148 Indian airports** (121 with IATA codes) and **379
distinct directional domestic nonstop IATA pairs**. Airport and city names
are matched by normalized spelling or an explicit alias. Bare Goa and Rajkot
are ambiguous where DGCA reports different airports under those names. They
remain unresolved, as do separately named airports missing from the snapshot.
The feature join preserves each original DGCA series key and all evaluation
rows.

The five inputs are great-circle distance in km, distinct operating airlines
per direction (excluding marketed codeshares), unique domestic nonstop
neighbors at each endpoint, and a flag for pairs linking two of BLR, BOM,
CCU, DEL, HYD and MAA. When both airports resolve, an unlisted route has zero
operating airlines in the snapshot. An unresolved airport's attributes are
missing. OpenFlights stopped receiving route updates in **June 2014**. The
carrier counts and hub degrees describe that historical network and the
airport lookup uses the downloaded snapshot.

| DGCA directional series | Both endpoints mapped | Direction in the route snapshot |
| --- | ---: | ---: |
| All non-self series (3,700) | 2,814 (76.05%) | 507 (13.70%) |
| Series with at least one scored row (2,000) | 1,548 (77.40%) | 481 (24.05%) |

The full list of 54 unmatched names, including Goa (Mopa), Rajkot
International Airport and Mumbai (Navi Mumbai), is in
`artifacts/reports/public-openflights.json` under `openflights.all_routes.unmatched_names`.

The comparison refits both no-festival LightGBM models on the same canonical
DGCA data, eligible origins, 1–3-month horizons and version-aware COVID
exclusions as Round 3. Both use seed 7, 150 rounds, one thread and the same
six-month, horizon/scale conformal calibration protocol. WAPE and signed
bias are passenger-weighted. Positive bias is overprediction. Coverage is
row-weighted. Cold-start rows have fewer than 12 known non-COVID monthly
observations at the decision. Reusing the Round 3 folds makes the comparison
an ablation on those folds.

The baseline reproduces all 32,532 prior P50 forecasts exactly across the
eight eligible origins. Both models score the same 26,806 published observations.

| Slice | Scored rows | WAPE baseline → OpenFlights | Calibrated P10–P90 coverage baseline → OpenFlights | Bias baseline → OpenFlights |
| --- | ---: | ---: | ---: | ---: |
| All | 26,806 | 15.89% → 15.91% | 79.50% → 79.48% | +2.40% → +2.30% |
| 1 month | 9,036 | 14.96% → 15.00% | 79.97% → 79.66% | +2.60% → +2.51% |
| 2 months | 8,876 | 16.62% → 16.68% | 78.86% → 79.06% | +1.33% → +1.30% |
| 3 months | 8,894 | 16.07% → 16.03% | 79.67% → 79.72% | +3.31% → +3.12% |
| Cold start (<12 months) | 3,860 | 26.72% → 26.98% | 72.33% → 72.12% | +15.98% → +16.39% |

**Decision.** Keep the adapter and catalog, with the features off by default
and available via `--openflights`. Pooled coverage meets the 76–84% band,
while pooled WAPE rises by 0.0167 percentage points. Adoption required
a decrease of at least 0.30 percentage points.

To replay against the existing canonical DGCA observations, run from the
repository root. The download option reuses both OpenFlights files after
validating their receipts.

```powershell
.venv\Scripts\python.exe -m optivoyage.data.public.dgca_evaluate --openflights --download-on 2026-11-26
```

The run writes parsed airports and routes, the DGCA feature join and paired
predictions under `artifacts/public-data/openflights/`. The JSON report at
`artifacts/reports/public-openflights.json` includes per-origin calibration
details, source hashes and the selection result.

## Round 5 — BTS DB1B Market fares

BTS lists **2025 Q2** as the last quarterly DB1B Market release. This round
uses the four consecutive quarters from **2024 Q3 to 2025 Q2**. The source
is US federal public-domain data from the US Department of Transportation,
Bureau of Transportation Statistics, TranStats, *Airline Origin and
Destination Survey (DB1B Market)*. The direct PREZIP downloads and their
dated URL, byte count, SHA-256, license and attribution receipts go in
`artifacts/public-data/db1b/`.
[TranStats release information](https://www.transtats.bts.gov/releaseinfo.asp)
and [market fields](https://transtats.bts.gov/DL_SelectFields.aspx?QO_fu146_anzr=b4vtv0+n0q+Qr56v0n6v10+f748rB&gnoyr_VQ=FHK).

Downloaded **421,935,216 bytes** (421.94 MB) on **2026-11-26**. `SOURCES.md`
and the per-archive JSON receipts are stored beside the ZIPs.

| Archive | Bytes | SHA-256 |
| --- | ---: | --- |
| [2024 Q3](https://transtats.bts.gov/PREZIP/Origin_and_Destination_Survey_DB1BMarket_2024_3.zip) | 107,964,122 | `b67439c62446f8bc98dfdca72e1cd05a5727d92bd9ffd57e744d459094cc55cf` |
| [2024 Q4](https://transtats.bts.gov/PREZIP/Origin_and_Destination_Survey_DB1BMarket_2024_4.zip) | 109,087,449 | `e129d9f32abc0c920abfe485a109af95cb8862af80073ab17c400a3b0cc04145` |
| [2025 Q1](https://transtats.bts.gov/PREZIP/Origin_and_Destination_Survey_DB1BMarket_2025_1.zip) | 94,587,240 | `6541728831788264d4c7da33ba20eb69d1e65d3bf97f75c32ae79e7084725b41` |
| [2025 Q2](https://transtats.bts.gov/PREZIP/Origin_and_Destination_Survey_DB1BMarket_2025_2.zip) | 110,296,405 | `e137271888e48ff2b6eb404d0f2ea532b3266aba64362249b42d05858ad87db2` |

The adapter reads the ZIP CSV in 200,000-row chunks and computes exact
passenger-weighted fare statistics with temporary Parquet and a four-thread
DuckDB aggregation. Each output row is a directional airport pair and
calendar quarter. Traffic is the positive, whole passenger count on distinct
airport pairs with positive nonstop distance and domestic itinerary geography
codes 1 or 2. The Parquet records the observed sample and the estimated
volume at **10×** the DB1B 10% sample. The expansion estimates traffic for
the survey population of reporting carriers. Distance is passenger-weighted
`NonStopMiles`. Carrier count uses distinct known on-line ticketing codes,
with the `99` interline placeholder excluded.

Fare statistics exclude bulk fares, unusable or nonfinite values, prorated
market fares under **$25**, and fares exceeding **$3 per flown market mile**.
The last screen follows BTS's yield ceiling using the published relation
between prorated market fare and flown miles. The Market archive supplies
the prorated fare but lacks the itinerary fare needed to apply BTS's $50
itinerary floor. Passengers with screened fares remain in total traffic. A
separate count tracks passengers represented in the fare distribution. The
quantiles use the first fare reaching the requested cumulative passenger
share. The coefficient of variation uses the weighted population standard
deviation divided by the weighted mean. [BTS Air Fares methodology](https://data.bts.gov/stories/s/Air-Fares/gsyp-spgc).

The primary comparison uses a balanced DB1B panel with at least 100 fared
sample passengers in every quarter. The twin baseline is the current `small`
preset generated in a temporary directory. It uses observed domestic flight
market quotes across all lead weeks, grouped by product and travel quarter.
Each market-quarter or product-quarter has equal weight in the dispersion
summary. The fare-distance fit gives each market or product equal weight and
regresses log mean fare on log nonstop distance in km. Binned median fares
are indexed to each dataset's fitted fare at the geometric midpoint of the
distance range. The seasonal index removes each series' four-quarter
geometric mean before pooling. This compares proportional swings over the
same four calendar quarters, with one observation of each season.

The price-response estimate regresses log expanded passengers on log mean
fare with directional-market and calendar-quarter fixed effects. Standard
errors cluster both directions of the same airport pair. Sensitivity checks
use median fare, fared-sample traffic, the twin distance range and sample
floors of 30 and 300. Capacity, demand shocks, competition and changing fare
mix can move both variables. The coefficient describes equilibrium fares
and sales. The pricing diagnosis measures the response to a TBO markup at
fixed quote and availability near 1.40×, a different estimand.

### Recorded measurements

The four ZIPs contained **32,570,394** CSV rows. The combined
`artifacts/public-data/db1b/market-quarter.parquet` contains **274,084**
market-quarters and occupies **9,426,525 bytes**. It represents **61,726,007**
sampled directional passenger trips, or **617,260,070** after expansion.
**55,543,941** sampled passenger trips (90.0%) have a retained fare. The
balanced comparison uses **9,954** directional markets (39,816 observations).
The small preset uses seed 7 and config hash `d60a6a7f19bc`, with **20,034**
quotes across **14** domestic flight products and 56 product-quarters.

| Fare structure | DB1B | Small twin |
| --- | ---: | ---: |
| Median within-series-quarter P90/P10 | 3.21× | 1.27× |
| Median within-series-quarter coefficient of variation | 52.4% | 9.8% |
| Fare-distance log-log slope, full support | 0.289 | 0.461 |
| Fare-distance log-log slope, shared 396–1,525 km range | 0.051 | 0.461 |
| Pooled quarterly peak-to-trough swing | 8.9% | 36.2% |
| Median within-series quarterly peak-to-trough swing | 16.1% | 44.1% |

The shared distance range includes 4,371 DB1B markets and all 14 twin
products. Rank correlations are 0.118 and 0.890, respectively. Both datasets
have rising median fares across the four distance bands. Fares rise more
sharply with distance for the twin within the shared range.

| Distance band (km, rounded) | DB1B median fare index | Small twin median fare index |
| --- | ---: | ---: |
| 396–554 | 1.006 | 0.804 |
| 554–777 | 1.049 | 0.829 |
| 777–1,088 | 1.124 | 1.043 |
| 1,088–1,525 | 1.171 | 1.329 |

DB1B transactions have much wider within-market-quarter dispersion than
twin quotes have within a product-quarter. Transactions mix airlines, fare
classes, lead times and connecting itineraries. The twin measures repeated
quotes for a single product. Both pooled indices peak in 2024 Q4, with a
larger swing in the twin. This period covers one seasonal cycle in two
different markets.

| Quarter transition | DB1B fare change | Small twin fare change |
| --- | ---: | ---: |
| 2024 Q3 → 2024 Q4 | +8.9% | +36.2% |
| 2024 Q4 → 2025 Q1 | −0.5% | −7.6% |
| 2025 Q1 → 2025 Q2 | −4.7% | −10.3% |

The primary price-response coefficient is **−0.558** (95% clustered CI
**−0.643 to −0.473**, 5,063 airport-pair clusters). A 1% higher market fare
is associated with about 0.56% fewer passenger trips within market after
absorbing quarter effects. The sensitivity coefficients are −0.472 for median
fare, −0.570 for fared traffic, −0.773 in the shared distance range, and
−0.564 and −0.397 at the 30- and 300-passenger sample floors. The equilibrium
association is numerically closer to the fitted −2.5 than the twin's −5.1
and considerably shallower than either ceiling response. It leaves the
conditional conversion response at a 1.40× markup unidentified.

**Decision — measured; proposals pending.** Keep the adapter, aggregate and
measurement report. The transaction mix precludes selecting a numerical quote
noise parameter. A single U.S. seasonal cycle supplies a comparison for the
Indian twin without establishing its calibration target. The price-response
design supplies an association without identifying a TBO markup coefficient.
No numeric parameter change is proposed from this evidence. This round makes
no change to the twin, pricing or presets.

To reproduce from the repository root, use the dated download command and
then run the comparison. Download reuses archives with matching receipts.
The comparison writes the Parquet and `artifacts/reports/public-db1b.json`.

```powershell
.venv\Scripts\python.exe -m optivoyage.data.public.db1b download --downloaded-on 2026-11-26
.venv\Scripts\python.exe -m optivoyage.data.public.db1b_evaluate
```

## Round 6 — Inside Airbnb calendar pickup

Downloaded all four public calendar snapshots for Bangkok, Singapore and
London on **2026-11-26**. Inside Airbnb publishes the data under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit **Inside
Airbnb** for the source calendars and listings summaries.
[Inside Airbnb archive](https://insideairbnb.com/get-the-data/).

| City | Snapshot | Calendar bytes | Listings summary bytes |
| --- | --- | ---: | ---: |
| Bangkok | 2025-12-28 | 25,993,407 | 5,340,808 |
| Bangkok | 2026-03-30 | 13,772,435 | 3,071,988 |
| Bangkok | 2026-06-29 | 25,955,190 | 5,771,627 |
| Bangkok | 2026-09-22 | 26,243,775 | 5,649,960 |
| Singapore | 2025-12-29 | 3,099,921 | 680,751 |
| Singapore | 2026-03-30 | 1,020,540 | 241,335 |
| Singapore | 2026-06-29 | 2,684,783 | 608,770 |
| Singapore | 2026-09-23 | 2,685,997 | 605,307 |
| London | 2025-12-13 | 87,038,525 | 16,185,467 |
| London | 2026-03-21 | 48,739,362 | 9,557,019 |
| London | 2026-06-19 | 82,435,981 | 16,046,567 |
| London | 2026-09-17 | 81,630,947 | 15,620,858 |
| **Total** | **12 snapshots** | **401,300,863** | **79,380,457** |

The 480,681,320-byte download is below the 1.5 GB cap. Each file has a receipt
with its source URL, city, snapshot date, download date, bytes, SHA-256,
license and attribution in `artifacts/public-data/inside-airbnb/`.
Listing coverage varies substantially across snapshots. The March publisher
summaries have 16,444 Bangkok listings, 1,192 Singapore listings and 53,734
London listings, compared with 31,069, 3,247 and 92,799 in June, respectively.

The adapter reads the gzip calendars in 250,000-row chunks and uses the
smaller listings summaries for `last_review`. A listing needs a review within
the 12 calendar months through the scrape date and at least one open night in
its observed future horizon (lead days 0–365, allowing for the scrape date
and listing calendar start to differ). Listings with missing or future
review dates, missing calendars or wholly unavailable calendars are excluded.
The daily aggregate divides unavailable listing nights by eligible listings
with a calendar row for that stay. A missing row contributes to neither
count. The aggregate has 4,386 city–stay–scrape rows. Both comparisons require
calendar rows for at least 90% of the scrape's eligible listings on each side
of a pair, leaving 4,339 daily rows eligible for pairing. This screens
partially observed dates near the scrape boundary. The flags mix reservations,
host blocks and possible reopenings and give an occupancy proxy.
[Inside Airbnb data assumptions](https://insideairbnb.com/data-assumptions/).

### Calendar pace and hotel comparisons

For each sampled stay date, use the nearest eligible scrape on or before
the stay and at most 28 days away as the endpoint. Match each earlier
scrape to that endpoint on listing ID and stay date, with eligibility and
observed flags required on both sides. The ratio sums earlier unavailable
nights and divides by endpoint unavailable nights in the same pairs. The
still-unavailable share counts the intersection instead. The 440 pairs span
217 distinct city–stay dates. Different lead buckets include different stays
and may compare to different endpoint leads. Quarterly sampling gives no
matched pace estimate inside 84 days except the endpoint itself.

Generate the current small twin (seed 7, hash `d60a6a7f19bc`) in a temporary
directory. Its 96 hotel products yield 2,216,668 completed net room nights
through the latest completed stay week. Sum bookings minus cancellations
visible at each weekly lead and compare both points at the calendar's lead
days rounded down to weeks. The original `hotels-public` CSV underlying
Round 1 supplies 255,040 realized room nights from noncancelled reservations.
Use the recorded reservation lead plus the zero-based night offset for its
daily curve. Expanding those offsets positionally fixes a row-index alignment
error in the initial comparison, which reported 435,594 nights and a 54.36%
share at 84–111 days.
Both comparators use the same stay quarter and lead pair as the calendar, with
weights given by endpoint unavailable nights. These sources cover different
markets, inventory types and years.

| Earlier lead (days) | Pairs | Calendar ratio | Still unavailable | Small twin | Hotels-public |
| --- | ---: | ---: | ---: | ---: | ---: |
| 84–111 | 150 | 52.70% | 42.41% | 10.25% | 52.98% |
| 112–139 | 67 | 66.25% | 46.47% | 8.14% | 49.50% |
| 168–195 | 65 | 51.88% | 34.28% | 0.07% | 25.30% |
| 196–223 | 82 | 65.02% | 44.27% | 0.00% | 21.40% |
| 252–279 | 17 | 74.78% | 40.61% | 0.00% | 8.43% |
| 280–307 | 59 | 85.61% | 52.10% | 0.00% | 6.92% |

At 84–111 days, the calendar ratios by stay quarter are as follows. There
were no eligible Q1 pairs in this bucket after the daily coverage screen.

| City | Q2 | Q3 | Q4 |
| --- | ---: | ---: | ---: |
| Bangkok | 35.1% (17) | 36.3% (23) | 41.5% (18) |
| Singapore | 30.8% (19) | 26.9% (23) | 47.4% (18) |
| London | 58.9% (4) | 58.9% (20) | 63.3% (8) |

Removing pairs that involve a March scrape leaves 64 pairs in that bucket
and yields 50.14% for Inside Airbnb, 11.67% for the twin and 48.05% for the
Portuguese hotels. The gap therefore persists without the March coverage
change. At the longest leads the gap between the two calendar measures and
the hotel transactions is consistent with host blocks and changing calendar
availability. The calendar ratios provide weak evidence for booking
behavior at those leads. The independent hotel bookings support earlier
pickup than the twin through the common lead range.

### Forecasting later calendar occupancy

Predict the occupancy proxy at the next quarterly scrape for the same city
and stays up to 83 days after the target scrape. Each predictor uses its
origin scrape's citywide aggregate and observed history. Eligibility is
recomputed independently at each scrape, so a change in citywide
occupancy can include changes in listing mix. Historical transitions must
have been observable at the origin, have earlier stay dates than the target
scrape, and share the same city and earlier lead bucket. The December-to-March
transitions provide the first training data. March-to-June and
June-to-September furnish the six scored origins across the three cities.

Additive pickup adds the historical mean occupancy change. Multiplicative
pickup uses the historical ratio of target to origin mean occupancy. The
engine comparison calls `pickup_estimate` with origin listing count as the
scale, historical mean target occupancy as the total prior, and historical
mean origin-to-target share capped at one. It adds the predicted nonnegative
pickup to the origin count. It uses unit prior strength at the first scored
origin and fits the blend on the earlier point-in-time errors for the second.
The quarterly panel supplies no independent origin for ratio-quantile
calibration, so the comparison uses the blend's point forecast. All
predictions are bounded to 0–100% occupancy.

WAPE is the sum of absolute errors divided by the sum of absolute actuals,
with equal weight for each city–stay forecast. Bias uses signed errors,
with a positive value indicating overprediction. The first table scores
later occupancy. The second scores net remaining change, using absolute
observed changes as the denominator so reopenings cannot cancel pickup.
Each cell gives WAPE / bias.

| Earlier lead (days) | Forecasts | Engine pickup | Additive | Multiplicative |
| --- | ---: | ---: | ---: | ---: |
| All | 477 | 15.38% / −6.80% | 21.81% / −13.41% | 20.13% / −9.82% |
| 84–111 | 112 | 18.17% / −3.92% | 16.45% / −0.35% | 20.52% / +1.48% |
| 112–139 | 168 | 14.73% / −11.43% | 22.85% / −18.80% | 19.12% / −15.37% |
| 140–167 | 168 | 13.06% / −5.83% | 27.77% / −22.81% | 21.95% / −17.26% |
| 168–195 | 29 | 11.73% / +1.42% | 21.31% / −20.29% | 13.87% / −12.86% |

| Earlier lead (days) | Engine pickup | Additive | Multiplicative |
| --- | ---: | ---: | ---: |
| All | 46.35% / −20.49% | 65.74% / −40.42% | 60.67% / −29.61% |
| 84–111 | 35.35% / −7.62% | 32.01% / −0.69% | 39.93% / +2.89% |
| 112–139 | 47.94% / −37.20% | 74.35% / −61.16% | 62.21% / −49.99% |
| 140–167 | 86.49% / −38.62% | 183.94% / −151.09% | 145.36% / −114.34% |
| 168–195 | 94.05% / +11.37% | 170.95% / −162.74% | 111.29% / −103.11% |

**Decision — measured; proposals pending.** Keep the adapter and
measurements. The published twin, pricing, demand code and presets retain
their current parameters.

- Test an additive alternative for completed hotel booking cohorts at 12–15
  weeks. Use the mean post-decision net arrivals, floored at zero, from at
  least eight completed cohorts for the same product and lead bucket.
  Fall back to the destination hotel mean at the same sample floor, then
  to the blend. Use the alternative where an independent rolling-origin
  comparison beats the existing blend on WAPE without worsening absolute
  bias. The calendar analogue gains 1.72 percentage
  points of later-occupancy WAPE in that bucket. The gain came from London
  and Singapore, while Bangkok favored the blend. The expected effect is
  less underprediction at that lead where additive pickup validates. There
  is no production gain estimate from this sample.
- Test a hotel-only empirical lead distribution in an experimental twin
  configuration. Convert the Round 1 room-night booking leads to whole
  weeks, fold the tail beyond 26 weeks into week 26, normalize within each
  stay quarter and use those weights for hotel lead allocation in place of
  the gamma weights. Keep total hotel demand intensity, flight weights and
  offer generation fixed for the comparison. Expect more on-the-books
  hotel nights at 12–15 weeks and a smaller share of demand arriving after
  those decisions. Check the realized net curve and horizon-level
  spending and profit before considering a preset change.

To reproduce from the repository root, run the download and evaluation in
that order. Downloads reuse files after receipt verification. The evaluation
writes daily, matched-pace and prediction Parquets in the source directory
and the city/quarter/lead and city/origin breakdowns to
`artifacts/reports/public-inside-airbnb.json`.

```powershell
.venv\Scripts\python.exe -B -m optivoyage.data.public.inside_airbnb --downloaded-on 2026-11-26
.venv\Scripts\python.exe -B -m optivoyage.data.public.inside_airbnb_evaluate
```

### Round 6 follow-up — hotel lead-time calibration held after backtesting

The hotel-only empirical candidate moved booking pace much closer to the
observed hotel curves. At 84–111 days it still overshot the corrected hotel
reference by 12.06 percentage points on tiny and 11.55 on small.
OptiVoyage profit fell 94% on tiny's five data-driven windows and turned
negative in its fixed summer window. The production presets retain their
original timing and regression thresholds.

For each reservation in the Hotel Booking Demand CSV, count one room-night
per night of stay and add its zero-based stay offset to the recorded
reservation lead. Gross includes cancelled reservations, matching the twin's
accepted bookings before its separate cancellation process. Kept is the
noncancelled subset used for the realized hotel pace comparator. Leisure uses
Resort Hotel, city uses City Hotel, and international uses the resort shape
as an assumption where no separate reference is available.

| Lead at least (weeks) | Resort gross | Resort kept | City gross | City kept |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 92.30% | 89.61% | 92.57% | 88.62% |
| 2 | 87.85% | 83.93% | 86.96% | 81.10% |
| 4 | 80.74% | 76.06% | 77.71% | 70.47% |
| 8 | 67.76% | 62.35% | 62.58% | 54.44% |
| 12 | 57.96% | 52.95% | 50.54% | 42.01% |
| 16 | 48.79% | 44.24% | 40.42% | 32.19% |
| 20 | 40.57% | 36.32% | 32.27% | 23.98% |
| 26 | 27.85% | 24.23% | 21.53% | 14.60% |
| 39 | 9.42% | 8.06% | 9.66% | 4.56% |
| 52 | 1.58% | 1.48% | 2.69% | 1.41% |

There were 173,001 gross and 119,887 kept resort nights, and 236,256 gross
and 135,153 kept city nights. Strictly past 182 days, the gross and kept
shares were 27.57% and 23.98% for resort, and 21.31% and 14.37% for city.
In whole lead weeks, the shares at week 27 or earlier booking dates were
26.00% and 22.60% for resort, and 20.09% and 13.35% for city.

| Timing input | Preset baseline | Experimental hotels |
| --- | --- | --- |
| International / leisure / city gamma means | 8 / 5 / 2.5 weeks | Resort / resort / city gross profiles |
| Shape | Gamma, 2.0 | Empirical bin weights, uniform within each bin |
| Seasonal adjustment | Stretch by 1.4 when seasonality × event pressure reaches 1.3 | Separate April–September and October–March profiles based on stay date |
| Maximum lead | 26 weeks for both products | 52 weeks for hotels, with longer leads folded into week 52 |
| First offer | Week 20 | Week 20 |

The candidate uses the following week-bin boundaries, with an exclusive
upper bound: 0, 1, 2, 4, 8, 12, 16, 20, 26, 32, 39, 46, 52, 53. Divide
each count by its row total and the number of weeks in its bin. Use the
stay Monday's month for the simulated profile. In the source, April–September
gross mean leads were 20.55 weeks for the resort and 18.67 for the city,
versus 13.21 and 12.47 weeks in October–March.

| Profile | Gross nights per bin in order |
| --- | --- |
| Resort, October–March | 8432, 4422, 6380, 11179, 6577, 5130, 4033, 5194, 3486, 2049, 2261, 1036, 1386 |
| Resort, April–September | 4883, 3285, 5913, 11278, 10387, 10732, 10188, 16802, 14070, 12284, 6149, 4112, 1353 |
| City, October–March | 8965, 7160, 12096, 20729, 12876, 8094, 4746, 4662, 3311, 3183, 3231, 1283, 2285 |
| City, April–September | 8594, 6078, 9759, 15036, 15555, 15822, 14498, 20713, 13564, 7991, 8220, 3742, 4063 |

The 52-week hotel window captures most of the long tail while both presets
retain complete booking exposure for their first stay week. The simulator
generates pre-history booking weeks and backfills matching FX dates, anchored
to the original rates. The candidate retains the baseline shared draws for
all flight facts and uses a separate seed stream for hotel facts. Temporary
dataset roots isolate each run.

The pace table uses the same round-6 stay-quarter matching and endpoint
weights. Hotel bookings and cancellations are summed through each comparison
week for completed stays. The public hotel reference uses the corrected
night offsets.

| Earlier lead (days) | Inside Airbnb | Hotels-public | Tiny baseline → candidate | Small baseline → candidate |
| --- | ---: | ---: | ---: | ---: |
| 84–111 | 52.70% | 52.98% | 9.80% → 65.04% | 10.25% → 64.53% |
| 112–139 | 66.25% | 49.50% | 7.62% → 63.19% | 8.14% → 62.52% |
| 168–195 | 51.88% | 25.30% | 0.07% → 35.36% | 0.07% → 34.47% |
| 196–223 | 65.02% | 21.40% | 0.00% → 30.32% | 0.00% → 29.62% |
| 252–279 | 74.78% | 8.43% | 0.00% → 12.26% | 0.00% → 12.18% |
| 280–307 | 85.61% | 6.92% | 0.00% → 10.31% | 0.00% → 10.16% |

| Measure | Tiny baseline → candidate | Small baseline → candidate |
| --- | ---: | ---: |
| Max gross lead CDF gap, leisure (pp) | 47.44 → 1.98 | 47.10 → 2.28 |
| Max gross lead CDF gap, city (pp) | No city products | 61.01 → 3.07 |
| Max gross lead CDF gap, international (pp) | 35.63 → 2.20 | 35.44 → 1.79 |
| Gross hotel bookings before first offer (lead ≥ 21) | 2.12% → 36.81% | 2.26% → 36.26% |
| Net hotel nights on books before the 8-week decision (lead ≥ 9) | 32.75% → 66.68% | 32.24% → 66.56% |
| LightGBM rolling-origin WAPE | 14.61% → 10.38% | 10.36% → 5.80% |
| LightGBM P10–P90 coverage | 78.03% → 79.80% | 77.97% → 79.84% |

The maximum absolute CDF gap compares weekly gross bookings on completed
stays with the whole-week source distribution including the original tail.
Both flight lead histograms and all 13 product-keyed flight tables per
preset matched exactly in the two runs. Tiny had 25,968 gross and 23,432 net
completed flight seats, with mean gross lead 6.817 weeks. Small had 205,198
gross and 185,346 net, with mean lead 6.800 weeks. In both runs and presets,
the gross P10/P50/P90 were 2/6/14 weeks.

Strategy backtests use a ₹5 crore budget per season, seed 7, risk aversion
0.5 and an eight-week decision before the first stay week. Data-driven
windows select each destination/year's four-week peak using booking units
from completed stays 52 weeks earlier. Profit is in INR lakh. The oracle
share uses the total oracle profit for the same run.

| Strategy | Tiny data-driven profit | Tiny oracle share | Small data-driven profit | Small oracle share |
| --- | ---: | ---: | ---: | ---: |
| Naive last year | −63.23 → −89.95 | −218.92% → −400.06% | 348.75 → −13.33 | 57.72% → −2.72% |
| Proportional | −69.09 → −97.21 | −239.21% → −432.36% | 348.24 → −5.69 | 57.64% → −1.16% |
| Newsvendor greedy | 9.02 → 0.43 | 31.24% → 1.89% | 255.14 → 24.82 | 42.23% → 5.06% |
| OptiVoyage | 6.13 → 0.38 | 21.23% → 1.69% | 236.47 → 47.18 | 39.14% → 9.63% |
| Oracle | 28.88 → 22.48 | 100% → 100% | 604.18 → 490.03 | 100% → 100% |

Small selects 24 windows in each run, with six start dates changing.
Across the 18 windows with matching dates, OptiVoyage goes from ₹172.27
lakh to ₹38.42 lakh (38.29% to 9.85% of oracle), and the oracle goes
from ₹449.95 lakh to ₹390.29 lakh. Small's data-driven OptiVoyage
spend drops from ₹2,170.79 lakh to ₹947.65 lakh, and its mean
sell-through drops from 91.80% to 81.59%. The history strategies
spend close to their baseline totals and sell about 71% of units,
down from about 96%. OptiVoyage gains rank in this comparison as
history-based profits turn negative.

The four standard small windows provide a fixed-calendar cross-check.

| Strategy | Small fixed-window profit | Small fixed-window oracle share |
| --- | ---: | ---: |
| Naive last year | 202.63 → 118.32 | 40.15% → 23.75% |
| Proportional | 179.39 → 134.22 | 35.55% → 26.94% |
| Newsvendor greedy | 262.55 → 124.70 | 52.02% → 25.03% |
| OptiVoyage | 272.59 → 125.20 | 54.01% → 25.13% |
| Oracle | 504.66 → 498.17 | 100% → 100% |

Tiny selects the same five windows in both runs. On the separately pinned
summer 2026 window, OptiVoyage profit falls from ₹14.58 lakh to a ₹1.09 lakh
loss. The oracle's profit falls from ₹36.49 lakh to ₹14.90 lakh.
Earlier gross bookings leave less inventory demand after the decision, and
the twin still charges cancellations after the decision against net arrivals.
This reduces both the available profit and the share captured by the
planner. On the data-driven windows, OptiVoyage cuts spend from ₹56.90 lakh
to ₹36.66 lakh while mean sell-through drops from 94.00% to 85.00%.
The history strategies continue spending close to their old totals because
they use prior-year stay totals or revenue. Their mean sell-through drops
from 50.67% to 33.15% for last year and from 49.62% to 32.36% for
proportional. In the four small fixed windows, OptiVoyage went from
₹93.20 lakh ahead of proportional to ₹9.02 lakh behind it while the oracle
declined by ₹6.49 lakh. These losses trigger the hold on applying the
hotel timing.

#### Earlier decision with realistic hotel pace

This comparison holds the production presets fixed. A uses gamma hotel
timing and the standard 20–2-week offer schedule. B uses the empirical
gross profiles above with the same schedule. C uses those profiles and
hotel offers at 26, 24, 22, 20, …, 2 weeks. All three use seed 7, ₹5 crore
per season and risk aversion 0.5. Data-driven windows use one four-week
prior-year peak per destination and year. Fixed windows use the four
standard small-preset windows and the one supported tiny-preset window.

The decision date is the first travel Monday minus the selected lead.
Each stay week in the window has its own forecast lead from that same
date. The backtest uses events strictly before the decision Monday for
both demand and supply, consistent with the eight-week run. A standard
20-week schedule therefore has no eligible offer at a 20-week decision,
and the 26-week schedule has none at a 26-week decision. All strategies
buy zero in those cases, including the oracle. The oracle share is
undefined when oracle profit is zero.

Adding hotel offer dates preserves the common supplier selection and
initial capacity and discount draws. The existing capacity decay and
discount progress use the hotel schedule's own index and first lead.
Snapshots are alternative allocations of the same inventory, so the
new dates do not add capacity. The presets' capacity decay is 1.0.
Flight offers and booking facts use the original draws and schedule.

The decision on-books share divides hotel bookings minus cancellations
strictly before each decision by final net hotel nights in the same
travel windows. It includes hotels without an eligible offer. The
pre-offer share pools completed hotel stays, counting gross bookings
strictly before the configured opening lead. Forecast WAPE and P10–P90
coverage use a Fourier LightGBM rolling-origin evaluation, pooling
predictions at the exact tested lead across the six folds.

For the default equivalence check, the original and updated tiny runs
generated 23 dataset files in separate temporary roots under the same
fixed manifest clock, with generation duration left null on both sides.
Every corresponding file had the same SHA-256 and both dataset IDs
were `2b08ea4481d0`. The default Windows CLI strategy JSON also matched
byte for byte with SHA-256
`ea485c03e5d0c856dfdf53af5835a374fe1e691159bcdca2d44cbe8d405d8ad3`.

The longer forecast horizon increased WAPE. With the standard offer
schedule, moving from 8 to 20 weeks increased small-preset WAPE from
10.19% to 19.39% under gamma timing and from 5.58% to 7.69% under
empirical timing. The earlier empirical pickups supplied more observed
hotel booking information at the longer horizons. This accuracy
improvement describes total demand. Portfolio profit depends on the
remaining sellable demand, prices and visible allotment inventory.

With empirical timing and standard offers, moving from eight to sixteen
weeks decreased the small data-driven hotel on-books share from 68.35%
to 48.65%. OptiVoyage's mean sell-through rose from 81.59% to 95.18% and
profit rose from ₹47.18 lakh to ₹133.21 lakh. The larger remaining market
also helped the history strategies. Proportional went from a ₹5.69 lakh
loss to ₹254.47 lakh profit, widening OptiVoyage's deficit to the best
history strategy at sixteen weeks. Extending the hotel schedule enabled
purchases at twenty weeks, when the flight offer schedule still supplied
no eligible inventory. That mixed scope yielded less OptiVoyage profit
and a smaller oracle share than the sixteen-week empirical run.

On tiny, the selected sixteen-week empirical run reached 10.51% of
oracle versus 21.23% at the current eight-week gamma baseline and 20.09%
at sixteen weeks with gamma timing. Its WAPE improved to 11.98% from
20.39% at the same lead under gamma timing.

**Small data-driven windows.** Profit in ₹ lakh with share of oracle in parentheses.

| Run | Windows | Last year | Proportional | Newsvendor | OptiVoyage | Oracle |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A 8 | 24 | 348.75 (57.72%) | 348.24 (57.64%) | 255.14 (42.23%) | 236.47 (39.14%) | 604.18 (100.00%) |
| A 12 | 24 | 403.02 (61.67%) | 403.73 (61.78%) | 437.38 (66.93%) | 354.89 (54.31%) | 653.48 (100.00%) |
| A 16 | 24 | 386.48 (60.42%) | 393.20 (61.47%) | 440.85 (68.92%) | 328.77 (51.40%) | 639.69 (100.00%) |
| A 20 | 24 | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) |
| B 8 | 24 | -13.33 (-2.72%) | -5.69 (-1.16%) | 24.82 (5.06%) | 47.18 (9.63%) | 490.03 (100.00%) |
| B 12 | 24 | 149.43 (26.30%) | 155.14 (27.31%) | 155.79 (27.42%) | 116.53 (20.51%) | 568.18 (100.00%) |
| B 16 | 24 | 245.30 (41.84%) | 254.47 (43.41%) | 212.36 (36.23%) | 133.21 (22.72%) | 586.21 (100.00%) |
| B 20 | 24 | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) |
| C 20 | 24 | 294.56 (53.50%) | 302.66 (54.97%) | 181.88 (33.04%) | 108.79 (19.76%) | 550.58 (100.00%) |
| C 26 | 24 | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) |

**Small fixed windows.** Same units.

| Run | Windows | Last year | Proportional | Newsvendor | OptiVoyage | Oracle |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A 8 | 4 | 202.63 (40.15%) | 179.39 (35.55%) | 262.55 (52.02%) | 272.59 (54.01%) | 504.66 (100.00%) |
| A 12 | 4 | 203.58 (40.46%) | 188.38 (37.44%) | 295.15 (58.66%) | 313.64 (62.34%) | 503.15 (100.00%) |
| A 16 | 4 | 222.01 (43.14%) | 217.21 (42.21%) | 324.77 (63.11%) | 329.50 (64.03%) | 514.58 (100.00%) |
| A 20 | 4 | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) |
| B 8 | 4 | 118.32 (23.75%) | 134.22 (26.94%) | 124.70 (25.03%) | 125.20 (25.13%) | 498.17 (100.00%) |
| B 12 | 4 | 178.98 (37.02%) | 168.72 (34.90%) | 225.00 (46.54%) | 203.20 (42.03%) | 483.44 (100.00%) |
| B 16 | 4 | 177.10 (37.49%) | 193.10 (40.88%) | 230.75 (48.85%) | 234.01 (49.54%) | 472.37 (100.00%) |
| B 20 | 4 | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) |
| C 20 | 4 | 222.93 (48.83%) | 240.53 (52.68%) | 266.86 (58.45%) | 238.78 (52.30%) | 456.57 (100.00%) |
| C 26 | 4 | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) | 0.00 (n/a) |

Spend, mean sell-through and on-books share are data-driven / fixed. Forecast metrics are pooled across rolling origins at each run's lead.

| Run | Spend, ₹ lakh | Sell-through | Hotel net on books | Gross before first offer | WAPE | P10–P90 coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A 8 | 2,170.79 / 1,998.70 | 91.80% / 93.45% | 39.38% / 27.35% | 2.26% | 10.19% | 83.05% |
| A 12 | 2,245.96 / 1,999.88 | 98.26% / 98.56% | 19.59% / 13.09% | 2.26% | 13.81% | 79.08% |
| A 16 | 2,048.62 / 1,999.76 | 99.94% / 99.38% | 8.76% / 5.68% | 2.26% | 16.39% | 77.98% |
| A 20 | 0.00 / 0.00 | 0.00% / 0.00% | 3.18% / 1.94% | 2.26% | 19.39% | 77.89% |
| B 8 | 947.65 / 1,770.59 | 81.59% / 81.71% | 68.35% / 70.04% | 36.26% | 5.58% | 82.88% |
| B 12 | 919.61 / 1,917.93 | 92.84% / 88.83% | 58.13% / 60.18% | 36.26% | 6.33% | 81.02% |
| B 16 | 920.67 / 1,842.62 | 95.18% / 92.64% | 48.65% / 50.67% | 36.26% | 7.03% | 80.14% |
| B 20 | 0.00 / 0.00 | 0.00% / 0.00% | 39.66% / 40.78% | 36.26% | 7.69% | 79.79% |
| C 20 | 641.83 / 1,587.87 | 97.02% / 97.44% | 39.66% / 40.78% | 24.52% | 7.77% | 79.63% |
| C 26 | 0.00 / 0.00 | 0.00% / 0.00% | 26.98% / 27.37% | 24.52% | 9.17% | 80.46% |

**Tiny sanity check for B 16.** Data-driven outcomes.

| Run | Windows | Last year | Proportional | Newsvendor | OptiVoyage | Oracle |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A 8 | 5 | -63.23 (-218.92%) | -69.09 (-239.21%) | 9.02 (31.24%) | 6.13 (21.23%) | 28.88 (100.00%) |
| A 16 | 5 | -18.74 (-54.14%) | -22.49 (-64.97%) | 13.56 (39.18%) | 6.96 (20.09%) | 34.62 (100.00%) |
| B 16 | 5 | -59.55 (-221.05%) | -63.90 (-237.20%) | 4.92 (18.28%) | 2.83 (10.51%) | 26.94 (100.00%) |

Tiny fixed-window outcomes.

| Run | Windows | Last year | Proportional | Newsvendor | OptiVoyage | Oracle |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A 8 | 1 | -20.43 (-56.01%) | -31.08 (-85.18%) | 15.82 (43.36%) | 14.58 (39.96%) | 36.49 (100.00%) |
| A 16 | 1 | 6.76 (20.75%) | -5.81 (-17.82%) | 12.79 (39.23%) | 10.85 (33.29%) | 32.60 (100.00%) |
| B 16 | 1 | -44.69 (-296.72%) | -72.87 (-483.75%) | 3.90 (25.87%) | 4.06 (26.93%) | 15.06 (100.00%) |

| Run | Spend, ₹ lakh | Sell-through | Hotel net on books | Gross before first offer | WAPE | P10–P90 coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A 8 | 56.90 / 101.02 | 94.00% / 97.34% | 33.15% / 21.97% | 2.12% | 14.65% | 82.12% |
| A 16 | 42.54 / 76.81 | 99.65% / 100.00% | 7.73% / 3.82% | 2.12% | 20.39% | 77.58% |
| B 16 | 23.36 / 44.98 | 97.82% / 90.88% | 42.80% / 57.65% | 36.81% | 11.98% | 80.50% |

**Decision rule for B 16.**

| Check | Measured | Required | Result |
| --- | ---: | ---: | ---: |
| Share of oracle | 22.72% | At least 36.14% | Fail |
| Gap to best history | −₹121.26 lakh | At least −₹64.43 lakh | Fail |
| Gap to newsvendor | −13.50 pp | At least −3.00 pp | Fail |
| Forecast WAPE | 7.03% | Below 15.00% | Pass |

Keep the production defaults.

The full matrix fit the 25-minute limit per small setting. Per-season
results, pooled metrics and the default-equivalence digests are in
`artifacts/reports/hotel-pace-decision-lead.json`.

#### Purchase volume under realistic hotel pace

The seasonal backtest uses the completed booking and cancellation ledgers
at the evaluation clock. It counts accepted units on or after the decision
Monday, subtracts cancellations dated in that same period, and floors the
result at zero per product and stay week. The cancellation ledger has no
booking-cohort link, so this is change in the net book. It can include
cancellations of reservations made earlier. Bookings already on hand and
unmet searches supply no sales. Units sell at the weighted average price
of post-decision bookings when that price covers salvage, with sales
capped at purchased units. The evaluation store has hidden access enabled.
This calculation reads the booking and cancellation ledgers through the
evaluation store's observed-table interface. Their post-decision events
were unavailable to the decision.

The point-in-time forecaster estimates unconstrained total demand. The
backtest replaces the total quantiles with net remaining-demand quantiles
using the median total, bookings visible through the previous Monday and
historical pickup profiles. OptiVoyage samples 256 draws of those net
arrivals and optimizes mean profit minus 0.5 times loss CVaR at 95%.
Newsvendor uses the remaining quantiles directly. The history rules use
last year's aggregate units or revenue to choose purchase quantities.
The oracle knows both realized net pickups and realized prices.

Incremental net pickup is the appropriate target when existing reservations
already have inventory assigned. Including them again credits a new purchase
for previously committed sales. If a new allotment replaces already sourced
supply, that is a separate cost-saving decision. A cohort assignment would
be needed to distinguish cancellations of new reservations from cancellations
of older ones.

The optimizer also models a separate loss of filled-block capacity when
customers cancel too late to replace. Its scenario sales are capped at
estimated retention times the purchase quantity. The settled backtest
allows the full purchased capacity against the net book. This is a
difference in capacity assumptions even though the net-arrival horizon
matches. The public ledger does not identify which allotment sold each
reservation or which cancelled rooms or seats could be resold.

**Small data-driven windows.** Each case has 24 windows, a ₹5 crore budget per window, seed 7 and risk aversion 0.5.

Unit counts cover each window's eligible offers. Lost is the backtest KPI on stocked items. Unmet is sellable units left unsold across all eligible rows. Currency is in ₹ lakh.

| Case | Strategy | Kind | Bought | Sellable | Sold | Unsold | Lost | Unmet | Spend | Profit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A8 | Last year | Hotel | 30,220 | 60,200 | 29,110 | 1,110 | 30,606 | 31,090 | 2,430.12 | 321.65 |
| A8 | Last year | Flight | 1,630 | 5,296 | 1,595 | 35 | 1,607 | 3,701 | 201.65 | 27.10 |
| A8 | Proportional | Hotel | 30,285 | 60,200 | 29,138 | 1,147 | 30,350 | 31,062 | 2,429.20 | 322.75 |
| A8 | Proportional | Flight | 1,670 | 5,296 | 1,619 | 51 | 1,688 | 3,677 | 200.75 | 25.49 |
| A8 | Newsvendor | Hotel | 29,660 | 60,200 | 25,928 | 3,732 | 20,364 | 34,272 | 2,414.15 | 208.87 |
| A8 | Newsvendor | Flight | 2,290 | 5,296 | 2,220 | 70 | 1,747 | 3,076 | 359.67 | 46.27 |
| A8 | OptiVoyage | Hotel | 23,450 | 60,200 | 21,355 | 2,095 | 27,220 | 38,845 | 1,893.03 | 204.91 |
| A8 | OptiVoyage | Flight | 1,740 | 5,296 | 1,666 | 74 | 1,925 | 3,630 | 277.76 | 31.57 |
| A8 | Oracle | Hotel | 31,075 | 60,200 | 31,069 | 6 | 3,251 | 29,131 | 2,535.08 | 518.44 |
| A8 | Oracle | Flight | 2,940 | 5,296 | 2,938 | 2 | 378 | 2,358 | 429.83 | 85.74 |
| B16 | Last year | Hotel | 31,400 | 47,055 | 26,831 | 4,569 | 19,610 | 20,224 | 2,420.53 | 215.81 |
| B16 | Last year | Flight | 1,820 | 7,649 | 1,803 | 17 | 2,927 | 5,846 | 191.68 | 29.48 |
| B16 | Proportional | Hotel | 31,370 | 47,055 | 27,020 | 4,350 | 19,421 | 20,035 | 2,427.81 | 224.05 |
| B16 | Proportional | Flight | 1,950 | 7,649 | 1,927 | 23 | 2,840 | 5,722 | 204.22 | 30.42 |
| B16 | Newsvendor | Hotel | 16,800 | 47,055 | 14,645 | 2,155 | 21,436 | 32,410 | 1,348.03 | 138.31 |
| B16 | Newsvendor | Flight | 2,970 | 7,649 | 2,946 | 24 | 2,906 | 4,703 | 499.35 | 74.05 |
| B16 | OptiVoyage | Hotel | 8,410 | 47,055 | 7,886 | 524 | 21,256 | 39,169 | 665.82 | 93.80 |
| B16 | OptiVoyage | Flight | 1,710 | 7,649 | 1,710 | 0 | 2,693 | 5,939 | 254.84 | 39.41 |
| B16 | Oracle | Hotel | 28,525 | 47,055 | 28,517 | 8 | 2,676 | 18,538 | 2,355.63 | 479.24 |
| B16 | Oracle | Flight | 4,250 | 7,649 | 4,238 | 12 | 322 | 3,411 | 560.46 | 106.97 |

**Planning demand vs realized sellable demand.** Numbers in the demand columns are averages per eligible product and stay-week item. Median WAPE here scores net sellable demand on the selected windows.

| Case | Kind | Items | Scenario P50 | Scenario mean | Realized | Median WAPE | Capacity retention | Planned retail, ₹ | Realized retail, ₹ | Offer cost, ₹ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A8 | Hotel | 508 | 161.33 | 188.07 | 118.50 | 57.41% | 92.11% | 9,069 | 9,762 | 8,406 |
| A8 | Flight | 138 | 46.97 | 54.57 | 38.38 | 42.15% | 92.32% | 16,465 | 17,673 | 15,180 |
| B16 | Hotel | 496 | 116.82 | 140.20 | 94.87 | 57.80% | 90.16% | 9,433 | 10,269 | 8,796 |
| B16 | Flight | 138 | 57.76 | 65.76 | 55.43 | 25.96% | 90.90% | 18,175 | 19,435 | 16,961 |

Price and cost averages use realized sellable units as weights across the same items.

**Constraint diagnostic.** For each eligible item, test an additional lot when stocked or the first legal order when unstocked. This test holds every other quantity fixed. A profit flip is a positive expected gain that becomes nonpositive after the change in portfolio loss CVaR.

| Measure | A8 | B16 |
| --- | ---: | ---: |
| Eligible items | 646 | 634 |
| Items stocked | 490 | 353 |
| Stocked at offer cap | 1 | 0 |
| Stocked at lot-rounded minimum | 90 | 117 |
| Opening minimum exceeds offer | 0 | 0 |
| Unstocked with scenario P50 below minimum | 8 | 1 |
| Unstocked with realized sellable units at least minimum | 146 | 262 |
| Blocked by total budget | 0 | 0 |
| Blocked by destination cap | 81 | 0 |
| Blocked by supplier cap | 0 | 0 |
| Feasible next orders | 564 | 634 |
| Feasible with nonpositive mean gain | 138 | 213 |
| Feasible positive mean gain that flips under CVaR | 417 | 420 |
| Feasible with positive risk-adjusted gain | 9 | 1 |
| Scenario item prices below salvage | 0 | 0 |

**Ablations.** Each row changes one input or objective term and keeps the original realized accounting and case oracle. Profit, spend and worst window are in ₹ lakh. Sell-through is the mean over windows.

| Case | Run | Profit | Oracle share | Spend | Sell-through | Loss windows | Worst window |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A8 | Baseline | 236.47 | 39.14% | 2,170.79 | 91.80% | 1 | -22.22 |
| A8 | Realized demand only | 443.28 | 73.37% | 2,954.42 | 95.38% | 0 | 11.39 |
| A8 | Risk aversion 0 | 259.77 | 42.99% | 2,744.75 | 88.42% | 4 | -29.96 |
| A8 | Constant forecast median | 131.77 | 21.81% | 2,996.70 | 77.58% | 7 | -32.69 |
| A8 | Realized retail price only | 333.51 | 55.20% | 2,777.50 | 90.37% | 1 | -27.62 |
| A8 | Fully reusable capacity | 264.86 | 43.84% | 2,606.14 | 90.76% | 1 | -26.15 |
| B16 | Baseline | 133.21 | 22.72% | 920.67 | 95.18% | 0 | 0.95 |
| B16 | Realized demand only | 386.53 | 65.94% | 2,636.64 | 94.07% | 0 | 3.98 |
| B16 | Risk aversion 0 | 200.12 | 34.14% | 1,709.82 | 91.24% | 1 | -3.11 |
| B16 | Constant forecast median | 106.02 | 18.09% | 2,782.31 | 75.29% | 7 | -17.47 |
| B16 | Realized retail price only | 285.97 | 48.78% | 2,086.30 | 92.73% | 1 | -4.50 |
| B16 | Fully reusable capacity | 210.13 | 35.84% | 1,702.32 | 93.53% | 1 | -2.57 |

**Cause and decision.** B16's global budget topped out at 16.2% used
in any window, and every eligible next order remained feasible. The
MILP returned an optimal solver status without fallback in all 24
windows. It uses product lot size and the lot-rounded minimum, with no
separate offer-block multiple, price ceiling or positive-margin constraint.
Prices below salvage would suppress scenario sales. All sampled item
prices covered salvage in both runs.

At B16, 420 of 421 feasible increments with positive expected profit
became nonpositive after the portfolio CVaR adjustment. This local check
measures additions to the chosen portfolio. It does not search across
reallocations. Modeled hotel retail averaged ₹9,433 against a realized
₹10,269 and an offer cost of ₹8,796, weighted by realized sellable demand
over the same items. The narrower modeled spread and the filled-block
capacity assumption reduced headroom for downside risk. OptiVoyage
bought 8,410 of the 47,055 eligible hotel nights and sold 7,886.

A shortage of median forecast units did not drive the low purchase
volume. The average B16 hotel item had a scenario P50 of 116.82 nights
against 94.87 realized. The 57.80% median error on the net decision
target also shows why the earlier 7.03% rolling-origin total-demand
WAPE cannot stand in for purchase accuracy. Giving the optimizer realized
demand improved both targeting and certainty. Giving it certainty at
its own median instead more than tripled spend and reduced realized
profit, with seven losing windows. That sensitivity used the existing
greedy fallback in one window per case. Using realized retail prices
also improved profit, with future price levels known and retail price
uncertainty removed.

Dropping the risk penalty increased B16 profit by ₹66.91 lakh and created
one losing window. Under A8 it increased the losing-window count from
one to four. The fully reusable-capacity sensitivity increased B16
profit by ₹76.92 lakh and also created one losing window. It represents
the evaluator's reusable-capacity assumption. The data do not validate
that assumption for live allotments whose cancelled inventory may be
hard to resell. The net-arrival definition, pricing method, risk target
and filled-block capacity model stay as configured. Every strategy's
small baseline reproduced the earlier A8 and B16 results. The tiny
baseline figures are carried forward because there is no product change.

Per-window and per-item diagnostics, strategy totals and the unchanged
before/after comparisons are in
`artifacts/reports/hotel-pace-underbuying.json`.

#### Point-in-time sale-price calibration

Candidate economics set the retail centre to the latest visible INR
market quote multiplied by 1.06. In the backtest, the snapshot ends
before the decision Monday. Scenario draws multiply the centre by a
mean-one lognormal shock with 5% log volatility and positive dependence
on unit demand. FX shocks enter the purchase-cost multipliers. The
conversion curve and its 1.40× recommendation ceiling are a separate
calculation. The twin
records bookings at that week's INR market quote times a product markup
and selling-price noise, with conversion depending on the relative
markup. The evaluation averages these prices by subsequent booked units.

The correction learns paid/reference ratios per item at an exact weekly
lead on completed stays. Historical backtest references use the last
quote before the corresponding decision Monday, and the paid price uses
bookings on or after that Monday. Live weekly snapshots include the
current Monday's quote and estimate sales after that week. Both fits
exclude stays and events on or after the current decision Monday. The
ratio is weighted by subsequent booked units. Product factors shrink
toward the same product kind and lead and sparse kind estimates shrink
toward 1.0, using 24 completed-stay observations at each step. With no
matching history the price centre stays at the reference quote.

The calibration changes the retail centre and preserves relative
scenario spread, demand draws, purchase costs, and salvage. OptiVoyage
and newsvendor both use the adjusted centres. The live planning context
also uses them for its fast plan and pricing curve. Historical strategies
base quantities on last-year units or revenue. The oracle uses realized
units and retail prices. Their quantities and scoring are the same in
the paired runs. Ceiling counts apply the live price-curve calculation to
the same eligible items before and after each historical decision.
The comparison used ₹5 Cr per decision, seed 7 and risk aversion 0.5.
Each run used the same data-driven or supported fixed windows as the
earlier booking-pace comparison.

**Profit and share of oracle.** Currency is in ₹ lakh. A single value denotes identical outcomes.

| Case | Last year | Proportional | Newsvendor | OptiVoyage | Oracle |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tiny A8 data-driven | -63.23 (-218.92%) | -69.09 (-239.21%) | 9.02 (31.24%) → 13.88 (48.06%) | 6.13 (21.23%) → 11.49 (39.77%) | 28.88 (100.00%) |
| Tiny A8 fixed | -20.43 (-56.01%) | -31.08 (-85.18%) | 15.82 (43.36%) → 20.84 (57.11%) | 14.58 (39.96%) → 20.12 (55.14%) | 36.49 (100.00%) |
| Tiny B16 data-driven | -59.55 (-221.05%) | -63.90 (-237.20%) | 4.92 (18.28%) → 7.52 (27.90%) | 2.83 (10.51%) → 6.96 (25.85%) | 26.94 (100.00%) |
| Tiny B16 fixed | -44.69 (-296.72%) | -72.87 (-483.75%) | 3.90 (25.87%) → -1.80 (-11.98%) | 4.06 (26.93%) → 4.07 (26.99%) | 15.06 (100.00%) |
| Small A8 data-driven | 348.75 (57.72%) | 348.24 (57.64%) | 255.14 (42.23%) → 287.51 (47.59%) | 236.47 (39.14%) → 291.53 (48.25%) | 604.18 (100.00%) |
| Small A8 fixed | 202.63 (40.15%) | 179.39 (35.55%) | 262.55 (52.02%) → 287.75 (57.02%) | 272.59 (54.01%) → 294.38 (58.33%) | 504.66 (100.00%) |
| Small B16 data-driven | 245.30 (41.84%) | 254.47 (43.41%) | 212.36 (36.23%) → 276.93 (47.24%) | 133.21 (22.72%) → 256.72 (43.79%) | 586.21 (100.00%) |
| Small B16 fixed | 177.10 (37.49%) | 193.10 (40.88%) | 230.75 (48.85%) → 251.08 (53.15%) | 234.01 (49.54%) → 262.39 (55.55%) | 472.37 (100.00%) |

**OptiVoyage operations and hindsight reference.** Spend and profit are in ₹ lakh. Ceiling counts use the same eligible candidates in both modes.

| Case | Spend | Sell-through | Losing windows | At 1.40× ceiling | In-sample profit (oracle) | In-sample spend | In-sample sell-through | In-sample losses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tiny A8 data-driven | 56.90 → 91.75 | 94.00% → 92.97% | 1 → 1 | 52.63% → 60.53% | 6.98 (24.17%) | 62.98 | 95.48% | 1 |
| Tiny A8 fixed | 101.02 → 159.10 | 97.34% → 96.53% | 0 → 0 | 55.93% → 55.93% | 15.79 (43.28%) | 111.50 | 97.14% | 0 |
| Tiny B16 data-driven | 23.36 → 55.56 | 97.82% → 96.50% | 0 → 0 | 57.89% → 65.79% | 4.32 (16.04%) | 30.78 | 98.40% | 0 |
| Tiny B16 fixed | 44.98 → 79.54 | 90.88% → 83.46% | 0 → 0 | 78.38% → 78.38% | 4.54 (30.13%) | 56.82 | 88.24% | 0 |
| Small A8 data-driven | 2,170.79 → 2,769.62 | 91.80% → 90.31% | 1 → 1 | 77.71% → 81.27% | 292.17 (48.36%) | 2,781.69 | 90.34% | 1 |
| Small A8 fixed | 1,998.70 → 1,999.83 | 93.45% → 93.88% | 0 → 0 | 69.98% → 74.07% | 281.70 (55.82%) | 1,999.88 | 93.70% | 0 |
| Small B16 data-driven | 920.67 → 2,089.73 | 95.18% → 92.62% | 0 → 1 | 88.64% → 95.27% | 245.45 (41.87%) | 2,023.38 | 92.54% | 1 |
| Small B16 fixed | 1,842.62 → 1,999.76 | 92.64% → 92.89% | 0 → 0 | 87.26% → 93.47% | 248.95 (52.70%) | 1,999.91 | 92.34% | 0 |

**Realized-minus-modeled price.** All prices are in INR per unit. Positive gaps mean the planner priced below the realized value.

| Case | Product | Paid ₹ | Before ₹ | Calibrated ₹ | Gap before ₹ | Gap after ₹ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tiny A8 data-driven | Hotel | 5,939 | 5,554 | 5,897 | 385 | 43 |
| Tiny A8 data-driven | Flight | 16,554 | 15,593 | 16,343 | 962 | 211 |
| Tiny A8 fixed | Hotel | 5,070 | 4,754 | 5,053 | 316 | 18 |
| Tiny A8 fixed | Flight | 10,975 | 10,798 | 11,289 | 177 | -313 |
| Tiny B16 data-driven | Hotel | 6,854 | 6,377 | 6,809 | 477 | 45 |
| Tiny B16 data-driven | Flight | 18,447 | 18,175 | 19,110 | 272 | -662 |
| Tiny B16 fixed | Hotel | 4,857 | 4,564 | 4,903 | 293 | -46 |
| Tiny B16 fixed | Flight | 12,144 | 11,398 | 11,912 | 746 | 232 |
| Small A8 data-driven | Hotel | 9,762 | 9,069 | 9,603 | 693 | 160 |
| Small A8 data-driven | Flight | 17,673 | 16,465 | 17,587 | 1,207 | 86 |
| Small A8 fixed | Hotel | 8,603 | 8,068 | 8,549 | 536 | 54 |
| Small A8 fixed | Flight | 16,601 | 15,540 | 16,600 | 1,060 | 1 |
| Small B16 data-driven | Hotel | 10,269 | 9,433 | 10,142 | 836 | 127 |
| Small B16 data-driven | Flight | 19,435 | 18,175 | 19,528 | 1,259 | -93 |
| Small B16 fixed | Hotel | 9,458 | 8,735 | 9,382 | 723 | 76 |
| Small B16 fixed | Flight | 18,814 | 17,565 | 18,867 | 1,249 | -53 |

**Price bridge.** Timing is the change in quote times the fixed 1.06 markup. Paid markup is paid price less contemporaneous quoted price times 1.06. Scenario sample is the residual from finite price draws.

| Case | Product | Decision quote ₹ | Booked-week quote ₹ | Quote timing ₹ | Paid markup ₹ | Scenario sample ₹ | Equal row weights ₹ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Small A8 data-driven | hotel_room | 8,560 | 8,897 | 358 | 331 | 4 | 9,930 |
| Small A8 data-driven | flight_block | 15,547 | 16,009 | 490 | 703 | 14 | 17,887 |
| Small B16 data-driven | hotel_room | 8,903 | 9,345 | 469 | 363 | 4 | 10,193 |
| Small B16 data-driven | flight_block | 17,161 | 17,623 | 490 | 754 | 15 | 19,504 |

Both the later booking-week quotes and the markup paid above those quotes
contribute to the gap. On small B16 the hotel gap was ₹836 per night,
of which ₹469 came from quote timing and ₹363 from the paid markup.
For flights the markup contribution exceeded the timing contribution
at both leads. Equal weighting of booking-week rows had a smaller effect
and moved the hotel B16 price in the opposite direction. Cross-item price
averages weight by realized sellable units on candidate items.

The hindsight reference uses the same shrinkage and exact leads, with
factors fitted from the realized paid prices of the evaluated windows.
On small data-driven A8, point-in-time calibration earned 48.25% of
oracle against 48.36% in-sample, recovering 98.8% of the in-sample
improvement. On small data-driven B16 it reached 43.79% against 41.87%
in-sample. The pooled historical fit has more cohorts per lead and the
profit depends on the resulting lot sizes and risk-adjusted allocation,
so the hindsight fit can earn less despite seeing the evaluated outcomes.

**Default decision.** Enable calibration for live plans and backtests.
Small A8 gained 9.11 points of oracle on data-driven windows against the
2-point threshold, and gained 4.32 points on fixed windows against the
maximum allowed decline of 1 point. Tiny A8 gained 18.54 points on
data-driven windows and 15.19 on fixed windows. Small A8 losing windows
held at one data-driven and zero fixed. B16 OptiVoyage improved in all four
preset/window combinations. Small data-driven B16 added one losing
window as spend rose from ₹921 lakh to ₹2,090 lakh. Tiny fixed B16
newsvendor moved from ₹3.90 lakh profit to a ₹1.80 lakh loss.
The CLI supports `--no-sale-price-calibration`; the normal API profile
can opt out with `OPTIVOYAGE_SALE_PRICE_CALIBRATION=false`.
The tiny dataset matched all 23 pre-change file hashes with the
generation clock held fixed.

The slow small-preset regression failed on the retained Diwali 2025
newsvendor expectation. Realized profit fell from ₹77.81 lakh to
₹77.33 lakh in that season. The corresponding profit and spend
expectations stay in place. The preset expectations for the nine
strategy/season pairs that improved were updated at the same tolerance.

Machine-readable results are in
[`artifacts/reports/price-calibration.json`](../../artifacts/reports/price-calibration.json).

#### OptiVoyage and the newsvendor benchmark

The published full comparison has ₹564.89 lakh for OptiVoyage and
₹574.81 lakh for newsvendor, with three season wins apiece. Reporting
CVaR uses **losses**. A more negative value means higher average profit
in the modeled worst 5%. On those reporting draws OptiVoyage's loss CVaR
was ₹1.20–₹1.52 lakh lower in every full season. Reported lost sales
count demand above bought units on stocked rows. Using unsold units and sell-through
to recover bought units, OptiVoyage bought 43,075 units versus 42,430
overall and bought more units in five of the six full seasons.

Both strategies receive the same point-in-time offer rows, including the
calibrated expected sale price, acquisition cost, salvage, lot size,
minimum order and availability. Both have the same ₹5 Cr budget and
absolute destination and supplier caps of 25% and 20% of that budget.
Newsvendor integrates each item's seven remaining-demand quantiles on a
401-point trapezoidal grid using piecewise-linear interpolation and
bounded linear tails, with retention limiting sellable capacity.
It values incremental lots at fixed base economics and allocates them
using greedy marginal profit per rupee.

OptiVoyage starts from the same seven net-demand quantiles and retention.
Its joint scenarios sample monotone cubic interpolation in log demand
with normal-score tails and round demand to whole units. Common factors
couple item demand, retail shocks covary with demand, and deferred FX
shocks change acquisition cost. Its exact lot formulation maximizes mean
profit minus 0.5 times 95% loss CVaR with sales recourse. The interpolation,
joint shocks and risk term distinguish the planning models. The
point-in-time forecast, nominal economics and buying constraints are shared.

The paired replay used 256 planning draws at seed 7, 4,096 independent
held-out draws at seed 1701, and the runner's 10,000 fresh reporting draws
at seed 8, all from the same seasonal scenario inputs. The objective uses
the same loss-tail convention on every draw set. Realized evaluation
uses net post-decision bookings and their unit-weighted paid price, and
credits salvage on unsold units. The advertised 20-second solve becomes
a 300-second safety limit in the deterministic solver wrapper, with
500 branch-and-bound nodes, 200,000 simplex iterations and a 0.5% target
relative gap. Native solver progress lines alone give no stop reason.

The experiment regenerated the small and tiny presets in temporary
roots. Data-driven windows are scoped to a single destination. The
supported fixed windows were replayed separately as multi-destination
comparisons. All measurements below used the current eight-week decision
and enabled sale-price calibration.

OptiVoyage led on the planning, held-out and reporting objectives in all
24 small and five tiny data-driven windows. Newsvendor had the higher
held-out mean in every one of those windows. On small, OptiVoyage's held-out
mean was ₹22.47 lakh lower across the 24 windows, and its loss CVaR was
₹88.63 lakh lower. At the configured weight the combined advantage was
₹21.85 lakh. The corresponding tiny differences were −₹1.56 lakh in
mean, −₹9.54 lakh in loss CVaR and +₹3.21 lakh in objective.
OptiVoyage nevertheless lost 12 small and three tiny data-driven windows
on realized profit. This captures the trade-off the full report can
show directly through its realized profit and reporting loss CVaR.
The full report has no planning-gap or held-out-mean records.

On small data-driven windows OptiVoyage bought fewer units mainly
because it spent less. It paid ₹8,766 per unit versus ₹8,819 overall,
paid less per hotel room-night and paid more per flight seat. It
carried fewer unsold hotel nights, and purchases had lower modeled
item profit volatility per rupee (6.55% versus 7.84%, averaged by
spend). Average purchased lot sizes were close (5.66 versus 5.63 units).
Neither strategy reached 99% of the overall budget in any of these
single-destination windows. OptiVoyage was within 1% of the absolute
destination cap in 16 windows versus 23 for newsvendor. Neither
reached 99% of a supplier cap. The stocked-row lost-sales gap was
8,635 units, while the all-eligible-row gap was 1,327.

The largest reallocations were mainly hotels. For example, OptiVoyage
added 145 units of a Port Blair standard room, contributing ₹4.07 lakh
in incremental realized profit, and cut 140 units of a Dubai deluxe
room, avoiding a ₹5.14 lakh realized loss on those units. The Maldives
flight line was a counterexample. Its extra 30 units added ₹0.49 lakh
to held-out mean profit and lost ₹4.26 lakh in realized profit.

In the tables, each yardstick entry is OptiVoyage minus newsvendor
in ₹ lakh. Status 0 is optimal within the configured tolerance. The
decomposition shows OptiVoyage / newsvendor pairs. Expected margin per
rupee is held-out mean profit divided by acquisition spend. Lost sales
compare realized net demand with bought units on the stated set of rows.
The pooled item table ranks absolute changes in spend. The results file
also has the largest 15 changes within each measured small window and
the absolute scenario scores for both portfolios.

Small fixed windows show a separate sampling effect. OptiVoyage led the
256-draw objective in all four, but lost three on the 4,096 held-out draws
and two on the 10,000 reporting draws. Its combined objective lead of
₹8.71 lakh in-sample became a ₹0.42 lakh held-out deficit and a ₹0.05 lakh
reporting deficit. It earned more realized profit in all four. The
multi-destination case comes closer to the full buying constraints than
the single-destination peak windows.

The tighter solve used a 0.05% gap target, with 50,000 nodes and a
120-second safety limit. The 1,024-draw case kept the same default
solver controls and planning seed. The zero-risk case changed only the
optimization weight and was still scored at the common 0.5 weight. The
seed repeat changed only the planning seed. The newsvendor interpolation
case replaced only the inverse demand CDF in OptiVoyage's planning
draws and kept latent dependence, rounding, prices, FX, retention and
the original held-out generator.

The 1,024-draw case improved the held-out objective by ₹4.44 lakh on
small data-driven windows and ₹3.49 lakh on small fixed windows.
It also improved that objective on both tiny sets, where realized
oracle share fell by 1.59 points on data-driven and 0.56 points on fixed
windows. Both declines exceeded the 0.5-point adoption limit. Tighter
solves changed the small held-out score by −₹0.03 lakh on data-driven
windows and +₹0.53 lakh on fixed windows. Zero risk aversion lowered
the held-out risk-adjusted objective on every preset/window set,
including tiny data-driven where realized profit rose.

Using the newsvendor's inverse CDF in the joint generator reduced
the held-out objective on small data-driven windows by ₹1.08 lakh and
reduced realized oracle share from 48.25% to 47.00%. The difference in
marginal interpolation does not explain the advantage of either
portfolio under the agreed scoring model.

The profit bridge holds each baseline allocation fixed and changes
the economics used to score it. On small data-driven windows the
realized profit difference was +₹4.02 lakh for OptiVoyage. Repricing
realized sales at the calibrated retail anchors moved that to
−₹0.99 lakh. Substituting modeled sales volumes and retention with
fixed economics moved it to −₹20.94 lakh. Adding the modeled
price and FX shocks yielded the −₹22.47 lakh held-out mean gap.
Quantity and retention account for the largest part of the difference
between modeled and realized relative profit on these windows.

**Decision.** Keep the current planner. The baseline solver returned
status 0 in all 34 windows. No default solve hit the wall-time limit or
used the greedy fallback. The risk-adjusted objective explains the
data-driven trade-off, and finite-sample optimism is measurable in
small fixed windows. The larger draw improves held-out performance,
but misses both tiny adoption bounds. The tighter solve and marginal
alignment offer no consistent held-out gain. Current A8 realized
outcomes for all five strategies reproduced the preceding replay.
The full runtime estimate remains the published run's approximately
63 minutes. Small fixed solve time alone was 27.35 seconds across four
baseline windows versus 127.59 seconds at 1,024 scenarios.

The ablation totals sum profit, spend, objective and solver time across
windows and average sell-through across windows. Each per-window
ablation cell lists profit (share of oracle), spend, sell-through,
held-out objective and solve seconds. Money is in ₹ lakh.

**Ablation totals**

| Preset/windows | Setting | Profit | Oracle | Spend | Sell-through | Held obj. | Held obj. Δ | Total solve s | Median / max s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| small/data driven | 256 baseline | 291.53 | 48.25% | 2,769.62 | 90.31% | 347.47 | +0.000 | 12.53 | 0.50 / 2.25 |
| small/data driven | Tighter solve | 291.98 | 48.33% | 2,770.17 | 90.33% | 347.43 | -0.032 | 20.52 | 0.59 / 3.63 |
| small/data driven | 1,024 draws | 298.11 | 49.34% | 2,786.73 | 90.46% | 351.91 | +4.441 | 35.46 | 1.24 / 4.61 |
| small/data driven | Risk aversion 0 | 290.57 | 48.09% | 2,991.43 | 87.74% | 323.40 | -24.063 | 2.75 | 0.07 / 0.29 |
| small/data driven | 256 draws, seed 173 | 285.92 | 47.32% | 2,743.62 | 90.23% | 347.91 | +0.447 | 12.04 | 0.59 / 0.86 |
| small/data driven | Newsvendor interpolation | 283.98 | 47.00% | 2,806.61 | 89.64% | 346.39 | -1.077 | 9.08 | 0.33 / 0.85 |
| small/fixed | 256 baseline | 294.38 | 58.33% | 1,999.83 | 93.88% | 424.81 | +0.000 | 27.35 | 7.07 / 7.83 |
| small/fixed | Tighter solve | 295.54 | 58.56% | 1,999.89 | 94.00% | 425.34 | +0.529 | 38.79 | 10.06 / 11.68 |
| small/fixed | 1,024 draws | 299.09 | 59.27% | 1,999.92 | 94.15% | 428.30 | +3.487 | 127.59 | 20.23 / 75.55 |
| small/fixed | Risk aversion 0 | 282.00 | 55.88% | 1,999.94 | 92.55% | 423.43 | -1.380 | 7.44 | 1.99 / 2.35 |
| small/fixed | 256 draws, seed 173 | 300.03 | 59.45% | 1,999.72 | 93.96% | 425.14 | +0.329 | 28.75 | 7.15 / 10.01 |
| small/fixed | Newsvendor interpolation | 288.83 | 57.23% | 1,999.32 | 93.20% | 425.46 | +0.654 | 31.37 | 5.68 / 16.18 |
| tiny/data driven | 256 baseline | 11.49 | 39.77% | 91.75 | 92.97% | 9.59 | +0.000 | 0.27 | 0.05 / 0.08 |
| tiny/data driven | Tighter solve | 11.56 | 40.01% | 92.14 | 92.97% | 9.59 | +0.006 | 0.41 | 0.06 / 0.16 |
| tiny/data driven | 1,024 draws | 11.03 | 38.18% | 89.87 | 93.15% | 9.62 | +0.033 | 1.04 | 0.11 / 0.53 |
| tiny/data driven | Risk aversion 0 | 14.89 | 51.57% | 133.15 | 90.53% | 6.42 | -3.171 | 0.12 | 0.03 / 0.03 |
| tiny/data driven | 256 draws, seed 173 | 10.62 | 36.76% | 86.39 | 93.79% | 9.55 | -0.041 | 0.65 | 0.09 / 0.37 |
| tiny/data driven | Newsvendor interpolation | 11.70 | 40.53% | 97.46 | 92.80% | 9.64 | +0.053 | 0.28 | 0.04 / 0.11 |
| tiny/fixed | 256 baseline | 20.12 | 55.14% | 159.10 | 96.53% | 17.00 | +0.000 | 0.92 | 0.92 / 0.92 |
| tiny/fixed | Tighter solve | 20.12 | 55.14% | 159.10 | 96.53% | 17.00 | +0.000 | 1.00 | 1.00 / 1.00 |
| tiny/fixed | 1,024 draws | 19.92 | 54.59% | 156.88 | 96.81% | 17.11 | +0.112 | 2.24 | 2.24 / 2.24 |
| tiny/fixed | Risk aversion 0 | 20.37 | 55.82% | 201.14 | 93.79% | 15.95 | -1.048 | 0.22 | 0.22 / 0.22 |
| tiny/fixed | 256 draws, seed 173 | 19.86 | 54.43% | 155.92 | 96.87% | 17.01 | +0.012 | 0.72 | 0.72 / 0.72 |
| tiny/fixed | Newsvendor interpolation | 20.16 | 55.27% | 161.29 | 96.43% | 17.00 | +0.004 | 1.25 | 1.25 / 1.25 |

**Top 15**

| Window | Item | OV/NV units | INR/unit | Spend Δ | Held mean Δ | Realized Δ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| peak-port_blair-2025 | port_blair-h01-std-20251229 | 145 / 0 | 9,817 | +14.235 | +1.116 | +4.069 |
| peak-dubai-2025 | dubai-h02-dlx-20251222 | 195 / 335 | 10,126 | -14.177 | -2.127 | +5.139 |
| peak-dubai-2026 | dubai-h03-dlx-20261109 | 75 / 155 | 13,809 | -11.047 | -0.622 | +4.004 |
| peak-port_blair-2025 | port_blair-h01-std-20251215 | 115 / 0 | 9,097 | +10.462 | +0.700 | +1.531 |
| peak-maldives-2025 | maldives-h02-dlx-20251229 | 20 / 0 | 50,934 | +10.187 | +0.578 | +0.615 |
| peak-singapore-2025 | singapore-h01-dlx-20250519 | 70 / 0 | 14,514 | +10.160 | +0.643 | +1.962 |
| peak-goa-2025 | goa-h04-dlx-20251222 | 135 / 215 | 12,450 | -9.960 | -1.115 | +5.040 |
| peak-dubai-2025 | dubai-h03-dlx-20251222 | 145 / 210 | 14,702 | -9.556 | -1.217 | +3.464 |
| peak-singapore-2026 | singapore-h01-dlx-20260608 | 65 / 0 | 13,993 | +9.095 | +0.594 | +1.159 |
| peak-goa-2026 | goa-h03-dlx-20260112 | 150 / 0 | 5,611 | +8.417 | +0.389 | +0.003 |
| peak-singapore-2025 | del-sin-coral-airways-20250519 | 20 / 0 | 42,007 | +8.401 | +0.456 | -1.628 |
| peak-singapore-2025 | singapore-h03-dlx-20250526 | 10 / 45 | 23,815 | -8.335 | -0.531 | -0.876 |
| peak-singapore-2026 | del-sin-coral-airways-20260608 | 20 / 0 | 40,906 | +8.181 | +0.439 | +0.272 |
| peak-singapore-2025 | del-sin-coral-airways-20250526 | 20 / 0 | 40,538 | +8.108 | +0.555 | +0.744 |
| peak-maldives-2025 | bom-mle-himalaya-connect-20251229 | 30 / 0 | 25,964 | +7.789 | +0.489 | -4.262 |

**Realized-to-held-out profit bridge**

| Preset/windows | Realized | Realized at calibrated retail | Held mean at fixed economics | Held mean with shocks |
| --- | ---: | ---: | ---: | ---: |
| small data driven | +4.020 | -0.986 | -20.940 | -22.466 |
| small fixed | +6.625 | +6.607 | -4.801 | -5.206 |
| tiny data driven | -2.395 | -2.688 | -1.385 | -1.556 |
| tiny fixed | -0.719 | -1.642 | -0.754 | -0.878 |

**Decomposition totals**

| Window | Product | Units | Spend lakh | INR/unit | Expected margin/₹ | Sell-through | Lost stocked | Lost eligible | Unsold |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All 24 small windows | Hotel | 29,215 / 31,330 | 2,403.33 / 2,613.39 | 8,226 / 8,341 | 10.49% / 10.48% | 90.32% / 87.74% | 26,653 / 18,526 | 33,814 / 32,710 | 2,829 / 3,840 |
| All 24 small windows | Flight | 2,380 / 2,590 | 366.29 / 377.88 | 15,390 / 14,590 | 11.18% / 11.06% | 94.66% / 95.60% | 1,984 / 1,476 | 3,043 / 2,820 | 127 / 114 |

**Decomposition by small data-driven window**

| Window | Product | Units | Spend lakh | INR/unit | Expected margin/₹ | Sell-through | Lost stocked | Lost eligible | Unsold |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| peak-manali-2025 | Hotel | 1,065 / 1,435 | 74.30 / 100.72 | 6,976 / 7,018 | 7.31% / 6.43% | 100.00% / 98.33% | 1,106 / 760 | 1,501 / 1,155 | 0 / 24 |
| peak-manali-2025 | Flight | 190 / 210 | 21.59 / 24.16 | 11,364 / 11,503 | 9.94% / 9.41% | 97.89% / 98.10% | 122 / 102 | 145 / 125 | 4 / 4 |
| peak-bangkok-2025 | Hotel | 1,055 / 1,070 | 92.37 / 92.59 | 8,755 / 8,653 | 11.34% / 11.78% | 95.83% / 94.86% | 528 / 366 | 528 / 524 | 44 / 55 |
| peak-bangkok-2025 | Flight | 100 / 100 | 32.45 / 32.40 | 32,453 / 32,404 | 13.35% / 13.95% | 90.00% / 100.00% | 66 / 56 | 66 / 56 | 10 / 0 |
| peak-singapore-2025 | Hotel | 850 / 875 | 94.36 / 103.55 | 11,101 / 11,834 | 10.90% / 11.01% | 94.35% / 99.31% | 700 / 462 | 1,156 / 1,089 | 48 / 6 |
| peak-singapore-2025 | Flight | 80 / 60 | 30.62 / 21.39 | 38,276 / 35,651 | 8.86% / 10.81% | 81.25% / 95.00% | 6 / 3 | 43 / 51 | 15 / 3 |
| peak-mumbai-2025 | Hotel | 1,150 / 1,380 | 96.08 / 111.31 | 8,354 / 8,066 | 11.84% / 11.31% | 100.00% / 100.00% | 1,504 / 1,102 | 1,504 / 1,274 | 0 / 0 |
| peak-mumbai-2025 | Flight | 160 / 190 | 11.37 / 13.54 | 7,103 / 7,127 | 16.58% / 15.02% | 100.00% / 100.00% | 131 / 101 | 131 / 101 | 0 / 0 |
| peak-bali-2025 | Hotel | 1,075 / 1,015 | 94.28 / 88.20 | 8,769 / 8,689 | 9.03% / 9.48% | 74.70% / 70.25% | 996 / 539 | 1,188 / 1,278 | 272 / 302 |
| peak-bali-2025 | Flight | 50 / 60 | 30.70 / 36.72 | 61,393 / 61,194 | 12.63% / 12.00% | 94.00% / 90.00% | 35 / 28 | 81 / 74 | 3 / 6 |
| peak-dubai-2025 | Hotel | 1,085 / 980 | 121.50 / 121.32 | 11,198 / 12,379 | 13.23% / 14.87% | 31.52% / 23.57% | 254 / 80 | 415 / 526 | 743 / 749 |
| peak-dubai-2025 | Flight | 10 / 10 | 3.48 / 3.48 | 34,799 / 34,799 | 8.88% / 8.88% | 0.00% / 0.00% | 0 / 0 | 43 / 43 | 10 / 10 |
| peak-goa-2025 | Hotel | 1,695 / 1,595 | 107.48 / 106.17 | 6,341 / 6,656 | 11.24% / 11.67% | 78.05% / 62.38% | 212 / 132 | 1,077 / 1,405 | 372 / 600 |
| peak-goa-2025 | Flight | 200 / 210 | 17.52 / 18.61 | 8,757 / 8,862 | 12.75% / 13.12% | 100.00% / 97.14% | 217 / 68 | 263 / 259 | 0 / 6 |
| peak-jaipur-2025 | Hotel | 1,750 / 1,730 | 111.75 / 109.08 | 6,385 / 6,305 | 11.22% / 12.10% | 91.03% / 86.13% | 1,120 / 679 | 1,492 / 1,595 | 157 / 240 |
| peak-jaipur-2025 | Flight | 130 / 160 | 12.97 / 15.85 | 9,975 / 9,903 | 11.74% / 11.20% | 100.00% / 95.62% | 107 / 84 | 107 / 84 | 0 / 7 |
| peak-kochi-2025 | Hotel | 1,930 / 1,875 | 116.03 / 115.30 | 6,012 / 6,149 | 9.30% / 9.53% | 97.25% / 93.97% | 942 / 960 | 942 / 1,057 | 53 / 113 |
| peak-kochi-2025 | Flight | 140 / 150 | 8.92 / 9.57 | 6,374 / 6,383 | 12.25% / 11.90% | 100.00% / 100.00% | 188 / 178 | 188 / 178 | 0 / 0 |
| peak-maldives-2025 | Hotel | 675 / 730 | 99.65 / 104.80 | 14,763 / 14,356 | 10.39% / 10.94% | 96.44% / 95.62% | 715 / 588 | 1,037 / 990 | 24 / 32 |
| peak-maldives-2025 | Flight | 90 / 70 | 25.30 / 19.96 | 28,106 / 28,513 | 12.07% / 14.19% | 66.67% / 100.00% | 49 / 39 | 84 / 74 | 30 / 0 |
| peak-port_blair-2025 | Hotel | 1,145 / 1,125 | 122.00 / 121.82 | 10,655 / 10,828 | 10.90% / 11.54% | 98.86% / 97.87% | 1,021 / 659 | 2,000 / 2,031 | 13 / 24 |
| peak-port_blair-2025 | Flight | 20 / 20 | 2.98 / 2.98 | 14,889 / 14,889 | 9.51% / 9.51% | 100.00% / 100.00% | 38 / 38 | 218 / 218 | 0 / 0 |
| peak-udaipur-2025 | Hotel | 1,255 / 1,260 | 119.55 / 119.58 | 9,526 / 9,490 | 10.91% / 11.77% | 100.00% / 97.38% | 1,586 / 903 | 2,164 / 2,192 | 0 / 33 |
| peak-udaipur-2025 | Flight | 80 / 80 | 5.31 / 5.31 | 6,643 / 6,643 | 14.22% / 14.22% | 100.00% / 100.00% | 62 / 62 | 117 / 117 | 0 / 0 |
| peak-goa-2026 | Hotel | 1,970 / 1,825 | 108.81 / 106.47 | 5,523 / 5,834 | 7.96% / 8.52% | 80.36% / 70.63% | 971 / 603 | 1,313 / 1,607 | 387 / 536 |
| peak-goa-2026 | Flight | 230 / 270 | 15.79 / 18.50 | 6,863 / 6,852 | 10.51% / 9.91% | 100.00% / 98.52% | 123 / 87 | 123 / 87 | 0 / 4 |
| peak-maldives-2026 | Hotel | 800 / 875 | 102.24 / 113.92 | 12,779 / 13,019 | 10.21% / 10.44% | 91.38% / 85.26% | 574 / 341 | 676 / 661 | 69 / 129 |
| peak-maldives-2026 | Flight | 80 / 40 | 22.70 / 10.92 | 28,376 / 27,304 | 6.55% / 6.59% | 78.75% / 62.50% | 33 / 11 | 97 / 135 | 17 / 15 |
| peak-port_blair-2026 | Hotel | 1,315 / 1,300 | 121.09 / 120.93 | 9,208 / 9,302 | 9.60% / 9.99% | 98.17% / 95.31% | 1,152 / 845 | 1,874 / 1,926 | 24 / 61 |
| peak-port_blair-2026 | Flight | 40 / 40 | 3.83 / 3.83 | 9,567 / 9,567 | 13.34% / 13.34% | 100.00% / 100.00% | 22 / 22 | 153 / 153 | 0 / 0 |
| peak-bali-2026 | Hotel | 990 / 1,015 | 87.60 / 93.84 | 8,848 / 9,245 | 9.89% / 9.87% | 84.55% / 90.44% | 938 / 731 | 1,059 / 978 | 153 / 97 |
| peak-bali-2026 | Flight | 50 / 50 | 31.06 / 31.06 | 62,122 / 62,122 | 13.27% / 13.27% | 100.00% / 100.00% | 29 / 29 | 29 / 29 | 0 / 0 |
| peak-mumbai-2026 | Hotel | 1,550 / 1,510 | 115.67 / 117.24 | 7,462 / 7,764 | 14.18% / 14.37% | 100.00% / 100.00% | 3,107 / 2,532 | 3,176 / 3,216 | 0 / 0 |
| peak-mumbai-2026 | Flight | 130 / 110 | 9.31 / 7.73 | 7,164 / 7,025 | 13.66% / 14.54% | 100.00% / 100.00% | 172 / 151 | 172 / 192 | 0 / 0 |
| peak-singapore-2026 | Hotel | 840 / 860 | 116.80 / 124.86 | 13,904 / 14,518 | 9.28% / 9.29% | 80.48% / 74.53% | 664 / 280 | 898 / 933 | 164 / 219 |
| peak-singapore-2026 | Flight | 20 / 0 | 8.18 / 0.00 | 40,906 / 0 | 5.36% / 0.00% | 100.00% / 0.00% | 18 / 0 | 150 / 170 | 0 / 0 |
| peak-bangkok-2026 | Hotel | 865 / 1,250 | 69.71 / 97.83 | 8,059 / 7,826 | 9.77% / 8.09% | 99.54% / 96.24% | 673 / 331 | 761 / 419 | 4 / 47 |
| peak-bangkok-2026 | Flight | 60 / 80 | 20.28 / 27.03 | 33,791 / 33,782 | 9.14% / 7.76% | 81.67% / 72.50% | 36 / 27 | 37 / 28 | 11 / 22 |
| peak-manali-2026 | Hotel | 1,640 / 1,670 | 105.76 / 105.78 | 6,448 / 6,334 | 9.94% / 10.66% | 84.88% / 76.41% | 1,135 / 742 | 1,486 / 1,602 | 248 / 394 |
| peak-manali-2026 | Flight | 150 / 150 | 19.18 / 19.07 | 12,789 / 12,714 | 9.54% / 9.93% | 82.00% / 82.00% | 143 / 68 | 158 / 158 | 27 / 27 |
| peak-jaipur-2026 | Hotel | 1,490 / 1,935 | 84.47 / 112.10 | 5,669 / 5,793 | 9.13% / 8.05% | 100.00% / 98.45% | 2,527 / 1,835 | 2,527 / 2,112 | 0 / 30 |
| peak-jaipur-2026 | Flight | 90 / 140 | 8.08 / 12.83 | 8,982 / 9,164 | 9.26% / 7.52% | 100.00% / 100.00% | 138 / 129 | 179 / 129 | 0 / 0 |
| peak-dubai-2026 | Hotel | 580 / 975 | 58.03 / 100.78 | 10,004 / 10,336 | 10.32% / 8.25% | 90.69% / 86.26% | 964 / 649 | 964 / 649 | 54 / 134 |
| peak-dubai-2026 | Flight | 30 / 80 | 9.13 / 24.16 | 30,424 / 30,195 | 9.20% / 5.32% | 100.00% / 95.00% | 23 / 48 | 127 / 81 | 0 / 4 |
| peak-kochi-2026 | Hotel | 1,200 / 1,730 | 72.54 / 106.31 | 6,044 / 6,144 | 10.61% / 8.56% | 100.00% / 99.13% | 1,600 / 1,085 | 2,248 / 1,733 | 0 / 15 |
| peak-kochi-2026 | Flight | 150 / 220 | 8.63 / 12.68 | 5,752 / 5,763 | 14.75% / 11.54% | 100.00% / 97.27% | 176 / 112 | 176 / 112 | 0 / 6 |
| peak-udaipur-2026 | Hotel | 1,245 / 1,315 | 111.25 / 118.88 | 8,935 / 9,040 | 11.33% / 11.37% | 100.00% / 100.00% | 1,664 / 1,322 | 1,828 / 1,758 | 0 / 0 |
| peak-udaipur-2026 | Flight | 100 / 90 | 6.91 / 6.10 | 6,912 / 6,781 | 10.54% / 11.54% | 100.00% / 100.00% | 50 / 33 | 156 / 166 | 0 / 0 |

**Small data driven same-yardstick results**

| Window | Planning obj. | Held obj. | Held mean | Report obj. | Report loss CVaR | Realized | Status | Gap | Solve s | Time limit | Fallback |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| peak-manali-2025 | +1.937 | +1.106 | -1.171 | +1.117 | -4.523 | -2.633 | 0 | 0.000% | 0.07 | no | no |
| peak-bangkok-2025 | +1.357 | +0.517 | -0.624 | +0.514 | -2.174 | -2.164 | 0 | 0.015% | 0.49 | no | no |
| peak-singapore-2025 | +1.681 | +1.503 | -0.711 | +1.472 | -4.304 | -5.033 | 0 | 0.045% | 0.59 | no | no |
| peak-mumbai-2025 | +1.258 | +0.445 | -1.361 | +0.594 | -3.812 | -3.904 | 0 | 0.010% | 0.06 | no | no |
| peak-bali-2025 | +1.414 | +0.777 | -0.378 | +0.928 | -2.540 | +3.389 | 0 | 0.406% | 0.68 | no | no |
| peak-dubai-2025 | +2.947 | +1.081 | -1.955 | +1.223 | -6.206 | +4.998 | 0 | 0.021% | 0.63 | no | no |
| peak-goa-2025 | +2.528 | +2.290 | -0.509 | +2.421 | -5.828 | +9.709 | 0 | 0.055% | 0.50 | no | no |
| peak-jaipur-2025 | +1.829 | +0.951 | -0.919 | +1.055 | -3.802 | +3.524 | 0 | 0.105% | 0.10 | no | no |
| peak-kochi-2025 | +0.579 | +0.212 | -0.237 | +0.241 | -0.904 | +1.429 | 0 | 0.003% | 0.32 | no | no |
| peak-maldives-2025 | +1.303 | +0.433 | -0.893 | +0.496 | -2.692 | -7.103 | 0 | 0.400% | 2.25 | no | no |
| peak-port_blair-2025 | +1.919 | +0.662 | -0.759 | +0.851 | -3.112 | +1.977 | 0 | 0.021% | 0.70 | no | no |
| peak-udaipur-2025 | +1.735 | +0.931 | -1.031 | +1.045 | -4.070 | +0.791 | 0 | 0.052% | 0.71 | no | no |
| peak-goa-2026 | +1.550 | +0.763 | -0.583 | +0.821 | -2.694 | +3.391 | 0 | 0.136% | 0.08 | no | no |
| peak-maldives-2026 | +0.901 | +0.544 | -0.696 | +0.666 | -2.676 | +3.412 | 0 | 0.022% | 0.75 | no | no |
| peak-port_blair-2026 | +1.099 | +0.331 | -0.457 | +0.412 | -1.708 | +1.475 | 0 | 0.020% | 0.63 | no | no |
| peak-bali-2026 | +0.713 | +0.107 | -0.596 | +0.083 | -1.335 | -1.881 | 0 | 0.023% | 0.11 | no | no |
| peak-mumbai-2026 | +0.667 | +0.252 | -0.299 | +0.298 | -1.147 | -0.200 | 0 | 0.033% | 0.74 | no | no |
| peak-singapore-2026 | +1.674 | +0.697 | -0.322 | +0.672 | -1.984 | +4.270 | 0 | 0.108% | 0.79 | no | no |
| peak-bangkok-2026 | +3.210 | +2.188 | -1.344 | +2.277 | -7.102 | -0.574 | 0 | 0.001% | 0.30 | no | no |
| peak-manali-2026 | +1.373 | +0.576 | -0.830 | +0.683 | -2.928 | +4.569 | 0 | 0.131% | 0.65 | no | no |
| peak-jaipur-2026 | +1.806 | +0.884 | -1.528 | +1.072 | -5.056 | -3.378 | 0 | 0.002% | 0.47 | no | no |
| peak-dubai-2026 | +4.149 | +2.489 | -2.769 | +2.947 | -10.922 | -3.807 | 0 | 0.014% | 0.50 | no | no |
| peak-kochi-2026 | +2.702 | +1.807 | -1.600 | +2.037 | -7.013 | -6.175 | 0 | 0.031% | 0.09 | no | no |
| peak-udaipur-2026 | +0.822 | +0.300 | -0.894 | +0.373 | -2.469 | -2.064 | 0 | 0.000% | 0.32 | no | no |

**Small data driven ablations by window**

| Window | 256 baseline | Tighter solve | 1,024 draws | Risk aversion 0 | 256 draws, seed 173 | Newsvendor interpolation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| peak-manali-2025 | 13.52 (60.81%), 95.89, 99.68%, 8.57, 0.07 | 13.52 (60.81%), 95.89, 99.68%, 8.57, 0.07 | 13.77 (61.92%), 97.16, 99.69%, 8.65, 0.26 | 15.70 (70.60%), 124.80, 97.99%, 7.51, 0.03 | 12.93 (58.16%), 93.10, 99.67%, 8.57, 0.19 | 14.47 (65.05%), 102.84, 99.70%, 8.59, 0.11 |
| peak-bangkok-2025 | 18.11 (67.86%), 124.82, 95.32%, 16.56, 0.49 | 18.11 (67.86%), 124.82, 95.32%, 16.56, 0.55 | 16.94 (63.47%), 124.82, 94.35%, 16.87, 2.52 | 19.14 (71.72%), 124.97, 94.22%, 15.44, 0.04 | 17.42 (65.31%), 124.90, 94.66%, 16.75, 0.41 | 17.44 (65.37%), 124.79, 94.77%, 16.67, 0.85 |
| peak-singapore-2025 | 13.53 (57.16%), 124.98, 93.23%, 16.22, 0.59 | 13.53 (57.16%), 124.98, 93.23%, 16.22, 0.64 | 15.23 (64.36%), 124.92, 92.82%, 16.32, 2.19 | 17.91 (75.65%), 124.99, 97.66%, 15.19, 0.26 | 16.27 (68.73%), 125.00, 94.05%, 16.36, 0.76 | 15.24 (64.38%), 124.89, 92.21%, 15.93, 0.72 |
| peak-mumbai-2025 | 19.01 (60.98%), 107.45, 100.00%, 15.62, 0.06 | 19.01 (60.98%), 107.45, 100.00%, 15.62, 0.06 | 19.50 (62.54%), 109.15, 100.00%, 15.86, 0.20 | 22.91 (73.51%), 124.85, 100.00%, 15.18, 0.04 | 18.89 (60.60%), 105.53, 100.00%, 15.64, 0.10 | 19.51 (62.58%), 110.41, 100.00%, 15.75, 0.06 |
| peak-bali-2025 | 3.33 (13.57%), 124.97, 75.56%, 14.47, 0.68 | 3.29 (13.44%), 124.96, 76.50%, 14.38, 2.71 | 5.80 (23.66%), 124.96, 78.07%, 14.73, 2.12 | -1.07 (-4.36%), 124.99, 70.53%, 13.49, 0.17 | 6.55 (26.74%), 124.96, 79.37%, 14.69, 0.72 | 2.91 (11.88%), 124.97, 75.85%, 14.36, 0.47 |
| peak-dubai-2025 | -23.91 (-174.73%), 124.98, 31.23%, 19.91, 0.63 | -23.91 (-174.73%), 124.98, 31.23%, 19.91, 0.63 | -25.09 (-183.34%), 124.62, 32.73%, 20.30, 0.34 | -27.87 (-203.68%), 124.95, 24.00%, 19.20, 0.05 | -25.03 (-182.89%), 124.75, 32.91%, 20.06, 0.09 | -24.16 (-176.58%), 124.95, 36.02%, 19.92, 0.33 |
| peak-goa-2025 | 2.84 (15.78%), 125.00, 80.37%, 17.50, 0.50 | 2.52 (13.97%), 124.99, 79.79%, 17.56, 1.24 | 4.70 (26.09%), 124.99, 81.74%, 17.71, 1.50 | -2.38 (-13.23%), 124.85, 74.88%, 15.69, 0.05 | 3.84 (21.28%), 124.99, 80.37%, 17.51, 0.55 | 0.64 (3.57%), 124.82, 76.26%, 17.38, 0.08 |
| peak-jaipur-2025 | 15.75 (63.43%), 124.72, 91.65%, 17.32, 0.10 | 15.88 (63.94%), 124.93, 91.65%, 17.39, 0.68 | 16.73 (67.37%), 124.70, 92.65%, 17.38, 0.32 | 12.23 (49.24%), 124.92, 86.93%, 16.37, 0.13 | 15.75 (63.44%), 124.84, 91.31%, 17.22, 0.14 | 16.44 (66.23%), 124.71, 91.97%, 17.16, 0.10 |
| peak-kochi-2025 | 18.95 (75.99%), 124.96, 97.44%, 14.16, 0.32 | 18.95 (75.99%), 124.96, 97.44%, 14.16, 0.33 | 18.28 (73.30%), 124.98, 96.25%, 14.26, 0.96 | 17.32 (69.46%), 125.00, 94.00%, 13.87, 0.24 | 17.91 (71.84%), 120.91, 96.38%, 14.13, 0.63 | 18.36 (73.63%), 124.95, 96.75%, 14.14, 0.26 |
| peak-maldives-2025 | 12.89 (42.90%), 124.95, 92.94%, 16.32, 2.25 | 12.70 (42.27%), 124.95, 91.79%, 16.25, 3.63 | 15.80 (52.60%), 124.94, 95.56%, 16.54, 4.61 | 19.18 (63.85%), 124.93, 94.41%, 15.71, 0.21 | 13.95 (46.44%), 124.86, 91.74%, 16.25, 0.81 | 9.71 (32.32%), 124.96, 87.68%, 16.07, 0.28 |
| peak-port_blair-2025 | 21.60 (75.73%), 124.98, 98.88%, 17.03, 0.70 | 21.60 (75.73%), 124.98, 98.88%, 17.03, 0.54 | 21.35 (74.86%), 124.99, 98.45%, 17.26, 2.93 | 19.42 (68.10%), 125.00, 97.92%, 16.07, 0.21 | 17.64 (61.85%), 124.98, 95.29%, 16.98, 0.86 | 20.55 (72.05%), 124.98, 97.92%, 17.07, 0.54 |
| peak-udaipur-2025 | 22.66 (79.99%), 124.87, 100.00%, 16.42, 0.71 | 22.67 (80.03%), 124.97, 100.00%, 16.46, 1.18 | 22.73 (80.25%), 124.97, 100.00%, 16.71, 2.29 | 21.51 (75.94%), 124.15, 96.79%, 15.05, 0.07 | 22.47 (79.32%), 124.98, 100.00%, 16.54, 0.74 | 22.30 (78.73%), 124.97, 100.00%, 16.31, 0.47 |
| peak-goa-2026 | 5.07 (24.98%), 124.60, 82.41%, 11.32, 0.08 | 5.33 (26.23%), 124.98, 82.68%, 11.29, 0.26 | 6.07 (29.89%), 124.36, 84.70%, 11.50, 0.32 | 1.68 (8.28%), 124.98, 74.22%, 10.56, 0.07 | 3.92 (19.31%), 124.99, 81.63%, 11.30, 0.49 | 2.93 (14.42%), 124.32, 80.19%, 11.23, 0.10 |
| peak-maldives-2026 | 10.63 (42.19%), 124.94, 90.23%, 13.28, 0.75 | 10.63 (42.19%), 124.94, 90.23%, 13.28, 0.79 | 9.32 (37.00%), 124.94, 87.24%, 13.36, 1.94 | 6.51 (25.85%), 124.99, 83.22%, 12.34, 0.16 | 11.78 (46.74%), 124.93, 90.34%, 13.22, 0.65 | 10.47 (41.55%), 124.96, 89.66%, 13.22, 0.60 |
| peak-port_blair-2026 | 19.60 (73.92%), 124.92, 98.23%, 14.80, 0.63 | 19.60 (73.92%), 124.92, 98.23%, 14.80, 0.77 | 18.74 (70.69%), 124.99, 96.76%, 14.99, 1.88 | 17.64 (66.53%), 124.91, 94.57%, 14.27, 0.06 | 18.59 (70.13%), 124.99, 98.07%, 14.83, 0.75 | 19.43 (73.28%), 124.98, 97.86%, 14.57, 0.73 |
| peak-bali-2026 | 8.77 (42.33%), 118.66, 85.29%, 14.45, 0.11 | 8.77 (42.33%), 118.66, 85.29%, 14.45, 0.10 | 8.67 (41.82%), 120.24, 86.38%, 14.54, 0.36 | 11.48 (55.40%), 124.59, 90.05%, 13.57, 0.08 | 8.02 (38.69%), 116.62, 85.49%, 14.34, 0.11 | 8.42 (40.60%), 123.13, 84.66%, 14.45, 0.10 |
| peak-mumbai-2026 | 25.65 (72.34%), 124.99, 100.00%, 22.59, 0.74 | 25.65 (72.34%), 124.99, 100.00%, 22.59, 0.77 | 25.45 (71.77%), 124.95, 100.00%, 22.71, 2.48 | 25.88 (72.99%), 124.98, 100.00%, 22.13, 0.25 | 24.76 (69.83%), 124.84, 100.00%, 22.47, 0.82 | 25.57 (72.12%), 124.99, 100.00%, 22.65, 0.77 |
| peak-singapore-2026 | 4.32 (20.16%), 124.98, 80.93%, 13.16, 0.79 | 4.58 (21.42%), 124.85, 81.04%, 13.17, 2.47 | 4.59 (21.47%), 125.00, 81.86%, 13.38, 2.38 | 3.89 (18.19%), 124.99, 79.66%, 12.77, 0.29 | 7.48 (34.94%), 124.96, 85.18%, 13.31, 0.69 | 2.18 (10.19%), 124.98, 77.18%, 12.90, 0.56 |
| peak-bangkok-2026 | 10.45 (51.74%), 89.99, 98.38%, 9.84, 0.30 | 10.45 (51.74%), 89.99, 98.38%, 9.84, 0.31 | 10.31 (51.06%), 91.05, 98.12%, 10.02, 0.85 | 10.37 (51.36%), 123.81, 94.39%, 7.58, 0.04 | 9.73 (48.18%), 85.46, 98.20%, 9.89, 0.16 | 11.05 (54.70%), 95.21, 98.30%, 9.89, 0.26 |
| peak-manali-2026 | 7.26 (29.10%), 124.94, 84.64%, 15.12, 0.65 | 7.60 (30.50%), 124.94, 85.39%, 15.10, 1.40 | 5.39 (21.62%), 125.00, 82.29%, 15.47, 2.09 | 2.08 (8.32%), 124.85, 75.78%, 14.42, 0.06 | 2.61 (10.47%), 125.00, 79.26%, 15.37, 0.79 | 6.04 (24.22%), 124.96, 82.82%, 15.21, 0.64 |
| peak-jaipur-2026 | 14.99 (53.84%), 92.55, 100.00%, 9.56, 0.47 | 14.99 (53.84%), 92.55, 100.00%, 9.56, 0.47 | 15.63 (56.14%), 96.92, 100.00%, 9.64, 0.89 | 18.37 (65.98%), 124.93, 98.55%, 8.68, 0.06 | 14.12 (50.73%), 86.01, 100.00%, 9.34, 0.76 | 15.70 (56.38%), 97.93, 100.00%, 9.56, 0.25 |
| peak-dubai-2026 | 8.15 (28.99%), 67.16, 91.15%, 7.03, 0.50 | 8.15 (28.99%), 67.16, 91.15%, 7.03, 0.50 | 8.86 (31.51%), 70.38, 91.50%, 7.24, 0.76 | 11.86 (42.18%), 124.93, 86.79%, 4.47, 0.08 | 8.46 (30.10%), 65.67, 91.48%, 7.08, 0.33 | 8.78 (31.22%), 70.02, 91.56%, 7.15, 0.36 |
| peak-kochi-2026 | 14.17 (57.54%), 81.17, 100.00%, 10.05, 0.09 | 14.17 (57.54%), 81.17, 100.00%, 10.05, 0.09 | 14.49 (58.83%), 82.93, 100.00%, 10.19, 0.28 | 20.56 (83.48%), 120.06, 99.18%, 8.00, 0.05 | 13.79 (56.00%), 78.86, 100.00%, 10.07, 0.11 | 14.81 (60.11%), 85.34, 100.00%, 10.07, 0.12 |
| peak-udaipur-2026 | 24.20 (75.05%), 118.16, 100.00%, 16.15, 0.32 | 24.20 (75.05%), 118.16, 100.00%, 16.15, 0.32 | 24.85 (77.08%), 120.79, 100.00%, 16.26, 0.98 | 26.26 (81.45%), 124.99, 100.00%, 15.85, 0.07 | 24.06 (74.61%), 117.50, 100.00%, 16.01, 0.36 | 25.21 (78.19%), 123.54, 100.00%, 16.14, 0.33 |

**Small fixed same-yardstick results**

| Window | Planning obj. | Held obj. | Held mean | Report obj. | Report loss CVaR | Realized | Status | Gap | Solve s | Time limit | Fallback |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| summer_2025 | +2.917 | -0.073 | -1.768 | +0.232 | -3.827 | +0.790 | 0 | 0.009% | 7.64 | no | no |
| diwali_2025 | +1.267 | +0.335 | -0.957 | +0.385 | -2.608 | +5.134 | 0 | 0.092% | 6.50 | no | no |
| christmas_2025 | +2.132 | -0.587 | -1.179 | -0.570 | -1.183 | +0.091 | 0 | 0.097% | 5.38 | no | no |
| summer_2026 | +2.395 | -0.097 | -1.301 | -0.095 | -2.395 | +0.609 | 0 | 0.450% | 7.83 | no | no |

**Small fixed ablations by window**

| Window | 256 baseline | Tighter solve | 1,024 draws | Risk aversion 0 | 256 draws, seed 173 | Newsvendor interpolation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| summer_2025 | 80.41 (63.77%), 499.99, 98.15%, 111.19, 7.64 | 80.41 (63.77%), 499.99, 98.15%, 111.19, 6.99 | 81.44 (64.59%), 499.95, 98.15%, 111.93, 75.55 | 80.75 (64.04%), 500.00, 97.82%, 111.22, 2.35 | 80.65 (63.97%), 499.91, 98.07%, 111.32, 8.55 | 80.43 (63.79%), 499.88, 97.89%, 111.34, 16.18 |
| diwali_2025 | 82.47 (67.93%), 499.89, 97.65%, 96.94, 6.50 | 82.46 (67.93%), 499.97, 97.61%, 96.95, 11.68 | 81.49 (67.13%), 499.99, 97.37%, 97.37, 17.93 | 78.28 (64.48%), 500.00, 96.52%, 96.20, 1.10 | 81.81 (67.39%), 499.96, 97.43%, 96.53, 5.75 | 82.86 (68.26%), 499.90, 97.54%, 96.75, 5.28 |
| christmas_2025 | 41.35 (35.00%), 499.96, 80.63%, 99.06, 5.38 | 42.48 (35.95%), 499.96, 81.16%, 99.27, 8.87 | 44.96 (38.05%), 500.00, 81.85%, 100.25, 11.57 | 35.20 (29.79%), 499.95, 78.04%, 99.05, 1.91 | 41.38 (35.02%), 499.91, 80.64%, 99.39, 4.44 | 34.72 (29.38%), 499.88, 78.47%, 99.40, 3.83 |
| summer_2026 | 90.15 (64.84%), 499.99, 99.07%, 117.62, 7.83 | 90.19 (64.87%), 499.98, 99.07%, 117.92, 11.25 | 91.20 (65.59%), 499.99, 99.24%, 118.75, 22.53 | 87.77 (63.13%), 500.00, 97.82%, 116.96, 2.08 | 96.19 (69.18%), 499.94, 99.68%, 117.90, 10.01 | 90.82 (65.32%), 499.65, 98.91%, 117.97, 6.07 |

**Tiny data driven same-yardstick results**

| Window | Planning obj. | Held obj. | Held mean | Report obj. | Report loss CVaR | Realized | Status | Gap | Solve s | Time limit | Fallback |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| peak-dubai-2026 | +0.751 | +0.252 | -0.267 | +0.301 | -1.113 | +0.320 | 0 | 0.376% | 0.08 | no | no |
| peak-bangkok-2026 | +1.291 | +1.182 | -0.220 | +1.174 | -2.738 | +0.521 | 0 | 0.001% | 0.06 | no | no |
| peak-manali-2026 | +0.750 | +0.523 | -0.341 | +0.589 | -1.811 | -0.661 | 0 | 0.014% | 0.05 | no | no |
| peak-goa-2026 | +0.510 | +0.402 | -0.314 | +0.462 | -1.486 | -1.527 | 0 | 0.019% | 0.04 | no | no |
| peak-jaipur-2026 | +0.886 | +0.855 | -0.413 | +0.951 | -2.642 | -1.047 | 0 | 0.373% | 0.03 | no | no |

**Tiny data driven ablations by window**

| Window | 256 baseline | Tighter solve | 1,024 draws | Risk aversion 0 | 256 draws, seed 173 | Newsvendor interpolation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| peak-dubai-2026 | 3.70 (66.93%), 30.95, 92.00%, 0.95, 0.08 | 3.70 (66.93%), 30.95, 92.00%, 0.95, 0.16 | 2.88 (52.20%), 28.26, 92.00%, 0.94, 0.53 | 3.57 (64.58%), 40.92, 90.00%, 0.67, 0.02 | 3.11 (56.40%), 27.56, 95.74%, 0.95, 0.37 | 3.50 (63.39%), 34.63, 89.29%, 0.99, 0.06 |
| peak-bangkok-2026 | -0.95 (-39.41%), 11.81, 72.83%, 1.58, 0.06 | -0.95 (-39.41%), 11.81, 72.83%, 1.58, 0.09 | -0.80 (-33.13%), 11.33, 73.73%, 1.57, 0.23 | -1.17 (-48.81%), 19.41, 66.06%, 0.84, 0.03 | -0.91 (-37.87%), 11.34, 73.20%, 1.55, 0.11 | -0.84 (-34.98%), 11.81, 74.72%, 1.57, 0.11 |
| peak-manali-2026 | 2.66 (61.49%), 17.16, 100.00%, 2.70, 0.05 | 2.66 (61.49%), 17.16, 100.00%, 2.70, 0.05 | 2.74 (63.38%), 17.68, 100.00%, 2.70, 0.08 | 3.53 (81.48%), 24.34, 98.29%, 2.09, 0.02 | 2.67 (61.67%), 17.35, 100.00%, 2.69, 0.04 | 2.71 (62.61%), 17.51, 100.00%, 2.70, 0.04 |
| peak-goa-2026 | 4.03 (40.24%), 18.76, 100.00%, 2.47, 0.04 | 4.03 (40.24%), 18.76, 100.00%, 2.47, 0.04 | 4.13 (41.21%), 19.32, 100.00%, 2.50, 0.11 | 5.77 (57.56%), 26.17, 100.00%, 1.96, 0.03 | 3.76 (37.55%), 17.37, 100.00%, 2.47, 0.04 | 4.15 (41.45%), 19.65, 100.00%, 2.49, 0.03 |
| peak-jaipur-2026 | 2.05 (30.92%), 13.07, 100.00%, 1.89, 0.03 | 2.11 (31.96%), 13.47, 100.00%, 1.90, 0.06 | 2.07 (31.28%), 13.29, 100.00%, 1.90, 0.08 | 3.21 (48.47%), 22.31, 98.31%, 0.86, 0.03 | 1.98 (29.95%), 12.77, 100.00%, 1.90, 0.09 | 2.18 (33.00%), 13.86, 100.00%, 1.89, 0.04 |

**Tiny fixed same-yardstick results**

| Window | Planning obj. | Held obj. | Held mean | Report obj. | Report loss CVaR | Realized | Status | Gap | Solve s | Time limit | Fallback |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| summer_2026 | +1.668 | +0.990 | -0.878 | +1.029 | -3.721 | -0.719 | 0 | 0.015% | 0.92 | no | no |

**Tiny fixed ablations by window**

| Window | 256 baseline | Tighter solve | 1,024 draws | Risk aversion 0 | 256 draws, seed 173 | Newsvendor interpolation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| summer_2026 | 20.12 (55.14%), 159.10, 96.53%, 17.00, 0.92 | 20.12 (55.14%), 159.10, 96.53%, 17.00, 1.00 | 19.92 (54.59%), 156.88, 96.81%, 17.11, 2.24 | 20.37 (55.82%), 201.14, 93.79%, 15.95, 0.22 | 19.86 (54.43%), 155.92, 96.87%, 17.01, 0.72 | 20.16 (55.27%), 161.29, 96.43%, 17.00, 1.25 |

Machine-readable results, including both portfolios' absolute scores and solver
diagnostics, are in
[`artifacts/reports/optivoyage-vs-newsvendor.json`](../../artifacts/reports/optivoyage-vs-newsvendor.json).

#### Realistic hotel pace after sale-price calibration

The replay used a ₹5 Cr budget per window, seed 7, risk aversion 0.5 and
enabled sale-price calibration. The engine source snapshot was taken at
`46349e9`. The backtest does not call the live pricing code, so concurrent
edits to that code did not affect these results.

A uses gamma hotel timing and the standard 20–2-week offer schedule. B
uses empirical hotel timing with the same schedule. C uses empirical
timing and opens hotel offers at 26, 24, 22, 20, …, 2 weeks. The number
in each run label is the decision lead before the first stay Monday.

**Small preset.** Each strategy cell shows the share of realized oracle
profit on 24 data-driven / four fixed windows. WAPE and P10–P90 coverage
pool six rolling origins at the tested lead. A8 reproduced the published
calibrated results, including OptiVoyage's 48.25% / 58.33% shares.

| Run | Last year | Proportional | Newsvendor | OptiVoyage | Oracle | WAPE | P10–P90 coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A8 | 57.72% / 40.15% | 57.64% / 35.55% | 47.59% / 57.02% | 48.25% / 58.33% | 100.00% / 100.00% | 10.19% | 83.05% |
| A12 | 61.67% / 40.46% | 61.78% / 37.44% | 74.13% / 63.18% | 70.78% / 66.87% | 100.00% / 100.00% | 13.81% | 79.08% |
| A16 | 60.42% / 43.14% | 61.47% / 42.21% | 75.50% / 67.57% | 72.14% / 67.88% | 100.00% / 100.00% | 16.39% | 77.98% |
| B8 | −2.72% / 23.75% | −1.16% / 26.94% | −3.52% / 29.41% | 7.99% / 30.54% | 100.00% / 100.00% | 5.58% | 82.88% |
| B12 | 26.30% / 37.02% | 27.31% / 34.90% | 31.64% / 51.31% | 32.59% / 49.77% | 100.00% / 100.00% | 6.33% | 81.02% |
| B16 | 41.84% / 37.49% | 43.41% / 40.88% | 47.24% / 53.15% | 43.79% / 55.55% | 100.00% / 100.00% | 7.03% | 80.14% |
| B20 | — / — | — / — | — / — | — / — | — / — | 7.69% | 79.79% |
| C20 | 53.50% / 48.83% | 54.97% / 52.68% | 53.45% / 63.75% | 44.15% / 63.01% | 100.00% / 100.00% | 7.77% | 79.63% |
| C26 | — / — | — / — | — / — | — / — | — / — | 9.17% | 80.46% |

B20 and C26 had no eligible offers because each decision fell on its
offer-opening week and the backtest uses offers strictly before the
decision. Every strategy earned zero profit, so oracle shares are undefined.

On the current twin, deciding 12–16 weeks ahead raised the oracle share
of every non-oracle strategy on both small window sets. On data-driven
windows, OptiVoyage rose from 48.25% to 70.78–72.14% and newsvendor gained
slightly more, rising from 47.59% to 74.13–75.50%. Forecast WAPE rose
from 10.19% to 13.81–16.39%.

On small data-driven windows, calibration raised B16's OptiVoyage share
from 22.72% to 43.79%. C20 led the empirical settings at 44.15%.

**Decision rule for C20.** The checks use data-driven windows. Each
preset's share threshold is its calibrated A8 share minus three points.
The history gap subtracts the profit of the stronger history strategy
from OptiVoyage's profit. A20 is the same-lead comparison and has a zero
history gap on both presets because the standard offer schedule supplies
no eligible offers at that lead.

| Check | Small measured | Small required | Small result | Tiny measured | Tiny required | Tiny result |
| --- | ---: | ---: | --- | ---: | ---: | --- |
| Share of oracle | 44.15% | ≥ 45.25% | Fail | 29.86% | ≥ 36.77% | Fail |
| Profit gap to best history (₹ lakh) | −59.60 | ≥ 0.00 | Fail | +44.45 | ≥ 0.00 | Pass |
| Oracle-share gap to newsvendor | −9.30 pp | ≥ −3.00 pp | Fail | −22.31 pp | ≥ −3.00 pp | Fail |
| Forecast WAPE | 7.77% | < 15.00% | Pass | 13.53% | < 15.00% | Pass |

Keep gamma hotel timing and the eight-week decision as defaults.

Per-window results are in
[`artifacts/reports/hotel-pace-recheck.json`](../../artifacts/reports/hotel-pace-recheck.json).

#### Remaining-demand pickup at longer decision leads

Six rolling decisions on each preset measured net bookings arriving from
the decision Monday onward, with cancellations subtracted and the result
floored at zero by product and stay week. Forecasts used events strictly
before each decision. Additive pickup used mean historical net arrivals
at the same lead. Multiplicative pickup scaled net bookings on hand by
the ratio of historical mean net arrivals to mean bookings on hand.

The blend selected an additive weight from 0 to 1 in steps of 0.1 by
minimizing absolute error on earlier point-in-time forecasts, separately
for hotels and flights. It pooled 12-, 14- and 16-week forecasts for
weight selection and used later completed history to fit interval
widths. The blend lowered WAPE at 12 and 14 weeks on both presets.
Small WAPE at 16 weeks rose from 27.46% to 29.77% in the diagnostic,
so the candidate applies only when both the decision lead and the
individual stay lead are from 12 to 15 weeks.

| Preset | 12-week WAPE, current / candidate | 12-week P10–P90 coverage, current / candidate | A12 OptiVoyage oracle share, data-driven | A12 OptiVoyage oracle share, fixed |
| --- | ---: | ---: | ---: | ---: |
| Small | 30.17% / 25.23% | 93.47% / 80.28% | 70.78% → 74.30% | 66.87% → 65.96% |
| Tiny | 27.09% / 25.70% | 84.44% / 73.33% | 37.31% → 45.90% | 48.27% → 55.39% |

The tiny A8 strategy reports for five data-driven windows and one fixed
window were byte-identical with the blend enabled and disabled. Both
serialized to SHA-256
`7a2c427ab6d05c6e36223bd8743370b3b960b7afdd514352824419473907666f`.

**Decision.** Leave the blend off by default. The small fixed A12 share
fell by 0.91 percentage points, exceeding the allowed 0.50-point loss.
The strategy backtest exposes the experiment through `--long-lead-pickup`.
Per-kind forecast metrics and per-window strategy results are in
[`artifacts/reports/long-lead-pickup.json`](../../artifacts/reports/long-lead-pickup.json).

On 28 November 2026, the published backtest decision moved to 12 weeks before the first travel Monday.

#### Flight-fare realism

The local files support descriptive comparisons for domestic flight fares.
They supply no comparable Indian quote target for dispersion, the distance
slope or seasonality, so the existing flight-fare parameters stay in place.

**Dispersion.** The DB1B market-quarter Parquet retains a carrier count.
The raw CSVs retain ticketing and operating carrier codes and the number
of market coupons, so they can isolate a carrier and one-coupon nonstop
markets. Paid fares still mix fare classes and booking leads, fields absent
from these archives. Twin dispersion measures repeated quotes for a product.

**Distance.** The shared distance range is the descriptive comparison for
the twin route mix. Small spans 396–1,525 km across 14 products and overlaps
4,371 DB1B markets. The full-support DB1B slope is 0.289 and the shared-range
slope is 0.051. Restricting the range does not align route weights, fare mix
or markets. Tiny has three domestic products, at 410–920 km.

**Seasonality.** DB1B pools US transaction fares over quarters. Indian
festival effects need an Indian fare series. The local DGCA workbooks and
monthly PDFs provide route traffic and aggregate capacity and utilization
data. DGCA passenger seasonality provides evidence about demand.

Each pair below is twin / DB1B. Small uses 2024 Q3 through 2025 Q2 and tiny
uses the two overlapping quarters, 2025 Q1–Q2. Tiny’s four-quarter twin-only
swing in 2025 was 38.41%.

| Preset | Median P90/P10 | Shared-range log-log slope | Pooled fare swing |
| --- | ---: | ---: | ---: |
| Small | 1.27× / 3.21× | 0.461 / 0.051 | 36.18% / 8.87% |
| Tiny | 1.23× / 3.19× | 0.374 / 0.039 | 7.22% / 4.96% |

Seed 7 generated both datasets in temporary roots. The strategy replay uses
a ₹5 Cr budget, risk aversion 0.5 and the published 12-week decision.
Forecast WAPE and coverage come from the Fourier calibration replay using
the default feature leads of 4, 8 and 12 weeks. The exact 12-week metrics
use those rows only. The existing small calibration test passed all bands.

| Preset | Wait share | Ceiling share | Expected ROI | Last-minute premium | Pooled WAPE | Pooled coverage | 12-week WAPE | 12-week coverage | Generate and write |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Small | 14.11% | 45.01% | 18.75% | 5.13% | 10.36% | 77.97% | 12.92% | 76.09% | 2.14 s |
| Tiny | 15.88% | 30.59% | 7.74% | 3.51% | 14.61% | 78.03% | 17.39% | 76.56% | 1.08 s |

On small, OptiVoyage earned 70.78% of oracle on data-driven windows and
66.87% on fixed windows. Tiny reached 37.31% and 48.27%. Two independent
tiny runs produced byte-identical datasets with the same manifest clock.
The regenerated tiny fixed CLI report matched the prior 12-week output
byte for byte. The data-driven replay matched every prior A12 strategy row.

**Decision.** Keep the existing flight-fare parameters. All three observed
differences lack a comparable target, so there is no candidate to score
against the adoption thresholds. The per-strategy results, source fields,
decision checks and byte proofs are in
[`artifacts/reports/flight-fare-realism.json`](../../artifacts/reports/flight-fare-realism.json).
