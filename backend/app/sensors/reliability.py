from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.agriculture.profiles import SENSOR_PHYSICAL_BOUNDS
from app.core.state_machines import SensorFaultStatus, SensorStatus


def reliability_band(score: float) -> str:
    if score >= 85.0:
        return "Reliable"
    if score >= 60.0:
        return "Degraded"
    if score >= 30.0:
        return "Unreliable"
    return "Critical"


@dataclass
class SensorAssessment:
    sensor_id: str
    expected_value: float
    lower_bound: float
    upper_bound: float
    uncertainty: float
    validity_label: str  # "VALID" | "INVALID"
    validity_probability: float
    confidence: float
    reliability_score: float
    band: str
    sensor_status: SensorStatus
    supporting_evidence: dict[str, Any]
    possible_cause: str
    suggested_solution: str


class SensorReliabilityEngine:
    """
    Combines physical bounds checks, expected-range regression outputs,
    ML validity classification, temporal consistency, stuck/stale detection,
    and neighbor sensor agreement to assign 0-100 reliability scores and
    manage deduplicated persistent fault records.
    """

    def __init__(self) -> None:
        self._history: dict[str, list[float | None]] = {}
        self._fault_counts: dict[str, int] = {}
        self._open_faults: dict[str, dict[str, Any]] = {}  # sensor_id -> active fault record

    def assess_sensor(
        self,
        sensor_id: str,
        sensor_type: str,
        observed_value: float | None,
        is_missing: bool,
        reading_age_ticks: int,
        expected_value: float,
        lower_bound: float,
        upper_bound: float,
        uncertainty: float,
        ml_valid_prob: float,
        neighbor_values: list[float],
    ) -> SensorAssessment:
        hist = self._history.setdefault(sensor_id, [])
        recent_vals = [v for v in hist[-8:] if v is not None]

        lo, hi = SENSOR_PHYSICAL_BOUNDS.get(sensor_type, (-1e6, 1e6))
        evidence: dict[str, Any] = {
            "observed_value": observed_value,
            "expected_value": round(expected_value, 3),
            "expected_interval": [round(lower_bound, 3), round(upper_bound, 3)],
            "ml_valid_probability": round(ml_valid_prob, 4),
            "reading_age_ticks": reading_age_ticks,
            "flags": [],
        }

        score = 100.0
        cause_parts: list[str] = []
        solution_parts: list[str] = []

        # 1. Missing / Disconnected / Stale check
        if is_missing or observed_value is None:
            score -= 75.0
            evidence["flags"].append("missing_reading")
            cause_parts.append("Potential sensor disconnection, telemetry packet loss, or power interruption")
            solution_parts.append("Check connectivity and sensor power; exclude missing readings and use verified neighbor/fallback")
        elif reading_age_ticks >= 3:
            score -= min(45.0, reading_age_ticks * 8.0)
            evidence["flags"].append("stale_reading")
            cause_parts.append("Reading timestamp has not updated across multiple simulation intervals")
            solution_parts.append("Inspect sensor polling interval and telemetry queue")

        # 2. Physical plausibility check
        if observed_value is not None and (observed_value < lo or observed_value > hi):
            score -= 80.0
            evidence["flags"].append("physically_impossible")
            cause_parts.append("Observed value lies outside physical limits for this sensor type")
            solution_parts.append("Exclude invalid reading immediately and inspect or replace faulty hardware")

        # 3. Expected range deviation & ML validity probability
        if observed_value is not None:
            half_width = max(0.5, (upper_bound - lower_bound) * 0.5)
            deviation = abs(observed_value - expected_value)
            norm_dev = deviation / half_width
            evidence["normalized_deviation"] = round(norm_dev, 3)

            if observed_value < lower_bound or observed_value > upper_bound:
                penalty = min(55.0, 18.0 + 12.0 * max(0.0, norm_dev - 1.0))
                score -= penalty
                evidence["flags"].append("out_of_expected_range")
                cause_parts.append(
                    f"Observed {observed_value:.2f} deviates from expected range [{lower_bound:.2f}, {upper_bound:.2f}]"
                )
                solution_parts.append("Recalibrate sensor and compare with nearby sensors or soil water balance estimate")

            if ml_valid_prob < 0.5:
                score -= (0.5 - ml_valid_prob) * 65.0
                evidence["flags"].append("ml_classified_invalid")
                cause_parts.append("Statistical/ML classifier flagged temporal or contextual anomaly")
                solution_parts.append("Verify sensor placement and inspect recent reading trajectory")

            # 4. Stuck reading detection (identical consecutive values across >= 5 ticks on dynamic signal)
            if len(recent_vals) >= 5 and sensor_type in ("soil_moisture", "temperature", "humidity"):
                last_5 = recent_vals[-5:]
                if max(abs(v - observed_value) for v in last_5) < 1e-4:
                    score -= 48.0
                    evidence["flags"].append("stuck_value")
                    cause_parts.append("Sensor output has remained completely frozen across consecutive ticks")
                    solution_parts.append("Inspect sensor probe and reset/replace stuck transducer")

            # 5. Sudden spike/drop temporal jump (skip switched flow/rainfall signals)
            if recent_vals and sensor_type in ("soil_moisture", "temperature", "humidity"):
                prev = recent_vals[-1]
                jump = abs(observed_value - prev)
                jump_limit = 7.0 if sensor_type == "soil_moisture" else (6.0 if sensor_type == "temperature" else 18.0)
                if jump > jump_limit:
                    score -= min(35.0, (jump - jump_limit) * 2.5 + 12.0)
                    evidence["flags"].append("abrupt_temporal_jump")
                    cause_parts.append(f"Abrupt step change of {jump:.2f} from previous reading {prev:.2f}")
                    solution_parts.append("Inspect wiring/noise interference and verify against subsequent ticks")

            # 6. Rolling high noise variance
            if len(recent_vals) >= 5 and sensor_type in ("soil_moisture", "temperature", "humidity"):
                mean_r = sum(recent_vals[-5:]) / 5.0
                var_r = sum((v - mean_r) ** 2 for v in recent_vals[-5:]) / 5.0
                std_r = var_r ** 0.5
                noise_limit = 2.6 if sensor_type == "soil_moisture" else 5.0
                if std_r > noise_limit:
                    score -= min(28.0, (std_r - noise_limit) * 6.0 + 8.0)
                    evidence["flags"].append("excessive_noise")
                    cause_parts.append(f"Elevated short-window variance (std={std_r:.2f})")
                    solution_parts.append("Check shielding/calibration and apply median smoothing during verification")

            # 7. Neighbor sensor inconsistency
            if neighbor_values:
                neighbor_mean = sum(neighbor_values) / len(neighbor_values)
                neighbor_diff = abs(observed_value - neighbor_mean)
                diff_limit = 6.5 if sensor_type == "soil_moisture" else 8.0
                if neighbor_diff > diff_limit:
                    score -= min(32.0, (neighbor_diff - diff_limit) * 2.8 + 10.0)
                    evidence["flags"].append("neighbor_inconsistency")
                    cause_parts.append(f"Disagrees with neighboring field sensors (neighbor mean={neighbor_mean:.2f})")
                    solution_parts.append("Compare with nearby sensors and verify local soil heterogeneity")

        # 8. Historical fault frequency penalty (capped small so resolved sensors recover)
        prior_faults = self._fault_counts.get(sensor_id, 0)
        if prior_faults > 0:
            score -= min(6.0, prior_faults * 0.5)

        neighbor_agrees = bool(
            observed_value is not None
            and neighbor_values
            and abs(observed_value - (sum(neighbor_values) / len(neighbor_values))) <= 2.5
            and "stuck_value" not in evidence["flags"]
            and "excessive_noise" not in evidence["flags"]
        )
        if neighbor_agrees and "physically_impossible" not in evidence["flags"]:
            score = max(score, 88.0)
            evidence["flags"] = [f for f in evidence["flags"] if f != "out_of_expected_range"]
            cause_parts = []
            solution_parts = []

        score = round(max(0.0, min(100.0, score)), 2)
        band = reliability_band(score)

        # Combine ML classifier and structural checks for final VALID / INVALID verdict.
        is_invalid = (
            is_missing
            or observed_value is None
            or "physically_impossible" in evidence["flags"]
            or (not neighbor_agrees and (score < 60.0 or (ml_valid_prob < 0.35 and score < 75.0)))
        )
        validity_label = "INVALID" if is_invalid else "VALID"
        if is_invalid:
            self._fault_counts[sensor_id] = prior_faults + 1

        if validity_label == "INVALID":
            sensor_status = SensorStatus.OFFLINE if is_missing else SensorStatus.INVALID
        elif band == "Degraded":
            sensor_status = SensorStatus.DEGRADED
        else:
            sensor_status = SensorStatus.VALID

        hist.append(observed_value)
        if len(hist) > 64:
            del hist[0 : len(hist) - 64]

        confidence = round(abs(ml_valid_prob - 0.5) * 2.0 * 0.5 + (abs(score - 60.0) / 60.0) * 0.5, 4)
        confidence = max(0.05, min(0.99, confidence))

        return SensorAssessment(
            sensor_id=sensor_id,
            expected_value=round(expected_value, 3),
            lower_bound=round(lower_bound, 3),
            upper_bound=round(upper_bound, 3),
            uncertainty=round(uncertainty, 3),
            validity_label=validity_label,
            validity_probability=round(ml_valid_prob, 4),
            confidence=round(confidence, 4),
            reliability_score=score,
            band=band,
            sensor_status=sensor_status,
            supporting_evidence=evidence,
            possible_cause="; ".join(dict.fromkeys(cause_parts)) or "Nominal sensor behavior",
            suggested_solution="; ".join(dict.fromkeys(solution_parts)) or "No corrective action required",
        )

    def reconcile_fault_incident(
        self,
        job_id: str,
        sensor_id: str,
        field_id: str | None,
        tick: int,
        sim_time: datetime,
        assessment: SensorAssessment,
        observed_value: float | None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """
        Deduplicates ongoing faults: opens a new fault incident only if none is open
        for this sensor, and resolves an open incident once the sensor returns to VALID.
        Returns (new_fault_to_insert, resolved_fault_to_update).
        """
        open_fault = self._open_faults.get(sensor_id)

        if assessment.validity_label == "INVALID":
            if open_fault is not None:
                return None, None

            flags = assessment.supporting_evidence.get("flags", [])
            inferred_type = flags[0] if flags else "anomalous_reading"
            sev = "critical" if assessment.reliability_score < 30.0 else ("high" if assessment.reliability_score < 50.0 else "medium")
            incident = {
                "job_id": job_id,
                "sensor_id": sensor_id,
                "field_id": field_id,
                "fault_type": inferred_type,
                "severity": sev,
                "status": SensorFaultStatus.DETECTED.value,
                "detection_tick": tick,
                "detection_time": sim_time.isoformat(),
                "reliability_score": assessment.reliability_score,
                "observed_value": observed_value,
                "expected_value": assessment.expected_value,
                "expected_lower": assessment.lower_bound,
                "expected_upper": assessment.upper_bound,
                "supporting_evidence": assessment.supporting_evidence,
                "possible_cause": assessment.possible_cause,
                "suggested_solution": assessment.suggested_solution,
                "irrigation_impact": "Automatic irrigation withheld or switched to verified fallback until sensor verified",
            }
            self._open_faults[sensor_id] = incident
            return incident, None

        # Sensor is now VALID — resolve any open fault
        if open_fault is not None:
            resolved = {
                **open_fault,
                "status": SensorFaultStatus.RESOLVED.value,
                "resolution_tick": tick,
                "resolution_time": sim_time.isoformat(),
            }
            self._open_faults.pop(sensor_id, None)
            return None, resolved

        return None, None
