from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CropProfile:
    id: str
    name: str
    kc_initial: float
    kc_mid: float
    kc_late: float
    root_depth_m: float
    target_vwc_min: float  # fraction, e.g. 0.24 = 24% VWC
    target_vwc_max: float
    critical_vwc: float
    drought_sensitivity: float

    def kc_for_stage(self, growth_stage: str) -> float:
        if growth_stage == "initial":
            return self.kc_initial
        if growth_stage == "development":
            return (self.kc_initial + self.kc_mid) / 2.0
        if growth_stage == "late":
            return self.kc_late
        return self.kc_mid


@dataclass(frozen=True)
class SoilProfile:
    id: str
    name: str
    field_capacity: float     # fraction VWC
    wilting_point: float      # fraction VWC
    saturation_point: float   # fraction VWC
    infiltration_rate_mm_hr: float
    drainage_coeff: float     # fraction of excess above field capacity drained per hour


CROP_PROFILES: dict[str, CropProfile] = {
    "wheat": CropProfile("wheat", "Wheat", 0.40, 1.15, 0.35, 0.80, 0.24, 0.34, 0.17, 1.00),
    "maize": CropProfile("maize", "Maize", 0.35, 1.20, 0.60, 0.90, 0.25, 0.35, 0.18, 1.15),
    "tomato": CropProfile("tomato", "Tomato", 0.60, 1.15, 0.80, 0.60, 0.27, 0.36, 0.20, 1.30),
    "soybean": CropProfile("soybean", "Soybean", 0.40, 1.15, 0.50, 0.75, 0.24, 0.33, 0.175, 1.05),
    "cotton": CropProfile("cotton", "Cotton", 0.35, 1.15, 0.70, 1.10, 0.22, 0.32, 0.16, 0.90),
    "rice_upland": CropProfile("rice_upland", "Upland Rice", 1.05, 1.20, 0.90, 0.45, 0.31, 0.41, 0.24, 1.35),
}

SOIL_PROFILES: dict[str, SoilProfile] = {
    "sandy_loam": SoilProfile("sandy_loam", "Sandy Loam", 0.27, 0.10, 0.41, 30.0, 0.18),
    "loam": SoilProfile("loam", "Loam", 0.34, 0.14, 0.45, 18.0, 0.12),
    "clay_loam": SoilProfile("clay_loam", "Clay Loam", 0.38, 0.18, 0.47, 10.0, 0.08),
    "silty_clay": SoilProfile("silty_clay", "Silty Clay", 0.41, 0.21, 0.49, 7.0, 0.06),
    "black_cotton": SoilProfile("black_cotton", "Black Cotton Soil", 0.43, 0.22, 0.51, 6.0, 0.05),
}

SENSOR_UNITS: dict[str, str] = {
    "soil_moisture": "% VWC",
    "temperature": "°C",
    "humidity": "%",
    "rainfall": "mm",
    "wind_speed": "m/s",
    "water_flow": "L/min",
    "tank_level": "L",
}

SENSOR_PHYSICAL_BOUNDS: dict[str, tuple[float, float]] = {
    "soil_moisture": (0.0, 65.0),
    "temperature": (-10.0, 55.0),
    "humidity": (0.0, 100.0),
    "rainfall": (0.0, 200.0),
    "wind_speed": (0.0, 45.0),
    "water_flow": (0.0, 500.0),
    "tank_level": (0.0, 500_000.0),
}
