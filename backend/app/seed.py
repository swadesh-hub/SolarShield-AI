"""Seed the demo database: users, a pilot site/array (100 kWp, simulated 1,095 days) and a rooftop (12 kWp), then train models.

Run:  python -m app.seed      (resets nothing if data already exists; use --reset to rebuild)
"""
import json
import os
import sys
from datetime import date, datetime, timedelta
import numpy as np
from . import config, ml, simulate, services, thermal, realdata
from .db import (init_db, SessionLocal, Base, engine, User, Site, Panel, WeatherRecord, OutputRecord, CleaningEvent,
                 CostConfig, UserPanelAccess)
from .features import expected_energy_kwh
from .security import hash_pw

USERS = [  # demo credentials - change before any real deployment
    ("Admin", "admin@solarshield.ai", "admin123", "admin"),
    ("Plant Operator", "operator@solarshield.ai", "operator123", "operator"),
    ("Maintenance Crew", "maintenance@solarshield.ai", "maint123", "maintenance"),
    ("O&M Manager", "manager@solarshield.ai", "manager123", "manager"),
    ("Rooftop Owner", "owner@solarshield.ai", "owner123", "owner"),
]


def _load_sim(db, sim, site, panel, source="simulated"):
    for d, r in sim.weather.iterrows():
        db.add(WeatherRecord(site_id=site.site_id, ts=d.date(), rainfall_mm=r.rainfall_mm, humidity_pct=r.humidity_pct, wind_ms=r.wind_ms,
                             temperature_c=r.temperature_c, irradiance_wm2=r.irradiance_wm2, pm10=(None if r.pm10 != r.pm10 else r.pm10), source=source))
    for i, d in enumerate(sim.weather.index):
        m = None if np.isnan(sim.measured[i]) else float(sim.measured[i])
        db.add(OutputRecord(panel_id=panel.panel_id, ts=d.date(), measured_kwh=m, expected_kwh=float(sim.expected[i]), quality_flag=sim.flags[i]))
    for c in sim.cleanings:
        db.add(CleaningEvent(panel_id=panel.panel_id, date=c, type="manual", cost_rs=2500.0))


def train_pilot(db):
    cfg = services.get_config(db, 1)
    pilot = db.query(Panel).order_by(Panel.panel_id).first()
    df = services.panel_frame(db, pilot, cfg)
    return ml.train(df, cfg["risk_low_pct"], cfg["risk_high_pct"])


def build(reset=False):
    if reset:
        Base.metadata.drop_all(engine)
    init_db()
    db = SessionLocal()
    try:
        if db.query(User).count():
            return
        users = {r: User(name=n, email=e, password_hash=hash_pw(p), role=r) for n, e, p, r in USERS}
        db.add_all(users.values()); db.flush()
        s1 = Site(name="Indore Solar Pilot Plant", latitude=22.72, longitude=75.86, owner_user_id=users["manager"].user_id)
        s2 = Site(name="Bhopal Commercial Rooftop", latitude=23.26, longitude=77.41, owner_user_id=users["owner"].user_id)
        db.add_all([s1, s2]); db.flush()
        p1 = Panel(site_id=s1.site_id, name="Pilot Array A (100 kWp)", capacity_kwp=100, tilt_deg=22, install_date=date(2023, 11, 1))
        p2 = Panel(site_id=s2.site_id, name="Rooftop Array (12 kWp)", capacity_kwp=12, tilt_deg=18, install_date=date(2023, 11, 1))
        db.add_all([p1, p2]); db.flush()
        for site in (s1, s2):
            db.add(CostConfig(site_id=site.site_id, changed_by=users["admin"].user_id, **config.DEFAULT_CONFIG))
        for r in ("admin", "operator", "maintenance", "manager"):
            db.add(UserPanelAccess(user_id=users[r].user_id, panel_id=p1.panel_id))
        db.add(UserPanelAccess(user_id=users["admin"].user_id, panel_id=p2.panel_id))
        db.add(UserPanelAccess(user_id=users["owner"].user_id, panel_id=p2.panel_id))
        w1 = w2 = None
        src = "simulated"
        if os.getenv("DATA_SOURCE", "real") == "real":
            try:
                w1 = realdata.load_weather("indore", s1.latitude, s1.longitude)
                w2 = realdata.load_weather("bhopal", s2.latitude, s2.longitude)
                src = "NASA POWER + Open-Meteo CAMS PM10"
            except Exception as e:
                print(f"Real weather unavailable ({type(e).__name__}); falling back to simulated weather")
        sim1 = simulate.simulate(capacity=100.0, lat=22.72, seed=config.RANDOM_SEED, weather=w1)
        sim2 = simulate.simulate(capacity=12.0, lat=23.26, seed=config.RANDOM_SEED + 1, clean_every=60, weather=w2)
        print("Weather source:", src)
        _load_sim(db, sim1, s1, p1, src); _load_sim(db, sim2, s2, p2, src)
        db.commit()
        v, m = train_pilot(db)
        thermal.train(services.panel_frame(db, p1, services.get_config(db, s1.site_id)), p1.capacity_kwp)
        cut = int(len(sim1.expected) * 0.7)
        cmp_ = simulate.compare_strategies(sim1, cut, services.get_config(db, s1.site_id))
        config.MODEL_DIR.mkdir(exist_ok=True)
        (config.MODEL_DIR / "strategy_comparison.json").write_text(json.dumps(dict(
            period_days=len(sim1.expected) - cut, strategies=cmp_, dataset="simulated, 100 kWp, Rs 5/kWh, Rs 2,500 per cleaning"), indent=2), encoding="utf-8")
        if os.getenv("DATA_SOURCE", "real") == "real":
            try:
                from . import kaggle_plants
                kaggle_plants.load(db)
            except Exception as e:
                print(f"Kaggle real plant data not loaded ({type(e).__name__}: {e})")
        print("Seeded. Model", v)
        print(json.dumps(m, indent=1)); print(json.dumps(cmp_, indent=1))
    finally:
        db.close()


def ensure_seeded():
    build(False)


if __name__ == "__main__":
    build("--reset" in sys.argv)
