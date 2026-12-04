# Deploy the API and console

The API runs as a Docker web service on Render; the Vite console runs on Vercel.
The same `render.yaml` also includes a Render static-site alternative for the console.
You need access to the private GitHub repository and permission to authorize the hosting
providers' GitHub apps. No credentials belong in Git or in the browser build variables.

## Resource choice and measurements

The blueprint uses **Render Free (512 MB, 0.1 CPU), preset `tiny`, profile `free`**.
Omitting `OPTIVOYAGE_PROFILE` selects the normal profile. The free image bakes its
planning inputs and a backtest at the default 12-week decision lead. Fast/exact
planning uses the original engine algorithms and lossless float64 inputs. Tests compare quantities,
economics and risk reports exactly, excluding IDs, timestamps and computation durations.

The resource measurements below use datasets generated before
[domestic flight seasonality calibration](data/public-datasets.md#domestic-flight-seasonality-calibration-2026-11-26).
Rebuild baked images to pick up the calibrated preset and its new configuration hash.

### Container baseline — 2026-11-25

Docker 29.6, `--memory 2g --cpus 1`, baked artifacts, LightGBM, one job worker.
These measurements precede the free-profile changes.

| Preset | Phase | Wall s | Peak RSS MiB |
| --- | --- | ---: | ---: |
| tiny | Startup | 5.63 | 485.7 |
| tiny | Fast plan | 0.05 | 477.5 |
| tiny | Exact plan | 0.93 | 646.0 |
| tiny | Risk, 10,000 scenarios | 0.16 | 686.7 |
| tiny | Backtest, defaults | 14.52 | 663.1 |
| small | Startup | 17.37 | 1047.4 |
| small | Fast plan | 0.19 | 839.5 |
| small | Exact plan | 2.38 | 1170.0 |
| small | Risk, 10,000 scenarios | 0.22 | 1098.8 |
| small | Backtest, defaults | 409.39 | 1504.5 |

Baseline image builds: tiny **110 s / 1.51 GB**, small **119 s / 1.57 GB**.
The baseline tiny workload cannot fit a 512 MB instance: startup is about 486 MiB
and workloads peak around 687 MiB. Free and `0.5c-512mb` require the free profile.

### First free-image Linux check — 2026-11-25

Docker 29.6, `--memory 512m --cpus 0.1`, tiny baked inputs, free profile,
one worker and one queued job. This image preceded scenario-buffer reuse:

| Phase | Wall s | Peak RSS MiB |
| --- | ---: | ---: |
| Startup | 44.60 | 283.2 |
| Fast plan | 5.00 | 288.7 |
| Exact plan | 20.49 | 486.7 |

The old harness stopped at the exact-plan ceiling, so risk/backtest did not run.
The earlier Windows exact result of 400.9 MiB did not predict Linux capacity safely.
The following Linux check confirmed the buffer changes under the free instance limits.

### Linux confirmation after scenario-buffer reuse — 2026-11-25

Docker, `--memory 512m --cpus 0.1`, tiny baked inputs, free profile, one worker and one
queued job. The complete run finished without an OOM kill:

| Phase | Wall s | Peak RSS MiB |
| --- | ---: | ---: |
| Startup | 42.40 | 279.2 |
| Fast plan | 1.70 | 284.9 |
| Exact plan | 23.91 | 408.7 |
| Risk, 10,000 scenarios | 4.79 | 363.5 |
| Baked backtest + refused job | 0.20 | 331.5 |

Accepted with about **103 MiB headroom** below 512 MiB. Compute admission serializes
heavy work. The container harness uses the original **430 MiB ceiling for every phase**,
prints all phases before reporting violations, and exits nonzero if any phase exceeds it.
This confirmation precedes the additional baked explanations/frontier described below;
repeat the container check after rebuilding that image.

### After scenario-buffer reuse: in-process comparison — 2026-11-25

Windows 11, signed Python 3.14.6, psutil 7.2.2, tiny artifacts, LightGBM,
one job worker, `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`. Each profile used a
fresh process; phases ran sequentially with warmed caches retained. Process RSS was
sampled every 5 ms. Startup includes imports and lifespan readiness; training/baking
is excluded. The normal column uses the current code, including lazy imports.

| Phase | Normal wall s | Normal RSS MiB | Free wall s | Free RSS MiB |
| --- | ---: | ---: | ---: | ---: |
| Startup | 8.68 | 366.0 | 4.69 | 241.2 |
| Fast plan | 0.09 | 347.8 | 0.13 | 243.8 |
| Exact plan | 0.71 | 429.1 | 1.67 | 336.0 |
| Risk, 10,000 scenarios | 0.12 | 405.4 | 0.23 | 298.9 |
| Backtest | 13.79 | 426.4 | 0.01 | 264.2 |

The free backtest phase reads the baked report and verifies a fresh job returns 503;
it does not recompute the normal backtest. All five free host peaks were below 430 MiB.
These are Windows host measurements, not Linux cgroup measurements or predictions of
0.1-CPU latency. The Linux confirmation above is the capacity evidence. The container
must finish without an OOM kill and stay below 430 MiB in each phase.

Sequential import-time RSS deltas before optimization: LightGBM and dependencies
**79.2 MiB**, pandas **59.8 MiB**, SHAP **46.6 MiB**, remaining API imports **31.6 MiB**,
SQLAlchemy **13.6 MiB**, NumPy
**11.8 MiB**, DuckDB **9.6 MiB**, pandera **8.5 MiB**, FastAPI **6.6 MiB**. These are
order-dependent marginal working-set changes, not disjoint package sizes. The original
retained training frame was **8.67 MiB**; free retains zero training rows. Savings come
from skipping runtime feature construction, LightGBM/Prophet loading and SHAP. DuckDB
and historical evaluation imports are deferred. The snapshot uses validated JSON and
Parquet with engine/dataset identity checks, without executable pickle.

### Exact-plan allocation findings

Tracing the same tiny inputs before/after the buffer changes found an initial sparse model of
5,839 constraints × 5,823 variables, 119,073 nonzeros and **1.38 MiB** of CSC storage.
There was one model build and one solver call. HiGHS/SciPy were already imported before
the request; result arrays occupied only **46,584 bytes**. Dense scenario accounting,
rather than a dense solver model or per-row Python records, dominated allocation.

| Operation | Previous traced peak growth MiB | Revised traced peak growth MiB |
| --- | ---: | ---: |
| Align 10,000 reference draws | 89.8 | 27.3 |
| Reference objective cut | 51.3 | 16.5 |
| Finish solution / fallback guard | 51.3 | 14.4 |
| Final evaluation | 115.5 | 40.1 |

These are phase-relative tracemalloc peaks, not total RSS or additive package sizes.
Reference inputs retained **51.3 MiB → 25.7 MiB**: already aligned demand/retention arrays
are borrowed at their original precision instead of copied to float64. INR coefficients
and all monetary calculations remain float64. Sales buffers become profit buffers after
unit reductions; unsold-cost/lost-sales work uses one column at a time. Column-major
money buffers preserve the previous summation order. Exact scenarios discard unused
counterfactual gross demand; independent risk/stress generation still retains it.

A revised direct-lifespan tracing run recorded these RSS values (the profiler itself
adds overhead and does not include the separate HTTP test client):

| Operation | Before MiB | Peak MiB | After MiB |
| --- | ---: | ---: | ---: |
| Sparse model build | 288.0 | 293.5 | 287.5 |
| Native solve | 311.7 | 336.4 | 314.8 |
| Finish solution | 319.9 | 333.8 | 321.0 |
| Final evaluation | 287.3 | 326.2 | 287.9 |

No exact-plan size cap was introduced: **256 optimization draws, 10,000 reference draws
and 64 jointly reoptimized lines remain unchanged**. A captured pre-change exact result
matches the revised result byte for byte after excluding timing; regression tests also
compare original accounting, monetary reductions and sparse coefficients exactly.

Free requests reclaim memory before scenario generation, before solving, after the solve
returns and after computation. Reclamation includes garbage collection, Arrow's native
pool (mimalloc on the measured host) and glibc `malloc_trim` on Linux. Arrow's allocator
is separate from glibc, so trimming glibc alone does not release its unused pages. This
adds cleanup work on free hosting; the normal profile does not run these cleanup hooks.

### Baked explanation/frontier cost — 2026-11-25

The free build runs `optivoyage_api.services.demo_bake` after bootstrap and the seasonal
comparison. It evaluates the existing registered model with the engine's rolling forecast
and hidden-demand evaluation, saves the enriched bundle, then exports the planning snapshot,
item responses and default frontier. Hidden demand is used for evaluation only; it is not
added to model inputs or served to the browser.

The tiny preset contains **15 forecastable products × 19 horizon weeks = 285 explanations**.
Each product JSON stores history/quantiles/events once plus the five drivers for every week.
The frontier file contains **six risk points and six complete linked plans**; responses are
read on demand rather than retained at startup. Requests receive fresh resource IDs and
creation times, with the baked numerical results and build-time computation durations.

| Added artifact | Count | Bytes |
| --- | ---: | ---: |
| Product explanation JSON | 15 files / 285 weeks | 418,175 |
| Frontier with linked plans | 1 file / 6 points | 453,577 |
| Identity/request manifest | 1 file | 471 |
| Total demo responses | 17 files | 872,223 |

This adds **0.87 MB (0.832 MiB)** of uncompressed response data, plus a few numeric fields
in the existing evaluation JSON. On the Windows host above, the new bake step took
**80.13 s**, compared with **6.60 s** for the previous snapshot-only step: approximately
**73.53 s extra**. Within the new step, model evaluation took 25.76 s, explanations
30.17 s and frontier computation 20.82 s. These are host timings without a CPU limit;
Docker build time and compressed image-size delta still need confirmation on the build host.
Existing free deployments need an image rebuild to acquire these artifacts; a runtime-only
redeploy cannot add them. No new environment variables are required.

A fresh-process free-profile host check on the same artifacts measured:

| Phase | Wall s | Peak RSS MiB |
| --- | ---: | ---: |
| Startup | 5.03 | 238.0 |
| Fast plan | 0.18 | 239.5 |
| Exact plan | 2.06 | 331.0 |
| Risk, 10,000 scenarios | 0.29 | 305.1 |
| Baked backtest + refused job | 0.02 | 261.8 |
| All baked explanation weeks + model metrics | 1.04 | 262.0 |
| Baked frontier + linked plan reads | 0.23 | 263.7 |

The immediately preceding five-phase host check peaked at 335.2 MiB; the new check peaked
at 331.0 MiB, with ordinary sampling/allocator variation and no increase from the baked
features. Neither run loaded SHAP, LightGBM, Prophet, scikit-learn or DuckDB. A clean-process
test rejects imports of those packages while serving explanations, metrics and the frontier.
The Linux harness now includes both additional baked-response phases so the rebuilt image
can be checked under `--memory 512m --cpus 0.1`.

### Free-profile limits

- Only the tiny simulator preset with baked LightGBM forecasts is supported; named imports,
  larger presets and runtime baseline selection are rejected.
- Planning inputs, explanations, the default frontier and a full default backtest must be baked. Missing/mismatched inputs
  stop startup with a rebuild instruction; there is no runtime training or data generation.
- One server process, one job worker, one queued job. Fast plans, exact plans and risk
  allocations share a gate; overlapping compute returns an actionable 503 problem.
- Fresh backtests return 503. Proof reads the report computed during image build.
- Forecast explanations are baked for every forecastable product and each horizon week,
  including the default first week. History, quantiles, calendar events, model identity and
  five SHAP drivers use the same response as normal computation. Unknown/unbaked products
  or weeks return a clear free-hosting-limit 503; runtime never imports SHAP or loads trees.
- The baked frontier uses budget **₹5 crore (50,000,000 INR)**, risk weights
  **0, 0.1, 0.25, 0.5, 1, 2**, alpha **0.95**, destination/supplier caps **0.25 / 0.2**,
  no filters and the base budget multiplier **1** (omitted/null or `[1]`). These are the
  Optimizer's default request values; its button submits the frontier, while Risk Lab
  consumes selected plans without requesting a separate frontier on load. A different
  budget, risk grid, multiplier, confidence, cap, filter, horizon or configured seed
  returns a free-hosting-limit 503 before queueing. The normal job/poll/SSE contract and
  retrievable linked plans remain available for baked requests.
- The image explicitly evaluates the registered bundle at build time; `/models/metrics`
  returns genuine persisted recovery/forecast metrics. This never runs at API startup.
  Heatmaps, opportunities, catalog and planning remain available.
- Risk supports at most 10,000 scenarios without stress overlays; larger/stressed requests
  return 503 before simulation. Exact retains its original 256 optimization draws and
  10,000 reference draws, preserving the normal profile's results.
- Plan/session/analytics caches retain 5 / 2 / 4 entries. Garbage collection and Arrow pool
  reclamation run between large phases and after computations, followed by `malloc_trim`
  on glibc Linux. `MALLOC_ARENA_MAX=2`
  reduces native arena retention. SQLite state remains ephemeral on Render.

### Reproduce and confirm capacity

Baking needs more memory and CPU than the final free runtime. Apply the free limits only
to the final container. Run from the repository root with Linux containers enabled:

```powershell
docker build -f docker/api.Dockerfile --build-arg OPTIVOYAGE_BAKE_PRESET=tiny `
    --build-arg OPTIVOYAGE_PROFILE=free -t optivoyage-api:free .
if ($LASTEXITCODE -ne 0) { throw "Image build failed" }
Get-Content -Raw docker/measure_api.py | docker run --rm -i --memory 512m --cpus 0.1 `
    -e OPTIVOYAGE_JOB_WORKERS=1 -e OPTIVOYAGE_JOB_QUEUE_CAPACITY=1 `
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 `
    --entrypoint python optivoyage-api:free -
if ($LASTEXITCODE -ne 0) { throw "Free capacity check failed" }
```

The container harness samples API process-tree RSS from `/proc` every 20 ms, excluding
its controller. Cgroup accounting also includes shared pages and page cache; check Docker's
OOM status and memory accounting alongside RSS. All data stays inside the disposable container.
On POSIX shells, pipe `cat docker/measure_api.py` into the same command with backslash continuations.

To reproduce host measurements, install psutil in the development environment and prepare
artifacts under a temporary directory outside the repository:

```powershell
$profileRoot = Join-Path $env:TEMP 'ov-free-profile'
uv pip install --python .venv/Scripts/python.exe psutil
.venv/Scripts/python.exe -m optivoyage bootstrap --preset tiny --root $profileRoot
.venv/Scripts/python.exe -m optivoyage_api.services.bootstrap --preset tiny --root $profileRoot --report-path "$profileRoot/free-backtest.json"
.venv/Scripts/python.exe -m optivoyage_api.services.demo_bake --root $profileRoot
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
.venv/Scripts/python.exe docker/profile_api.py --root $profileRoot --profile normal
.venv/Scripts/python.exe docker/profile_api.py --root $profileRoot --profile free
```

For detailed allocation tracing, run
`python docker/profile_exact.py --root <prepared-root>`. It prints tracemalloc growth,
top live allocation sites, matrix/result sizes and sampled RSS before/after each stage.
Its Linux RSS reader uses `/proc` and needs no psutil or test-client dependency, so the
same script can be piped into the image:

```powershell
Get-Content -Raw docker/profile_exact.py | docker run --rm -i --memory 512m --cpus 0.1 `
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 `
    --entrypoint python optivoyage-api:free - --root /data/artifacts
```

Tracing changes the memory footprint; use `docker/measure_api.py` for the capacity verdict.

### Upgrade path

For unrestricted computations, use **`1c-2g` + `small` + `normal`**: change both preset
variables to `small`, set `OPTIVOYAGE_PROFILE=normal`, select `plan: 1c-2g`, and rebuild.
These settings are commented beside `plan: free` in the blueprint. The small baseline peaks
near **1.5 GiB** during a backtest; its four-season run took about **7 minutes on one CPU**,
with live progress streamed to the console. The paid 512 MB tier cannot fit the normal profile.
Plan IDs are listed in the [Render compute reference](https://render.com/docs/blueprint-spec).

## 1. Prepare the Vercel project, then deploy the API

1. Sign in to Vercel and choose **Add New → Project → Import Git Repository**. Authorize
   its GitHub app for this private repository (an organization owner may need to approve
   access). Select `main`, set **Root Directory** to `web`, and select the **Vite** preset.
   Keep build command `pnpm build` and output directory `dist`. The repository's
   `packageManager` pins pnpm. Reserve the intended production domain, but deploy the
   API before deploying the console. Use a stable production/custom domain for CORS.
2. Sign in to Render, choose **New → Blueprint**, connect GitHub, and authorize its app
   for the private repository. Select `main` and the root `render.yaml`. If an existing
   service name is already taken, use a unique name consistently in the dashboard.
3. Review the resources before applying the blueprint. The API uses Singapore and a
   free instance; check the selected compute plan before creation. If Vercel is your
   chosen frontend host, omit the `optivoyage-web` service from your deployment copy of
   the blueprint. Keeping both is also supported, but requires both origins below.
4. Set the prompted `OPTIVOYAGE_CORS_ORIGINS` to the exact intended frontend origin,
   such as `https://optivoyage.vercel.app`. Multiple origins use commas:
   `https://optivoyage.vercel.app,https://console.example.com`. Do not include `/api/v1`,
   a trailing slash, route paths or quotes. Unlisted preview domains are not allowed;
   add the exact preview origin if you need it. An empty value installs no CORS middleware.
5. Set up Neon and enter the database URL as described below.
6. Apply the blueprint and wait for the API to become healthy. Copy its public HTTPS
   URL, for example `https://optivoyage-api.onrender.com`. Open `/api/v1/health` and
   `/api/docs` on that URL before moving on.

The API environment is defined in the blueprint:

| Variable | Default / purpose |
| --- | --- |
| `OPTIVOYAGE_ENVIRONMENT` | `prod` |
| `OPTIVOYAGE_PRESET` | `tiny`; must match the baked preset |
| `OPTIVOYAGE_BAKE_PRESET` | `tiny`; Render passes it as a Docker build argument |
| `OPTIVOYAGE_PROFILE` | `free`; omit or use `normal` for unrestricted computations |
| `OPTIVOYAGE_FORECASTER` | `lightgbm`; the free snapshot preserves the original model identity |
| `OPTIVOYAGE_CORS_ORIGINS` | Comma-separated exact frontend origins |
| `OPTIVOYAGE_ARTIFACTS_DIR` | `/data/artifacts`; contains the baked dataset and model |
| `OPTIVOYAGE_DATABASE_URL` | Required for durable accounts and demo state. Without it the image falls back to ephemeral `sqlite:////data/optivoyage.db`. |
| `OPTIVOYAGE_AUTH_MODE` | `accounts`, with optional account sign-in |
| `OPTIVOYAGE_AUTH_SECRET` | Generated and stored by Render |
| `OPTIVOYAGE_ALLOW_SIGNUP` | `"true"` to allow personal workspace registration |
| `OPTIVOYAGE_GOOGLE_CLIENT_ID` | Optional public OAuth web client ID for Google sign-in in accounts mode |
| `OPTIVOYAGE_JOB_WORKERS` / `OPTIVOYAGE_JOB_QUEUE_CAPACITY` | `1` / `1` in the free profile |
| `OMP_NUM_THREADS` / `OPENBLAS_NUM_THREADS` | `1` / `1` |
| `PORT` | Injected by Render; leave it unset manually. Defaults to `8000` locally |

Do not set `OPTIVOYAGE_BAKED_PRESET`: the image records that internal value at build time.
Render exposes service environment variables as [Docker build arguments](https://render.com/docs/docker).
To switch presets, change both preset variables and **rebuild** the image; a runtime-only
preset change fails with an actionable error. Empty `OPTIVOYAGE_BAKE_PRESET` keeps first-run
bootstrap behavior for local use. The API uses a single server process; avoid adding
multiple server processes sharing one database because startup interrupts queued and running jobs.
The server process can run multiple job workers where the selected profile allows it.

### Google sign-in

1. In Google Cloud Console, configure the OAuth consent screen for an **External**
   audience. Set the app name to **OptiVoyage**, enter a support email your team
   monitors, and add the scopes `openid`, `email` and `profile`.
2. Under **Credentials**, create an **OAuth client ID** of type **Web application**.
   Authorize both JavaScript origins.
   - `https://optivoyage-web.onrender.com`
   - `http://localhost:5173`
3. Set `OPTIVOYAGE_GOOGLE_CLIENT_ID` on the Render **optivoyage-api** service to
   the public client ID. Keep `OPTIVOYAGE_AUTH_MODE=accounts`. The browser receives
   the ID from `/api/v1/meta`. No client secret is needed.
   [Google Identity Services setup](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid)

On the first Google sign-in, a verified email matching an existing password
account links the Google identity to that workspace. Linking removes the old
password and revokes existing sessions so an unverified password set during
registration cannot retain access. [Account linking details](security.md#google-sign-in)

### Neon Postgres

1. Create a Neon Free project named `optivoyage` in **AWS Asia Pacific (Singapore)**,
   `ap-southeast-1`. [Neon pricing](https://neon.com/pricing)
2. In the Neon console, choose **Connect** and enable **Connection pooling**. Copy the
   pooled URL with `-pooler` in its hostname. Change only the leading
   `postgresql://` to `postgresql+psycopg://`. Keep `?sslmode=require` and any other
   query options supplied by Neon.
3. Enter the URL in the Render API service's `OPTIVOYAGE_DATABASE_URL`. The blueprint
   generates the signing secret and enables public signup. [Render Blueprint reference](https://render.com/docs/blueprint-spec#generating-random-secrets)

Account lockout, team membership and administrator-assisted password resets are described
in [Security and operations](security.md).

Neon suspends idle compute and wakes on connection. The API checks pooled connections
before use, keeps two connections with one overflow slot, recycles connections after
four minutes, allows 15 seconds to connect and disables psycopg prepared statements.
Startup applies Alembic migrations. Migration `0007` creates durable job records and replay keys.
If a migration fails through transaction pooling,
run it once from an operator environment with the same database's **direct** Neon URL
set in `OPTIVOYAGE_DATABASE_URL`, using the same driver prefix and SSL option.

```bash
python -m alembic -c api/alembic.ini upgrade head
```

Leave the pooled URL in Render for API traffic. Neon Free offers a short point-in-time
restore window. [Neon Free plan](https://neon.com/blog/neon-free-plan-1-gb-per-project)

Keep independent exports using `python -m optivoyage_api.backup export` and rehearse
a restore as described in [Security and operations](security.md).

## 2. Deploy the Vercel console

1. In the Vercel project's **Settings → Environment Variables**, add:
   - `VITE_API_BASE_URL=https://YOUR-API.onrender.com/api/v1`
   - `VITE_API_MOCKS=false`
2. Apply these to Production and to any Preview environment that should call this API.
   Confirm the API's CORS list includes the domain that will actually serve that build.
3. Deploy `main`. `web/vercel.json` supplies the SPA fallback and immutable caching for
   hashed `/assets/` files. See [Vercel's Vite guidance](https://vercel.com/docs/frameworks/frontend/vite).
4. If Vercel assigns a different production domain than expected, copy its exact origin
   into Render's CORS variable and deploy the API configuration again. Open the console,
   generate a fast plan, then an exact plan. Browser Network tools should show JSON calls
   and `/jobs/<id>/events` requests going directly to the Render API.

These variables are compiled into the bundle. Changing `VITE_API_BASE_URL` requires a
new web deployment; changing only an existing runtime environment does not update assets.
If initial API health has not succeeded within three seconds, a non-blocking wake-up banner
explains the possible minute-long cold start and disappears when the API becomes healthy.
The default `/api/v1` keeps local nginx/Compose and end-to-end tests on the same origin.
The console uses credential-free EventSource streams, with polling if a stream fails.

## Render static-site alternative

Keep the `optivoyage-web` service in `render.yaml`. Its root is `web`, publish directory
is `dist`, and all client routes rewrite to `/index.html`. When prompted, set
`VITE_API_BASE_URL` to the deployed API's HTTPS URL **including `/api/v1`**. Mocks are
disabled in the blueprint. Set the API CORS list to the resulting static site's exact
`https://...onrender.com` origin, then deploy. Region is set only on the API: static sites
are served by a global CDN. Frontend variables still require a rebuild on this host.

## Startup, persistence and redeployment

A baked image contains the preset's dataset and registered model. Free images additionally
contain lossless planning inputs, explanations, a default frontier and a backtest report; free startup reads these
without training, feature construction or tree loading. Normal startup reuses its model
and builds the planning context once. Startup is not instantaneous. Missing or
invalid baked artifacts stop startup and require a rebuild. No persistent disk is needed
for the demo, and no Docker volume is declared by the image. Do not mount an empty host
directory over `/data`, because it hides the baked files. Compose explicitly mounts its
own named volume and keeps its existing persistence behavior; use the default unbaked
Compose build for established volumes.

Render's [free-plan documentation](https://render.com/docs/free) describes spin-down after
15 idle minutes and roughly a minute to spin back up. Baked artifacts remain in the image
across cold starts. Neon preserves accounts and database records across Render
restarts, redeploys and spin-downs. The image's SQLite fallback loses accounts and demo
state when Render replaces its ephemeral filesystem. When the database survives, job
status and result references survive with it. Startup marks queued or running jobs
as failed with a `job-interrupted` problem. Polling and the event stream replay that
state. Submitting the same request with the same idempotency key starts a new attempt
after an interruption and returns the saved attempt after a successful commit.

Both services deploy from `main`; Render's `checksPass` trigger waits for CI to pass.
Vercel deploys commits to its configured production branch. In the dashboards, use Render's
**Manual Deploy → Deploy latest commit** or Vercel's **Redeploy** action for a manual rebuild.
Use Render's **Save, rebuild, and deploy** after changing the bake preset. Runtime-only CORS
changes can use **Save and deploy**. After changing frontend environment variables, redeploy
the web build. Changing service settings alone does not require committing credentials.

## Smoke tests

Replace the example hostnames below. Run these after every deployment:

```sh
curl --fail https://YOUR-API.onrender.com/api/v1/health
curl --fail https://YOUR-API.onrender.com/api/v1/meta
curl --fail https://YOUR-API.onrender.com/api/v1/models/metrics
# Copy a product_id from /api/v1/catalog/products, then inspect its default-week drivers:
curl --fail https://YOUR-API.onrender.com/api/v1/forecasts/items/PRODUCT-ID
curl --fail https://YOUR-API.onrender.com/api/v1/plans/frontier \
  -H 'Content-Type: application/json' -d '{"budget":50000000}'
# Poll the returned status_url, then GET /api/v1/plans/frontier/<result_id>.
curl --fail -X OPTIONS https://YOUR-API.onrender.com/api/v1/plans \
  -H 'Origin: https://YOUR-WEB.vercel.app' \
  -H 'Access-Control-Request-Method: POST' \
  -H 'Access-Control-Request-Headers: content-type' -i
curl --fail https://YOUR-API.onrender.com/api/v1/plans \
  -H 'Content-Type: application/json' -d '{"budget":50000000,"mode":"exact"}'
# Copy events_url from the accepted job response; do not invent a job ID.
curl --fail -N https://YOUR-API.onrender.com/api/v1/jobs/JOB-ID/events \
  -H 'Origin: https://YOUR-WEB.vercel.app' -i
```

Preflight and SSE should include `Access-Control-Allow-Origin` for the configured origin
and no `Access-Control-Allow-Credentials` header. The SSE response has
`Content-Type: text/event-stream`, `Cache-Control: no-cache` and `X-Accel-Buffering: no`.
Open `https://YOUR-WEB.vercel.app/app/optimizer` directly and refresh to check SPA routing.
In the console, complete fast/exact plans and a risk simulation. In the free profile, open
Proof to read the baked comparison and verify that a fresh backtest shows the hosting limit.
On the normal profile, complete a fresh backtest job as well. Check a
hashed `/assets/` response for `Cache-Control: public, max-age=31536000, immutable`.

For a local baked smoke run (also verifies a non-default port):

```sh
docker build -f docker/api.Dockerfile --build-arg OPTIVOYAGE_BAKE_PRESET=tiny --build-arg OPTIVOYAGE_PROFILE=free -t optivoyage-api:tiny .
docker run --rm --name optivoyage-smoke -p 10000:10000 -e PORT=10000 optivoyage-api:tiny
# In another terminal:
curl --fail http://localhost:10000/api/v1/health
# Stop the foreground container with Ctrl+C when finished.
```

CI deliberately builds the API without baking to keep the Docker job within its timeout.
Production baking and the above workload measurements are separate checks.
