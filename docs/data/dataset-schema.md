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
| Seasonal strategy backtest | Full prior year: every travel week minus 52 weeks must be >=history_start; also >=26 weeks before the decision, decision <=as_of, travel end <=horizon_end |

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
