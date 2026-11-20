# OptiVoyage web

Development uses deterministic MSW API mocks by default. The worker starts before
React renders, only in development and only when `VITE_API_MOCKS` is not `false`.
Production builds always use the real API via `/api/v1`.

Use the real backend without changing code:

```sh
VITE_API_MOCKS=false pnpm -C web dev
```

PowerShell equivalent:

```powershell
$env:VITE_API_MOCKS = 'false'
pnpm -C web dev
```

Generate client types from the checked-in contract with `pnpm -C web gen:api`.
When the backend is running, `pnpm -C web gen:api:live` regenerates from its OpenAPI
endpoint. No backend is needed for `pnpm -C web test`; Vitest uses MSW setupServer.

Mock plans use a fixed catalog of 48 offers (24 products across 12 destinations).
Rupee allocations scale in integer blocks with the requested budget. Filters or
infeasible concentration limits can produce fewer lines or an empty plan. Mock
plans persist in memory for the current browser session and are reproducible for
the same normalized request.
