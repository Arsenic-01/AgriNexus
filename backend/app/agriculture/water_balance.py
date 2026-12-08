from __future__ import annotations

import math
from dataclasses import dataclass

from app.agriculture.profiles import CropProfile, SoilProfile


@dataclass(frozen=True)
class WaterBalanceStepResult:
    new_vwc: float
    etc_mm: float
    et0_mm: float
    infiltrated_rain_mm: float
    effective_irrigation_mm: float
    runoff_mm: float
    deep_percolation_mm: float


def estimate_et0_mm_per_hour(
    temperature_c: float,
    humidity_pct: float,
    wind_speed_ms: float,
    hour_of_day: float,
) -> float:
    """
    Documented simplified ET0 estimation (empirical diurnal temperature/VPD/wind model).
    Note: This is a simplified simulation equation, NOT full FAO-56 Penman-Monteith
    (which requires net solar radiation and atmospheric pressure).
    """
    # Diurnal solar factor peaking at 13:30 local time, low at night
    solar_factor = max(0.08, math.sin(math.pi * max(0.0, min(1.0, (hour_of_day - 6.0) / 14.0)))) if 6.0 <= hour_of_day <= 20.0 else 0.06
    temp_term = max(0.0, (temperature_c + 5.0) / 30.0)
    # Vapor pressure deficit proxy via relative humidity
    vpd_factor = max(0.15, (100.0 - min(100.0, max(0.0, humidity_pct))) / 75.0)
    wind_factor = 1.0 + 0.08 * min(10.0, max(0.0, wind_speed_ms))
    et0_mm_hr = 0.68 * solar_factor * temp_term * vpd_factor * wind_factor
    return round(max(0.01, et0_mm_hr), 5)


def compute_water_stress_coefficient(
    vwc: float,
    field_capacity: float,
    wilting_point: float,
) -> float:
    """Ks in [0, 1]: transpiration declines linearly below readily available water threshold."""
    if vwc <= wilting_point:
        return 0.05
    taw = max(1e-4, field_capacity - wilting_point)
    raw_threshold = wilting_point + 0.45 * taw
    if vwc >= raw_threshold:
        return 1.0
    return max(0.05, (vwc - wilting_point) / max(1e-4, raw_threshold - wilting_point))


def step_root_zone_water_balance(
    current_vwc: float,
    crop: CropProfile,
    soil: SoilProfile,
    growth_stage: str,
    root_depth_m: float,
    area_m2: float,
    rainfall_mm: float,
    applied_irrigation_liters: float,
    irrigation_efficiency: float,
    temperature_c: float,
    humidity_pct: float,
    wind_speed_ms: float,
    hour_of_day: float,
    dt_minutes: float,
) -> WaterBalanceStepResult:
    """
    Single deterministic time-step of the root-zone water balance.
    All VWC values are volumetric fractions (0..1).
    1 mm of water depth over 1 m^2 = 1 litre.
    Root-zone water storage (mm) = VWC * root_depth_m * 1000.
    """
    dt_hours = dt_minutes / 60.0
    root_depth_mm = max(100.0, root_depth_m * 1000.0)

    # 1. Evapotranspiration: ETc = Kc * ET0 * Ks
    et0_mm = estimate_et0_mm_per_hour(temperature_c, humidity_pct, wind_speed_ms, hour_of_day) * dt_hours
    kc = crop.kc_for_stage(growth_stage)
    ks = compute_water_stress_coefficient(current_vwc, soil.field_capacity, soil.wilting_point)
    etc_mm = kc * et0_mm * ks

    # 2. Rainfall infiltration vs surface runoff (no double counting)
    max_infil_mm = soil.infiltration_rate_mm_hr * dt_hours
    infiltrated_rain_mm = min(max(0.0, rainfall_mm), max_infil_mm)
    rain_runoff_mm = max(0.0, rainfall_mm - infiltrated_rain_mm)

    # 3. Effective irrigation applied over field area
    gross_irr_mm = (max(0.0, applied_irrigation_liters) / max(1.0, area_m2))
    effective_irr_mm = gross_irr_mm * min(1.0, max(0.1, irrigation_efficiency))

    # 4. Update storage
    storage_mm = current_vwc * root_depth_mm
    new_storage_mm = storage_mm + infiltrated_rain_mm + effective_irr_mm - etc_mm

    # 5. Deep percolation above field capacity & overflow runoff above saturation
    sat_storage_mm = soil.saturation_point * root_depth_mm
    fc_storage_mm = soil.field_capacity * root_depth_mm

    overflow_runoff_mm = 0.0
    if new_storage_mm > sat_storage_mm:
        overflow_runoff_mm = new_storage_mm - sat_storage_mm
        new_storage_mm = sat_storage_mm

    deep_percolation_mm = 0.0
    if new_storage_mm > fc_storage_mm:
        excess = new_storage_mm - fc_storage_mm
        drain_frac = min(1.0, soil.drainage_coeff * dt_hours)
        deep_percolation_mm = excess * drain_frac
        new_storage_mm -= deep_percolation_mm

    # Clamp physically above residual minimum (0.4 * wilting_point)
    min_storage_mm = soil.wilting_point * 0.4 * root_depth_mm
    new_storage_mm = max(min_storage_mm, new_storage_mm)
    new_vwc = new_storage_mm / root_depth_mm

    return WaterBalanceStepResult(
        new_vwc=round(new_vwc, 6),
        etc_mm=round(etc_mm, 4),
        et0_mm=round(et0_mm, 4),
        infiltrated_rain_mm=round(infiltrated_rain_mm, 4),
        effective_irrigation_mm=round(effective_irr_mm, 4),
        runoff_mm=round(rain_runoff_mm + overflow_runoff_mm, 4),
        deep_percolation_mm=round(deep_percolation_mm, 4),
    )


def calculate_net_and_gross_demand_liters(
    estimated_vwc: float,
    target_vwc: float,
    root_depth_m: float,
    area_m2: float,
    irrigation_efficiency: float,
    expected_effective_rainfall_mm: float = 0.0,
) -> tuple[float, float]:
    """
    Matches Section 17 equations:
    Net demand (L) = max(0, target_VWC - estimated_VWC) * root_depth_m * area_m2 * 1000
    Adjusted for expected effective rainfall (1 mm * 1 m^2 = 1 L).
    Gross demand (L) = Net demand / irrigation_efficiency.
    """
    raw_net_l = max(0.0, target_vwc - estimated_vwc) * root_depth_m * area_m2 * 1000.0
    expected_rain_l = max(0.0, expected_effective_rainfall_mm) * area_m2
    net_l = max(0.0, raw_net_l - expected_rain_l)
    eff = max(0.25, min(1.0, irrigation_efficiency))
    gross_l = net_l / eff
    return round(net_l, 3), round(gross_l, 3)
