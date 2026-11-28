"""Thermal vs soiling loss breakdown (hybrid physics + XGBoost).

Daily energy accounting for a panel:
    potential (nameplate x irradiance x sun hours)
      - thermal loss   : heat derating of a CLEAN array         <- cannot be fixed by cleaning
      - soiling loss   : clean-array output minus measured      <- the part cleaning can recover
      = delivered (measured)

The clean-array performance ratio is physics (cell temperature = ambient + (NOCT-20)/800 x irradiance, -0.4 %/degC above 25 degC)
multiplied by an XGBoost correction learned from days right after cleaning/rain (when soiling is ~0), using weather features.
Everything is an ESTIMATE: it needs recorded cleanings and clean-day data, and ignores shading, degradation and faults.
"""
import joblib
import numpy as np
from datetime import datetime
from xgboost import XGBRegressor
from sklearn.metrics import mean_absolute_error
from . import config
from .features import expected_energy_kwh

PATH = config.MODEL_DIR / "thermal_xgb.joblib"
FEATS = ["temperature", "irradiance", "wind", "humidity", "month_sin", "month_cos"]
GAMMA = 0.004          # power temperature coefficient per degC
NOCT = 45.0
SUN_HOURS = 10.0
_cache = {}


def potential_kwh(cap_kwp, irr):
    return np.asarray(cap_kwp * (np.asarray(irr, dtype=float) / 1000.0) * SUN_HOURS)


def physics_pr(temp, irr, wind=None):
    """Clean-array performance ratio from cell temperature (>= 25 degC derates)."""
    tc = np.asarray(temp, dtype=float) + (NOCT - 20.0) / 800.0 * np.asarray(irr, dtype=float)
    return 1.0 - GAMMA * np.maximum(tc - 25.0, 0.0)


def _clean_rows(df):
    d = df[df["valid"] & df[FEATS].notna().all(axis=1)]
    return d[(d["days_since_clean"] <= 3) | (d["rain3"] >= 10)]      # soiling ~ 0 shortly after a wash or heavy rain


def train(df, cap_kwp):
    d = _clean_rows(df)
    if len(d) < 30:
        raise ValueError("Not enough clean-day data (need at least 30 days soon after cleaning or rain) to train the thermal model")
    pot = potential_kwh(cap_kwp, d["irradiance"].values)
    pr_obs = d["measured_kwh"].values / pot
    base = physics_pr(d["temperature"].values, d["irradiance"].values)
    corr = np.clip(pr_obs / base, 0.7, 1.3)
    cut = int(len(d) * 0.7)
    X = d[FEATS].values
    m = XGBRegressor(n_estimators=200, max_depth=3, learning_rate=0.05, subsample=0.8, random_state=config.RANDOM_SEED, n_jobs=1)
    m.fit(X[:cut], corr[:cut])
    hold = slice(cut, None)
    mae_phys = float(mean_absolute_error(pr_obs[hold], base[hold]))
    mae_hyb = float(mean_absolute_error(pr_obs[hold], base[hold] * m.predict(X[hold])))
    m.fit(X, corr)                                                       # final fit on all clean rows
    bundle = dict(model=m, trained_at=datetime.now().isoformat(), n_clean_days=int(len(d)),
                  mae_physics_only=mae_phys, mae_hybrid=mae_hyb, features=FEATS)
    config.MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump(bundle, PATH)
    _cache.clear()
    return bundle


def load():
    if "b" not in _cache and PATH.exists():
        try:
            _cache["b"] = joblib.load(PATH)
        except Exception:
            return None
    return _cache.get("b")


def breakdown(df, cap_kwp, tariff, bundle, days=90):
    """Daily + summary thermal/soiling split over the last `days` valid days."""
    df = df.copy()
    df['wind'] = df['wind'].fillna(2.0); df['humidity'] = df['humidity'].fillna(50.0)    # typical values if a site has none
    d = df[df["valid"] & df[FEATS].notna().all(axis=1)].tail(days)
    if d.empty:
        return None
    pot = potential_kwh(cap_kwp, d["irradiance"].values)
    base = physics_pr(d["temperature"].values, d["irradiance"].values)
    pr_hat = np.clip(base * bundle["model"].predict(d[FEATS].values), 0.3, 1.0)
    meas = d["measured_kwh"].values
    thermal = pot * (1 - pr_hat)
    soiling = np.maximum(pot * pr_hat - meas, 0.0)
    rows = [dict(date=str(i.date()), potential_kwh=round(float(p), 1), thermal_kwh=round(float(t), 1), soiling_kwh=round(float(s), 1),
                 delivered_kwh=round(float(m), 1), temperature_c=round(float(tc), 1))
            for i, p, t, s, m, tc in zip(d.index, pot, thermal, soiling, meas, d["temperature"].values)]
    T, S, P, M = float(thermal.sum()), float(soiling.sum()), float(pot.sum()), float(meas.sum())
    lost = T + S
    last7 = slice(-7, None)
    t7, s7 = float(thermal[last7].sum()), float(soiling[last7].sum())
    share_soil = s7 / (t7 + s7) if (t7 + s7) > 0 else 0.0
    if share_soil < 0.3:
        insight = (f"Over the last week about {100 - share_soil * 100:.0f}% of your lost energy is caused by heat, not dust. "
                   "Cleaning cannot recover heat losses, so washing now would mostly waste money and water.")
    elif share_soil < 0.6:
        insight = f"Heat and dust both matter: roughly {share_soil * 100:.0f}% of last week's losses are soiling (recoverable by cleaning), the rest is heat."
    else:
        insight = f"Most losses ({share_soil * 100:.0f}% last week) come from soiling, which cleaning can recover."
    return dict(
        summary=dict(days=int(len(d)), potential_kwh=round(P, 0), delivered_kwh=round(M, 0), thermal_loss_kwh=round(T, 0), soiling_loss_kwh=round(S, 0),
                     thermal_loss_pct=round(T / P * 100, 2), soiling_loss_pct=round(S / P * 100, 2),
                     thermal_loss_rs=round(T * tariff), soiling_loss_rs=round(S * tariff),
                     recoverable_share_pct=round(S / lost * 100, 1) if lost > 0 else 0.0,
                     last7_soiling_share_pct=round(share_soil * 100, 1)),
        today=rows[-1], insight=insight, series=rows,
        model=dict(name="Physics + XGBoost correction", clean_days_used=bundle["n_clean_days"],
                   mae_physics_only_pr=round(bundle["mae_physics_only"], 4), mae_hybrid_pr=round(bundle["mae_hybrid"], 4),
                   trained_at=bundle["trained_at"]),
        assumptions=dict(sun_hours=SUN_HOURS, temp_coefficient_pct_per_c=GAMMA * 100, noct_c=NOCT, tariff_rs_per_kwh=tariff),
        note="Estimate. Thermal loss is learned from clean days; shading, degradation and faults are not separated (SRS OI-2).")
