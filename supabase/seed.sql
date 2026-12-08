-- Apollo AgriNexus: Reference Seed Data (Crops & Soils)

INSERT INTO crop_profiles (id, name, kc_initial, kc_mid, kc_late, root_depth_m, target_vwc_min, target_vwc_max, critical_vwc, drought_sensitivity)
VALUES
    ('wheat', 'Wheat', 0.40, 1.15, 0.35, 0.80, 0.2400, 0.3400, 0.1700, 1.000),
    ('maize', 'Maize', 0.35, 1.20, 0.60, 0.90, 0.2500, 0.3500, 0.1800, 1.150),
    ('tomato', 'Tomato', 0.60, 1.15, 0.80, 0.60, 0.2700, 0.3600, 0.2000, 1.300),
    ('soybean', 'Soybean', 0.40, 1.15, 0.50, 0.75, 0.2400, 0.3300, 0.1750, 1.050),
    ('cotton', 'Cotton', 0.35, 1.15, 0.70, 1.10, 0.2200, 0.3200, 0.1600, 0.900),
    ('rice_upland', 'Upland Rice', 1.05, 1.20, 0.90, 0.45, 0.3100, 0.4100, 0.2400, 1.350)
ON CONFLICT (id) DO NOTHING;

INSERT INTO soil_profiles (id, name, field_capacity, wilting_point, saturation_point, infiltration_rate_mm_hr, drainage_coeff)
VALUES
    ('sandy_loam', 'Sandy Loam', 0.2700, 0.1000, 0.4100, 30.000, 0.1800),
    ('loam', 'Loam', 0.3400, 0.1400, 0.4500, 18.000, 0.1200),
    ('clay_loam', 'Clay Loam', 0.3800, 0.1800, 0.4700, 10.000, 0.0800),
    ('silty_clay', 'Silty Clay', 0.4100, 0.2100, 0.4900, 7.000, 0.0600),
    ('black_cotton', 'Black Cotton Soil', 0.4300, 0.2200, 0.5100, 6.000, 0.0500)
ON CONFLICT (id) DO NOTHING;
