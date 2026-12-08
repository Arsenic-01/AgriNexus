from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from app.core.config import get_settings


def generate_job_plots(
    job_id: str,
    field_history: list[dict[str, Any]],
    sensor_readings: list[dict[str, Any]],
    sensor_predictions: list[dict[str, Any]],
    tank_ledger: list[dict[str, Any]],
    field_summaries: list[dict[str, Any]],
    classification_metrics: dict[str, Any],
    fields_meta: dict[str, dict[str, Any]],
) -> dict[str, str]:
    """
    Generate Matplotlib research plots for a completed simulation job.
    Returns map {plot_key: absolute_png_path}.
    """
    out_dir = get_settings().reports_dir / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    plots: dict[str, str] = {}

    # 1. Soil Moisture Over Time
    if field_history:
        fig, ax = plt.subplots(figsize=(9, 4.5), dpi=130)
        by_field: dict[str, list[dict[str, Any]]] = {}
        for row in field_history:
            by_field.setdefault(str(row["field_id"]), []).append(row)
        for fid, rows in by_field.items():
            rows.sort(key=lambda r: r["tick"])
            ticks = [r["tick"] for r in rows]
            vwc_pct = [r["true_vwc"] * 100.0 for r in rows]
            label = fields_meta.get(fid, {}).get("name", fid[:8])
            ax.plot(ticks, vwc_pct, label=label, linewidth=1.6)
        ax.set_title("Simulated Root-Zone Soil Moisture (% VWC) Over Time")
        ax.set_xlabel("Simulation Tick")
        ax.set_ylabel("Soil Moisture (% VWC)")
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8, loc="best")
        fig.tight_layout()
        p = out_dir / "soil_moisture_timeseries.png"
        fig.savefig(p)
        plt.close(fig)
        plots["soil_moisture_timeseries"] = str(p)

    # 2. Observed vs Expected Sensor Readings (first soil moisture sensor with predictions)
    if sensor_predictions:
        by_sensor: dict[str, list[dict[str, Any]]] = {}
        for row in sensor_predictions:
            by_sensor.setdefault(str(row["sensor_id"]), []).append(row)
        # Pick sensor with most invalid ticks or first sensor
        target_sid = max(
            by_sensor.keys(),
            key=lambda k: sum(1 for r in by_sensor[k] if r["validity_label"] == "INVALID"),
        )
        preds_s = sorted(by_sensor[target_sid], key=lambda r: r["tick"])
        obs_map = {r["tick"]: r["observed_value"] for r in sensor_readings if str(r["sensor_id"]) == target_sid}
        ticks = [r["tick"] for r in preds_s]
        exp = [r["expected_value"] for r in preds_s]
        lo = [r["lower_bound"] for r in preds_s]
        hi = [r["upper_bound"] for r in preds_s]
        obs = [obs_map.get(t, np.nan) for t in ticks]

        fig, ax = plt.subplots(figsize=(9, 4.2), dpi=130)
        ax.fill_between(ticks, lo, hi, alpha=0.2, color="#2e7d32", label="Expected Range")
        ax.plot(ticks, exp, color="#1b5e20", linewidth=1.5, label="Expected Value")
        ax.plot(ticks, obs, color="#d84315", linestyle="--", linewidth=1.3, label="Observed Reading")
        ax.set_title(f"Observed vs Expected Sensor Readings ({target_sid[:8]})")
        ax.set_xlabel("Simulation Tick")
        ax.set_ylabel("Reading Value")
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8)
        fig.tight_layout()
        p = out_dir / "observed_vs_expected_sensors.png"
        fig.savefig(p)
        plt.close(fig)
        plots["observed_vs_expected_sensors"] = str(p)

        # 3. Sensor Reliability Over Time
        fig, ax = plt.subplots(figsize=(9, 3.8), dpi=130)
        for sid, rows in list(by_sensor.items())[:6]:
            rows.sort(key=lambda r: r["tick"])
            ax.plot([r["tick"] for r in rows], [r["reliability_score"] for r in rows], label=sid[:8], linewidth=1.3)
        ax.axhline(60, color="#ed6c02", linestyle=":", linewidth=1.0, label="Degraded Threshold (60)")
        ax.set_ylim(-5, 105)
        ax.set_title("Sensor Reliability Scores Over Time")
        ax.set_xlabel("Simulation Tick")
        ax.set_ylabel("Reliability (0-100)")
        ax.grid(alpha=0.25)
        ax.legend(fontsize=7, ncol=2)
        fig.tight_layout()
        p = out_dir / "sensor_reliability_over_time.png"
        fig.savefig(p)
        plt.close(fig)
        plots["sensor_reliability_over_time"] = str(p)

    # 4. Tank Balance Over Time
    if tank_ledger:
        fig, ax = plt.subplots(figsize=(9, 4.0), dpi=130)
        ticks = [r["event_tick"] for r in tank_ledger]
        phys = [r["physical_balance_after"] for r in tank_ledger]
        res = [r["reserved_balance_after"] for r in tank_ledger]
        avail = [r["available_unreserved_after"] for r in tank_ledger]
        ax.step(ticks, phys, where="post", label="Physical Balance (L)", linewidth=1.8, color="#1565c0")
        ax.step(ticks, res, where="post", label="Reserved Balance (L)", linewidth=1.5, color="#ef6c00")
        ax.step(ticks, avail, where="post", label="Available Unreserved (L)", linewidth=1.5, color="#2e7d32")
        ax.set_title("Water Tank Ledger Balance Over Time")
        ax.set_xlabel("Simulation Tick")
        ax.set_ylabel("Volume (Litres)")
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8)
        fig.tight_layout()
        p = out_dir / "tank_balance_over_time.png"
        fig.savefig(p)
        plt.close(fig)
        plots["tank_balance_over_time"] = str(p)

    # 5. Field-Wise Water Consumption & Unmet Demand
    if field_summaries:
        fig, ax = plt.subplots(figsize=(8.5, 4.0), dpi=130)
        names = [fs["field_name"][:18] for fs in field_summaries]
        consumed = [fs["water_consumed_l"] for fs in field_summaries]
        unmet = [fs["unmet_demand_l"] for fs in field_summaries]
        x = np.arange(len(names))
        w = 0.36
        ax.bar(x - w / 2, consumed, width=w, label="Water Consumed (L)", color="#2e7d32")
        ax.bar(x + w / 2, unmet, width=w, label="End Unmet Demand (L)", color="#c62828")
        ax.set_xticks(x)
        ax.set_xticklabels(names, rotation=20, ha="right", fontsize=8)
        ax.set_title("Field-Wise Water Consumption vs Unmet Demand")
        ax.set_ylabel("Litres")
        ax.grid(axis="y", alpha=0.25)
        ax.legend(fontsize=8)
        fig.tight_layout()
        p = out_dir / "field_water_consumption.png"
        fig.savefig(p)
        plt.close(fig)
        plots["field_water_consumption"] = str(p)

    # 6. Fault Classification Confusion Matrix
    cm = np.array([
        [classification_metrics.get("tn", 0), classification_metrics.get("fp", 0)],
        [classification_metrics.get("fn", 0), classification_metrics.get("tp", 0)],
    ])
    fig, ax = plt.subplots(figsize=(4.5, 4.0), dpi=130)
    im = ax.imshow(cm, cmap="Greens")
    ax.set_xticks([0, 1])
    ax.set_yticks([0, 1])
    ax.set_xticklabels(["Pred Healthy", "Pred Faulty"])
    ax.set_yticklabels(["True Healthy", "True Faulty"])
    for i in range(2):
        for j in range(2):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center", color="black", fontsize=11, fontweight="bold")
    ax.set_title("Sensor Fault Detection Confusion Matrix")
    fig.colorbar(im, ax=ax, fraction=0.046)
    fig.tight_layout()
    p = out_dir / "confusion_matrix.png"
    fig.savefig(p)
    plt.close(fig)
    plots["confusion_matrix"] = str(p)

    return plots


def generate_benchmark_plot(benchmark_id: str, aggregated: list[dict[str, Any]]) -> str:
    out_dir = get_settings().reports_dir / f"benchmark_{benchmark_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.0), dpi=130)

    algos = [row["algorithm"] for row in aggregated]
    consumed = [row["mean_water_consumed_l"] for row in aggregated]
    missed = [row["mean_missed_irrigation_ticks"] for row in aggregated]
    compliance = [row["mean_target_compliance_pct"] for row in aggregated]

    axes[0].bar(algos, consumed, color=["#607d8b", "#ef6c00", "#2e7d32"])
    axes[0].set_title("Mean Water Consumed (L)")
    axes[0].tick_params(axis="x", rotation=15, labelsize=8)

    axes[1].bar(algos, missed, color=["#607d8b", "#ef6c00", "#2e7d32"])
    axes[1].set_title("Mean Missed Irrigation Ticks")
    axes[1].tick_params(axis="x", rotation=15, labelsize=8)

    axes[2].bar(algos, compliance, color=["#607d8b", "#ef6c00", "#2e7d32"])
    axes[2].set_title("Target Moisture Compliance (%)")
    axes[2].tick_params(axis="x", rotation=15, labelsize=8)

    fig.suptitle("Baseline A vs Baseline B vs Apollo AgriNexus")
    fig.tight_layout()
    p = out_dir / "baseline_comparison.png"
    fig.savefig(p)
    plt.close(fig)
    return str(p)


def export_rows_to_csv(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
