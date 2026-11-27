"""CSV ingestion + validation (FR-1.x, FR-2.x). Problems are flagged/rejected visibly; gaps are never silently filled."""
import io
from datetime import timedelta
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from .db import Panel, Site, WeatherRecord, OutputRecord, CleaningEvent
from .features import expected_energy_kwh
from .services import get_config

COLS = {
    "weather": ["timestamp", "site_id", "rainfall_mm", "humidity_pct", "wind_ms", "temperature_c", "irradiance_wm2"],
    "output": ["timestamp", "panel_id", "irradiance_wm2"],
    "cleaning": ["date", "panel_id", "type", "cost_rs"],
}
TYPES = {"manual", "robotic", "water-less"}


class ImportError_(Exception):
    pass


def _num(v):
    try:
        f = float(v)
        return None if np.isnan(f) else f
    except (TypeError, ValueError):
        return None


def import_csv(db: Session, kind: str, content: bytes, user_id=None, default_site_id=None):
    if kind not in COLS:
        raise ImportError_("type must be weather, output or cleaning")
    try:
        df = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except Exception:
        raise ImportError_("File is not a readable UTF-8 CSV with a header row")
    df.columns = [c.strip().lower() for c in df.columns]
    need = COLS[kind]
    if kind == "weather" and "site_id" not in df.columns and default_site_id:
        df["site_id"] = str(default_site_id)
    if kind == "cleaning" and "date" not in df.columns and "timestamp" in df.columns:
        df["date"] = df["timestamp"]
    if kind == "output" and not ({"energy_kwh", "power_kw"} & set(df.columns)):
        raise ImportError_("Wrong columns: output CSV needs energy_kwh or power_kw")
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise ImportError_(f"Wrong columns: missing {', '.join(missing)}")
    fn = {"weather": _weather, "output": _output, "cleaning": _cleaning}[kind]
    summary = fn(db, df, user_id)
    db.commit()
    summary["type"] = kind
    return summary


def _new_summary(n):
    return dict(rows_read=n, accepted=0, flagged=0, rejected=0, issues=[])


def _issue(s, row, msg, kind):
    s[kind] += 1
    if len(s["issues"]) < 50:
        s["issues"].append(dict(row=int(row) + 2, status=kind, message=msg))


def _weather(db, df, user_id):
    s = _new_summary(len(df))
    for i, r in df.iterrows():
        ts = pd.to_datetime(r["timestamp"], errors="coerce")
        if not r["timestamp"].strip():
            _issue(s, i, "missing timestamp", "flagged"); continue
        if pd.isna(ts):
            _issue(s, i, f"unreadable timestamp '{r['timestamp']}'", "rejected"); continue
        sid = _num(r.get("site_id"))
        if sid is None or not db.get(Site, int(sid)):
            _issue(s, i, "unknown site_id", "rejected"); continue
        v = {k: _num(r.get(k)) for k in ["rainfall_mm", "humidity_pct", "wind_ms", "temperature_c", "irradiance_wm2", "pm10"]}
        bad = None
        if v["humidity_pct"] is not None and not 0 <= v["humidity_pct"] <= 100: bad = "humidity must be 0-100 %"
        elif v["irradiance_wm2"] is not None and not 0 <= v["irradiance_wm2"] <= 1500: bad = "irradiance must be 0-1500 W/m2"
        elif v["rainfall_mm"] is not None and v["rainfall_mm"] < 0: bad = "rainfall cannot be negative"
        elif v["wind_ms"] is not None and v["wind_ms"] < 0: bad = "wind speed cannot be negative"
        elif v["temperature_c"] is not None and not -50 <= v["temperature_c"] <= 70: bad = "temperature out of range"
        elif v["pm10"] is not None and v["pm10"] < 0: bad = "pm10 cannot be negative"
        if bad:
            _issue(s, i, bad, "rejected"); continue
        db.query(WeatherRecord).filter_by(site_id=int(sid), ts=ts.date()).delete()
        db.add(WeatherRecord(site_id=int(sid), ts=ts.date(), source="csv", **v))
        if any(x is None for k, x in v.items() if k != "pm10"):
            _issue(s, i, "some weather values are blank (kept as missing)", "flagged")
        else:
            s["accepted"] += 1
    return s


def _output(db, df, user_id):
    s = _new_summary(len(df))
    df = df.copy()
    df["_i"] = range(len(df))
    ok_rows, cap = [], {}
    for i, r in df.iterrows():
        if not r["timestamp"].strip():
            _issue(s, i, "missing timestamp (row cannot be placed on the time axis)", "flagged"); continue
        ts = pd.to_datetime(r["timestamp"], errors="coerce")
        if pd.isna(ts):
            _issue(s, i, f"unreadable timestamp '{r['timestamp']}'", "rejected"); continue
        pid = _num(r.get("panel_id"))
        p = db.get(Panel, int(pid)) if pid is not None else None
        if not p:
            _issue(s, i, "unknown panel_id", "rejected"); continue
        cap[p.panel_id] = p
        e = _num(r.get("energy_kwh")) if "energy_kwh" in df.columns else None
        pw = _num(r.get("power_kw")) if "power_kw" in df.columns else None
        irr = _num(r.get("irradiance_wm2"))
        pm = _num(r.get("pm10"))
        if (e is not None and e < 0) or (pw is not None and pw < 0):
            _issue(s, i, "negative power/energy is physically impossible", "rejected"); continue
        if e is not None and e > p.capacity_kwp * 24:
            _issue(s, i, "energy exceeds what the array could produce in 24 h", "rejected"); continue
        if irr is not None and not 0 <= irr <= 1500:
            _issue(s, i, "irradiance must be 0-1500 W/m2", "rejected"); continue
        if pm is not None and pm < 0:
            _issue(s, i, "pm10 cannot be negative", "rejected"); continue
        ok_rows.append(dict(i=i, ts=ts, panel=p, e=e, pw=pw, irr=irr, pm=pm))
    if not ok_rows:
        return s
    d = pd.DataFrame([{**x, "panel_id": x["panel"].panel_id, "date": x["ts"].normalize()} for x in ok_rows])
    # sub-daily power_kw readings are integrated to daily energy using the median sampling interval
    for (pid, day), g in d.groupby(["panel_id", "date"]):
        pid = int(pid)
        p = cap[pid]
        site_cfg = get_config(db, p.site_id)
        if g["e"].notna().any():
            energy = float(g["e"].dropna().sum())
        elif g["pw"].notna().any():
            ts_sorted = g["ts"].sort_values()
            step = ts_sorted.diff().dt.total_seconds().median() / 3600 if len(g) > 1 else 24.0
            energy = float(g["pw"].dropna().sum() * (step if step == step and step > 0 else 1.0))
        else:
            energy = None
        irr = g["irr"].dropna().mean() if g["irr"].notna().any() else None
        pm = g["pm"].dropna().mean() if g["pm"].notna().any() else None
        wr = db.query(WeatherRecord).filter_by(site_id=p.site_id, ts=day.date()).first()
        if irr is not None or pm is not None:
            if not wr:
                wr = WeatherRecord(site_id=p.site_id, ts=day.date(), source="csv"); db.add(wr)
            if irr is not None: wr.irradiance_wm2 = float(irr)
            if pm is not None: wr.pm10 = float(pm)
        use_irr = irr if irr is not None else (wr.irradiance_wm2 if wr else None)
        temp = wr.temperature_c if wr and wr.temperature_c is not None else 25.0
        exp = float(expected_energy_kwh(p.capacity_kwp, use_irr, temp)) if use_irr is not None else None
        flag, msg = "ok", None
        if energy is None:
            flag, msg = "missing", "reading is blank"
        elif use_irr is not None and use_irr < site_cfg["low_irradiance_wm2"]:
            flag, msg = "low_irradiance", "low irradiance - excluded from soiling estimate"
        elif exp and energy > 1.3 * exp:
            flag, msg = "outlier", "output far above expected clean output"
        db.query(OutputRecord).filter_by(panel_id=pid, ts=day.date()).delete()
        db.add(OutputRecord(panel_id=pid, ts=day.date(), measured_kwh=energy, expected_kwh=exp, quality_flag=flag))
        if flag in ("missing", "outlier", "low_irradiance"):
            _issue(s, g["i"].iloc[0], msg, "flagged")
        else:
            s["accepted"] += 1
    db.flush()
    # missing timestamps in the series -> explicit 'missing' markers (flagged, not filled)
    for pid in cap:
        have = {r.ts for r in db.query(OutputRecord.ts).filter_by(panel_id=pid).all()}
        mine = [x["ts"].date() for x in ok_rows if x["panel"].panel_id == pid]
        day = min(mine)
        while day < max(mine):
            if day not in have:
                db.add(OutputRecord(panel_id=pid, ts=day, measured_kwh=None, expected_kwh=None, quality_flag="missing"))
                _issue(s, -1, f"missing reading for {day} (panel {pid}) flagged", "flagged")
            day += timedelta(days=1)
    return s


def _cleaning(db, df, user_id):
    s = _new_summary(len(df))
    for i, r in df.iterrows():
        d = pd.to_datetime(r["date"], errors="coerce")
        pid, cost = _num(r.get("panel_id")), _num(r.get("cost_rs"))
        t = r.get("type", "").strip().lower()
        if pd.isna(d): _issue(s, i, "unreadable date", "rejected"); continue
        if pid is None or not db.get(Panel, int(pid)): _issue(s, i, "unknown panel_id", "rejected"); continue
        if cost is None or cost < 0: _issue(s, i, "cost must be a non-negative number", "rejected"); continue
        if t not in TYPES: _issue(s, i, "type must be manual, robotic or water-less", "rejected"); continue
        db.add(CleaningEvent(panel_id=int(pid), date=d.date(), type=t, cost_rs=cost, recorded_by=user_id))
        s["accepted"] += 1
    return s
