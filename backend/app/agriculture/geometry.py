from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class Point2D:
    x: float
    y: float


def rect_to_polygon(x_m: float, y_m: float, width_m: float, length_m: float) -> list[list[float]]:
    return [
        [round(x_m, 3), round(y_m, 3)],
        [round(x_m + width_m, 3), round(y_m, 3)],
        [round(x_m + width_m, 3), round(y_m + length_m, 3)],
        [round(x_m, 3), round(y_m + length_m, 3)],
    ]


def polygon_area(coords: list[list[float]]) -> float:
    if len(coords) < 3:
        return 0.0
    area = 0.0
    n = len(coords)
    for i in range(n):
        x1, y1 = coords[i][0], coords[i][1]
        x2, y2 = coords[(i + 1) % n][0], coords[(i + 1) % n][1]
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def polygon_bbox(coords: list[list[float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in coords]
    ys = [p[1] for p in coords]
    return min(xs), min(ys), max(xs), max(ys)


def point_in_polygon(x: float, y: float, coords: list[list[float]]) -> bool:
    if len(coords) < 3:
        return False
    inside = False
    n = len(coords)
    j = n - 1
    for i in range(n):
        xi, yi = coords[i][0], coords[i][1]
        xj, yj = coords[j][0], coords[j][1]
        # Allow boundary points (within small epsilon)
        if _point_on_segment(x, y, xi, yi, xj, yj):
            return True
        intersects = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) if (yj - yi) != 0 else 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _point_on_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float, eps: float = 1e-6) -> bool:
    cross = (px - ax) * (by - ay) - (py - ay) * (bx - ax)
    if abs(cross) > eps:
        return False
    dot = (px - ax) * (bx - ax) + (py - ay) * (by - ay)
    if dot < -eps:
        return False
    sq_len = (bx - ax) ** 2 + (by - ay) ** 2
    return dot <= sq_len + eps


def _segments_intersect(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float], d: tuple[float, float]) -> bool:
    def orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = orient(a, b, c)
    o2 = orient(a, b, d)
    o3 = orient(c, d, a)
    o4 = orient(c, d, b)
    return (o1 * o2 < -1e-9) and (o3 * o4 < -1e-9)


def polygons_overlap(poly_a: list[list[float]], poly_b: list[list[float]]) -> bool:
    """Detect whether two polygons have positive interior overlap (shared edges allowed)."""
    min_ax, min_ay, max_ax, max_ay = polygon_bbox(poly_a)
    min_bx, min_by, max_bx, max_by = polygon_bbox(poly_b)
    if max_ax <= min_bx + 1e-6 or max_bx <= min_ax + 1e-6 or max_ay <= min_by + 1e-6 or max_by <= min_ay + 1e-6:
        return False

    # Check edge crossings
    na, nb = len(poly_a), len(poly_b)
    for i in range(na):
        a1 = (poly_a[i][0], poly_a[i][1])
        a2 = (poly_a[(i + 1) % na][0], poly_a[(i + 1) % na][1])
        for j in range(nb):
            b1 = (poly_b[j][0], poly_b[j][1])
            b2 = (poly_b[(j + 1) % nb][0], poly_b[(j + 1) % nb][1])
            if _segments_intersect(a1, a2, b1, b2):
                return True

    # Sample interior centroids and midpoints
    cx_a = sum(p[0] for p in poly_a) / na
    cy_a = sum(p[1] for p in poly_a) / na
    cx_b = sum(p[0] for p in poly_b) / nb
    cy_b = sum(p[1] for p in poly_b) / nb
    if point_in_polygon(cx_a, cy_a, poly_b) or point_in_polygon(cx_b, cy_b, poly_a):
        return True

    # Check strictly interior vertices
    for px, py in poly_a:
        if point_in_polygon(px, py, poly_b) and not any(
            _point_on_segment(px, py, poly_b[k][0], poly_b[k][1], poly_b[(k + 1) % nb][0], poly_b[(k + 1) % nb][1])
            for k in range(nb)
        ):
            return True
    for px, py in poly_b:
        if point_in_polygon(px, py, poly_a) and not any(
            _point_on_segment(px, py, poly_a[k][0], poly_a[k][1], poly_a[(k + 1) % na][0], poly_a[(k + 1) % na][1])
            for k in range(na)
        ):
            return True
    return False


def analyze_sprinkler_coverage(
    boundary_coords: list[list[float]],
    sprinklers: Iterable[dict],
    grid_resolution: int = 24,
) -> dict:
    """
    Compute geometry-based unique vs overlapping sprinkler coverage over a field polygon
    using deterministic grid sampling (never double-counting overlapping circles).
    """
    area_m2 = polygon_area(boundary_coords)
    if area_m2 <= 0:
        return {
            "field_area_m2": 0.0,
            "unique_covered_area_m2": 0.0,
            "coverage_pct": 0.0,
            "uncovered_area_m2": 0.0,
            "overlap_area_m2": 0.0,
            "active_flow_l_min": 0.0,
            "invalid_placements": [],
            "non_operational": [],
        }

    min_x, min_y, max_x, max_y = polygon_bbox(boundary_coords)
    step_x = (max_x - min_x) / grid_resolution
    step_y = (max_y - min_y) / grid_resolution

    sprinkler_list = list(sprinklers)
    invalid_placements: list[str] = []
    non_operational: list[str] = []
    operational_sprinklers: list[dict] = []

    for sp in sprinkler_list:
        if not point_in_polygon(float(sp["x_m"]), float(sp["y_m"]), boundary_coords):
            invalid_placements.append(str(sp.get("id", sp.get("name", "unknown"))))
        status = sp.get("operational_status", "Idle")
        if status in ("Unavailable", "Faulty", "Maintenance"):
            non_operational.append(str(sp.get("id", sp.get("name", "unknown"))))
        else:
            operational_sprinklers.append(sp)

    inside_points = 0
    covered_points = 0
    overlap_points = 0

    for ix in range(grid_resolution):
        px = min_x + (ix + 0.5) * step_x
        for iy in range(grid_resolution):
            py = min_y + (iy + 0.5) * step_y
            if not point_in_polygon(px, py, boundary_coords):
                continue
            inside_points += 1
            hits = 0
            for sp in operational_sprinklers:
                dx = px - float(sp["x_m"])
                dy = py - float(sp["y_m"])
                r = float(sp["coverage_radius_m"])
                if dx * dx + dy * dy <= r * r:
                    hits += 1
            if hits >= 1:
                covered_points += 1
            if hits >= 2:
                overlap_points += 1

    if inside_points == 0:
        coverage_ratio = 0.0
        overlap_ratio = 0.0
    else:
        coverage_ratio = covered_points / inside_points
        overlap_ratio = overlap_points / inside_points

    unique_covered = round(area_m2 * coverage_ratio, 2)
    overlap_area = round(area_m2 * overlap_ratio, 2)
    uncovered = round(max(0.0, area_m2 - unique_covered), 2)
    total_flow = sum(float(sp.get("flow_rate_l_min", 0.0)) for sp in operational_sprinklers)

    return {
        "field_area_m2": round(area_m2, 2),
        "unique_covered_area_m2": unique_covered,
        "coverage_pct": round(coverage_ratio * 100.0, 2),
        "uncovered_area_m2": uncovered,
        "overlap_area_m2": overlap_area,
        "active_flow_l_min": round(total_flow, 2),
        "invalid_placements": invalid_placements,
        "non_operational": non_operational,
    }


def suggest_sensor_placements(
    boundary_coords: list[list[float]],
    existing_sensors: Iterable[dict],
) -> dict:
    """
    Geometric heuristic sensor placement advisor.
    Note: Simplified geometric coverage heuristic, not a soil-variability model.
    """
    min_x, min_y, max_x, max_y = polygon_bbox(boundary_coords)
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5
    w = max_x - min_x
    h = max_y - min_y

    sensors_list = list(existing_sensors)
    soil_sensors = [s for s in sensors_list if s.get("sensor_type") == "soil_moisture"]
    suggestions: list[dict] = []
    warnings: list[str] = []

    if len(soil_sensors) == 0:
        warnings.append("Missing critical soil_moisture sensor.")
        if point_in_polygon(cx, cy, boundary_coords):
            suggestions.append({"sensor_type": "soil_moisture", "x_m": round(cx, 2), "y_m": round(cy, 2), "reason": "Primary field centroid coverage"})
    if len(soil_sensors) < 2 and polygon_area(boundary_coords) >= 400.0:
        warnings.append("Single soil_moisture sensor provides no local redundancy if a fault occurs.")
        candidates = [
            (min_x + 0.25 * w, min_y + 0.25 * h),
            (min_x + 0.75 * w, min_y + 0.75 * h),
        ]
        for cand_x, cand_y in candidates:
            if not point_in_polygon(cand_x, cand_y, boundary_coords):
                continue
            too_close = any(
                math.hypot(cand_x - float(s["x_m"]), cand_y - float(s["y_m"])) < min(w, h) * 0.25
                for s in soil_sensors
            )
            if not too_close:
                suggestions.append({
                    "sensor_type": "soil_moisture",
                    "x_m": round(cand_x, 2),
                    "y_m": round(cand_y, 2),
                    "reason": "Secondary redundant soil moisture node for neighbor cross-validation",
                })
                break

    return {
        "soil_moisture_count": len(soil_sensors),
        "warnings": warnings,
        "suggested_positions": suggestions,
    }


def suggest_sprinkler_placements(
    boundary_coords: list[list[float]],
    coverage_radius_m: float = 8.0,
) -> list[dict]:
    min_x, min_y, max_x, max_y = polygon_bbox(boundary_coords)
    spacing = max(3.0, coverage_radius_m * 1.4)
    suggestions: list[dict] = []
    x = min_x + spacing * 0.5
    while x < max_x:
        y = min_y + spacing * 0.5
        while y < max_y:
            if point_in_polygon(x, y, boundary_coords):
                suggestions.append({
                    "x_m": round(x, 2),
                    "y_m": round(y, 2),
                    "coverage_radius_m": coverage_radius_m,
                })
            y += spacing
        x += spacing
    if not suggestions:
        cx = (min_x + max_x) * 0.5
        cy = (min_y + max_y) * 0.5
        if point_in_polygon(cx, cy, boundary_coords):
            suggestions.append({"x_m": round(cx, 2), "y_m": round(cy, 2), "coverage_radius_m": coverage_radius_m})
    return suggestions
