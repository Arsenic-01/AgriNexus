from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any


@dataclass(frozen=True)
class WeatherState:
    condition: str
    temperature_c: float
    humidity_pct: float
    rainfall_mm: float
    wind_speed_ms: float


@dataclass(frozen=True)
class WeatherForecastItem:
    target_sim_time: datetime
    horizon_hours: int
    expected_rainfall_mm: float
    forecast_temp_c: float
    forecast_humidity_pct: float
    forecast_wind_ms: float
    confidence: float


@dataclass
class ScheduledWeatherEvent:
    start_tick: int
    end_tick: int
    condition: str
    rainfall_mm_per_hour: float = 0.0
    temp_offset_c: float = 0.0
    humidity_offset_pct: float = 0.0
    wind_offset_ms: float = 0.0
    field_ids: list[str] = field(default_factory=list)  # empty => all fields
    unexpected: bool = False  # if True, hidden from forecasts until start_tick!


class WeatherProvider(ABC):
    @abstractmethod
    def get_true_weather(self, tick: int, sim_time: datetime, field_id: str | None = None) -> WeatherState:
        ...

    @abstractmethod
    def get_forecast(
        self,
        current_tick: int,
        current_sim_time: datetime,
        horizon_hours: int = 12,
        step_hours: int = 3,
    ) -> list[WeatherForecastItem]:
        ...


PROFILE_BASELINES: dict[str, dict[str, float]] = {
    "temperate_mixed": {"temp_mean": 28.0, "temp_amp": 6.5, "hum_mean": 52.0, "wind_mean": 2.6, "rain_prob": 0.025},
    "hot_dry": {"temp_mean": 34.5, "temp_amp": 8.0, "hum_mean": 32.0, "wind_mean": 3.4, "rain_prob": 0.0},
    "sunny": {"temp_mean": 30.0, "temp_amp": 7.0, "hum_mean": 44.0, "wind_mean": 2.2, "rain_prob": 0.0},
    "cloudy_humid": {"temp_mean": 24.0, "temp_amp": 4.0, "hum_mean": 78.0, "wind_mean": 2.9, "rain_prob": 0.08},
    "monsoon_rain": {"temp_mean": 25.0, "temp_amp": 3.5, "hum_mean": 84.0, "wind_mean": 4.2, "rain_prob": 0.22},
}


class SimulatedWeatherProvider(WeatherProvider):
    """
    Deterministic offline simulated weather engine with separate ground-truth weather
    and uncertainty-bearing weather forecasts (forecasts never leak unexpected events
    or exact future ground truth).
    """

    def __init__(
        self,
        seed: int = 42,
        profile: str = "temperate_mixed",
        tick_minutes: int = 5,
        scheduled_events: list[dict[str, Any]] | None = None,
    ) -> None:
        self.seed = seed
        self.profile = profile if profile in PROFILE_BASELINES else "temperate_mixed"
        self.tick_minutes = tick_minutes
        self.events: list[ScheduledWeatherEvent] = []
        for ev in scheduled_events or []:
            self.events.append(
                ScheduledWeatherEvent(
                    start_tick=int(ev.get("start_tick", 0)),
                    end_tick=int(ev.get("end_tick", 12)),
                    condition=str(ev.get("condition", "heavy_rain")),
                    rainfall_mm_per_hour=float(ev.get("rainfall_mm_per_hour", 12.0)),
                    temp_offset_c=float(ev.get("temp_offset_c", -3.0)),
                    humidity_offset_pct=float(ev.get("humidity_offset_pct", 18.0)),
                    wind_offset_ms=float(ev.get("wind_offset_ms", 1.5)),
                    field_ids=[str(f) for f in ev.get("field_ids", [])],
                    unexpected=bool(ev.get("unexpected", False)),
                )
            )
        self._truth_cache: dict[tuple[int, str | None], WeatherState] = {}

    def add_event(self, event: dict[str, Any]) -> None:
        self.events.append(
            ScheduledWeatherEvent(
                start_tick=int(event.get("start_tick", 0)),
                end_tick=int(event.get("end_tick", 12)),
                condition=str(event.get("condition", "heavy_rain")),
                rainfall_mm_per_hour=float(event.get("rainfall_mm_per_hour", 12.0)),
                temp_offset_c=float(event.get("temp_offset_c", -3.0)),
                humidity_offset_pct=float(event.get("humidity_offset_pct", 18.0)),
                wind_offset_ms=float(event.get("wind_offset_ms", 1.5)),
                field_ids=[str(f) for f in event.get("field_ids", [])],
                unexpected=bool(event.get("unexpected", False)),
            )
        )
        # Invalidate future cache entries from start_tick onward
        start_t = int(event.get("start_tick", 0))
        self._truth_cache = {k: v for k, v in self._truth_cache.items() if k[0] < start_t}

    def _base_climate_at(self, tick: int, sim_time: datetime) -> WeatherState:
        cfg = PROFILE_BASELINES[self.profile]
        rng = random.Random(self.seed * 10007 + tick // 6)  # smooth 30-min weather regimes
        hour = sim_time.hour + sim_time.minute / 60.0
        diurnal = math.sin(math.pi * (hour - 8.0) / 12.0)

        temp = cfg["temp_mean"] + cfg["temp_amp"] * diurnal + rng.gauss(0.0, 0.7)
        hum = cfg["hum_mean"] - 14.0 * diurnal + rng.gauss(0.0, 3.0)
        wind = max(0.2, cfg["wind_mean"] + 0.8 * math.sin(tick / 18.0) + rng.gauss(0.0, 0.4))

        # Deterministic stochastic background shower blocks (3-hour blocks)
        block = tick // max(1, (180 // self.tick_minutes))
        block_rng = random.Random(self.seed * 31337 + block)
        rain_mm = 0.0
        condition = "sunny" if diurnal > 0.2 else "cloudy"
        if self.profile == "hot_dry" and temp > 34.0:
            condition = "hot_dry"
        if block_rng.random() < cfg["rain_prob"]:
            intensity_mm_hr = block_rng.uniform(0.8, 3.5)
            rain_mm = intensity_mm_hr * (self.tick_minutes / 60.0)
            condition = "heavy_rain" if intensity_mm_hr >= 3.0 else "light_rain"
            hum = min(98.0, hum + 15.0)
            temp -= 2.0

        return WeatherState(
            condition=condition,
            temperature_c=round(max(-5.0, min(50.0, temp)), 2),
            humidity_pct=round(max(12.0, min(100.0, hum)), 2),
            rainfall_mm=round(max(0.0, rain_mm), 3),
            wind_speed_ms=round(max(0.0, wind), 2),
        )

    def get_true_weather(self, tick: int, sim_time: datetime, field_id: str | None = None) -> WeatherState:
        key = (tick, field_id)
        if key in self._truth_cache:
            return self._truth_cache[key]

        base = self._base_climate_at(tick, sim_time)
        temp = base.temperature_c
        hum = base.humidity_pct
        wind = base.wind_speed_ms
        rain = base.rainfall_mm
        condition = base.condition

        for ev in self.events:
            if ev.start_tick <= tick <= ev.end_tick:
                if not ev.field_ids or (field_id and field_id in ev.field_ids):
                    rain += ev.rainfall_mm_per_hour * (self.tick_minutes / 60.0)
                    temp += ev.temp_offset_c
                    hum += ev.humidity_offset_pct
                    wind += ev.wind_offset_ms
                    condition = ev.condition

        state = WeatherState(
            condition=condition,
            temperature_c=round(max(-5.0, min(50.0, temp)), 2),
            humidity_pct=round(max(10.0, min(100.0, hum)), 2),
            rainfall_mm=round(max(0.0, rain), 3),
            wind_speed_ms=round(max(0.0, wind), 2),
        )
        self._truth_cache[key] = state
        return state

    def get_forecast(
        self,
        current_tick: int,
        current_sim_time: datetime,
        horizon_hours: int = 12,
        step_hours: int = 3,
    ) -> list[WeatherForecastItem]:
        """
        Produce forecast ONLY from information available at current_tick:
        - Scheduled non-unexpected events are visible with timing/intensity uncertainty.
        - Unexpected rainfall events are NOT exposed before they begin.
        - Forecast error grows with horizon_hours.
        """
        forecasts: list[WeatherForecastItem] = []
        ticks_per_hour = max(1, 60 // self.tick_minutes)

        for h in range(step_hours, horizon_hours + 1, step_hours):
            target_tick = current_tick + h * ticks_per_hour
            target_time = current_sim_time + timedelta(hours=h)
            rng = random.Random(self.seed * 7919 + current_tick * 31 + h)

            base = self._base_climate_at(target_tick, target_time)
            rain_expected_mm_hr = base.rainfall_mm * (60.0 / self.tick_minutes)

            for ev in self.events:
                # Only events already started OR explicitly non-unexpected are known to the forecaster
                known_at_now = (not ev.unexpected) or (ev.start_tick <= current_tick)
                if known_at_now and ev.start_tick <= target_tick <= ev.end_tick:
                    rain_expected_mm_hr += ev.rainfall_mm_per_hour

            # Forecast uncertainty grows with horizon
            uncertainty_scale = 0.08 + 0.025 * h
            rain_noise = rng.gauss(1.0, uncertainty_scale) if rain_expected_mm_hr > 0 else max(0.0, rng.gauss(0.0, 0.35))
            forecast_rain_mm = max(0.0, rain_expected_mm_hr * step_hours * max(0.4, rain_noise)) if rain_expected_mm_hr > 0 else max(0.0, rain_noise)
            forecast_temp = base.temperature_c + rng.gauss(0.0, 0.6 + 0.12 * h)
            forecast_hum = max(10.0, min(100.0, base.humidity_pct + rng.gauss(0.0, 2.0 + 0.4 * h)))
            forecast_wind = max(0.0, base.wind_speed_ms + rng.gauss(0.0, 0.3 + 0.08 * h))
            confidence = round(max(0.35, min(0.96, 0.96 - 0.028 * h)), 3)

            forecasts.append(
                WeatherForecastItem(
                    target_sim_time=target_time,
                    horizon_hours=h,
                    expected_rainfall_mm=round(forecast_rain_mm, 2),
                    forecast_temp_c=round(forecast_temp, 2),
                    forecast_humidity_pct=round(forecast_hum, 2),
                    forecast_wind_ms=round(forecast_wind, 2),
                    confidence=confidence,
                )
            )
        return forecasts
