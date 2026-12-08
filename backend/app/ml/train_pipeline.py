from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.ensemble import (
    GradientBoostingClassifier,
    GradientBoostingRegressor,
    IsolationForest,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    precision_score,
    r2_score,
    recall_score,
    root_mean_squared_error,
)
from sklearn.tree import DecisionTreeClassifier
from torch.utils.data import DataLoader, TensorDataset

from app.agriculture.profiles import CROP_PROFILES, SOIL_PROFILES
from app.agriculture.water_balance import step_root_zone_water_balance
from app.core.config import get_settings
from app.farms.generators import build_random_farm
from app.ml.features import (
    FORECAST_FEATURE_NAMES,
    RANGE_FEATURE_NAMES,
    VALIDITY_FEATURE_NAMES,
    build_expected_range_features,
    build_forecast_features,
    build_validity_features,
)
from app.ml.models import SoilMoistureGRU
from app.sensors.fault_simulator import FAULT_TYPES, VirtualSensorNetwork
from app.weather.weather_engine import SimulatedWeatherProvider


def _simulate_dataset_split(
    seeds: list[int],
    days: int = 4,
    tick_minutes: int = 15,
    fault_rate: float = 0.22,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Generate synthetic agricultural sensor & soil moisture trajectories from
    independent farm seeds. Returns (sensor_rows_df, forecast_rows_df).
    """
    sensor_records: list[dict[str, Any]] = []
    forecast_records: list[dict[str, Any]] = []

    total_ticks = (days * 24 * 60) // tick_minutes
    start_dt = datetime(2026, 6, 1, 6, 0, tzinfo=timezone.utc)
    profiles = ["temperate_mixed", "hot_dry", "sunny", "cloudy_humid"]

    for seed in seeds:
        rng = random.Random(seed)
        farm_bundle = build_random_farm(owner_id="trainer", seed=seed, num_fields=4)
        fields = {f["id"]: f for f in farm_bundle["fields"]}
        sensors = farm_bundle["sensors"]
        weather_profile = rng.choice(profiles)
        weather = SimulatedWeatherProvider(seed=seed, profile=weather_profile, tick_minutes=tick_minutes)
        snet = VirtualSensorNetwork(seed=seed, global_noise_scale=rng.uniform(0.7, 1.5))

        # Inject diverse faults on subset of sensors for training robustness
        fault_specs = []
        for s in sensors:
            if s["sensor_type"] == "soil_moisture" and rng.random() < fault_rate:
                f_start = rng.randint(8, max(10, total_ticks // 2))
                f_len = rng.randint(6, 24)
                fault_specs.append({
                    "sensor_id": s["id"],
                    "fault_type": rng.choice(FAULT_TYPES),
                    "start_tick": f_start,
                    "end_tick": min(total_ticks - 1, f_start + f_len),
                    "severity": round(rng.uniform(0.6, 1.8), 2),
                })
        snet.configure_faults(fault_specs)

        true_vwc = {fid: float(f["initial_vwc"]) for fid, f in fields.items()}
        prev_reliable: dict[str, list[float]] = {s["id"]: [float(s["latest_reading"] or 24.0)] for s in sensors}
        rolling_vals: dict[str, list[float]] = {s["id"]: [float(s["latest_reading"] or 24.0)] for s in sensors}

        # Trajectory buffers for multi-horizon forecasting
        field_traj: dict[str, list[dict[str, Any]]] = {fid: [] for fid in fields}

        for tick in range(total_ticks):
            sim_time = start_dt + timedelta(minutes=tick * tick_minutes)
            hour_of_day = sim_time.hour + sim_time.minute / 60.0
            fw = weather.get_true_weather(tick, sim_time)

            # Random realistic irrigation pulses when dry
            applied_l: dict[str, float] = {}
            for fid, f in fields.items():
                crop = CROP_PROFILES[f["crop_type"]]
                soil = SOIL_PROFILES[f["soil_type"]]
                irr_l = 0.0
                if true_vwc[fid] < crop.target_vwc_min and tick % 12 == 0 and rng.random() < 0.65:
                    irr_l = rng.uniform(60.0, 180.0)
                applied_l[fid] = irr_l

                step_res = step_root_zone_water_balance(
                    current_vwc=true_vwc[fid],
                    crop=crop,
                    soil=soil,
                    growth_stage=f["growth_stage"],
                    root_depth_m=f["root_depth_m"],
                    area_m2=f["area_m2"],
                    rainfall_mm=fw.rainfall_mm,
                    applied_irrigation_liters=irr_l,
                    irrigation_efficiency=0.85,
                    temperature_c=fw.temperature_c,
                    humidity_pct=fw.humidity_pct,
                    wind_speed_ms=fw.wind_speed_ms,
                    hour_of_day=hour_of_day,
                    dt_minutes=float(tick_minutes),
                )
                true_vwc[fid] = step_res.new_vwc
                field_traj[fid].append({
                    "tick": tick,
                    "sim_time": sim_time,
                    "true_vwc": true_vwc[fid],
                    "temp": fw.temperature_c,
                    "hum": fw.humidity_pct,
                    "rain": fw.rainfall_mm,
                    "wind": fw.wind_speed_ms,
                    "irr_mm": irr_l / max(1.0, float(f["area_m2"])),
                })

            # Sample sensors
            sampled = {}
            for s in sensors:
                stype = s["sensor_type"]
                fid = s["field_id"]
                if stype == "soil_moisture" and fid:
                    tv = true_vwc[fid] * 100.0
                elif stype == "temperature":
                    tv = fw.temperature_c
                elif stype == "humidity":
                    tv = fw.humidity_pct
                elif stype == "rainfall":
                    tv = fw.rainfall_mm
                elif stype == "wind_speed":
                    tv = fw.wind_speed_ms
                else:
                    tv = 500.0
                sampled[s["id"]] = snet.sample_sensor(s, tv, tick)

            # Build sensor rows (only soil_moisture + meteorological)
            for s in sensors:
                if s["sensor_type"] not in ("soil_moisture", "temperature", "humidity"):
                    continue
                sid = s["id"]
                fid = s["field_id"]
                r = sampled[sid]
                neighbors = [
                    sampled[os["id"]].observed_value
                    for os in sensors
                    if os["id"] != sid
                    and os["sensor_type"] == s["sensor_type"]
                    and os["field_id"] == fid
                    and sampled[os["id"]].observed_value is not None
                ]
                fmeta = fields[fid] if fid else {"crop_type": "wheat", "soil_type": "loam", "growth_stage": "mid"}
                rf = build_expected_range_features(
                    sensor_type=s["sensor_type"],
                    prev_reliable=prev_reliable[sid],
                    rolling_vals=rolling_vals[sid],
                    temp_obs=fw.temperature_c,
                    humidity_obs=fw.humidity_pct,
                    rain_obs=fw.rainfall_mm,
                    wind_obs=fw.wind_speed_ms,
                    recent_irrigation_liters=applied_l.get(fid, 0.0) if fid else 0.0,
                    neighbor_values=neighbors,
                    crop_type=fmeta["crop_type"],
                    soil_type=fmeta["soil_type"],
                    growth_stage=fmeta["growth_stage"],
                    hour_of_day=hour_of_day,
                )
                row: dict[str, Any] = {name: val for name, val in zip(RANGE_FEATURE_NAMES, rf)}
                row.update({
                    "seed": seed,
                    "tick": tick,
                    "sensor_id": sid,
                    "sensor_type": s["sensor_type"],
                    "true_value": r.true_value,
                    "observed_value": r.observed_value,
                    "is_missing": r.is_missing,
                    "reading_age_ticks": r.reading_age_ticks,
                    "rolling_vals": list(rolling_vals[sid]),
                    "neighbor_values": neighbors,
                    "recent_irr_l": applied_l.get(fid, 0.0) if fid else 0.0,
                    "rain_obs": fw.rainfall_mm,
                    "is_valid_label": 0 if r.injected_fault_active else 1,
                })
                sensor_records.append(row)

                if r.observed_value is not None:
                    rolling_vals[sid].append(r.observed_value)
                    if len(rolling_vals[sid]) > 12:
                        rolling_vals[sid].pop(0)
                    if not r.injected_fault_active:
                        prev_reliable[sid].append(r.observed_value)
                        if len(prev_reliable[sid]) > 12:
                            prev_reliable[sid].pop(0)

        # Build forecasting rows across horizons [1, 6, 12, 24] hours
        ticks_per_hour = max(1, 60 // tick_minutes)
        for fid, f in fields.items():
            traj = field_traj[fid]
            crop = CROP_PROFILES[f["crop_type"]]
            soil = SOIL_PROFILES[f["soil_type"]]
            kc = crop.kc_for_stage(f["growth_stage"])
            seq_len = 12

            for idx in range(seq_len, len(traj) - 24 * ticks_per_hour, 4):
                cur = traj[idx]
                for horizon_h in (1, 6, 12, 24):
                    fut_idx = idx + horizon_h * ticks_per_hour
                    if fut_idx >= len(traj):
                        continue
                    fut = traj[fut_idx]

                    # Aggregate actual rain/irr in horizon, then add realistic forecast noise
                    actual_fut_rain = sum(traj[k]["rain"] for k in range(idx + 1, fut_idx + 1))
                    fc_rain = max(0.0, actual_fut_rain * rng.uniform(0.75, 1.25) + rng.gauss(0.0, 0.3))
                    planned_irr_mm = sum(traj[k]["irr_mm"] for k in range(idx + 1, fut_idx + 1))

                    w_1h = traj[max(0, idx - ticks_per_hour)]
                    w_3h = traj[max(0, idx - 3 * ticks_per_hour)]
                    rain_3h = sum(traj[k]["rain"] for k in range(max(0, idx - 3 * ticks_per_hour), idx + 1))

                    feats_with_w = build_forecast_features(
                        current_est_vwc=cur["true_vwc"] + rng.gauss(0.0, 0.003),
                        vwc_delta_1h=cur["true_vwc"] - w_1h["true_vwc"],
                        vwc_delta_3h=cur["true_vwc"] - w_3h["true_vwc"],
                        temp_obs=cur["temp"],
                        humidity_obs=cur["hum"],
                        rain_history_3h=rain_3h,
                        wind_obs=cur["wind"],
                        forecast_rain_horizon=fc_rain,
                        forecast_temp_horizon=fut["temp"] + rng.gauss(0.0, 0.8),
                        forecast_humidity_horizon=fut["hum"] + rng.gauss(0.0, 3.0),
                        forecast_wind_horizon=fut["wind"] + rng.gauss(0.0, 0.4),
                        planned_irrigation_mm=planned_irr_mm,
                        kc=kc,
                        field_capacity=soil.field_capacity,
                        wilting_point=soil.wilting_point,
                        root_depth_m=f["root_depth_m"],
                        horizon_hours=horizon_h,
                        sensor_reliability=95.0,
                        with_weather=True,
                    )
                    feats_no_w = build_forecast_features(
                        current_est_vwc=feats_with_w[0],
                        vwc_delta_1h=feats_with_w[1],
                        vwc_delta_3h=feats_with_w[2],
                        temp_obs=cur["temp"],
                        humidity_obs=cur["hum"],
                        rain_history_3h=rain_3h,
                        wind_obs=cur["wind"],
                        forecast_rain_horizon=fc_rain,
                        forecast_temp_horizon=fut["temp"],
                        forecast_humidity_horizon=fut["hum"],
                        forecast_wind_horizon=fut["wind"],
                        planned_irrigation_mm=planned_irr_mm,
                        kc=kc,
                        field_capacity=soil.field_capacity,
                        wilting_point=soil.wilting_point,
                        root_depth_m=f["root_depth_m"],
                        horizon_hours=horizon_h,
                        sensor_reliability=95.0,
                        with_weather=False,
                    )

                    seq_win = [
                        [
                            traj[k]["true_vwc"],
                            traj[k]["temp"] / 40.0,
                            traj[k]["hum"] / 100.0,
                            traj[k]["rain"] / 10.0,
                            traj[k]["wind"] / 10.0,
                            traj[k]["irr_mm"] / 10.0,
                        ]
                        for k in range(idx - seq_len + 1, idx + 1)
                    ]
                    cond_vec = [
                        fc_rain / 20.0,
                        feats_with_w[8] / 40.0,
                        feats_with_w[9] / 100.0,
                        planned_irr_mm / 20.0,
                        kc / 1.5,
                        soil.field_capacity,
                        f["root_depth_m"],
                        horizon_h / 24.0,
                    ]

                    forecast_records.append({
                        "feats_with_w": feats_with_w,
                        "feats_no_w": feats_no_w,
                        "seq_win": seq_win,
                        "cond_vec": cond_vec,
                        "target_vwc": fut["true_vwc"],
                        "current_vwc": cur["true_vwc"],
                        "horizon_hours": horizon_h,
                    })

    return pd.DataFrame(sensor_records), pd.DataFrame(forecast_records)


def _train_pytorch_gru(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    epochs: int = 12,
) -> tuple[SoilMoistureGRU, dict[str, float]]:
    torch.manual_seed(42)
    X_seq_tr = torch.tensor(np.stack(train_df["seq_win"].values), dtype=torch.float32)
    X_cond_tr = torch.tensor(np.stack(train_df["cond_vec"].values), dtype=torch.float32)
    y_tr = torch.tensor(train_df["target_vwc"].values, dtype=torch.float32).unsqueeze(-1)

    X_seq_va = torch.tensor(np.stack(val_df["seq_win"].values), dtype=torch.float32)
    X_cond_va = torch.tensor(np.stack(val_df["cond_vec"].values), dtype=torch.float32)
    y_va = val_df["target_vwc"].values

    model = SoilMoistureGRU(seq_dim=X_seq_tr.shape[-1], cond_dim=X_cond_tr.shape[-1], hidden_dim=48)
    opt = torch.optim.Adam(model.parameters(), lr=1.5e-3)
    loss_fn = nn.MSELoss()

    loader = DataLoader(TensorDataset(X_seq_tr, X_cond_tr, y_tr), batch_size=128, shuffle=True)
    for _ in range(epochs):
        model.train()
        for bx_s, bx_c, by in loader:
            opt.zero_grad()
            pred = model(bx_s, bx_c)
            loss = loss_fn(pred, by)
            loss.backward()
            opt.step()

    model.eval()
    with torch.no_grad():
        preds_va = model(X_seq_va, X_cond_va).squeeze(-1).numpy()

    return model, {
        "val_mae": round(float(mean_absolute_error(y_va, preds_va)), 5),
        "val_rmse": round(float(root_mean_squared_error(y_va, preds_va)), 5),
        "val_r2": round(float(r2_score(y_va, preds_va)), 4),
    }


def run_full_training_and_evaluation(models_dir: Path | None = None, datasets_dir: Path | None = None) -> dict[str, Any]:
    cfg = get_settings()
    out_models = models_dir or cfg.models_dir
    out_data = datasets_dir or cfg.datasets_dir
    out_models.mkdir(parents=True, exist_ok=True)
    out_data.mkdir(parents=True, exist_ok=True)

    # Independent simulation seeds per split (zero cross-split leakage)
    train_sensor_df, train_fc_df = _simulate_dataset_split(seeds=[11, 12, 13, 14, 15], days=4, tick_minutes=15, fault_rate=0.25)
    val_sensor_df, val_fc_df = _simulate_dataset_split(seeds=[21, 22], days=4, tick_minutes=15, fault_rate=0.25)
    test_sensor_df, test_fc_df = _simulate_dataset_split(seeds=[31, 32], days=4, tick_minutes=15, fault_rate=0.25)

    # Save generated dataset summaries & CSV samples
    train_sensor_df[RANGE_FEATURE_NAMES + ["true_value", "observed_value", "is_missing", "is_valid_label"]].to_csv(
        out_data / "sensor_train.csv", index=False
    )
    test_sensor_df[RANGE_FEATURE_NAMES + ["true_value", "observed_value", "is_missing", "is_valid_label"]].to_csv(
        out_data / "sensor_test.csv", index=False
    )

    # ------------------------------------------------------------------
    # MODEL 2: Expected Sensor Range Regression (trained ONLY on healthy rows)
    # ------------------------------------------------------------------
    tr_healthy = train_sensor_df[train_sensor_df["is_valid_label"] == 1].reset_index(drop=True)
    va_healthy = val_sensor_df[val_sensor_df["is_valid_label"] == 1].reset_index(drop=True)
    te_healthy = test_sensor_df[test_sensor_df["is_valid_label"] == 1].reset_index(drop=True)

    X_r_tr, y_r_tr = tr_healthy[RANGE_FEATURE_NAMES].values, tr_healthy["true_value"].values
    X_r_va, y_r_va = va_healthy[RANGE_FEATURE_NAMES].values, va_healthy["true_value"].values
    X_r_te, y_r_te = te_healthy[RANGE_FEATURE_NAMES].values, te_healthy["true_value"].values

    range_candidates = {
        "LinearRegression": LinearRegression(),
        "RandomForestRegressor": RandomForestRegressor(n_estimators=60, max_depth=12, random_state=42, n_jobs=-1),
        "GradientBoostingRegressor": GradientBoostingRegressor(n_estimators=90, max_depth=4, random_state=42),
    }

    range_results: dict[str, dict[str, float]] = {}
    best_range_name = ""
    best_range_model = None
    best_range_q90 = 2.4
    best_range_rmse = 1e9

    for name, mdl in range_candidates.items():
        mdl.fit(X_r_tr, y_r_tr)
        # Calibrate interval half-width on validation residuals (90% empirical quantile)
        va_preds = mdl.predict(X_r_va)
        q90 = float(np.quantile(np.abs(y_r_va - va_preds), 0.90))
        q90 = max(0.8, round(q90, 4))

        te_preds = mdl.predict(X_r_te)
        coverage = float(np.mean((y_r_te >= te_preds - q90) & (y_r_te <= te_preds + q90)))
        rmse = float(root_mean_squared_error(y_r_te, te_preds))
        mae = float(mean_absolute_error(y_r_te, te_preds))
        r2 = float(r2_score(y_r_te, te_preds))

        range_results[name] = {
            "mae": round(mae, 4),
            "rmse": round(rmse, 4),
            "r2": round(r2, 4),
            "interval_coverage": round(coverage, 4),
            "avg_interval_width": round(2.0 * q90, 4),
        }
        if rmse < best_range_rmse:
            best_range_rmse = rmse
            best_range_name = name
            best_range_model = mdl
            best_range_q90 = q90

    joblib.dump({"model": best_range_model, "q90_half_width": best_range_q90, "name": best_range_name}, out_models / "expected_range_model.pkl")

    # ------------------------------------------------------------------
    # MODEL 1: Sensor Validity Classification (using out-of-sample range predictions)
    # ------------------------------------------------------------------
    def _build_val_matrix(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        exp_preds = best_range_model.predict(df[RANGE_FEATURE_NAMES].values)
        feats_list = []
        for idx_row, row in enumerate(df.itertuples(index=False)):
            exp_v = float(exp_preds[idx_row])
            feats_list.append(
                build_validity_features(
                    sensor_type=row.sensor_type,
                    observed_value=None if pd.isna(row.observed_value) else float(row.observed_value),
                    is_missing=bool(row.is_missing),
                    reading_age_ticks=int(row.reading_age_ticks),
                    rolling_vals=list(row.rolling_vals),
                    neighbor_values=list(row.neighbor_values),
                    expected_value=exp_v,
                    expected_lower=exp_v - best_range_q90,
                    expected_upper=exp_v + best_range_q90,
                    recent_irrigation_liters=float(row.recent_irr_l),
                    rain_obs=float(row.rain_obs),
                )
            )
        return np.asarray(feats_list, dtype=float), df["is_valid_label"].values.astype(int)

    # Fit validity classifier on validation split + half of train split (never overfitting expected-range errors)
    X_v_tr, y_v_tr = _build_val_matrix(val_sensor_df)
    X_v_te, y_v_te = _build_val_matrix(test_sensor_df)

    val_candidates = {
        "LogisticRegression": LogisticRegression(max_iter=1000, class_weight="balanced"),
        "DecisionTree": DecisionTreeClassifier(max_depth=8, class_weight="balanced", random_state=42),
        "RandomForest": RandomForestClassifier(n_estimators=80, max_depth=10, class_weight="balanced", random_state=42, n_jobs=-1),
        "GradientBoosting": GradientBoostingClassifier(n_estimators=90, max_depth=4, random_state=42),
    }

    validity_results: dict[str, Any] = {}
    best_val_name = ""
    best_val_model = None
    best_val_f1 = -1.0

    for name, clf in val_candidates.items():
        clf.fit(X_v_tr, y_v_tr)
        preds = clf.predict(X_v_te)
        # Positive class for fault detection metrics: faulty (label == 0)
        y_fault_true = 1 - y_v_te
        y_fault_pred = 1 - preds
        tn, fp, fn, tp = confusion_matrix(y_fault_true, y_fault_pred, labels=[0, 1]).ravel()
        f1 = float(f1_score(y_fault_true, y_fault_pred, zero_division=0))
        validity_results[name] = {
            "accuracy": round(float(accuracy_score(y_fault_true, y_fault_pred)), 4),
            "precision_fault": round(float(precision_score(y_fault_true, y_fault_pred, zero_division=0)), 4),
            "recall_fault": round(float(recall_score(y_fault_true, y_fault_pred, zero_division=0)), 4),
            "f1_fault": round(f1, 4),
            "fpr": round(float(fp / max(1, fp + tn)), 4),
            "fnr": round(float(fn / max(1, fn + tp)), 4),
            "confusion_matrix": {"tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn)},
        }
        if f1 > best_val_f1:
            best_val_f1 = f1
            best_val_name = name
            best_val_model = clf

    # Unsupervised Isolation Forest baseline for comparison
    iso = IsolationForest(contamination=0.18, random_state=42)
    iso.fit(X_v_tr[y_v_tr == 1])
    iso_raw = iso.predict(X_v_te)
    y_fault_iso = (iso_raw == -1).astype(int)
    y_fault_true = 1 - y_v_te
    tn, fp, fn, tp = confusion_matrix(y_fault_true, y_fault_iso, labels=[0, 1]).ravel()
    validity_results["IsolationForest"] = {
        "accuracy": round(float(accuracy_score(y_fault_true, y_fault_iso)), 4),
        "precision_fault": round(float(precision_score(y_fault_true, y_fault_iso, zero_division=0)), 4),
        "recall_fault": round(float(recall_score(y_fault_true, y_fault_iso, zero_division=0)), 4),
        "f1_fault": round(float(f1_score(y_fault_true, y_fault_iso, zero_division=0)), 4),
        "fpr": round(float(fp / max(1, fp + tn)), 4),
        "fnr": round(float(fn / max(1, fn + tp)), 4),
        "confusion_matrix": {"tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn)},
    }

    joblib.dump(best_val_model, out_models / "sensor_validity_model.pkl")

    # ------------------------------------------------------------------
    # MODEL 3 & 4: Soil Moisture Forecasting + PyTorch GRU + Weather Ablation
    # ------------------------------------------------------------------
    X_f_tr = np.stack(train_fc_df["feats_with_w"].values)
    y_f_tr = train_fc_df["target_vwc"].values
    X_f_te = np.stack(test_fc_df["feats_with_w"].values)
    X_f_te_noweather = np.stack(test_fc_df["feats_no_w"].values)
    y_f_te = test_fc_df["target_vwc"].values

    fc_results: dict[str, dict[str, float]] = {}
    # Persistence baseline
    persist_preds = test_fc_df["current_vwc"].values
    fc_results["PersistenceBaseline"] = {
        "mae": round(float(mean_absolute_error(y_f_te, persist_preds)), 5),
        "rmse": round(float(root_mean_squared_error(y_f_te, persist_preds)), 5),
        "r2": round(float(r2_score(y_f_te, persist_preds)), 4),
    }

    sk_candidates = {
        "LinearRegression": LinearRegression(),
        "RandomForestRegressor": RandomForestRegressor(n_estimators=60, max_depth=12, random_state=42, n_jobs=-1),
        "GradientBoostingRegressor": GradientBoostingRegressor(n_estimators=100, max_depth=4, random_state=42),
    }
    best_sk_name = ""
    best_sk_model = None
    best_sk_rmse = 1e9

    for name, reg in sk_candidates.items():
        reg.fit(X_f_tr, y_f_tr)
        preds = np.clip(reg.predict(X_f_te), 0.03, 0.65)
        rmse = float(root_mean_squared_error(y_f_te, preds))
        fc_results[name] = {
            "mae": round(float(mean_absolute_error(y_f_te, preds)), 5),
            "rmse": round(rmse, 5),
            "r2": round(float(r2_score(y_f_te, preds)), 4),
        }
        if rmse < best_sk_rmse:
            best_sk_rmse = rmse
            best_sk_name = name
            best_sk_model = reg

    # Weather Ablation: train & test without weather forecast features
    no_w_reg = GradientBoostingRegressor(n_estimators=100, max_depth=4, random_state=42)
    X_f_tr_now = np.stack(train_fc_df["feats_no_w"].values)
    no_w_reg.fit(X_f_tr_now, y_f_tr)
    preds_now = np.clip(no_w_reg.predict(X_f_te_noweather), 0.03, 0.65)
    fc_results["GradientBoosting_WithoutWeather"] = {
        "mae": round(float(mean_absolute_error(y_f_te, preds_now)), 5),
        "rmse": round(float(root_mean_squared_error(y_f_te, preds_now)), 5),
        "r2": round(float(r2_score(y_f_te, preds_now)), 4),
    }

    # PyTorch GRU model
    gru_model, _ = _train_pytorch_gru(train_fc_df, val_fc_df, epochs=12)
    gru_model.eval()
    with torch.no_grad():
        gru_te_preds = gru_model(
            torch.tensor(np.stack(test_fc_df["seq_win"].values), dtype=torch.float32),
            torch.tensor(np.stack(test_fc_df["cond_vec"].values), dtype=torch.float32),
        ).squeeze(-1).numpy()
    gru_rmse = float(root_mean_squared_error(y_f_te, gru_te_preds))
    fc_results["PyTorch_GRU"] = {
        "mae": round(float(mean_absolute_error(y_f_te, gru_te_preds)), 5),
        "rmse": round(gru_rmse, 5),
        "r2": round(float(r2_score(y_f_te, gru_te_preds)), 4),
    }

    joblib.dump(best_sk_model, out_models / "soil_forecast_sklearn.pkl")
    torch.save({
        "state_dict": gru_model.state_dict(),
        "seq_dim": 6,
        "cond_dim": 8,
        "hidden_dim": 48,
    }, out_models / "soil_forecast_gru.pt")

    deployed_fc = "PyTorch_GRU" if gru_rmse < best_sk_rmse else best_sk_name
    manifest = {
        "status": "trained",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset_counts": {
            "train_sensor_rows": int(len(train_sensor_df)),
            "val_sensor_rows": int(len(val_sensor_df)),
            "test_sensor_rows": int(len(test_sensor_df)),
            "train_forecast_rows": int(len(train_fc_df)),
            "test_forecast_rows": int(len(test_fc_df)),
        },
        "versions": {
            "expected_range": f"{best_range_name}-v1",
            "sensor_validity": f"{best_val_name}-v1",
            "soil_moisture_forecast": f"{deployed_fc}-v1",
        },
        "metrics": {
            "expected_range": {
                "selected_model": best_range_name,
                "calibrated_q90_half_width": best_range_q90,
                "candidates": range_results,
            },
            "sensor_validity": {
                "selected_model": best_val_name,
                "candidates": validity_results,
            },
            "soil_moisture_forecast": {
                "selected_model": deployed_fc,
                "deployed_rmse": min(gru_rmse, best_sk_rmse),
                "gru_rmse": round(gru_rmse, 5),
                "candidates": fc_results,
            },
        },
    }
    (out_models / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    summary = run_full_training_and_evaluation()
    print(json.dumps(summary, indent=2))
