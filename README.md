# Apollo AgriNexus — Digital Twin & Water Ledger

**A Reliability-Aware Multi-Field Irrigation Decision Support System**

- **Institution:** Vishwakarma Institute of Technology, Pune — Department of CSE (AI & ML)
- **Academic Year:** 2026–27 (Group 15)
- **Project Guide:** Prof. Prajakta Musale
- **Industry Sponsor:** Chatake Innoworks Private Limited (*Apollo Continuum – Mission II | Apollo AgriVerse*)
- **Team:** Vedant Bhor · Goutami Neeli · Rajvardhan Jamwal · Shreyash Raut

---

## 1. Overview
Apollo AgriNexus is a **simulation-based** agricultural Digital Twin and Water Ledger platform. It separates simulated ground truth from observed (and potentially faulted) sensor readings, evaluates sensor validity and reliability before authorizing irrigation, forecasts future soil moisture with Scikit-learn and PyTorch GRU models, incorporates weather forecasts with uncertainty, optimizes shared water allocation via constrained linear programming, dynamically freezes and reallocates irrigation rights on rainfall events, and maintains an append-only double Water Ledger (Tank Ledger + Irrigation Ledger).

> **Scope Note:** All sensors, weather, sprinklers, and tanks in this release are software-simulated. No physical IoT devices, hardware controllers, blockchain networks, or external paid weather APIs are required.

---

## 2. Repository Structure
```text
AgriNexus/
├── backend/
│   ├── app/
│   │   ├── agriculture/       # Crop/soil profiles, 2D geometry & coverage, root-zone water balance
│   │   ├── api/               # FastAPI routes (REST + SSE live streaming)
│   │   ├── benchmarks/        # 20 canonical scenarios + Baseline A/B vs Method C runner
│   │   ├── core/              # Settings, PBKDF2/JWT security, 9 state machines
│   │   ├── farms/             # Sample 6-field farm & seeded random farm generators
│   │   ├── irrigation/        # Scheduler + Dynamic Irrigation Rights Reallocation
│   │   ├── jobs/              # Durable JobController, locking, checkpointing
│   │   ├── ledger/            # Tank Ledger + Water Reservations + Irrigation Ledger
│   │   ├── ml/                # Feature extraction, Sklearn models, PyTorch GRU, train pipeline
│   │   ├── optimization/      # Availability checks, priority scoring, SciPy LP optimizer
│   │   ├── reports/           # Matplotlib plots + CSV/JSON exports
│   │   ├── repositories/      # SQLite durable repository mirroring Supabase schema
│   │   ├── schemas/           # Pydantic API contracts
│   │   ├── sensors/           # Virtual sensor network, 11 fault injectors, reliability engine
│   │   ├── simulation/        # Deterministic time-stepped SimulationEngine
│   │   ├── weather/           # WeatherProvider interface + offline SimulatedWeatherProvider
│   │   └── main.py
│   ├── datasets/generated/    # Synthetic train/test datasets generated from simulation
│   ├── artifacts/models/      # Trained .pkl, .pt, and manifest.json metrics
│   ├── artifacts/reports/     # Matplotlib PNG research plots
│   ├── tests/                 # Pytest unit & FastAPI integration suite
│   └── requirements.txt
├── frontend/                  # Next.js 14 App Router + TypeScript + Tailwind + R3F Three.js + Recharts
├── supabase/
│   ├── migrations/            # PostgreSQL DDL, indexes, RLS policies, atomic PL/pgSQL functions
│   └── seed.sql               # Canonical crop & soil reference profiles
├── docs/
│   └── ARCHITECTURE.md        # System architecture, ER/state diagrams, equations & methodology
├── scripts/
│   └── setup_local.ps1
├── docker-compose.yml
├── .env.example
└── PROGRESS.md
```

---

## 3. Environment Variables
Copy `.env.example` to `.env`:
```env
AGRINEXUS_PERSISTENCE_MODE=local
AGRINEXUS_SQLITE_PATH=./backend/agrinexus_local.db
AGRINEXUS_JWT_SECRET=replace-with-secure-random-string
AGRINEXUS_CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```
For hosted **Supabase PostgreSQL**, set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, and `DATABASE_URL`, and apply the migrations in `supabase/migrations/`. When Supabase credentials are blank, the backend runs in **local durable SQLite mode** (`agrinexus_local.db`) with PBKDF2+JWT auth and a seeded research user:
- **Email:** `demo@agrinexus.local`
- **Password:** `AgriNexus2026!`

---

## 4. Setup & Execution Commands

### Backend (Python 3.12)
```powershell
cd backend
.\.venv\python.exe -m pip install -r requirements.txt
# CPU PyTorch wheel (recommended for Windows):
.\.venv\python.exe -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cpu
```

### Generate Datasets & Train ML / PyTorch Models
```powershell
cd backend
$env:PYTHONPATH="."
.\.venv\python.exe -m app.ml.train_pipeline
```

### Run Backend API Server
```powershell
cd backend
.\.venv\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
OpenAPI docs: `http://127.0.0.1:8000/docs`

### Frontend (Next.js)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`

### Testing & Verification
```powershell
# Backend unit & integration tests
cd backend
$env:PYTHONPATH="."
.\.venv\python.exe -m pytest -v

# Frontend typecheck, unit tests, and production build
cd frontend
npm run typecheck
npm test
npm run build
```
