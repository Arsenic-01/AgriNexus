from __future__ import annotations

import math
from typing import Any

SENSOR_TYPE_INDEX = {
    "soil_moisture": 0,
    "temperature": 1,
    "humidity": 2,
    "rainfall": 3,
    "wind_speed": 4,
    "water_flow": 5,
    "tank_level": 6,
}

CROP_INDEX = {
    "wheat": 0,
    "maize": 1,
    "tomato": 2,
    "soybean": 3,
    "cotton": 4,
    "rice_upland": 5,
}

SOIL_INDEX = {
    "sandy_loam": 0,
    "loam": 1,
    "clay_loam": 2,
    "silty_clay": 3,
    "black_cotton": 4,
}

STAGE_INDEX = {
    "initial": 0,
    "development": 1,
    "mid": 2,
    "late": 3,
}

RANGE_FEATURE_NAMES = [
    "sensor_type_code",
    "prev_reliable_1",
    "prev_reliable_2",
    "rolling_mean_6",
    "temp_obs",
    "humidity_obs",
    "rain_obs",
    "wind_obs",
    "recent_irrigation_liters",
    "neighbor_mean",
    "crop_code",
    "soil_code",
    "stage_code",
    "hour_sin",
    "hour_cos",
]

VALIDITY_FEATURE_NAMES = [
    "sensor_type_code",
    "observed_filled",
    "is_missing",
    "reading_age_ticks",
    "rolling_mean_6",
    "rolling_std_6",
    "delta_1",
    "delta_3",
    "neighbor_diff",
    "expected_value",
    "expected_lower",
    "expected_upper",
    "deviation_from_expected",
    "normalized_interval_dist",
    "recent_irrigation_liters",
    "rain_obs",
]

FORECAST_FEATURE_NAMES = [
    "current_est_vwc",
    "vwc_delta_1h",
    "vwc_delta_3h",
    "temp_obs",
    "humidity_obs",
    "rain_history_3h",
    "wind_obs",
    "forecast_rain_horizon",
    "forecast_temp_horizon",
    "forecast_humidity_horizon",
    "forecast_wind_horizon",
    "planned_irrigation_mm",
    "kc",
    "field_capacity",
    "wilting_point",
    "root_depth_m",
    "horizon_hours",
    "sensor_reliability",
]


def build_expected_range_features(
    sensor_type: str,
    prev_reliable: list[float],
    rolling_vals: list[float],
    temp_obs: float,
    humidity_obs: float,
    rain_obs: float,
    wind_obs: float,
    recent_irrigation_liters: float,
    neighbor_values: list[float],
    crop_type: str,
    soil_type: str,
    growth_stage: str,
    hour_of_day: float,
) -> list[float]:
    p1 = prev_reliable[-1] if len(prev_reliable) >= 1 else (neighbor_values[0] if neighbor_values else 25.0)
    p2 = prev_reliable[-2] if len(prev_reliable) >= 2 else p1
    rm = sum(rolling_vals[-6:]) / len(rolling_vals[-6:]) if rolling_vals else p1
    n_mean = sum(neighbor_values) / len(neighbor_values) if neighbor_values else rm
    angle = 2.0 * math.pi * (hour_of_day / 24.0)
    return [
        float(SENSOR_TYPE_INDEX.get(sensor_type, 0)),
        float(p1),
        float(p2),
        float(rm),
        float(temp_obs),
        float(humidity_obs),
        float(rain_obs),
        float(wind_obs),
        float(recent_irrigation_liters),
        float(n_mean),
        float(CROP_INDEX.get(crop_type, 0)),
        float(SOIL_INDEX.get(soil_type, 1)),
        float(STAGE_INDEX.get(growth_stage, 2)),
        float(math.sin(angle)),
        float(math.cos(angle)),
    ]


def build_validity_features(
    sensor_type: str,
    observed_value: float | None,
    is_missing: bool,
    reading_age_ticks: int,
    rolling_vals: list[float],
    neighbor_values: list[float],
    expected_value: float,
    expected_lower: float,
    expected_upper: float,
    recent_irrigation_liters: float,
    rain_obs: float,
) -> list[float]:
    obs_filled = float(observed_value) if observed_value is not None else float(expected_value)
    last_6 = rolling_vals[-6:]
    rm = sum(last_6) / len(last_6) if last_6 else obs_filled
    rstd = (sum((x - rm) ** 2 for x in last_6) / max(1, len(last_6))) ** 0.5 if len(last_6) >= 2 else 0.0
    delta_1 = (obs_filled - rolling_vals[-1]) if rolling_vals else 0.0
    delta_3 = (obs_filled - rolling_vals[-3]) if len(rolling_vals) >= 3 else delta_1
    n_mean = sum(neighbor_values) / len(neighbor_values) if neighbor_values else obs_filled
    n_diff = abs(obs_filled - n_mean)
    dev = abs(obs_filled - expected_value)
    half_w = max(0.5, (expected_upper - expected_lower) * 0.5)
    norm_dist = dev / half_w

    return [
        float(SENSOR_TYPE_INDEX.get(sensor_type, 0)),
        obs_filled,
        1.0 if is_missing else 0.0,
        float(reading_age_ticks),
        float(rm),
        float(rstd),
        float(delta_1),
        float(delta_3),
        float(n_diff),
        float(expected_value),
        float(expected_lower),
        float(expected_upper),
        float(dev),
        float(norm_dist),
        float(recent_irrigation_liters),
        float(rain_obs),
    ]


def build_forecast_features(
    current_est_vwc: float,
    vwc_delta_1h: float,
    vwc_delta_3h: float,
    temp_obs: float,
    humidity_obs: float,
    rain_history_3h: float,
    wind_obs: float,
    forecast_rain_horizon: float,
    forecast_temp_horizon: float,
    forecast_humidity_horizon: float,
    forecast_wind_horizon: float,
    planned_irrigation_mm: float,
    kc: float,
    field_capacity: float,
    wilting_point: float,
    root_depth_m: float,
    horizon_hours: int,
    sensor_reliability: float,
    with_weather: bool = True,
) -> list[float]:
    f_rain = forecast_rain_horizon if with_weather else 0.0
    f_temp = forecast_temp_horizon if with_weather else temp_obs
    f_hum = forecast_humidity_horizon if with_weather else humidity_obs
    f_wind = forecast_wind_horizon if with_weather else wind_obs
    return [
        float(current_est_vwc),
        float(vwc_delta_1h),
        float(vwc_delta_3h),
        float(temp_obs),
        float(humidity_obs),
        float(rain_history_3h),
        float(wind_obs),
        float(f_rain),
        float(f_temp),
        float(f_hum),
        float(f_wind),
        float(planned_irrigation_mm),
        float(kc),
        float(field_capacity),
        float(wilting_point),
        float(root_depth_m),
        float(horizon_hours),
        float(sensor_reliability),
    ]
