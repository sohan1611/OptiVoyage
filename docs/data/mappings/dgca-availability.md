# India domestic air traffic: source availability

Checked **2026-11-26**. Acquisition is blocked by the approved source-host
boundary. No passenger observations have been downloaded or imported.

## Official catalogue

The [DGCA portal](https://www.dgca.gov.in/digigov-portal/) provides the following
navigation under Data & Reports → Aviation Data and Statistics → Air Transport
→ Domestic Air Transport:

| Page | Portal `page` value | Observed listing |
| --- | --- | --- |
| Air Traffic | `4264/4206/sericename` | Monthly report PDFs; latest listed month September 2026 |
| Monthly Statistics | `259/4184/servicename` | Year index, including every year 2019–2026 |
| Operator, 2019 | `monthlyStatistics/259/9521/html` | Operator tables and Total Domestic, PDF/XLSX; link to domestic city pairs |
| City pairs, 2019 | `monthlyStatistics/259/4183/html` | January–December, PDF/XLSX |
| Operator, 2026 | `monthlyStatistics/259/9644/html` | Operator tables and Total Domestic, PDF/XLSX; link to domestic city pairs |
| City pairs, 2026 | `yearly/259/9645/html` | January–October, PDF/XLSX |

These are **catalogue listings**, not verified report contents or continuous
dataset coverage. Intermediate-year city-pair pages were not inspected. The
2026 city-pair HTML also contains commented-out November/December rows; these
are not counted as available. Publication dates and historical revision
availability have not been established.

Direct portal GETs return the homepage shell. The public JavaScript
`assets/DGCA/script/common.js?v=1.8`, function `mainAjaxCall`, describes a POST
to `scan?` that returns JSON with `contentText`, either directly or within
`ruleBookContentDtlsList`. This metadata request works without browser
interaction. The exact POST bodies and raw JSON responses are retained in
`artifacts/public-data/raw/dgca/SOURCES.md` and the adjacent evidence files.

## Download boundary

The portal's `inventoryConstantPath` is
`https://public-prd-dgca.s3.ap-south-1.amazonaws.com/`. Its published
`internal-link.js`, function `showPdf`, constructs asset URLs by prepending
that value and removing `jsp/dgca/` from the catalogue path. This identifies
the portal's configured asset host; ownership and file contents were not
independently verified. The S3 hostname is outside the approved
`dgca.gov.in` source host, so it was not requested.

Representative file paths requested directly under
`https://www.dgca.gov.in/digigov-portal/` all returned HTTP 404:

- `jsp/dgca/InventoryList/dataReports/aviationDataStatistics/airTransport/domestic/airTraffic/traffic Data Sep 26.pdf`
- `jsp/dgca/InventoryList/dataReports/aviationDataStatistics/airTransport/domestic/monthly/totaldom19.xlsx`
- `jsp/dgca/InventoryList/dataReports/aviationDataStatistics/airTransport/domestic/monthly/DOM CITYPAIR DATA, OCTOBER 2026.xlsx`

The September PDF path under the website root also returned 404. This is a
source-host mismatch, not an inability to retrieve the catalogue JSON. An
approved report-serving URL or explicit authorization for the portal's
configured asset hostname is needed before proceeding. No mirrors were used.

## Provenance and terms

Seven public catalogue/script responses were retained: **88,039 bytes** in
total. Every response has its URL, method, POST body where relevant, retrieval
date, SHA-256 and byte length in `artifacts/public-data/raw/dgca/SOURCES.md`.
The adjacent `availability.json` records the three direct-path 404 checks.
These small metadata responses are separate from traffic-data downloads:
**0 traffic files, 0 traffic bytes**, within the 150 MB cap.

Source attribution: Directorate General of Civil Aviation, Government of
India. The [DGCA website copyright policy](https://www.dgca.gov.in/digigov-portal/jsp/dgca/footerLink/WebsitePolicy.jsp)
permits reproduction with source acknowledgement, accurate representation
and restrictions on misleading/derogatory use; third-party copyrighted
material is excluded. A separate Government Open Data License grant was not
verified. Do not assume that licence from government provenance alone.

## Evaluation status

| Model / feature configuration | WAPE, horizons 1/2/3 months | P10–P90 coverage |
| --- | --- | --- |
| LightGBM, without India festivals | Not measured | Not measured |
| LightGBM, with India festivals | Not measured | Not measured |
| Seasonal naive | Not measured | Not measured |
| Moving average | Not measured | Not measured |

No tidy adapter, unit mapping, total reconciliation, gap report or manual
data fixes were produced because raw table layouts and values remain
unverified. No parser dependency was added. The festival calendar remains
unchanged; there is no evidence here to retain or reject it for India flights.

COVID 2020–2021 handling is undecided pending actual monthly observations.
An eventual comparison must explicitly define the shock treatment and use
identical rolling origins and horizons across models. Report release dates
and revisions must constrain training availability; the latest revised
historical tables alone cannot establish a strictly point-in-time evaluation.

Market Twin monthly-index correlation, mean absolute deviation and a numbered
parameter proposal are **not measured**. Twin parameters were not changed.
The optional partially synthetic import and backtest were not run. City-pair
listings exist, but their presence does not supply verified passenger data.
