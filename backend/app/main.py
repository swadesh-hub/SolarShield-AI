"""SolarShield AI - FastAPI backend (SRS section 7). OpenAPI docs at /docs."""
import csv
import io
import json  
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Dict, List
import numpy as np
import pandas as pd
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from . import config, ml, services, ingestion, chatbot, security, vision, health, thermal, eco
from .db import (get_db, init_db, SessionLocal, User, Site, Panel, Prediction, CleaningEvent, CostConfig, Alert,
                 OutputRecord, WeatherRecord)
from .features import FEATURES, schema_check, risk_class

app = FastAPI(title="SolarShield AI", version="1.0.0",
              description="Predictive solar panel soiling & maintenance system (advisory only).")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def _startup():
    init_db()
    from .seed import ensure_seeded
    ensure_seeded()


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError):
    errs = [{"field": ".".join(str(x) for x in e["loc"] if x != "body"), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=400, content={"detail": "Validation error", "errors": errs})


# ---------- schemas ----------
class LoginReq(BaseModel):
    email: str
    password: str


class PredictReq(BaseModel):
    panel_id: int
    date: Optional[date] = None
    features: Optional[Dict[str, float]] = None


class RecommendReq(BaseModel):
    panel_id: int
    horizon_days: int = Field(7, ge=1, le=14)
    rain_override: Optional[List[float]] = Field(None, max_length=14, description="What-if rain forecast in mm per day (not stored)")


class CleaningReq(BaseModel):
    panel_id: int
    date: date
    type: str
    cost_rs: float = Field(..., ge=0)


class CostReq(BaseModel):
    site_id: int
    tariff_rs_kwh: float = Field(..., gt=0)
    labour_rs: float = Field(..., ge=0)
    water_rs: float = Field(..., ge=0)
    equipment_rs: float = Field(..., ge=0)
    mobilization_rs: float = Field(..., ge=0)
    risk_low_pct: float = Field(3.0, ge=0, le=100)
    risk_high_pct: float = Field(8.0, ge=0, le=100)
    rain_threshold_mm: float = Field(5.0, ge=0)
    min_quality: float = Field(0.5, ge=0, le=1)
    low_irradiance_wm2: float = Field(200.0, ge=0, le=1500)


class ChatReq(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    panel_id: Optional[int] = None
    history: list = []


class ActiveModelReq(BaseModel):
    version: str


def iso(d):
    return None if d is None else (d.isoformat() if isinstance(d, date) and not isinstance(d, datetime) else d.isoformat())


# ---------- auth ----------
@app.post("/auth/login")
def login(req: LoginReq, db: Session = Depends(get_db)):
    u = db.query(User).filter(User.email == req.email.strip().lower()).first()
    if not u or not security.verify_pw(req.password, u.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    return {"access_token": security.make_token(u), "token_type": "bearer", "expires_in_minutes": config.TOKEN_MINUTES,
            "user": {"user_id": u.user_id, "name": u.name, "email": u.email, "role": u.role}}


@app.get("/auth/me")
def me(u: User = Depends(security.current_user)):
    return {"user_id": u.user_id, "name": u.name, "email": u.email, "role": u.role}


# ---------- panels ----------
def _panel_summary(db, p, user_id=None):
    site = db.get(Site, p.site_id)
    try:
        a = services.assess(db, p, store=False)
    except Exception:
        a = dict(decision="insufficient_data", risk_class=None)
    return dict(panel_id=p.panel_id, name=p.name, site_id=p.site_id, site_name=site.name, capacity_kwp=p.capacity_kwp,
                latitude=site.latitude, longitude=site.longitude, risk_class=a.get("risk_class"),
                current_loss_pct=a.get("current_loss_pct"), predicted_loss_pct=a.get("predicted_loss_pct"),
                decision=a.get("decision"), confidence=a.get("confidence"), latest_data=a.get("as_of"),
                reason=a.get("reason"), window_start=a.get("window_start"), window_end=a.get("window_end"),
                value_rs=a.get("value_rs"), cost_rs=a.get("cost_rs"), recovered_kwh=a.get("recovered_kwh"),
                data_quality=a.get("data_quality"), model_version=a.get("model_version"), fallback=a.get("fallback", False))


@app.get("/panels")
def panels(db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    ids = security.accessible_panel_ids(db, u)
    return [_panel_summary(db, p) for p in db.query(Panel).filter(Panel.panel_id.in_(ids)).all()] if ids else []


@app.get("/panels/{panel_id}/series")
def series(panel_id: int, days: int = Query(90, ge=7, le=1095), db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    p = security.get_panel_or_error(db, u, panel_id)
    df = services.panel_frame(db, p, services.get_config(db, p.site_id)).tail(days)
    cl = {c.date for c in db.query(CleaningEvent).filter_by(panel_id=panel_id).all()}
    rows = []
    for d, r in df.iterrows():
        rows.append(dict(date=str(d.date()), measured_kwh=None if np.isnan(r["measured_kwh"]) or r["quality_flag"] in ("missing",) else round(float(r["measured_kwh"]), 1),
                         expected_kwh=None if np.isnan(r["expected_kwh"]) else round(float(r["expected_kwh"]), 1),
                         loss_pct=None if np.isnan(r["loss_pct"]) else round(float(r["loss_pct"]), 2),
                         rainfall_mm=None if np.isnan(r["rainfall_obs"]) else float(r["rainfall_obs"]), flag=r["quality_flag"],
                         cleaned=d.date() in cl))
    return rows


@app.get("/panels/{panel_id}/loss-breakdown")
def loss_breakdown(panel_id: int, days: int = Query(90, ge=14, le=365), db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    """Thermal (heat) vs soiling loss split - XGBoost-corrected physics model."""
    p = security.get_panel_or_error(db, u, panel_id)
    cfg = services.get_config(db, p.site_id)
    df = services.panel_frame(db, p, cfg)
    b = thermal.load()
    if b is None:
        try:
            b = thermal.train(df, p.capacity_kwp)
        except ValueError as e:
            raise HTTPException(503, str(e))
    out = thermal.breakdown(df, p.capacity_kwp, cfg["tariff_rs_kwh"], b, days)
    if out is None:
        raise HTTPException(404, "No valid data to analyse")
    return out


@app.get("/sites/{site_id}/weather")
def site_weather(site_id: int, db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    ids = security.accessible_panel_ids(db, u)
    if site_id not in {p.site_id for p in db.query(Panel).filter(Panel.panel_id.in_(ids)).all()} if ids else True:
        raise HTTPException(403, "You do not have access to this site")
    site = db.get(Site, site_id)
    out = services.weather_summary(db, site)
    if not out:
        raise HTTPException(404, "No weather data for this site")
    return dict(out, site=dict(site_id=site.site_id, name=site.name, latitude=site.latitude, longitude=site.longitude))


@app.get("/eco")
def eco_impact(site_id: Optional[int] = None, from_: Optional[date] = Query(None, alias="from"), to: Optional[date] = None,
               db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    """Money, water and CO2 saved vs a fixed 14-day schedule, plus washes postponed by the 72 h rain rule."""
    ids = security.accessible_panel_ids(db, u)
    mine = db.query(Panel).filter(Panel.panel_id.in_(ids)).all() if ids else []
    sites = {p.site_id for p in mine}
    if site_id is None:
        if not sites:
            raise HTTPException(404, "No site available")
        site_id = sorted(sites)[0]
    if site_id not in sites:
        raise HTTPException(403, "You do not have access to this site")
    to = to or date.today()
    from_ = from_ or to - timedelta(days=365)
    ps = [p for p in mine if p.site_id == site_id]
    cfg = services.get_config(db, site_id)
    events = {p.panel_id: [c.date for c in db.query(CleaningEvent).filter(CleaningEvent.panel_id == p.panel_id, CleaningEvent.date >= from_, CleaningEvent.date <= to).all()] for p in ps}
    rain = {}
    for p in ps:
        rows = db.query(Prediction).filter(Prediction.panel_id == p.panel_id, Prediction.decision == "wait", Prediction.for_date >= from_, Prediction.for_date <= to + timedelta(days=14)).all()
        rain[p.panel_id] = [r.for_date for r in rows if r.reason and r.reason.startswith("Wait: rain")]
    rep = _report(db, site_id, from_, to)
    out = eco.compute([(p.panel_id, p.name, p.capacity_kwp) for p in ps], events, cfg["cleaning_cost_rs"], rep["energy_recovered_kwh"], rain, from_, to)
    out["site_id"] = site_id
    return out


# ---------- data ----------
@app.post("/data/upload")
async def upload(file: UploadFile = File(...), type: str = Form(...), site_id: Optional[int] = Form(None),
                 db: Session = Depends(get_db), u: User = Depends(security.require_roles("admin"))):
    content = await file.read()
    if len(content) > 10_000_000:
        raise HTTPException(400, "File too large (max 10 MB)")
    try:
        return ingestion.import_csv(db, type, content, u.user_id, site_id)
    except ingestion.ImportError_ as e:
        raise HTTPException(400, str(e))


# ---------- prediction / recommendation ----------
@app.post("/predict")
def predict(req: PredictReq, db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    p = security.get_panel_or_error(db, u, req.panel_id)
    if req.features is not None:                          # direct feature vector: must match the schema (NFR-6, T10)
        errs = schema_check(req.features) + [f"missing feature '{k}'" for k in FEATURES if k not in req.features]
        if errs:
            raise HTTPException(400, {"message": "Input does not match the feature schema", "errors": errs})
        cfg = services.get_config(db, p.site_id)
        bundle, warn = ml.load_active()
        s = pd.Series(req.features)
        pr = ml.predict_row(bundle, s, cfg["risk_low_pct"], cfg["risk_high_pct"])
        return dict(predicted_loss_pct=round(pr["loss"], 2), risk_class=pr["risk"], confidence=round(pr["model_conf"], 2),
                    model_version=pr["version"], estimate=True, warning=warn)
    df = None
    if req.date:
        full = services.panel_frame(db, p, services.get_config(db, p.site_id))
        df = full.loc[: pd.Timestamp(req.date)]
        if df.empty:
            raise HTTPException(404, "No data on or before that date for this panel")
    a = services.assess(db, p, store=True, user_id=u.user_id, df_override=df)
    if a.get("predicted_loss_pct") is None:
        raise HTTPException(503, a.get("reason", "No prediction available"))
    return {k: a[k] for k in ("panel_id", "as_of", "for_date", "current_loss_pct", "predicted_loss_pct", "risk_class", "confidence",
                              "model_version", "data_quality", "estimate", "warnings", "fallback")}


@app.post("/recommend")
def recommend(req: RecommendReq, db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    p = security.get_panel_or_error(db, u, req.panel_id)
    return services.assess(db, p, horizon_days=req.horizon_days, store=req.rain_override is None, user_id=u.user_id, rain_override=req.rain_override)


# ---------- history / cleaning ----------
@app.get("/history/{panel_id}")
def history(panel_id: int, from_: Optional[date] = Query(None, alias="from"), to: Optional[date] = None,
            db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    security.get_panel_or_error(db, u, panel_id)
    to = to or date.today() + timedelta(days=1)
    from_ = from_ or to - timedelta(days=365)
    pr = db.query(Prediction).filter(Prediction.panel_id == panel_id, Prediction.ts >= datetime.combine(from_, datetime.min.time()),
                                     Prediction.ts <= datetime.combine(to, datetime.max.time())).order_by(Prediction.ts.desc()).limit(200).all()
    al = db.query(Alert).filter(Alert.panel_id == panel_id).order_by(Alert.ts.desc()).limit(100).all()
    ce = db.query(CleaningEvent).filter(CleaningEvent.panel_id == panel_id, CleaningEvent.date >= from_, CleaningEvent.date <= to).order_by(CleaningEvent.date.desc()).all()
    return dict(
        predictions=[dict(id=x.id, ts=iso(x.ts), for_date=iso(x.for_date), predicted_loss_pct=x.predicted_loss_pct, risk_class=x.risk_class,
                          confidence=x.confidence, model_version=x.model_version, decision=x.decision, reason=x.reason,
                          window_start=iso(x.recommended_window_start), window_end=iso(x.recommended_window_end),
                          recovered_kwh=x.recovered_kwh, value_rs=x.value_rs, cost_rs=x.cost_rs) for x in pr],
        alerts=[dict(id=x.id, ts=iso(x.ts), type=x.type, message=x.message, status=x.status) for x in al],
        cleaning_events=[dict(id=x.id, date=iso(x.date), type=x.type, cost_rs=x.cost_rs, recorded_by=x.recorded_by) for x in ce])


@app.post("/cleaning-events", status_code=201)
def add_cleaning(req: CleaningReq, db: Session = Depends(get_db),
                 u: User = Depends(security.require_roles("maintenance", "manager", "admin"))):
    p = security.get_panel_or_error(db, u, req.panel_id)
    if req.type not in ingestion.TYPES:
        raise HTTPException(400, {"message": "Validation error", "errors": [{"field": "type", "message": "must be manual, robotic or water-less"}]})
    if req.date > date.today():
        raise HTTPException(400, {"message": "Validation error", "errors": [{"field": "date", "message": "cleaning date cannot be in the future"}]})
    ev = CleaningEvent(panel_id=p.panel_id, date=req.date, type=req.type, cost_rs=req.cost_rs, recorded_by=u.user_id)
    db.add(ev)
    db.commit()
    return dict(id=ev.id, panel_id=p.panel_id, date=iso(ev.date), type=ev.type, cost_rs=ev.cost_rs,
                message="Cleaning recorded; days since last cleaning reset to 0 for this panel (BR-5).")


# ---------- alerts ----------
@app.get("/alerts")
def alerts(status: Optional[str] = None, db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    ids = security.accessible_panel_ids(db, u)
    q = db.query(Alert).filter(Alert.panel_id.in_(ids)) if ids else None
    if q is None:
        return []
    if status:
        q = q.filter(Alert.status == status)
    names = {p.panel_id: p.name for p in db.query(Panel).all()}
    return [dict(id=a.id, panel_id=a.panel_id, panel_name=names.get(a.panel_id), ts=iso(a.ts), type=a.type, message=a.message, status=a.status)
            for a in q.order_by(Alert.ts.desc()).limit(200).all()]


@app.post("/alerts/{alert_id}/resolve")
def resolve(alert_id: int, db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    a = db.get(Alert, alert_id)
    if not a:
        raise HTTPException(404, "Unknown alert")
    security.get_panel_or_error(db, u, a.panel_id)
    a.status = "resolved"
    db.commit()
    return {"id": a.id, "status": a.status}


# ---------- config ----------
@app.get("/config/costs")
def get_costs(site_id: Optional[int] = None, db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    ids = security.accessible_panel_ids(db, u)
    sites = {p.site_id for p in db.query(Panel).filter(Panel.panel_id.in_(ids)).all()} if ids else set()
    if site_id is None:
        if not sites:
            raise HTTPException(404, "No site available")
        site_id = sorted(sites)[0]
    if site_id not in sites:
        raise HTTPException(403, "You do not have access to this site")
    cfg = services.get_config(db, site_id)
    cfg["site_id"] = site_id
    return cfg


@app.put("/config/costs")
def put_costs(req: CostReq, db: Session = Depends(get_db), u: User = Depends(security.require_roles("manager", "admin"))):
    ids = security.accessible_panel_ids(db, u)
    if req.site_id not in {p.site_id for p in db.query(Panel).filter(Panel.panel_id.in_(ids)).all()}:
        raise HTTPException(403, "You do not have access to this site")
    if req.risk_low_pct >= req.risk_high_pct:
        raise HTTPException(400, {"message": "Validation error", "errors": [{"field": "risk_low_pct", "message": "must be lower than risk_high_pct"}]})
    row = CostConfig(**req.model_dump(), changed_by=u.user_id, valid_from=datetime.now(timezone.utc).replace(tzinfo=None))
    db.add(row)
    db.commit()
    cfg = services.get_config(db, req.site_id)
    cfg["site_id"] = req.site_id
    return cfg


# ---------- reports ----------
def _report(db, site_id, d_from, d_to):
    panels_ = db.query(Panel).filter_by(site_id=site_id).all()
    cfg = services.get_config(db, site_id)
    rows, tot_cost, tot_kwh = [], 0.0, 0.0
    for p in panels_:
        df = services.panel_frame(db, p, cfg)
        evs = db.query(CleaningEvent).filter(CleaningEvent.panel_id == p.panel_id, CleaningEvent.date >= d_from, CleaningEvent.date <= d_to).order_by(CleaningEvent.date).all()
        alld = sorted(c.date for c in db.query(CleaningEvent).filter_by(panel_id=p.panel_id).all())
        for e in evs:
            ts = pd.Timestamp(e.date)
            before = df.loc[: ts - pd.Timedelta(days=1), "loss_ff"].dropna()
            after = df.loc[ts: ts + pd.Timedelta(days=2), "loss_pct"].dropna()
            nxt = next((d for d in alld if d > e.date), None)
            payback = min(config.BENEFIT_HORIZON_DAYS, (nxt - e.date).days if nxt else config.BENEFIT_HORIZON_DAYS)
            exp = float(df.loc[: ts, "expected_kwh"].tail(30).mean()) if len(df.loc[: ts]) else 0.0
            if len(before) and len(after):
                rec = max(0.0, exp * (float(before.iloc[-1]) - float(after.mean())) / 100.0 * payback)
            else:
                rec = 0.0
            tot_cost += e.cost_rs
            tot_kwh += rec
            rows.append(dict(panel=p.name, date=str(e.date), type=e.type, cost_rs=e.cost_rs, est_energy_recovered_kwh=round(rec, 1)))
    return dict(site_id=site_id, **{"from": str(d_from), "to": str(d_to)}, cleanings=len(rows), energy_recovered_kwh=round(tot_kwh, 1),
                total_cost_rs=round(tot_cost, 0), cost_per_kwh_recovered=round(tot_cost / tot_kwh, 2) if tot_kwh > 0 else None,
                note="Energy recovered is an estimate: expected output x (loss before - loss after cleaning) x payback days.", rows=rows)


@app.get("/reports")
def reports(site_id: Optional[int] = None, from_: Optional[date] = Query(None, alias="from"), to: Optional[date] = None,
            format: str = "json", db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    ids = security.accessible_panel_ids(db, u)
    sites = {p.site_id for p in db.query(Panel).filter(Panel.panel_id.in_(ids)).all()} if ids else set()
    if site_id is None:
        if not sites:
            raise HTTPException(404, "No site available")
        site_id = sorted(sites)[0]
    if site_id not in sites:
        raise HTTPException(403, "You do not have access to this site")
    to = to or date.today()
    from_ = from_ or to - timedelta(days=365)
    rep = _report(db, site_id, from_, to)
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["panel", "date", "type", "cost_rs", "est_energy_recovered_kwh"])
        for r in rep["rows"]:
            w.writerow([r["panel"], r["date"], r["type"], r["cost_rs"], r["est_energy_recovered_kwh"]])
        w.writerow([]); w.writerow(["cleanings", rep["cleanings"]]); w.writerow(["energy_recovered_kwh", rep["energy_recovered_kwh"]])
        w.writerow(["total_cost_rs", rep["total_cost_rs"]]); w.writerow(["cost_per_kwh_recovered", rep["cost_per_kwh_recovered"]])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=solarshield_report.csv"})
    return rep


# ---------- models ----------
def _strategy():
    f = config.MODEL_DIR / "strategy_comparison.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


@app.get("/model/metrics")
def model_metrics(u: User = Depends(security.current_user)):
    reg = ml.versions()
    act = reg.get("active")
    return dict(active=act, versions=reg.get("versions", {}), metrics=(reg.get("versions", {}).get(act) or {}).get("metrics"),
                strategy_comparison=_strategy(), data_note="Metrics are from a simulated 3-year dataset; re-validate on real site data.")


@app.post("/model/train")
def train_model(db: Session = Depends(get_db), u: User = Depends(security.require_roles("admin"))):
    from .seed import train_pilot
    v, m = train_pilot(db)
    return dict(version=v, metrics=m)


@app.put("/model/active")
def set_active(req: ActiveModelReq, u: User = Depends(security.require_roles("admin"))):
    try:
        ml.set_active(req.version)
    except KeyError:
        raise HTTPException(404, "Unknown model version")
    return dict(active=req.version)


# ---------- photo check ----------
@app.post("/vision/analyze")
async def vision_analyze(file: UploadFile = File(...), panel_id: Optional[int] = Form(None), blend: bool = Form(True),
                         kind: str = Form("visual"), full: bool = Form(False),
                         db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    panel = security.get_panel_or_error(db, u, panel_id) if panel_id is not None else None
    content = await file.read()
    if len(content) > 8_000_000:
        raise HTTPException(400, "Image too large (max 8 MB)")
    try:
        im = vision.load_image(content)
    except vision.ImageError as e:
        raise HTTPException(400, str(e))
    res, cover = vision.analyze(im)
    out = dict(visual=res, heatmap=vision.heatmap(im, cover), ai_notes=vision.llm_observations(im), estimate=True,
               disclaimer="Photo analysis is a rough visual colour check, not a measurement. Glare, shadows, clouds and white frames can mislead it. "
                          "The image is analysed in memory and is not stored.")
    if kind not in ("visual", "thermal"):
        raise HTTPException(400, "kind must be 'visual' or 'thermal'")
    if full and (res["panel_detected"] or kind == "thermal"):  # multi-defect health check (dust, droppings, cracks, hotspots)
        out["health"] = health.check(im, res["visual_loss_pct"], res["dust_coverage_pct"], kind)
        out["health_engine"] = health.engine_info()
        if panel is not None and out["health"]["score"] < 60:
            services._alert(db, panel.panel_id, "health_poor", f"Photo health check scored {out['health']['score']}/100 ({out['health']['grade']}): "
                            + ", ".join(sorted(out["health"]["counts"])) + ".")
            db.commit()
    if not res["panel_detected"]:
        out["warning"] = "No clear panel area was found. Take a closer, well-lit photo of the glass, avoiding glare and shadows."
        return out
    if panel is not None:
        base = services.assess(db, panel, store=False)
        out["system"] = {k: base.get(k) for k in ("current_loss_pct", "risk_class", "decision", "confidence", "reason")}
        if blend and base.get("predicted_loss_pct") is not None:
            w = res["confidence"]                                  # photo weight is capped at 0.6 x coverage confidence
            blended = (1 - w * 0.5) * base["predicted_loss_pct"] + (w * 0.5) * res["visual_loss_pct"]
            out["blend"] = dict(photo_weight=round(w * 0.5, 2), blended_loss_pct=round(blended, 2))
            out["recommendation"] = services.assess(db, panel, store=False, loss_override=blended)
        else:
            out["recommendation"] = base
    return out


# ---------- AI assistant ----------
@app.post("/chat")
def chat(req: ChatReq, db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    ctx = dict(user_role=u.role, today=str(date.today()))
    if req.panel_id is not None:
        p = security.get_panel_or_error(db, u, req.panel_id)
        a = services.assess(db, p, store=False)
        ctx.update(panel=dict(name=p.name, capacity_kwp=p.capacity_kwp), assessment=a, config=services.get_config(db, p.site_id))
        act_alerts = db.query(Alert).filter_by(panel_id=p.panel_id, status="active").order_by(Alert.ts.desc()).limit(5).all()
        ctx["active_alerts"] = [x.message for x in act_alerts]
    if req.panel_id is not None:
        try:
            p_ = db.get(Panel, req.panel_id)
            b_ = thermal.load()
            if b_ is not None:
                bd = thermal.breakdown(services.panel_frame(db, p_, services.get_config(db, p_.site_id)), p_.capacity_kwp, ctx["config"]["tariff_rs_kwh"], b_, 30)
                ctx["loss_breakdown_30d"] = dict(bd["summary"], insight=bd["insight"]) if bd else None
            ro = (ctx.get("assessment") or {}).get("rain_outlook")
            if ro:
                ctx["rain_outlook"] = {k: ro[k] for k in ("window_days", "rain_within_window", "delayed_by_rain", "resume_date", "water_saved_l", "cost_saved_rs")}
        except Exception:
            pass
    reg = ml.versions()
    ctx["model_metrics"] = (reg.get("versions", {}).get(reg.get("active")) or {}).get("metrics")
    return chatbot.answer(req.message, ctx, req.history)


@app.get("/data/info")
def data_info(db: Session = Depends(get_db), u: User = Depends(security.current_user)):
    """Where the numbers come from - shown on the dashboard so demo data is never mistaken for live plant data."""
    ids = security.accessible_panel_ids(db, u)
    sites = sorted({p.site_id for p in db.query(Panel).filter(Panel.panel_id.in_(ids)).all()}) if ids else []
    srcs = sorted({r[0] for r in db.query(WeatherRecord.source).filter(WeatherRecord.site_id.in_(sites)).distinct().all()}) if sites else []
    real = any("NASA" in (s or "") for s in srcs)
    notes = {}
    for sid in sites:
        sr = {r[0] for r in db.query(WeatherRecord.source).filter(WeatherRecord.site_id == sid).distinct().all()}
        if any("Kaggle" in (x or "") for x in sr):
            notes[sid] = ("REAL plant data (Kaggle, 34 days in May-Jun 2020): inverter power and plant sensors. Capacity is estimated, there is no rain/humidity/wind or "
                          "cleaning record, and losses may include faults or shading, so treat the advice as a demonstration.")
        elif any("NASA" in (x or "") for x in sr):
            notes[sid] = "Weather and PM10 are real (NASA POWER, Open-Meteo). Panel output and soiling are SIMULATED demo data."
        else:
            notes[sid] = "All data for this site is simulated demo data."
    return dict(weather_sources=srcs, weather_is_real=real, site_notes=notes,
                output="Panel output and soiling are SIMULATED demo data (no real plant data is connected). Upload your own CSV in Settings to replace it.",
                note=("Weather and PM10 are real (NASA POWER, Open-Meteo)." if real else "Weather is simulated."))


@app.get("/health")
def health_endpoint():
    return {"status": "ok", "llm_assistant": bool(config.ANTHROPIC_API_KEY)}
