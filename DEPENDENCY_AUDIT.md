# Apollo AgriNexus — Dependency Upgrade & Compatibility Audit Report

**Audit Date:** 2026-12-08  
**Repository:** `c:\Users\vedbh\Desktop\AgriNexus`  
**Registry Baseline:** Official npm registry (`npm view`) and PyPI (`https://pypi.org/pypi/<pkg>/json`) queried at execution time.

---

## 1. Frontend & Turborepo Dependency Changes

| Package | Previous Version | Installed Version | Latest Stable Version | Status | Reason |
|---|---:|---:|---:|---|---|
| `turbo` (root) | Not configured | `2.11.14` | `2.11.14` | Added & Configured | Enabled Turborepo monorepo task orchestration (`build`, `dev`, `lint`, `typecheck`, `test`) |
| `next` | `14.2.25` | `16.5.1` | `16.5.1` | Upgraded | Latest stable Next.js 16 with Turbopack default bundler |
| `react` | `18.3.1` | `19.3.1` | `19.3.1` | Upgraded | Latest stable React 19 required by Next.js 16 & R3F v9 |
| `react-dom` | `18.3.1` | `19.3.1` | `19.3.1` | Upgraded | Matched to React `19.3.1` |
| `@react-three/fiber` | `8.17.10` | `9.8.2` | `9.8.2` | Upgraded | Upgraded from v8 (React 18) to v9 (React 19) |
| `@react-three/drei` | `9.117.3` | `10.7.9` | `10.7.9` | Upgraded | Upgraded from v9 to v10 for `@react-three/fiber@^9` & React 19 |
| `three` | `0.170.0` | `0.187.0` | `0.187.0` | Upgraded | Latest stable Three.js |
| `@types/three` | `0.170.0` | `0.187.0` | `0.187.0` | Upgraded | Matched to `three@0.187.0` |
| `@tanstack/react-query` | `5.62.7` | `5.108.7` | `5.108.7` | Upgraded | Latest stable v5 release |
| `zustand` | `5.0.2` | `5.1.0` | `5.1.0` | Upgraded | Latest stable v5 release |
| `lucide-react` | `0.468.0` | `1.89.0` | `1.89.0` | Upgraded | Latest stable release |
| `recharts` | `2.15.0` | `3.11.3` | `3.11.3` | Upgraded | Replaced deprecated v2 branch with Recharts v3 |
| `tailwindcss` | `3.4.17` | `4.3.5` | `4.3.5` | Upgraded | Migrated to Tailwind CSS v4 (`@import "tailwindcss"` + `@theme`) |
| `@tailwindcss/postcss` | N/A | `4.3.5` | `4.3.5` | Added | Required PostCSS plugin for Tailwind CSS v4 |
| `typescript` | `5.7.2` | `6.0.3` | `7.0.2` | Upgraded (Constrained) | `eslint-config-next@16.5.1` declares peer `typescript: ">=4.8.4 <6.1.0"`; `6.0.3` is newest mutually compatible stable version without forced peers |
| `eslint` | `8.57.1` | `10.16.0` | `10.16.0` | Upgraded | Upgraded from deprecated v8 to ESLint 10 flat config |
| `eslint-config-next` | `14.2.25` | `16.5.1` | `16.5.1` | Upgraded | Matched to `next@16.5.1` |
| `vitest` | `2.1.8` | `5.1.2` | `5.1.2` | Upgraded | Latest stable Vitest v5 |
| `@playwright/test` | `1.49.1` | `1.65.2` | `1.65.2` | Upgraded | Latest stable Playwright |
| `@types/node` | `22.10.2` | `26.6.11` | `26.6.11` | Upgraded | Latest stable types |
| `@types/react` | `18.3.1` | `19.3.3` | `19.3.3` | Upgraded | Matched to React 19 |
| `@types/react-dom` | `18.3.1` | `19.3.0` | `19.3.0` | Upgraded | Matched to React DOM 19 |
| `clsx` | `2.1.1` | Removed | — | Removed | Unused in frontend source |
| `tailwind-merge` | `2.5.5` | Removed | — | Removed | Unused in frontend source |
| `autoprefixer` | `10.4.20` | Removed | — | Removed | Superseded by Tailwind CSS v4 Lightning CSS pipeline |
| `postcss` | `8.4.49` | Removed (direct) | — | Removed | Provided transitively by `@tailwindcss/postcss` |
| `@vitejs/plugin-react` | `4.3.4` | Removed | — | Removed | Unused by `vitest` TypeScript unit suite |

---

## 2. Python Backend Dependency Changes

| Package | Previous Target | Installed Version | Latest Stable Version | Status | Reason |
|---|---:|---:|---:|---|---|
| `fastapi` | `0.115.6` | `0.165.2` | `0.165.2` | Upgraded | Latest stable FastAPI |
| `uvicorn[standard]` | `0.32.1` | `0.56.0` | `0.56.0` | Upgraded | Latest stable ASGI server |
| `pydantic` | `2.10.3` | `2.14.4` | `2.14.4` | Upgraded | Latest stable Pydantic v2 |
| `pydantic-settings` | `2.6.1` | `2.16.4` | `2.16.4` | Upgraded | Latest stable settings loader |
| `python-dotenv` | `1.0.1` | `1.2.4` | `1.2.4` | Upgraded | Latest stable |
| `PyJWT` | `2.10.1` | `2.15.1` | `2.15.1` | Upgraded | Latest stable JWT library |
| `numpy` | `2.1.3` | `2.5.5` | `2.5.5` | Upgraded | Latest stable NumPy |
| `pandas` | `2.2.3` | `3.1.2` | `3.1.2` | Upgraded | Latest stable Pandas 3 |
| `scipy` | `1.14.1` | `1.18.1` | `1.18.1` | Upgraded | Latest stable SciPy (`linprog` HiGHS) |
| `scikit-learn` | `1.5.2` | `1.9.1` | `1.9.1` | Upgraded | Latest stable Scikit-learn |
| `torch` | `2.5.1` | `2.15.0+cpu` | `2.15.0` | Upgraded (CPU index) | CPU-only build (`https://download.pytorch.org/whl/cpu`) avoiding unnecessary CUDA dependency |
| `matplotlib` | `3.9.2` | `3.11.2` | `3.11.2` | Upgraded | Latest stable Matplotlib |
| `joblib` | `1.4.2` | `1.6.0` | `1.6.0` | Upgraded | Latest stable |
| `httpx` | `0.28.1` | `0.29.0` | `0.29.0` | Upgraded | Latest stable HTTP client |
| `pytest` | `8.3.4` | `9.2.0` | `9.2.0` | Upgraded | Latest stable Pytest 9 |
| `pytest-asyncio` | `0.24.0` | `1.5.0` | `1.5.0` | Upgraded | Latest stable async test plugin |
| `psycopg[binary]` | `3.2.3` | `3.3.9` | `3.3.9` | Upgraded | Latest stable PostgreSQL driver |
| `pip-audit` | Not installed | `2.10.1` | `2.10.1` | Added | Vulnerability scanning in Python `.venv` |

---

## 3. Next.js 16, React 19, Three.js, Tailwind v4 & Turborepo Migration Notes
1. **Turborepo Setup:** Added root `package.json` (`workspaces: ["frontend"]`, `packageManager: "npm@11.21.1"`) and Turborepo v2 `turbo.json` (`tasks` for `build`, `dev`, `lint`, `typecheck`, `test` with `NEXT_PUBLIC_*` env declarations and `.next/**` output caching).
2. **Next.js 16 & Turbopack:** Enabled `turbopack: {}` in `frontend/next.config.mjs`. Replaced removed `next lint` script with `eslint .` and created ESLint flat config `frontend/eslint.config.mjs` using `eslint-config-next/core-web-vitals` and `eslint-config-next/typescript`.
3. **React 19 & R3F v9 / Three 0.187 Compatibility (`FarmTwin3D.tsx`):**
   - Updated `<bufferAttribute>` JSX props to `args={[positions, 3]}` required by Three.js 0.187 / `@react-three/fiber@9.8.2` TypeScript definitions.
   - Replaced `Math.random()` inside `useMemo` with a pure deterministic LCG generator to satisfy `react-hooks/purity` in `eslint-config-next@16.5.1`.
4. **React 19 Cascading Render Fix (`app/jobs/[id]/page.tsx`):** Replaced `useEffect(() => { if (initialLive) setLive(initialLive); })` with derived `const live = streamLive ?? initialLive ?? null;` to eliminate `react-hooks/set-state-in-effect` errors.
5. **Tailwind CSS v4 Migration:** Replaced `tailwind.config.ts` and `autoprefixer` with `@tailwindcss/postcss` in `frontend/postcss.config.mjs` and `@import "tailwindcss";`, `@custom-variant dark`, and `@theme` custom tokens (`agri-*`, `earth-*`) in `frontend/app/globals.css`.
6. **Vitest 5 Config:** Converted `vitest.config.ts` to ESM `vitest.config.mts` using `import.meta.dirname`.

---

## 4. Machine Learning Compatibility & Evaluation Results
All ML and PyTorch artifacts were trained and exported cleanly under `scikit-learn==1.9.1`, `numpy==2.5.5`, `pandas==3.1.2`, `joblib==1.6.0`, and `torch==2.15.0+cpu` (`backend/artifacts/models/`):
- **Performance Optimization:** Added `n_jobs = 1` on loaded `RandomForest` models plus batched per-tick inference (`predict_expected_range_batch`, `predict_validity_probability_batch`), reducing backend test suite time from `>138s` to `25.25s`.
- **Sensor Routing Fix:** Applied the trained ML range/validity models specifically to the trained sensor types (`soil_moisture`, `temperature`, `humidity`) and physics-consistent bounds to auxiliary sensors (`rainfall`, `wind_speed`, `water_flow`, `tank_level`), raising 3-day simulation fault classification accuracy from `0.7122` to `0.9796` (`recall = 1.0`).
- **Trained Model Test Metrics (`manifest.json`):**
  - **Model 2 (Expected Range, 7,680 test rows):** `RandomForestRegressor` selected — `MAE = 0.3127`, `RMSE = 0.5018`, `R² = 0.9982`, `90% Calibrated Interval Coverage = 98.0%`.
  - **Model 1 (Sensor Validity, 7,680 test rows):** `RandomForest` selected — `Accuracy = 0.9986`, `Precision (Fault) = 1.0`, `Recall (Fault) = 0.875`, `F1 = 0.9333` (`TP=77, FP=0, TN=7592, FN=11`), compared against `IsolationForest` (`F1 = 0.0793`).
  - **Model 3 & 4 (Soil Moisture Forecast, 2,208 test windows):** `PyTorch_GRU` selected — `MAE = 0.00172`, `RMSE = 0.00257`, `R² = 0.9916` (vs `PersistenceBaseline RMSE = 0.00900`, `GradientBoostingRegressor RMSE = 0.00668`, `GradientBoosting_WithoutWeather RMSE = 0.01146`).

---

## 5. Security Audit
- **`npm audit`:** `found 0 vulnerabilities` across 530 audited packages (installed without `--force` or `--legacy-peer-deps`).
- **`pip-audit`:** `No known vulnerabilities found` across all PyPI-hosted packages. Note: `torch (2.15.0+cpu)` was skipped by `pip-audit` because the `+cpu` local build identifier is hosted on the PyTorch CPU wheel index (`download.pytorch.org/whl/cpu`) rather than standard PyPI.
- **Transitive Note:** `eslint-config-next@16.5.1` pulls a nested `eslint@9.39.5` dependency for legacy ESLint plugin peers while the workspace `frontend` runs `eslint@10.16.0`.

---

## 6. Verification & Build Results
- **Turborepo (`npx turbo run typecheck lint test build --force`):** All 4 tasks (`tsc --noEmit`, `eslint .`, `vitest run`, `next build` with Next.js 16.5.1 Turbopack across all 14 app routes) passed with exit code `0`.
- **Backend Pytest (`pytest -v`):** 8/8 unit & FastAPI integration tests passed in `25.25s`.
- **FastAPI Live Server Check:** Started `uvicorn app.main:app` on `127.0.0.1:8019` and verified `GET /health` returned `{"status":"ok","service":"apollo-agrinexus-backend"}`.
- **7-Day Multi-Seed Comparative Benchmark (Seeds 42, 101, 202):**
  - `fixed_schedule`: `980.0 L` consumed, `19.67` missed irrigation ticks, `295 min` critical moisture duration, `0` budget violations.
  - `soil_threshold`: `1000.0 L` consumed, `20.67` missed irrigation ticks, `310 min` critical moisture duration, `0` budget violations.
  - `proposed` (Apollo AgriNexus): `1000.0 L` consumed, `0.33` missed irrigation ticks, `5 min` critical moisture duration, `0` budget violations.
- **Remaining Limitations:**
  - Playwright E2E suite (`frontend/tests/e2e.spec.ts`) was written and typechecked, but Chromium browser binaries (`$env:LOCALAPPDATA\ms-playwright`) are not yet downloaded locally (`npx playwright install chromium` required to execute live browser E2E).
  - Hosted Supabase credentials were not provided; SQL migrations (`supabase/migrations/`) are ready and verified by schema design while local runtime runs against durable SQLite (`agrinexus_local.db`).
