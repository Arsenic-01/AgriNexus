from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import torch
import torch.nn as nn

from app.core.config import get_settings


def _fast_rf_predict_reg(model: Any, x_f32: np.ndarray) -> np.ndarray:
    """Evaluate RandomForestRegressor trees directly without joblib dispatch overhead."""
    estimators = getattr(model, "estimators_", None)
    if estimators and all(hasattr(est, "tree_") for est in estimators):
        total = np.zeros(x_f32.shape[0], dtype=np.float64)
        for est in estimators:
            total += est.tree_.predict(x_f32)[:, 0]
        return total / len(estimators)
    return model.predict(x_f32)


def _fast_rf_predict_proba1(model: Any, x_f32: np.ndarray) -> np.ndarray:
    """Evaluate RandomForestClassifier class-1 probabilities without joblib overhead."""
    estimators = getattr(model, "estimators_", None)
    if estimators and all(hasattr(est, "tree_") for est in estimators):
        total = np.zeros(x_f32.shape[0], dtype=np.float64)
        for est in estimators:
            counts = est.tree_.predict(x_f32)
            denom = np.maximum(counts.sum(axis=1), 1e-12)
            total += counts[:, 1] / denom
        return total / len(estimators)
    return model.predict_proba(x_f32)[:, 1]


class SoilMoistureGRU(nn.Module):
    """
    PyTorch GRU sequence model for multi-horizon soil moisture forecasting.
    Processes a historical window of [vwc, temp, hum, rain, wind, irr_mm]
    and fuses with static/forecast conditioning features.
    """

    def __init__(self, seq_dim: int = 6, cond_dim: int = 8, hidden_dim: int = 48) -> None:
        super().__init__()
        self.gru = nn.GRU(input_size=seq_dim, hidden_size=hidden_dim, num_layers=2, batch_first=True, dropout=0.1)
        self.head = nn.Sequential(
            nn.Linear(hidden_dim + cond_dim, 48),
            nn.ReLU(),
            nn.Linear(48, 1),
        )

    def forward(self, seq_x: torch.Tensor, cond_x: torch.Tensor) -> torch.Tensor:
        out, _ = self.gru(seq_x)
        last_h = out[:, -1, :]
        fused = torch.cat([last_h, cond_x], dim=-1)
        delta_vwc = self.head(fused)
        # Predict residual delta over last observed VWC (seq_x[:, -1, 0])
        base_vwc = seq_x[:, -1, 0:1]
        return torch.clamp(base_vwc + delta_vwc, 0.03, 0.65)


class ModelRegistry:
    """
    Loads trained Scikit-learn and PyTorch artifacts from backend/artifacts/models.
    When trained artifacts are absent, clearly marks status as 'deterministic_fallback'
    and never fabricates ML metrics.
    """

    def __init__(self, models_dir: Path | None = None) -> None:
        self.models_dir = models_dir or get_settings().models_dir
        self.manifest: dict[str, Any] = {}
        self.range_model: Any = None
        self.range_residual_q90: float = 2.4
        self.validity_model: Any = None
        self.forecast_sklearn_model: Any = None
        self.forecast_gru_model: SoilMoistureGRU | None = None
        self.forecast_gru_norm: dict[str, Any] | None = None
        self.load()

    def load(self) -> None:
        manifest_path = self.models_dir / "manifest.json"
        if not manifest_path.exists():
            self.manifest = {"status": "training_required", "versions": {}}
            return
        try:
            self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            range_path = self.models_dir / "expected_range_model.pkl"
            val_path = self.models_dir / "sensor_validity_model.pkl"
            fc_sk_path = self.models_dir / "soil_forecast_sklearn.pkl"
            fc_gru_path = self.models_dir / "soil_forecast_gru.pt"

            if range_path.exists():
                bundle = joblib.load(range_path)
                self.range_model = bundle["model"]
                if hasattr(self.range_model, "n_jobs"):
                    self.range_model.n_jobs = 1
                self.range_residual_q90 = float(bundle.get("q90_half_width", 2.4))
            if val_path.exists():
                self.validity_model = joblib.load(val_path)
                if hasattr(self.validity_model, "n_jobs"):
                    self.validity_model.n_jobs = 1
            if fc_sk_path.exists():
                self.forecast_sklearn_model = joblib.load(fc_sk_path)
                if hasattr(self.forecast_sklearn_model, "n_jobs"):
                    self.forecast_sklearn_model.n_jobs = 1
            if fc_gru_path.exists():
                ckpt = torch.load(fc_gru_path, map_location="cpu", weights_only=False)
                model = SoilMoistureGRU(
                    seq_dim=ckpt["seq_dim"],
                    cond_dim=ckpt["cond_dim"],
                    hidden_dim=ckpt["hidden_dim"],
                )
                model.load_state_dict(ckpt["state_dict"])
                model.eval()
                self.forecast_gru_model = model
                self.forecast_gru_norm = ckpt.get("norm", {})
        except Exception as exc:
            self.manifest = {"status": "load_error", "error": str(exc), "versions": {}}

    @property
    def is_trained(self) -> bool:
        return (
            self.range_model is not None
            and self.validity_model is not None
            and self.forecast_sklearn_model is not None
        )

    def active_versions(self) -> dict[str, str]:
        if not self.is_trained:
            return {
                "expected_range": "deterministic-fallback-v1",
                "sensor_validity": "deterministic-fallback-v1",
                "soil_moisture_forecast": "deterministic-fallback-v1",
            }
        return dict(self.manifest.get("versions", {}))

    def predict_expected_range_batch(
        self,
        features_list: list[list[float]],
        sensor_types: list[str],
        prev_reliables: list[list[float]],
        rain_obs: float,
        recent_irrs: list[float],
    ) -> list[tuple[float, float, float, float]]:
        if not features_list:
            return []
        if self.range_model is not None:
            x = np.asarray(features_list, dtype=np.float32)
            preds = _fast_rf_predict_reg(self.range_model, x)
            out: list[tuple[float, float, float, float]] = []
            min_hw = {
                "soil_moisture": 2.4,
                "temperature": 2.6,
                "humidity": 6.5,
            }
            for pred, stype in zip(preds, sensor_types):
                half_w = max(min_hw.get(stype, 2.5), self.range_residual_q90 * (1.25 if stype != "soil_moisture" else 1.0))
                p = float(pred)
                out.append((round(p, 3), round(p - half_w, 3), round(p + half_w, 3), round(half_w, 3)))
            return out
        return [
            self.predict_expected_range(f, st, pr, rain_obs, ri)
            for f, st, pr, ri in zip(features_list, sensor_types, prev_reliables, recent_irrs)
        ]

    def predict_validity_probability_batch(
        self,
        features_list: list[list[float]],
        is_missings: list[bool],
        observed_values: list[float | None],
        lowers: list[float],
        uppers: list[float],
    ) -> list[float]:
        if not features_list:
            return []
        if self.validity_model is not None:
            x = np.asarray(features_list, dtype=np.float32)
            probs = _fast_rf_predict_proba1(self.validity_model, x)
            return [
                0.02 if (miss or obs is None) else round(float(p), 4)
                for p, miss, obs in zip(probs, is_missings, observed_values)
            ]
        return [
            self.predict_validity_probability(f, m, o, lo, hi)
            for f, m, o, lo, hi in zip(features_list, is_missings, observed_values, lowers, uppers)
        ]

    def predict_expected_range(
        self,
        features: list[float],
        sensor_type: str,
        prev_reliable: list[float],
        rain_obs: float,
        recent_irr_l: float,
    ) -> tuple[float, float, float, float]:
        if self.range_model is not None:
            x = np.asarray([features], dtype=np.float32)
            pred = float(_fast_rf_predict_reg(self.range_model, x)[0])
            # Scale uncertainty slightly by sensor type if non-soil-moisture
            scale = 1.0 if sensor_type == "soil_moisture" else 1.25
            half_w = max(0.8, self.range_residual_q90 * scale)
            return round(pred, 3), round(pred - half_w, 3), round(pred + half_w, 3), round(half_w, 3)

        # Honest deterministic physics-informed fallback when models haven't been trained
        base = prev_reliable[-1] if prev_reliable else features[1]
        if sensor_type == "soil_moisture":
            expected = base + 0.15 * rain_obs + (0.04 if recent_irr_l > 0 else -0.04)
            half_w = 2.6
        else:
            expected = base
            half_w = 3.5
        return round(expected, 3), round(expected - half_w, 3), round(expected + half_w, 3), half_w

    def predict_validity_probability(
        self,
        features: list[float],
        is_missing: bool,
        observed_value: float | None,
        lower_bound: float,
        upper_bound: float,
    ) -> float:
        if is_missing or observed_value is None:
            return 0.02
        if self.validity_model is not None:
            x = np.asarray([features], dtype=np.float32)
            prob1 = float(_fast_rf_predict_proba1(self.validity_model, x)[0])
            # class 1 = VALID
            return round(prob1, 4)

        # Honest deterministic fallback
        if lower_bound <= observed_value <= upper_bound:
            return 0.92
        half_w = max(0.5, (upper_bound - lower_bound) * 0.5)
        dist = min(abs(observed_value - lower_bound), abs(observed_value - upper_bound)) / half_w
        return round(max(0.05, 0.65 - 0.35 * dist), 4)

    def predict_future_soil_moisture(
        self,
        features: list[float],
        seq_window: list[list[float]] | None = None,
        cond_vec: list[float] | None = None,
        prefer_gru: bool = False,
    ) -> tuple[float, float, float, str]:
        """
        Predict future VWC (fraction 0..1), lower bound, upper bound, and model version tag.
        """
        current_vwc = features[0]
        horizon_h = features[16]

        if prefer_gru and self.forecast_gru_model is not None and seq_window is not None and cond_vec is not None:
            with torch.no_grad():
                sx = torch.tensor([seq_window], dtype=torch.float32)
                cx = torch.tensor([cond_vec], dtype=torch.float32)
                pred = float(self.forecast_gru_model(sx, cx).item())
            rmse = float(self.manifest.get("metrics", {}).get("soil_moisture_forecast", {}).get("gru_rmse", 0.015))
            margin = max(0.008, rmse * (1.0 + 0.04 * horizon_h))
            return round(pred, 4), round(max(0.04, pred - margin), 4), round(min(0.60, pred + margin), 4), self.active_versions().get("soil_moisture_forecast", "gru-v1")

        if self.forecast_sklearn_model is not None:
            x = np.asarray([features], dtype=float)
            pred = float(np.clip(self.forecast_sklearn_model.predict(x)[0], 0.04, 0.60))
            rmse = float(self.manifest.get("metrics", {}).get("soil_moisture_forecast", {}).get("deployed_rmse", 0.014))
            margin = max(0.008, rmse * (1.0 + 0.04 * horizon_h))
            return round(pred, 4), round(max(0.04, pred - margin), 4), round(min(0.60, pred + margin), 4), self.active_versions().get("soil_moisture_forecast", "gbr-v1")

        # Deterministic water-balance projection fallback
        forecast_rain = features[7]
        planned_irr = features[11]
        kc = features[12]
        root_depth_mm = max(200.0, features[15] * 1000.0)
        et_est_mm = kc * 0.22 * horizon_h
        delta_vwc = (forecast_rain * 0.85 + planned_irr * 0.85 - et_est_mm) / root_depth_mm
        pred = float(np.clip(current_vwc + delta_vwc, 0.05, 0.55))
        margin = 0.012 + 0.001 * horizon_h
        return round(pred, 4), round(max(0.04, pred - margin), 4), round(min(0.60, pred + margin), 4), "deterministic-fallback-v1"
