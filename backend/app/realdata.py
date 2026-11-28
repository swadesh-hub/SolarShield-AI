"""Real data sources (cached under backend/data/ so the app works offline afterwards).

  * NASA POWER (https://power.larc.nasa.gov) - daily satellite/reanalysis weather: irradiance, temperature, humidity, wind, rain.
    Free, no key. Gridded (about 0.5 degree), so values are regional, not a site sensor.
  * Open-Meteo Air Quality (CAMS reanalysis) - hourly PM10, averaged to daily. Free, no key; used as the optional dust input (FR-1.4).

Not used (need a login/registration or blocked automated access): Kaggle datasets, DeepSolarEye, Mendeley Jaipur data.
Credit: NASA POWER (public domain); Open-Meteo.com (CC BY 4.0) with Copernicus Atmosphere Monitoring Service data.
"""
import datetime as dt
from pathlib import Path
import httpx
import numpy as np
import pandas as pd
from . import config

DATA = config.BASE / "data"
NASA = "https://power.larc.nasa.gov/api/temporal/daily/point"
AQ = "https://air-quality-api.open-meteo.com/v1/air-quality"
IRR_FACTOR = 100.0   # kWh/m2/day -> mean daytime W/m2 for the app's 10 sun-hour energy model (5 kWh/m2/day = 500 W/m2)


def fetch_nasa(lat, lon, start="20230101", end=None):
    end = end or dt.date.today().strftime("%Y%m%d")
    r = httpx.get(NASA, timeout=120, params=dict(parameters="ALLSKY_SFC_SW_DWN,T2M,RH2M,WS2M,PRECTOTCORR", community="RE",
                                                longitude=lon, latitude=lat, start=start, end=end, format="JSON"))
    r.raise_for_status()
    p = r.json()["properties"]["parameter"]
    df = pd.DataFrame(p)
    df.index = pd.to_datetime(df.index, format="%Y%m%d")
    df = df.replace(-999, np.nan).dropna()
    return pd.DataFrame(dict(
        rainfall_mm=df["PRECTOTCORR"].clip(lower=0).round(2), humidity_pct=df["RH2M"].clip(0, 100).round(1), wind_ms=df["WS2M"].round(2),
        temperature_c=df["T2M"].round(1), irradiance_wm2=(df["ALLSKY_SFC_SW_DWN"] * IRR_FACTOR).clip(0, 1500).round(1)))


def fetch_pm10(lat, lon, start, end):
    """Daily mean PM10 (ug/m3) from CAMS via Open-Meteo, fetched per year. Returns a Series (may be empty)."""
    parts = []
    s = pd.Timestamp(start)
    while s <= pd.Timestamp(end):
        e = min(pd.Timestamp(end), s + pd.DateOffset(years=1) - pd.Timedelta(days=1))
        r = httpx.get(AQ, timeout=120, params=dict(latitude=lat, longitude=lon, hourly="pm10", start_date=s.date().isoformat(), end_date=e.date().isoformat()))
        r.raise_for_status()
        h = r.json()["hourly"]
        parts.append(pd.Series(h["pm10"], index=pd.to_datetime(h["time"]), dtype=float))
        s = e + pd.Timedelta(days=1)
    return pd.concat(parts).resample("D").mean().round(1) if parts else pd.Series(dtype=float)


def load_weather(name, lat, lon, days=1095, refresh=False):
    """Return a date-indexed DataFrame of `days` consecutive days ending at the latest day NASA POWER has data for.
    Uses data/<name>_weather.csv if present; otherwise downloads and caches. Raises on network failure."""
    DATA.mkdir(exist_ok=True)
    f = DATA / f"{name}_weather.csv"
    if f.exists() and not refresh:
        df = pd.read_csv(f, index_col=0, parse_dates=True)
    else:
        df = fetch_nasa(lat, lon)
        df = df.asfreq("D")
        df = df.interpolate(limit=3).dropna()                 # tiny interior gaps only; nothing at the ragged end
        try:
            df["pm10"] = fetch_pm10(lat, lon, df.index[0], df.index[-1]).reindex(df.index)
        except Exception:
            df["pm10"] = np.nan
        df.to_csv(f)
    df = df.asfreq("D").interpolate(limit=3).dropna(subset=["irradiance_wm2", "temperature_c"])
    return df.iloc[-days:]
