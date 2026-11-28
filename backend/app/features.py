"""Feature engineering (FR-3.x). The SAME code builds features for training and inference (FR-3.4)."""
import numpy as np
import pandas as pd

FEATURES = [
    "loss_ff", "loss_ma3", "irradiance", "temperature", "humidity", "wind", "rainfall",
    "rain3", "rain7", "wind3", "wind7", "expected_kwh", "measured_kwh",
    "days_since_clean", "rain_next_fcst", "month_sin", "month_cos",
]


def expected_energy_kwh(capacity_kwp, irradiance_wm2, temperature_c):
    """Expected daily energy (kWh) of a CLEAN array under the same irradiance and temperature (A-model).

    Uses 10 effective daylight hours and a 0.4 %/degC temperature derating above 25 degC.
    """
    irr = np.asarray(irradiance_wm2, dtype=float)
    t = np.asarray(temperature_c, dtype=float)
    return capacity_kwp * (irr / 1000.0) * 10.0 * (1.0 - 0.004 * np.maximum(t - 25.0, 0.0))


def risk_class(loss_pct, low=3.0, high=8.0):
    """BR-2: Low if L < low, Medium if low <= L <= high, High if L > high."""
    if loss_pct is None or (isinstance(loss_pct, float) and np.isnan(loss_pct)):
        return None
    return "Low" if loss_pct < low else ("High" if loss_pct > high else "Medium")


def build_frame(out_rows, weather_rows, cleaning_dates, capacity_kwp, cfg, install_date=None, rain_next_override=None):
    """Return a daily DataFrame (index = date) with raw columns, validity flags and engineered features.

    out_rows: list of dicts(ts, measured_kwh, expected_kwh, quality_flag)
    weather_rows: list of dicts(ts, rainfall_mm, humidity_pct, wind_ms, temperature_c, irradiance_wm2, pm10)
    rain_next_override: optional forecast of rainfall (mm) for the day AFTER the last date.
    """
    if not out_rows:
        return pd.DataFrame()
    out = pd.DataFrame(out_rows)
    out["ts"] = pd.to_datetime(out["ts"])
    out = out.drop_duplicates("ts", keep="last").set_index("ts").sort_index()
    idx = pd.date_range(out.index.min(), out.index.max(), freq="D")
    df = out.reindex(idx)
    df["quality_flag"] = df["quality_flag"].fillna("missing")      # gaps are flagged, never filled (FR-2.2)

    w = pd.DataFrame(weather_rows) if weather_rows else pd.DataFrame(
        columns=["ts", "rainfall_mm", "humidity_pct", "wind_ms", "temperature_c", "irradiance_wm2", "pm10"])
    if len(w):
        w["ts"] = pd.to_datetime(w["ts"])
        w = w.drop_duplicates("ts", keep="last").set_index("ts").sort_index()
    w = w.reindex(idx)
    df["rainfall"] = w["rainfall_mm"].astype(float)
    df["humidity"] = w["humidity_pct"].astype(float)
    df["wind"] = w["wind_ms"].astype(float)
    df["temperature"] = w["temperature_c"].astype(float)
    df["irradiance"] = w["irradiance_wm2"].astype(float)
    df["pm10"] = w["pm10"].astype(float)
    df["measured_kwh"] = df["measured_kwh"].astype(float)
    df["expected_kwh"] = df["expected_kwh"].astype(float)
    calc = pd.Series(expected_energy_kwh(capacity_kwp, df["irradiance"].fillna(0), df["temperature"].fillna(25)), index=idx)
    df["expected_kwh"] = df["expected_kwh"].fillna(calc.where(df["irradiance"].notna()))

    low_irr = cfg["low_irradiance_wm2"]
    df.loc[(df["irradiance"] < low_irr) & (df["quality_flag"] == "ok"), "quality_flag"] = "low_irradiance"   # FR-2.4 / BR-4
    df["valid"] = (df["quality_flag"] == "ok") & df["measured_kwh"].notna() & df["expected_kwh"].gt(0)
    df["sr"] = np.where(df["valid"], df["measured_kwh"] / df["expected_kwh"], np.nan)           # FR-3.1
    df["loss_pct"] = (1.0 - df["sr"]) * 100.0

    # data-quality score (FR-2.5): share of the last 7 days that are not missing/outlier
    bad = df["quality_flag"].isin(["missing", "outlier"]).astype(float)
    df["quality"] = 1.0 - bad.rolling(7, min_periods=1).mean()

    # soiling state carried over days with no valid estimate (stale days are visible via stale_days)
    df["loss_ff"] = df["loss_pct"].ffill()
    last_valid = pd.Series(np.where(df["valid"], np.arange(len(df)), np.nan), index=idx).ffill()
    df["stale_days"] = np.arange(len(df)) - last_valid
    df["loss_ma3"] = df["loss_pct"].rolling(3, min_periods=1).mean().ffill()
    df["measured_kwh"] = df["measured_kwh"].where(df["valid"]).ffill()
    df["expected_kwh"] = df["expected_kwh"].where(df["valid"]).ffill()

    df["rainfall_obs"] = df["rainfall"]
    rain = df["rainfall"].fillna(0.0)
    df["rainfall"] = rain
    wind = df["wind"].ffill().bfill()
    df["rain3"] = rain.rolling(3, min_periods=1).sum()                                           # FR-3.3
    df["rain7"] = rain.rolling(7, min_periods=1).sum()
    df["wind3"] = wind.rolling(3, min_periods=1).mean()
    df["wind7"] = wind.rolling(7, min_periods=1).mean()
    for c in ["irradiance", "temperature", "humidity"]:
        df[c] = df[c].ffill()
    df["wind"] = wind

    # days since last cleaning (BR-5)
    cdates = np.array(sorted(pd.to_datetime(list(cleaning_dates)).values)) if len(cleaning_dates) else np.array([], dtype="datetime64[ns]")
    base = pd.Timestamp(install_date) if install_date is not None else df.index[0]
    dvals = df.index.values
    if len(cdates):
        pos = np.searchsorted(cdates, dvals, side="right") - 1
        last = np.where(pos >= 0, cdates[np.clip(pos, 0, None)], np.datetime64(base))
    else:
        last = np.full(len(dvals), np.datetime64(base))
    df["days_since_clean"] = ((dvals - last) / np.timedelta64(1, "D")).astype(float).clip(min=0)

    nxt = rain.shift(-1)
    if rain_next_override is not None and len(nxt):
        nxt.iloc[-1] = float(rain_next_override)
    assumed = []
    for col, default in (('humidity', 50.0), ('wind', 2.0)):
        if df[col].isna().all():
            df[col] = default; assumed.append(col)
    if assumed:
        df['wind3'] = df['wind']; df['wind7'] = df['wind']
    if df['rainfall_obs'].isna().all():
        assumed.append('rainfall')
    df.attrs['assumed_weather'] = assumed
    df["rain_next_fcst"] = nxt.fillna(0.0)                    # forecast rainfall for the next day
    m = df.index.month.values
    df["month_sin"] = np.sin(2 * np.pi * m / 12)
    df["month_cos"] = np.cos(2 * np.pi * m / 12)
    df["loss_next"] = df["loss_pct"].shift(-1)                 # training target: next-day loss
    return df


def schema_check(payload: dict):
    """Reject inputs that do not match the feature schema (NFR-6 / T10). Returns list of error strings."""
    errs = []
    for k, v in payload.items():
        if k not in FEATURES:
            errs.append(f"unknown feature '{k}'")
        elif not isinstance(v, (int, float)) or isinstance(v, bool) or np.isnan(v):
            errs.append(f"feature '{k}' must be a number")
    return errs
