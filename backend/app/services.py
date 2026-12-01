"""Core business logic shared by the API, the AI assistant and the seed/training scripts."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import numpy as np
import httpx
from sqlalchemy.orm import Session
from . import config, ml, scheduler
from .db import (Panel, Site, WeatherRecord, OutputRecord, CleaningEvent, CostConfig, Prediction, Alert)
from .features import build_frame, risk_class

CFG_KEYS = list(config.DEFAULT_CONFIG.keys())
_fc_cache = {}


def get_config(db: Session, site_id: int) -> dict:
    row = db.query(CostConfig).filter_by(site_id=site_id).order_by(CostConfig.id.desc()).first()
    cfg = dict(config.DEFAULT_CONFIG)
    if row:
        cfg.update({k: getattr(row, k) for k in CFG_KEYS})
        cfg["version"] = row.id
        cfg["valid_from"] = row.valid_from.isoformat() if row.valid_from else None
    cfg["cleaning_cost_rs"] = scheduler.cleaning_cost(cfg)
    cfg["breakeven_kwh"] = cfg["cleaning_cost_rs"] / cfg["tariff_rs_kwh"] if cfg["tariff_rs_kwh"] else None
    return cfg


def panel_frame(db: Session, panel: Panel, cfg: dict, rain_next=None):
    out = [dict(ts=r.ts, measured_kwh=r.measured_kwh, expected_kwh=r.expected_kwh, quality_flag=r.quality_flag)
           for r in db.query(OutputRecord).filter_by(panel_id=panel.panel_id).order_by(OutputRecord.ts).all()]
    wx = [dict(ts=r.ts, rainfall_mm=r.rainfall_mm, humidity_pct=r.humidity_pct, wind_ms=r.wind_ms,
               temperature_c=r.temperature_c, irradiance_wm2=r.irradiance_wm2, pm10=r.pm10)
          for r in db.query(WeatherRecord).filter_by(site_id=panel.site_id).order_by(WeatherRecord.ts).all()]
    cl = [c.date for c in db.query(CleaningEvent).filter_by(panel_id=panel.panel_id).all()]
    return build_frame(out, wx, cl, panel.capacity_kwp, cfg, panel.install_date, rain_next)


def rain_forecast(site: Site, as_of: date, days=14):
    """Rain forecast (mm) for as_of+1 ... as_of+days (IF-SW-1). Returns (list, source).

    Tries Open-Meteo (no key). If offline, uses a deterministic climatology placeholder and says so.
    """
    key = (site.site_id, as_of)
    if key in _fc_cache:
        return _fc_cache[key]
    res = None
    if config.WEATHER_ENABLED and abs((date.today() - as_of).days) <= 10:
        try:
            r = httpx.get("https://api.open-meteo.com/v1/forecast",
                          params=dict(latitude=site.latitude, longitude=site.longitude, daily="precipitation_sum",
                                      timezone="Asia/Kolkata", forecast_days=16, past_days=10), timeout=3.0)
            r.raise_for_status()
            d = r.json()["daily"]
            m = {t: (p or 0.0) for t, p in zip(d["time"], d["precipitation_sum"])}
            vals = [float(m.get((as_of + timedelta(days=i + 1)).isoformat(), 0.0)) for i in range(days)]
            res = (vals, "open-meteo forecast")
        except Exception:
            res = None
    if res is None:
        seed = int(hashlib.md5(f"{site.site_id}-{as_of}".encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        doy = as_of.timetuple().tm_yday
        p = 0.5 if 166 <= doy <= 273 else (0.03 if (doy >= 305 or doy <= 60) else 0.06)
        vals = [round(float(rng.exponential(10.0)), 1) if rng.random() < p else 0.0 for _ in range(days)]
        res = (vals, "offline climatology estimate (weather API unreachable or disabled)")
    _fc_cache[key] = res
    return res


def _alert(db, panel_id, typ, msg):
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=20)
    ex = db.query(Alert).filter(Alert.panel_id == panel_id, Alert.type == typ, Alert.status == "active", Alert.ts >= since).first()
    if not ex:
        db.add(Alert(panel_id=panel_id, type=typ, message=msg, status="active"))


def assess(db: Session, panel: Panel, horizon_days=7, store=True, user_id=None, df_override=None, loss_override=None, rain_override=None):
    """Predict loss + risk and produce the cost-aware recommendation (UC-03)."""
    site = db.get(Site, panel.site_id)
    cfg = get_config(db, panel.site_id)
    df0 = panel_frame(db, panel, cfg) if df_override is None else df_override
    if df0.empty:
        return dict(panel_id=panel.panel_id, decision="insufficient_data", reason="No data has been uploaded for this panel yet.",
                    estimate=True, warnings=["No data"], assumptions={}, confidence=0.0, risk_class=None, predicted_loss_pct=None)
    as_of = df0.index[-1].date()
    fc, fc_src = rain_forecast(site, as_of)
    if rain_override is not None:       # what-if: a user-supplied (simulated) forecast; never stored
        fc = [max(0.0, float(x)) for x in rain_override][:14]
        fc += [0.0] * (14 - len(fc))
        fc_src = "simulated forecast (what-if)"
        store = False
    df = panel_frame(db, panel, cfg, rain_next=fc[0]) if df_override is None else df_override
    last = df.iloc[-1]
    quality = float(last["quality"])
    stale = int(last["stale_days"]) if not np.isnan(last["stale_days"]) else 99
    low, high = cfg["risk_low_pct"], cfg["risk_high_pct"]
    warnings = []
    am = df.attrs.get('assumed_weather') or []
    if am:
        warnings.append('No ' + ', '.join(am) + ' data for this site: typical values are assumed, so predictions are less reliable.')
    if np.isnan(last["loss_ff"]):
        return dict(panel_id=panel.panel_id, as_of=str(as_of), decision="insufficient_data", reason="No valid soiling estimate is available yet (all days are missing or low-irradiance).",
                    estimate=True, warnings=["Insufficient data"], assumptions={}, confidence=0.0, risk_class=None, predicted_loss_pct=None)

    bundle, warn = ml.load_active()
    if warn:
        warnings.append(warn)
    pr = ml.predict_row(bundle, last, low, high)
    if loss_override is not None:      # e.g. blended with a photo-based estimate; risk follows the configured bands
        pr = dict(pr, loss=float(loss_override), risk=risk_class(float(loss_override), low, high))
    conf = float(np.clip(pr["model_conf"] * (0.5 + 0.5 * quality) * (0.92 ** min(stale, 10)), 0.05, 0.99))
    rate = scheduler.estimate_rate(df["loss_pct"].tail(30).values)
    exp_daily = float(df["expected_kwh"].tail(30).mean())
    d0 = as_of + timedelta(days=1)
    if pr["loss"] > 12.0:      # dust rarely costs this much: faults, shading or inverter limits are likely (SRS OI-2)
        warnings.append(f"Estimated loss of {pr['loss']:.0f}% is unusually high for dust alone. It may include faults, shading or inverter limits - have the system inspected before assuming cleaning will fix it.")
    age = (date.today() - as_of).days
    if age >= 3:
        warnings.append(f"Latest data is from {as_of:%d %b %Y} ({age} days ago), so this advice is based on that date. Upload newer readings for up-to-date advice.")
    if stale >= 2:
        warnings.append(f"Latest valid reading is {stale} days old; confidence reduced.")
    if quality < 1.0:
        warnings.append(f"Data quality over the last 7 days is {quality:.0%} (missing or outlier readings were flagged, not filled).")

    insufficient = quality < cfg["min_quality"]
    if insufficient:
        decision, reason, plan = "insufficient_data", (f"Insufficient data: data quality {quality:.0%} is below the minimum {cfg['min_quality']:.0%}. "
                                                       "No cleaning recommendation is given until more valid readings arrive."), None
    else:
        plan = scheduler.plan(pr["loss"], rate, exp_daily, fc, cfg, horizon_days)
        decision = plan["decision"]
        reason = scheduler.explain(plan, d0, fc, cfg, conf, quality, pr["fallback"])
    ws = we = None
    if plan and plan["decision"] == "clean":
        ws, we = d0 + timedelta(days=plan["start_day"]), d0 + timedelta(days=plan["end_day"])

    proj = []
    if plan:
        n = 14
        base = scheduler._project(pr["loss"], rate, fc, n, cfg["rain_threshold_mm"])
        cd = plan["start_day"] if plan["start_day"] is not None else 0
        cl = scheduler._project(pr["loss"], rate, fc, n, cfg["rain_threshold_mm"], clean_at=cd)
        proj = [dict(date=str(d0 + timedelta(days=i)), no_clean=round(float(base[i]), 2), if_cleaned=round(float(cl[i]), 2),
                     rain_mm=float(fc[i]) if i < len(fc) else 0.0) for i in range(n)]
    risk = pr["risk"]
    thr = cfg["rain_threshold_mm"]
    w = config.RAIN_WINDOW_DAYS
    rain_days = [j for j, r_ in enumerate(fc) if r_ >= thr]
    delayed = bool(plan and plan["decision"] == "wait" and plan["rain_block"])
    resume = None
    if plan and plan["decision"] == "clean" and plan["start_day"] > 0:      # wash moved to after the rain
        cost_ = plan["cost_rs"]
        if any(c["day"] < plan["start_day"] and c["rain_block"] and c["value_rs"] >= cost_ for c in plan["candidates"]):
            delayed, resume = True, str(d0 + timedelta(days=plan["start_day"]))
    if rain_days and resume is None:
        for dd in range(rain_days[0] + 1, len(fc) + 1):
            if not any((j < len(fc) and fc[j] >= thr) for j in range(dd, dd + w)):
                resume = str(d0 + timedelta(days=dd)); break
    outlook = dict(window_days=w, threshold_mm=thr, source=fc_src,
                   days=[dict(date=str(d0 + timedelta(days=j)), rain_mm=float(fc[j]), heavy=bool(fc[j] >= thr)) for j in range(min(14, len(fc)))],
                   rain_within_window=any(j < w for j in rain_days), delayed_by_rain=delayed, resume_date=resume,
                   water_saved_l=round(panel.capacity_kwp * config.WATER_L_PER_KWP) if delayed else 0,
                   cost_saved_rs=round(plan["cost_rs"]) if delayed else 0)
    res = dict(rain_outlook=outlook, 
        panel_id=panel.panel_id, as_of=str(as_of), for_date=str(d0), estimate=True,   # NFR-14: always an estimate
        current_loss_pct=round(float(last["loss_ff"]), 2), predicted_loss_pct=round(pr["loss"], 2), risk_class=risk,
        confidence=round(conf, 2), model_version=pr["version"], fallback=pr["fallback"], data_quality=round(quality, 2),
        loss_source="blended with photo estimate" if loss_override is not None else "performance model",
        decision=decision, reason=reason, window_start=str(ws) if ws else None, window_end=str(we) if we else None,
        recovered_kwh=round(plan["e_recovered_kwh"], 1) if plan else None, value_rs=round(plan["value_rs"], 0) if plan else None,
        cost_rs=round(plan["cost_rs"], 0) if plan else None, breakeven_kwh=round(plan["breakeven_kwh"], 0) if plan else None,
        warnings=warnings, projection=proj,
        assumptions=dict(tariff_rs_per_kwh=cfg["tariff_rs_kwh"], cleaning_cost_rs=cfg["cleaning_cost_rs"], breakeven_kwh=cfg["breakeven_kwh"],
                         rain_threshold_mm=cfg["rain_threshold_mm"], risk_thresholds_pct=[low, high], soiling_rate_pp_per_day=round(rate, 3),
                         expected_clean_kwh_per_day=round(exp_daily, 1), payback_horizon_days=config.BENEFIT_HORIZON_DAYS,
                         rain_forecast_source=fc_src, config_version=cfg.get("version"),
                         note="Soiling loss is inferred from performance and weather data; it is an estimate, not a dust measurement."),
        safety_note="Cleaning crews must follow site electrical-safety and working-at-height procedures.")
    if store:
        db.add(Prediction(panel_id=panel.panel_id, for_date=d0, predicted_loss_pct=res["predicted_loss_pct"], risk_class=risk,
                          confidence=res["confidence"], model_version=pr["version"], recommended_window_start=ws, recommended_window_end=we,
                          decision=decision, reason=reason, recovered_kwh=res["recovered_kwh"], value_rs=res["value_rs"],
                          cost_rs=res["cost_rs"], user_id=user_id))
        if risk == "High":
            _alert(db, panel.panel_id, "high_risk", f"High soiling risk: estimated loss {res['predicted_loss_pct']:.1f}%.")
        if decision == "clean":
            _alert(db, panel.panel_id, "break_even", f"Break-even crossed: cleaning recovers ~Rs {res['value_rs']:,.0f} vs cost Rs {res['cost_rs']:,.0f}.")
        if stale >= 2 or quality < cfg["min_quality"]:
            _alert(db, panel.panel_id, "missing_data", f"Missing or late data (latest valid reading {stale} day(s) old, quality {quality:.0%}).")
        if pr["fallback"]:
            _alert(db, panel.panel_id, "model_fallback", warn or "Baseline model in use.")
        db.commit()
    return res


_wx_cache = {}


def _wmo(code):
    """WMO weather code -> (label, icon)."""
    if code is None: return "Unknown", "cloud"
    if code == 0: return "Sunny", "sun"
    if code in (1, 2): return "Partly cloudy", "partly"
    if code == 3: return "Overcast", "cloud"
    if code in (45, 48): return "Fog", "cloud"
    if 51 <= code <= 67 or 80 <= code <= 82: return "Rain", "rain"
    if 71 <= code <= 77 or code in (85, 86): return "Snow", "cloud"
    if code >= 95: return "Thunderstorm", "storm"
    return "Cloudy", "cloud"


def weather_summary(db: Session, site: Site):
    """Current conditions + 5-day outlook for the dashboard weather card (live Open-Meteo, else last stored record)."""
    import time
    hit = _wx_cache.get(site.site_id)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    out = None
    if config.WEATHER_ENABLED:
        try:
            r = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=3.5, params=dict(
                latitude=site.latitude, longitude=site.longitude, timezone="Asia/Kolkata", forecast_days=5,
                current="temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,cloud_cover,shortwave_radiation,weather_code",
                daily="temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code"))
            r.raise_for_status()
            j = r.json(); c = j["current"]; d = j["daily"]
            lab, ic = _wmo(c.get("weather_code"))
            days = []
            for i, t in enumerate(d["time"]):
                dl, di = _wmo(d["weather_code"][i])
                days.append(dict(date=t, tmax=round(d["temperature_2m_max"][i]), tmin=round(d["temperature_2m_min"][i]),
                                 rain_mm=float(d["precipitation_sum"][i] or 0), label=dl, icon=di))
            out = dict(live=True, source="Open-Meteo (live)", current=dict(
                temp=round(c["temperature_2m"]), feels=round(c["apparent_temperature"]), humidity=round(c["relative_humidity_2m"]),
                wind_kmh=round(c["wind_speed_10m"]), cloud=round(c["cloud_cover"]), irradiance=round(c["shortwave_radiation"]),
                label=lab, icon=ic), days=days)
        except Exception:
            out = None
    if out is None:        # offline: last stored daily record + rain forecast placeholder
        last = db.query(WeatherRecord).filter_by(site_id=site.site_id).order_by(WeatherRecord.ts.desc()).first()
        if not last:
            return None
        irr = last.irradiance_wm2 or 0
        lab, ic = ("Sunny", "sun") if irr > 500 else (("Partly cloudy", "partly") if irr > 250 else ("Cloudy", "cloud"))
        fc, _ = rain_forecast(site, last.ts, 5)
        days = [dict(date=str(last.ts + timedelta(days=i + 1)), tmax=None, tmin=None, rain_mm=float(fc[i]),
                     label="Rain" if fc[i] >= 1 else "Dry", icon="rain" if fc[i] >= 1 else "sun") for i in range(5)]
        out = dict(live=False, source=f"last stored reading ({last.ts})", current=dict(
            temp=round(last.temperature_c or 0), feels=None, humidity=round(last.humidity_pct or 0), wind_kmh=round((last.wind_ms or 0) * 3.6),
            cloud=None, irradiance=round(irr), label=lab, icon=ic), days=days)
    _wx_cache[site.site_id] = (time.time(), out)
    return out
    
