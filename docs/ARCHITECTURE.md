# Apollo AgriNexus — Technical Architecture & Research Methodology

## 1. Confirmed Requirements vs. Implementation Extensions
- **Confirmed Core Factors (1–10):** Soil moisture (% VWC), Temperature (°C), Relative humidity (%), Rainfall (mm), Water flow rate (L/min), Water tank level (L), Wind speed (m/s), Crop type, Soil type, Crop growth stage.
- **Proposed Engineering Extensions (11–30):** Field area, root-zone depth, field capacity, permanent wilting point, saturation point, crop coefficient ($K_c$), reference ET ($ET_0$), crop ET ($ET_c$), effective rainfall, infiltration rate, surface runoff, deep percolation, irrigation efficiency, sprinkler coverage, sprinkler flow capacity, time since irrigation, historical moisture, sensor reliability, available unreserved water, and crop water stress ($K_s$).

---

## 2. End-to-End Architecture & Data Flow

```mermaid
flowchart TD
    UI[Next.js + 2D Spatial Editor + Three.js Digital Twin] -->|REST + SSE| API[FastAPI Application Layer]
    API --> JC[Job Controller + Locking + Checkpoints]
    JC --> SIM[Deterministic Simulation Engine]
    SIM -->|Ground Truth Physics| WB[Root-Zone Water Balance]
    SIM -->|Noisy + Faulted Telemetry| VSN[Virtual Sensor Network]
    VSN -->|Observed Only| M2[Model 2: Expected Range Regression]
    M2 --> M1[Model 1: Sensor Validity Classifier]
    M1 --> REL[Reliability Engine 0-100 & Fault Deduplication]
    REL -->|INVALID| REV[Review Required — Water Withheld]
    REL -->|VALID| M3[Model 3/4: Soil Moisture Forecast + Weather Ablation]
    M3 --> OPT[Field Availability + Priority + SciPy LP Optimizer]
    OPT --> SCH[Irrigation Scheduler + Dynamic Reallocation]
    SCH --> LED[Double Water Ledger: Tank Ledger + Irrigation Ledger]
    LED --> DB[(SQLite / Supabase PostgreSQL)]
```

---

## 3. Entity-Relationship Overview

```mermaid
erDiagram
    PROFILES ||--o{ FARMS : owns
    FARMS ||--o{ FIELDS : contains
    FARMS ||--o{ WATER_TANKS : contains
    FARMS ||--o{ SENSORS : monitors
    FIELDS ||--o{ SPRINKLERS : irrigates
    FARMS ||--o{ SIMULATION_JOBS : executes
    SIMULATION_JOBS ||--o{ JOB_CHECKPOINTS : snapshots
    SIMULATION_JOBS ||--o{ TANK_LEDGER : accounts
    SIMULATION_JOBS ||--o{ IRRIGATION_LEDGER : audits
    SIMULATION_JOBS ||--o{ DETECTED_SENSOR_FAULTS : logs
    SIMULATION_JOBS ||--|| JOB_RESULTS : summarizes
```

---

## 4. State Machines
All 9 operational & accounting state machines are enforced in `backend/app/core/state_machines.py`:
- **SimulationJob:** `Draft -> Running <-> Paused -> Completed | Cancelled | Failed`
- **ScheduleStatus:** `Pending -> Scheduled -> Active -> Completed | Paused | Frozen | Cancelled | Failed`
- **ReservationStatus:** `Reserved -> Partially Consumed -> Consumed | Released | Cancelled`
- **SensorFaultStatus:** `Detected -> Acknowledged -> Under Verification -> Resolved`

---

## 5. Agricultural Mathematical Model
- **Simplified $ET_0$:** Empirical diurnal solar curve + temperature + vapor-pressure-deficit humidity proxy + wind scaling (explicitly documented as a simplified simulation model, not full FAO-56 Penman–Monteith).
- **Crop Evapotranspiration:** $ET_c = K_c(\text{stage}) \cdot ET_0 \cdot K_s(\theta)$
- **Root-Zone Water Balance:**
  $$\Delta S = I_{\text{rain}} + I_{\text{eff}} - ET_c - D_{\text{perc}}$$
  with surface runoff subtracted prior to infiltration ($I_{\text{rain}} = \min(R, f_{\max}\Delta t)$) so losses are never double-counted.
- **Demand Equations:**
  $$\text{Net Demand (L)} = \max(0, \theta_{\text{target}} - \hat{\theta}) \cdot d_{\text{root}} \cdot A \cdot 1000 - R_{\text{eff,forecast}} \cdot A$$
  $$\text{Gross Demand (L)} = \frac{\text{Net Demand}}{\eta_{\text{irrigation}}}$$

---

## 6. Water Ledger Accounting Invariants
1. $\text{Physical Balance} = \text{Initial} + \text{Inflow} - \text{Consumed} - \text{Losses} \ge 0$
2. $\text{Available Unreserved} = \text{Physical Balance} - \text{Outstanding Reservations} \ge 0$
3. Allocation increases `reserved_balance` without deducting `physical_balance`.
4. Consumption reduces **both** `physical_balance` and the reservation's remaining reserved balance simultaneously.
5. Freezing a schedule due to rainfall releases only `reserved - consumed - released` (never already-consumed water).

---

## 7. Known Limitations
1. Synthetic simulation physics cannot capture full 3D soil heterogeneity, preferential flow, or microclimate advection.
2. Expected-range intervals and reliability thresholds require empirical recalibration before any real-world sensor deployment.
3. Simulated weather forecast uncertainty uses parametric noise rather than numerical weather prediction ensembles.
4. Synthetic benchmark improvements demonstrate algorithmic consistency under simulation assumptions, not guaranteed real-world water savings.
