from __future__ import annotations

import random
import uuid
from typing import Any

from app.agriculture.geometry import polygon_area, rect_to_polygon
from app.agriculture.profiles import CROP_PROFILES, SENSOR_UNITS, SOIL_PROFILES


def build_sample_farm(owner_id: str, farm_id: str | None = None) -> dict[str, Any]:
    """
    Create the canonical 6-field demonstration farm (120m x 90m metric coordinate system)
    with diverse crops, soils, multi-sensor redundancy, sprinklers, and shared water tank.
    """
    fid = farm_id or str(uuid.uuid4())
    farm = {
        "id": fid,
        "owner_id": owner_id,
        "name": "Apollo Demo Research Farm (6 Zones)",
        "description": "Seeded 6-field multi-crop demonstration farm for reliability-aware irrigation and water ledger validation.",
        "source_type": "sample",
        "random_seed": 42,
        "width_m": 120.0,
        "length_m": 90.0,
        "pump_capacity_l_min": 120.0,
        "rainwater_harvesting_enabled": False,
        "archived": False,
    }

    tank_id = str(uuid.uuid4())
    tanks = [
        {
            "id": tank_id,
            "farm_id": fid,
            "name": "Main Reservoir Tank T-01",
            "x_m": 8.0,
            "y_m": 45.0,
            "radius_m": 4.0,
            "capacity_liters": 5000.0,
            "initial_level_liters": 1000.0,
            "operational_status": "Available",
        }
    ]

    field_specs = [
        ("Field A — North Wheat", 18.0, 6.0, 30.0, 36.0, "wheat", "loam", "mid", 0.215),
        ("Field B — Central Maize", 52.0, 6.0, 30.0, 36.0, "maize", "sandy_loam", "mid", 0.190),
        ("Field C — East Tomato", 86.0, 6.0, 28.0, 36.0, "tomato", "clay_loam", "development", 0.255),
        ("Field D — South Soybean", 18.0, 48.0, 30.0, 36.0, "soybean", "loam", "mid", 0.275),
        ("Field E — South Cotton", 52.0, 48.0, 30.0, 36.0, "cotton", "black_cotton", "initial", 0.260),
        ("Field F — East Upland Rice", 86.0, 48.0, 28.0, 36.0, "rice_upland", "silty_clay", "mid", 0.295),
    ]

    fields: list[dict[str, Any]] = []
    sensors: list[dict[str, Any]] = []
    sprinklers: list[dict[str, Any]] = []

    for idx, (name, x, y, w, l, crop_id, soil_id, stage, init_vwc) in enumerate(field_specs):
        crop = CROP_PROFILES[crop_id]
        soil = SOIL_PROFILES[soil_id]
        poly = rect_to_polygon(x, y, w, l)
        area = round(polygon_area(poly), 2)
        fld_id = str(uuid.uuid4())
        fields.append({
            "id": fld_id,
            "farm_id": fid,
            "name": name,
            "boundary_coords": poly,
            "x_m": x,
            "y_m": y,
            "width_m": w,
            "length_m": l,
            "area_m2": area,
            "crop_type": crop_id,
            "soil_type": soil_id,
            "growth_stage": stage,
            "root_depth_m": crop.root_depth_m,
            "initial_vwc": init_vwc,
            "target_vwc_min": crop.target_vwc_min,
            "target_vwc_max": crop.target_vwc_max,
            "field_capacity": soil.field_capacity,
            "wilting_point": soil.wilting_point,
            "saturation_point": soil.saturation_point,
            "operational_status": "Available",
            "water_status": "Water Required" if init_vwc < crop.target_vwc_min else "Healthy",
            "archived": False,
        })

        # Two soil moisture sensors per field for neighbor cross-validation
        sensors.append({
            "id": str(uuid.uuid4()),
            "farm_id": fid,
            "field_id": fld_id,
            "tank_id": None,
            "name": f"SM-{idx+1}A",
            "sensor_type": "soil_moisture",
            "x_m": round(x + w * 0.33, 2),
            "y_m": round(y + l * 0.50, 2),
            "z_m": 0.2,
            "unit": SENSOR_UNITS["soil_moisture"],
            "sampling_interval_sec": 300,
            "latest_reading": round(init_vwc * 100.0, 2),
            "reliability_score": 100.0,
            "validity_status": "Valid",
        })
        sensors.append({
            "id": str(uuid.uuid4()),
            "farm_id": fid,
            "field_id": fld_id,
            "tank_id": None,
            "name": f"SM-{idx+1}B",
            "sensor_type": "soil_moisture",
            "x_m": round(x + w * 0.68, 2),
            "y_m": round(y + l * 0.50, 2),
            "z_m": 0.2,
            "unit": SENSOR_UNITS["soil_moisture"],
            "sampling_interval_sec": 300,
            "latest_reading": round(init_vwc * 100.0, 2),
            "reliability_score": 100.0,
            "validity_status": "Valid",
        })

        # Two sprinklers per field
        sprinklers.append({
            "id": str(uuid.uuid4()),
            "farm_id": fid,
            "field_id": fld_id,
            "name": f"SP-{idx+1}A",
            "x_m": round(x + w * 0.30, 2),
            "y_m": round(y + l * 0.50, 2),
            "coverage_radius_m": 11.5,
            "flow_rate_l_min": 22.0,
            "efficiency": 0.86,
            "operational_status": "Idle",
        })
        sprinklers.append({
            "id": str(uuid.uuid4()),
            "farm_id": fid,
            "field_id": fld_id,
            "name": f"SP-{idx+1}B",
            "x_m": round(x + w * 0.70, 2),
            "y_m": round(y + l * 0.50, 2),
            "coverage_radius_m": 11.5,
            "flow_rate_l_min": 22.0,
            "efficiency": 0.86,
            "operational_status": "Idle",
        })

    # Farm-level meteorological & infrastructure sensors
    farm_sensors = [
        ("TEMP-01", "temperature", 12.0, 20.0, None, 26.0),
        ("HUM-01", "humidity", 12.0, 24.0, None, 58.0),
        ("RAIN-01", "rainfall", 12.0, 28.0, None, 0.0),
        ("WIND-01", "wind_speed", 12.0, 32.0, None, 2.5),
        ("FLOW-01", "water_flow", 14.5, 48.5, None, 0.0),
        ("TANK-01", "tank_level", 8.0, 45.0, tank_id, 1000.0),
    ]
    for s_name, stype, sx, sy, tid, init_val in farm_sensors:
        sensors.append({
            "id": str(uuid.uuid4()),
            "farm_id": fid,
            "field_id": None,
            "tank_id": tid,
            "name": s_name,
            "sensor_type": stype,
            "x_m": sx,
            "y_m": sy,
            "z_m": 1.5 if stype in ("temperature", "humidity", "wind_speed") else 0.3,
            "unit": SENSOR_UNITS[stype],
            "sampling_interval_sec": 300,
            "latest_reading": init_val,
            "reliability_score": 100.0,
            "validity_status": "Valid",
        })

    total_area = round(sum(f["area_m2"] for f in fields), 2)
    farm["total_area_m2"] = total_area
    return {
        "farm": farm,
        "tanks": tanks,
        "fields": fields,
        "sensors": sensors,
        "sprinklers": sprinklers,
    }


def _build_curated_farm(
    owner_id: str,
    farm_id: str,
    name: str,
    description: str,
    width_m: float,
    length_m: float,
    pump_capacity_l_min: float,
    rainwater_harvesting_enabled: bool,
    tank_spec: tuple[str, float, float, float, float],
    field_specs: list[tuple[str, float, float, float, float, str, str, str, float]],
    sensors_per_field: int = 2,
    sprinkler_radius_m: float = 11.0,
    seed: int = 42,
) -> dict[str, Any]:
    """Assemble a complete starter sample farm bundle from declarative zone specifications."""
    tank_name, tx, ty, cap_l, init_l = tank_spec
    tank_id = str(uuid.uuid4())
    tanks = [{
        "id": tank_id,
        "farm_id": farm_id,
        "name": tank_name,
        "x_m": tx,
        "y_m": ty,
        "radius_m": 4.0,
        "capacity_liters": cap_l,
        "initial_level_liters": init_l,
        "operational_status": "Available",
    }]

    fields: list[dict[str, Any]] = []
    sensors: list[dict[str, Any]] = []
    sprinklers: list[dict[str, Any]] = []

    for idx, (fname, x, y, w, l, crop_id, soil_id, stage, init_vwc) in enumerate(field_specs):
        crop = CROP_PROFILES[crop_id]
        soil = SOIL_PROFILES[soil_id]
        poly = rect_to_polygon(x, y, w, l)
        area = round(polygon_area(poly), 2)
        fld_id = str(uuid.uuid4())
        fields.append({
            "id": fld_id,
            "farm_id": farm_id,
            "name": fname,
            "boundary_coords": poly,
            "x_m": x,
            "y_m": y,
            "width_m": w,
            "length_m": l,
            "area_m2": area,
            "crop_type": crop_id,
            "soil_type": soil_id,
            "growth_stage": stage,
            "root_depth_m": crop.root_depth_m,
            "initial_vwc": init_vwc,
            "target_vwc_min": crop.target_vwc_min,
            "target_vwc_max": crop.target_vwc_max,
            "field_capacity": soil.field_capacity,
            "wilting_point": soil.wilting_point,
            "saturation_point": soil.saturation_point,
            "operational_status": "Available",
            "water_status": "Water Required" if init_vwc < crop.target_vwc_min else "Healthy",
            "archived": False,
        })

        for s_i in range(sensors_per_field):
            frac_x = (s_i + 1) / (sensors_per_field + 1)
            sensors.append({
                "id": str(uuid.uuid4()),
                "farm_id": farm_id,
                "field_id": fld_id,
                "tank_id": None,
                "name": f"SM-{idx+1}{chr(65 + s_i)}",
                "sensor_type": "soil_moisture",
                "x_m": round(x + w * frac_x, 2),
                "y_m": round(y + l * 0.50, 2),
                "z_m": 0.2,
                "unit": SENSOR_UNITS["soil_moisture"],
                "sampling_interval_sec": 300,
                "latest_reading": round(init_vwc * 100.0, 2),
                "reliability_score": 100.0,
                "validity_status": "Valid",
            })

        for sp_i, frac_x in enumerate((0.30, 0.70)):
            sprinklers.append({
                "id": str(uuid.uuid4()),
                "farm_id": farm_id,
                "field_id": fld_id,
                "name": f"SP-{idx+1}{chr(65 + sp_i)}",
                "x_m": round(x + w * frac_x, 2),
                "y_m": round(y + l * 0.50, 2),
                "coverage_radius_m": sprinkler_radius_m,
                "flow_rate_l_min": 22.0,
                "efficiency": 0.86,
                "operational_status": "Idle",
            })

    for s_name, stype, sx, sy, tid, init_val in [
        ("TEMP-01", "temperature", 11.0, 16.0, None, 26.5),
        ("HUM-01", "humidity", 11.0, 20.0, None, 57.0),
        ("RAIN-01", "rainfall", 11.0, 24.0, None, 0.0),
        ("WIND-01", "wind_speed", 11.0, 28.0, None, 2.4),
        ("FLOW-01", "water_flow", tx + 6.0, ty + 4.5, None, 0.0),
        ("TANK-01", "tank_level", tx, ty, tank_id, init_l),
    ]:
        sensors.append({
            "id": str(uuid.uuid4()),
            "farm_id": farm_id,
            "field_id": None,
            "tank_id": tid,
            "name": s_name,
            "sensor_type": stype,
            "x_m": sx,
            "y_m": sy,
            "z_m": 1.5 if stype in ("temperature", "humidity", "wind_speed") else 0.3,
            "unit": SENSOR_UNITS[stype],
            "sampling_interval_sec": 300,
            "latest_reading": init_val,
            "reliability_score": 100.0,
            "validity_status": "Valid",
        })

    return {
        "farm": {
            "id": farm_id,
            "owner_id": owner_id,
            "name": name,
            "description": description,
            "source_type": "sample",
            "random_seed": seed,
            "width_m": width_m,
            "length_m": length_m,
            "total_area_m2": round(sum(f["area_m2"] for f in fields), 2),
            "pump_capacity_l_min": pump_capacity_l_min,
            "rainwater_harvesting_enabled": rainwater_harvesting_enabled,
            "archived": False,
        },
        "tanks": tanks,
        "fields": fields,
        "sensors": sensors,
        "sprinklers": sprinklers,
    }


def build_starter_sample_farms(owner_id: str) -> list[dict[str, Any]]:
    """
    Deterministic starter suite of 6 unique agricultural sample estates
    seeded once on clean installation for reproducible multi-device testing.
    """
    return [
        # 1. Canonical 6-zone all-crop flagship estate
        build_sample_farm(owner_id=owner_id, farm_id="10000000-0000-4000-8000-000000000001"),
        # 2. Semi-arid water-scarcity stress estate
        _build_curated_farm(
            owner_id=owner_id,
            farm_id="10000000-0000-4000-8000-000000000002",
            name="Deccan Semi-Arid Stress Estate (4 Zones)",
            description="Sandy/loam drought-priority testbed with dry initial moisture for scarcity optimization.",
            width_m=105.0,
            length_m=82.0,
            pump_capacity_l_min=110.0,
            rainwater_harvesting_enabled=False,
            tank_spec=("Arid Buffer Reservoir T-01", 8.0, 41.0, 4000.0, 1000.0),
            field_specs=[
                ("Zone A — Dryland Cotton", 18.0, 6.0, 36.0, 32.0, "cotton", "sandy_loam", "mid", 0.165),
                ("Zone B — Sorghum/Maize", 60.0, 6.0, 36.0, 32.0, "maize", "sandy_loam", "development", 0.172),
                ("Zone C — Winter Wheat", 18.0, 44.0, 36.0, 32.0, "wheat", "loam", "mid", 0.185),
                ("Zone D — Pulse Soybean", 60.0, 44.0, 36.0, 32.0, "soybean", "loam", "initial", 0.195),
            ],
            sprinkler_radius_m=11.0,
            seed=202,
        ),
        # 3. High-density tomato & paddy horticultural trial
        _build_curated_farm(
            owner_id=owner_id,
            farm_id="10000000-0000-4000-8000-000000000003",
            name="Sahyadri Tomato & Paddy Trial (3 Zones)",
            description="High-value horticultural and upland paddy plots with high-flow micro-sprinklers.",
            width_m=98.0,
            length_m=76.0,
            pump_capacity_l_min=160.0,
            rainwater_harvesting_enabled=True,
            tank_spec=("Hillside Cistern T-01", 8.0, 38.0, 8000.0, 2500.0),
            field_specs=[
                ("Zone A — Roma Tomato", 18.0, 7.0, 34.0, 28.0, "tomato", "loam", "mid", 0.245),
                ("Zone B — Upland Paddy", 56.0, 7.0, 34.0, 62.0, "rice_upland", "clay_loam", "mid", 0.295),
                ("Zone C — Heirloom Tomato", 18.0, 41.0, 34.0, 28.0, "tomato", "silty_clay", "development", 0.238),
            ],
            sprinkler_radius_m=10.5,
            seed=305,
        ),
        # 4. Wide-grid Indus cereal & rice belt
        _build_curated_farm(
            owner_id=owner_id,
            farm_id="10000000-0000-4000-8000-000000000004",
            name="Indus Basin Cereal Belt (4 Zones)",
            description="Symmetric 2x2 grain and rice production grid with wide-throw sprinklers.",
            width_m=114.0,
            length_m=86.0,
            pump_capacity_l_min=140.0,
            rainwater_harvesting_enabled=False,
            tank_spec=("Canal Head Tank T-01", 8.0, 43.0, 12000.0, 4000.0),
            field_specs=[
                ("North-West Wheat", 19.0, 7.0, 42.0, 33.0, "wheat", "clay_loam", "mid", 0.228),
                ("North-East Maize", 65.0, 7.0, 42.0, 33.0, "maize", "loam", "mid", 0.218),
                ("South-West Wheat", 19.0, 46.0, 42.0, 33.0, "wheat", "silty_clay", "late", 0.235),
                ("South-East Paddy Rice", 65.0, 46.0, 42.0, 33.0, "rice_upland", "silty_clay", "mid", 0.305),
            ],
            sprinkler_radius_m=12.5,
            seed=412,
        ),
        # 5. Vidarbha black-cotton & soybean cooperative with rainwater harvesting
        _build_curated_farm(
            owner_id=owner_id,
            farm_id="10000000-0000-4000-8000-000000000005",
            name="Vidarbha Black-Soil Cooperative (5 Zones)",
            description="Heavy moisture-retentive black-cotton clay strips with rainwater harvesting enabled.",
            width_m=132.0,
            length_m=90.0,
            pump_capacity_l_min=135.0,
            rainwater_harvesting_enabled=True,
            tank_spec=("Rainwater Sump T-01", 8.0, 45.0, 10000.0, 3200.0),
            field_specs=[
                ("Strip 1 — BT Cotton", 18.0, 6.0, 33.0, 36.0, "cotton", "black_cotton", "mid", 0.255),
                ("Strip 2 — Soybean", 55.0, 6.0, 33.0, 36.0, "soybean", "clay_loam", "development", 0.268),
                ("Strip 3 — Late Cotton", 92.0, 6.0, 33.0, 36.0, "cotton", "black_cotton", "initial", 0.242),
                ("Strip 4 — Intercrop Soybean", 18.0, 48.0, 51.0, 36.0, "soybean", "black_cotton", "mid", 0.275),
                ("Strip 5 — Irrigated Cotton", 74.0, 48.0, 51.0, 36.0, "cotton", "clay_loam", "mid", 0.248),
            ],
            sprinkler_radius_m=12.0,
            seed=518,
        ),
        # 6. Monsoon 2-zone high-redundancy sensor fault lab
        _build_curated_farm(
            owner_id=owner_id,
            farm_id="10000000-0000-4000-8000-000000000006",
            name="Monsoon Sensor Redundancy Lab (2 Zones)",
            description="Compact dual-plot benchmark with 3 soil moisture sensors per zone for fault-fallback testing.",
            width_m=88.0,
            length_m=66.0,
            pump_capacity_l_min=90.0,
            rainwater_harvesting_enabled=True,
            tank_spec=("Lab Reservoir T-01", 8.0, 33.0, 3000.0, 1200.0),
            field_specs=[
                ("Alpha Plot — Tomato", 18.0, 10.0, 29.0, 46.0, "tomato", "loam", "mid", 0.240),
                ("Beta Plot — Maize", 52.0, 10.0, 29.0, 46.0, "maize", "sandy_loam", "mid", 0.195),
            ],
            sensors_per_field=3,
            sprinkler_radius_m=10.0,
            seed=609,
        ),
    ]


def build_random_farm(
    owner_id: str,
    seed: int = 101,
    num_fields: int = 4,
    name: str | None = None,
) -> dict[str, Any]:
    """Reproducible seeded farm layout generator."""
    rng = random.Random(seed)
    num_fields = max(2, min(12, num_fields))
    fid = str(uuid.uuid4())
    cols = 2 if num_fields <= 4 else 3
    rows = (num_fields + cols - 1) // cols

    cell_w = 34.0
    cell_l = 36.0
    margin_x = 18.0
    margin_y = 8.0
    farm_w = margin_x + cols * (cell_w + 6.0) + 8.0
    farm_l = margin_y + rows * (cell_l + 6.0) + 8.0

    crop_keys = list(CROP_PROFILES.keys())
    soil_keys = list(SOIL_PROFILES.keys())
    stages = ["initial", "development", "mid", "late"]

    tank_id = str(uuid.uuid4())
    tanks = [{
        "id": tank_id,
        "farm_id": fid,
        "name": "Reservoir T-01",
        "x_m": 8.0,
        "y_m": round(farm_l * 0.5, 2),
        "radius_m": 4.0,
        "capacity_liters": 6000.0,
        "initial_level_liters": 1500.0,
        "operational_status": "Available",
    }]

    fields: list[dict[str, Any]] = []
    sensors: list[dict[str, Any]] = []
    sprinklers: list[dict[str, Any]] = []

    for i in range(num_fields):
        r = i // cols
        c = i % cols
        w = round(rng.uniform(22.0, 32.0), 1)
        l = round(rng.uniform(24.0, 34.0), 1)
        x = round(margin_x + c * (cell_w + 6.0), 1)
        y = round(margin_y + r * (cell_l + 6.0), 1)
        crop_id = rng.choice(crop_keys)
        soil_id = rng.choice(soil_keys)
        stage = rng.choice(stages)
        crop = CROP_PROFILES[crop_id]
        soil = SOIL_PROFILES[soil_id]
        init_vwc = round(rng.uniform(crop.critical_vwc * 0.92, crop.target_vwc_min * 0.98), 3)
        poly = rect_to_polygon(x, y, w, l)
        area = round(polygon_area(poly), 2)
        fld_id = str(uuid.uuid4())

        fields.append({
            "id": fld_id,
            "farm_id": fid,
            "name": f"Zone {chr(65 + i)} ({crop.name})",
            "boundary_coords": poly,
            "x_m": x,
            "y_m": y,
            "width_m": w,
            "length_m": l,
            "area_m2": area,
            "crop_type": crop_id,
            "soil_type": soil_id,
            "growth_stage": stage,
            "root_depth_m": crop.root_depth_m,
            "initial_vwc": init_vwc,
            "target_vwc_min": crop.target_vwc_min,
            "target_vwc_max": crop.target_vwc_max,
            "field_capacity": soil.field_capacity,
            "wilting_point": soil.wilting_point,
            "saturation_point": soil.saturation_point,
            "operational_status": "Available",
            "water_status": "Water Required" if init_vwc < crop.target_vwc_min else "Healthy",
            "archived": False,
        })

        for s_idx, fx in enumerate((0.33, 0.67)):
            sensors.append({
                "id": str(uuid.uuid4()),
                "farm_id": fid,
                "field_id": fld_id,
                "tank_id": None,
                "name": f"SM-{i+1}{'AB'[s_idx]}",
                "sensor_type": "soil_moisture",
                "x_m": round(x + w * fx, 2),
                "y_m": round(y + l * 0.5, 2),
                "z_m": 0.2,
                "unit": SENSOR_UNITS["soil_moisture"],
                "sampling_interval_sec": 300,
                "latest_reading": round(init_vwc * 100.0, 2),
                "reliability_score": 100.0,
                "validity_status": "Valid",
            })

        for sp_idx, fx in enumerate((0.30, 0.70)):
            sprinklers.append({
                "id": str(uuid.uuid4()),
                "farm_id": fid,
                "field_id": fld_id,
                "name": f"SP-{i+1}{'AB'[sp_idx]}",
                "x_m": round(x + w * fx, 2),
                "y_m": round(y + l * 0.5, 2),
                "coverage_radius_m": round(max(w, l) * 0.36, 1),
                "flow_rate_l_min": round(rng.uniform(18.0, 26.0), 1),
                "efficiency": round(rng.uniform(0.82, 0.90), 2),
                "operational_status": "Idle",
            })

    for s_name, stype, sx, sy, tid, init_val in [
        ("TEMP-01", "temperature", 9.0, 12.0, None, 27.0),
        ("HUM-01", "humidity", 9.0, 16.0, None, 55.0),
        ("RAIN-01", "rainfall", 9.0, 20.0, None, 0.0),
        ("WIND-01", "wind_speed", 9.0, 24.0, None, 2.5),
        ("FLOW-01", "water_flow", 13.5, round(farm_l * 0.5 + 4.5, 2), None, 0.0),
        ("TANK-01", "tank_level", 8.0, round(farm_l * 0.5, 2), tank_id, 1500.0),
    ]:
        sensors.append({
            "id": str(uuid.uuid4()),
            "farm_id": fid,
            "field_id": None,
            "tank_id": tid,
            "name": s_name,
            "sensor_type": stype,
            "x_m": sx,
            "y_m": sy,
            "z_m": 1.0,
            "unit": SENSOR_UNITS[stype],
            "sampling_interval_sec": 300,
            "latest_reading": init_val,
            "reliability_score": 100.0,
            "validity_status": "Valid",
        })

    return {
        "farm": {
            "id": fid,
            "owner_id": owner_id,
            "name": name or f"Generated Farm (Seed {seed})",
            "description": f"Reproducibly generated {num_fields}-field farm with seed {seed}.",
            "source_type": "random",
            "random_seed": seed,
            "width_m": round(farm_w, 1),
            "length_m": round(farm_l, 1),
            "total_area_m2": round(sum(f["area_m2"] for f in fields), 2),
            "pump_capacity_l_min": 120.0,
            "rainwater_harvesting_enabled": False,
            "archived": False,
        },
        "tanks": tanks,
        "fields": fields,
        "sensors": sensors,
        "sprinklers": sprinklers,
    }
