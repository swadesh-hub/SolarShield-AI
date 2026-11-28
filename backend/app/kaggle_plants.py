"""Real plant data: Kaggle "Solar Power Generation Data" (Ani Kannal) - two Indian plants, 22 inverters each,
15-minute AC power + plant weather sensor, 15 May - 17 Jun 2020 (34 days).

Downloaded through Kaggle's documented public download endpoint (no login needed for this dataset) into backend/data_raw/
(not committed: data files (c) original authors). Converted to daily CSVs and loaded through the platform's own CSV import
path (FR-1.2), so validation/flagging applies. Honest limits (also shown in the UI):
  * only 34 days, so it cannot train models - it is used to run the platform on real readings;
  * nameplate capacity is not given -> estimated so the best 10 % of days run at a performance ratio of 0.85;
  * no rain/humidity/wind and no plant location in the data; no cleaning records -> losses may include faults and shading
    (Plant 2 is known to have under-performing strings), and 'days since cleaning' is not meaningful.
    Run: python -m app.kaggle_plants          (downloads if needed, loads into the DB; safe to repeat)
"""
import io
import sys
import zipfile
from pathlib import Path
import httpx
import numpy as np
import pandas as pd
from . import config
from .db import SessionLocal, Site, Panel, CostConfig, UserPanelAccess, User, WeatherRecord, init_db
from . import ingestion

RAW = config.BASE / "data_raw" / "kaggle_solar_plants"
URL = "https://www.kaggle.com/api/v1/datasets/download/anikannal/solar-power-generation-data"
SRC = "Kaggle plant sensor (real, 2020)"
MIN_COVERAGE = 0.9          # share of expected 15-min rows needed for a trustworthy daily total


def download():
    RAW.mkdir(parents=True, exist_ok=True)
    if (RAW / "Plant_1_Generation_Data.csv").exists():
        return
    r = httpx.get(URL, follow_redirects=True, timeout=180)
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    for n in z.namelist():                                   # refuse path tricks in the archive
        if n.startswith(("/", "\\")) or ".." in Path(n).parts:
            raise ValueError("unsafe path in archive")
    z.extractall(RAW)


def daily(n):
    """Daily energy (kWh), irradiation (kWh/m2), mean ambient temp and data coverage for plant n."""
    g = pd.read_csv(RAW / f"Plant_{n}_Generation_Data.csv")
    g["t"] = pd.to_datetime(g["DATE_TIME"], format="%d-%m-%Y %H:%M" if n == 1 else None)
    w = pd.read_csv(RAW / f"Plant_{n}_Weather_Sensor_Data.csv")
    w["t"] = pd.to_datetime(w["DATE_TIME"])
    inv = g["SOURCE_KEY"].nunique()
    gd = g.groupby(g["t"].dt.date).agg(rows=("AC_POWER", "size"), ac=("AC_POWER", "sum"))
    gd["kwh"] = gd["ac"] * 0.25                                            # kW x 15 min
    gd["coverage"] = gd["rows"] / (inv * 96)
    wd = w.groupby(w["t"].dt.date).agg(irr=("IRRADIATION", "sum"), temp=("AMBIENT_TEMPERATURE", "mean"), wrows=("IRRADIATION", "size"))
    wd["irr_kwh"] = wd["irr"] * 0.25
    d = gd.join(wd, how="inner")
    d.index = pd.to_datetime(d.index)
    d.loc[d["wrows"] < 90, "irr_kwh"] = np.nan                              # incomplete sensor day
    return d


def estimate_capacity(d):
    ok = d[(d["coverage"] >= MIN_COVERAGE) & d["irr_kwh"].gt(1)]
    derate = 1 - 0.004 * np.maximum(ok["temp"] - 25, 0)
    ratio = ok["kwh"] / (ok["irr_kwh"] * derate)
    return float(np.percentile(ratio, 90) / 0.85)                           # kWp such that the best days run at PR 0.85


def load(db=None):
    """Create sites/panels for both plants and import the data via the CSV pipeline. Idempotent."""
    own = db is None
    db = db or SessionLocal()
    try:
        download()
        users = {u.role: u for u in db.query(User).all()}
        out = []
        for n in (1, 2):
            name = f"Kaggle Plant {n} (real data, May-Jun 2020)"
            if db.query(Site).filter_by(name=name).first():
                continue
            d = daily(n)
            cap = estimate_capacity(d)
            site = Site(name=name, latitude=20.59, longitude=78.96, owner_user_id=users["manager"].user_id)   # location not given: India centre
            db.add(site); db.flush()
            panel = Panel(site_id=site.site_id, name=f"Plant {n} - all inverters (~{cap / 1000:.0f} MWp est.)", capacity_kwp=round(cap, 0), tilt_deg=None)
            db.add(panel); db.add(CostConfig(site_id=site.site_id, changed_by=users["admin"].user_id, **config.DEFAULT_CONFIG)); db.flush()
            for r in ("admin", "operator", "maintenance", "manager"):
                db.add(UserPanelAccess(user_id=users[r].user_id, panel_id=panel.panel_id))
            db.commit()
            # weather CSV (only irradiance + temperature exist in the data) and output CSV go through the normal importer
            wcsv = pd.DataFrame(dict(timestamp=d.index.strftime("%Y-%m-%d"), site_id=site.site_id, rainfall_mm="", humidity_pct="", wind_ms="",
                                     temperature_c=d["temp"].round(1).values, irradiance_wm2=(d["irr_kwh"] * 100).round(1).values))
            ocsv = pd.DataFrame(dict(timestamp=d.index.strftime("%Y-%m-%d"), panel_id=panel.panel_id,
                                     energy_kwh=np.where(d["coverage"] >= MIN_COVERAGE, d["kwh"].round(1), np.nan), irradiance_wm2=(d["irr_kwh"] * 100).round(1).values))
            s1 = ingestion.import_csv(db, "weather", wcsv.to_csv(index=False).encode(), users["admin"].user_id)
            s2 = ingestion.import_csv(db, "output", ocsv.to_csv(index=False).encode(), users["admin"].user_id)
            for rec in db.query(WeatherRecord).filter_by(site_id=site.site_id):
                rec.source = SRC
            db.commit()
            out.append((name, round(cap), s2["accepted"], s2["flagged"], s2["rejected"]))
            print(f"{name}: capacity est. {cap:,.0f} kWp; output rows accepted {s2['accepted']}, flagged {s2['flagged']}, rejected {s2['rejected']}")
        return out
    finally:
        if own:
            db.close()


if __name__ == "__main__":
    init_db()
    load()
