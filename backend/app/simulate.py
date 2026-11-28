"""Simulated 3-year daily dataset (A4, DR-4) and strategy replay for the acceptance comparison (Section 8).

Soiling dynamics: dust accumulates daily (seasonal, wind-dependent); rain >= 5 mm removes most of it,
1-5 mm removes some; a cleaning resets it. These are SIMULATED data and must be re-validated on real sites (OI-1).
"""
from dataclasses import dataclass
from datetime import date, timedelta
import numpy as np
import pandas as pd
from . import config, scheduler
from .features import expected_energy_kwh

DAYS = 1095


@dataclass
class Sim:
    weather: pd.DataFrame      # date-indexed weather
    expected: np.ndarray       # clean daily energy kWh
    measured: np.ndarray       # measured daily energy kWh (NaN where missing)
    flags: list
    rate: np.ndarray           # dust accumulation pp/day
    wash: np.ndarray           # residual factor for rain >= 5 mm
    noise: np.ndarray
    loss: np.ndarray           # true soiling loss pp
    cleanings: list            # historical cleaning dates
    capacity: float


def _weather(rng, start, days, lat):
    idx = pd.date_range(start, periods=days, freq="D")
    doy = idx.dayofyear.values
    monsoon = ((doy >= 166) & (doy <= 273))
    winter = (doy >= 305) | (doy <= 60)
    p_rain = np.where(monsoon, 0.55, np.where(winter, 0.03, 0.06))
    rain = np.where(rng.random(days) < p_rain, rng.exponential(np.where(monsoon, 14.0, 5.0)), 0.0)
    cloud = np.where(rain > 0, 0.35 + 0.25 * rng.random(days), 1.0) * np.where(monsoon, 0.8, 1.0)
    seasonal = 640 + 70 * np.sin(2 * np.pi * (doy - 80) / 365)
    irr = np.clip(seasonal * cloud + rng.normal(0, 25, days), 60, 900)
    # a few heavily overcast days
    irr[rng.random(days) < 0.015] = rng.uniform(80, 180)
    temp = 26 + 8 * np.sin(2 * np.pi * (doy - 100) / 365) - np.where(monsoon, 3, 0) + rng.normal(0, 1.5, days)
    hum = np.clip(38 + np.where(monsoon, 38, 0) + np.where(rain > 0, 12, 0) + rng.normal(0, 7, days), 12, 99)
    wind = np.clip(2.5 + 1.2 * np.sin(2 * np.pi * (doy - 120) / 365) + rng.normal(0, 0.9, days), 0.3, 12)
    pm10 = np.clip(70 + 40 * winter - 35 * monsoon + 12 * wind + rng.normal(0, 15, days), 10, 400)
    w = pd.DataFrame(dict(rainfall_mm=rain.round(1), humidity_pct=hum.round(1), wind_ms=wind.round(2),
                          temperature_c=temp.round(1), irradiance_wm2=irr.round(1), pm10=pm10.round(1)), index=idx)
    return w


def _step(L, t, sim_rate, sim_wash, rain):
    L = L + sim_rate[t]
    if rain[t] >= 5:
        L *= sim_wash[t]
    elif rain[t] >= 1:
        L *= 0.85
    return min(L, 30.0)


def simulate(start=None, days=DAYS, capacity=100.0, lat=22.72, seed=config.RANDOM_SEED, clean_every=45, weather=None):
    """Simulate PV output + soiling. With `weather` (real NASA POWER / Open-Meteo data) the weather is REAL and only the
    panel soiling and measured output are simulated; real PM10 (if present) drives the dust deposition rate."""
    rng = np.random.default_rng(seed)
    if weather is not None:
        w = weather.copy(); days = len(w)
    else:
        start = start or (date(2026, 11, 26) - timedelta(days=days - 1))
        w = _weather(rng, start, days, lat)
    doy = w.index.dayofyear.values
    dry = ~((doy >= 166) & (doy <= 273))
    if weather is not None and "pm10" in w and w["pm10"].notna().any():
        pm = w["pm10"].fillna(w["pm10"].median()).values
        rate = (0.0026 * pm + 0.02 * w["wind_ms"].values) * (0.8 + 0.4 * rng.random(days))
    else:
        rate = (0.20 + 0.16 * dry + 0.08 * (w["wind_ms"].values / 4)) * (0.8 + 0.4 * rng.random(days))
    wash = 0.10 + 0.20 * rng.random(days)
    noise = rng.normal(0, 0.005, days)
    expected = expected_energy_kwh(capacity, w["irradiance_wm2"].values, w["temperature_c"].values)
    rain = w["rainfall_mm"].values
    # historical practice: manual cleaning roughly every `clean_every` days
    cleanings, next_clean = [], int(clean_every * (0.5 + rng.random()))
    L = 1.0
    loss = np.zeros(days)
    for t in range(days):
        if t == next_clean:
            L = 0.5
            cleanings.append(w.index[t].date())
            next_clean = t + int(clean_every * (0.8 + 0.4 * rng.random()))
        L = _step(L, t, rate, wash, rain)
        loss[t] = L
    measured = expected * (1 - loss / 100.0) * (1 + noise)
    flags = ["ok"] * days
    for t in rng.choice(days, size=int(days * 0.015), replace=False):      # missing readings
        measured[t] = np.nan
        flags[t] = "missing"
    for t in rng.choice(days, size=int(days * 0.004), replace=False):      # outliers (flagged, kept)
        if flags[t] == "ok":
            measured[t] = expected[t] * rng.uniform(1.4, 1.8)
            flags[t] = "outlier"
    return Sim(w, expected, measured, flags, rate, wash, noise, loss, cleanings, capacity)


def compare_strategies(sim: Sim, start_idx: int, cfg: dict):
    """Replay the soiling dynamics over [start_idx, end) under three policies and compare total cost."""
    rain = sim.weather["rainfall_mm"].values
    exp = sim.expected
    n = len(exp)
    cost_clean = scheduler.cleaning_cost(cfg)
    tariff = cfg["tariff_rs_kwh"]
    L0 = sim.loss[start_idx - 1]
    hist_rate = []

    def run(policy):
        L, last, cleans, lost = L0, -10**6, 0, 0.0
        hist = []
        for t in range(start_idx, n):
            if policy(t, L, last, hist):
                L, last = 0.5, t
                cleans += 1
            L = _step(L, t, sim.rate, sim.wash, rain)
            hist.append(L)
            lost += exp[t] * L / 100.0 * tariff
        return dict(cleanings=cleans, cleaning_cost_rs=cleans * cost_clean, lost_energy_rs=round(lost),
                    total_cost_rs=round(cleans * cost_clean + lost))

    def fixed14(t, L, last, hist):
        return t - last >= 14

    def reactive8(t, L, last, hist):
        return L > 8.0

    def smart(t, L, last, hist):
        # the system only sees yesterday's soiling estimate and a 7-day rain forecast
        L_seen = hist[-1] if hist else L0
        rate = scheduler.estimate_rate(hist[-30:]) if len(hist) > 5 else 0.15
        fc = rain[t + 1: t + 8]
        p = scheduler.plan(L_seen, rate, float(np.mean(exp[max(0, t - 30):t])), fc, cfg, horizon_days=7)
        return p["decision"] == "clean" and p["start_day"] == 0

    return {"fixed_14_day": run(fixed14), "reactive_8pct": run(reactive8), "solarshield": run(smart)}
