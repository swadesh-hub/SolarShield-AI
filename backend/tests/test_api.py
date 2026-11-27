"""Acceptance tests mapped to SRS section 8 (T1-T15)."""
import time
from app import ml, config, scheduler


def test_t8_no_auth_401(client):
    assert client.get("/panels").status_code == 401
    assert client.post("/predict", json={"panel_id": 1}).status_code == 401


def test_t9_other_users_panel_403(client, owner):
    assert client.post("/recommend", json={"panel_id": 1}, headers=owner).status_code == 403
    assert client.get("/history/1", headers=owner).status_code == 403
    assert client.get("/panels", headers=owner).json()[0]["panel_id"] == 2
    assert client.post("/recommend", json={"panel_id": 999}, headers=owner).status_code == 404


def test_login_failure(client):
    assert client.post("/auth/login", json={"email": "x@y.z", "password": "bad"}).status_code == 401


def test_t7_predict_fast_and_estimate(client, operator):
    t = time.time()
    r = client.post("/predict", json={"panel_id": 1}, headers=operator)
    assert r.status_code == 200 and time.time() - t < 3
    j = r.json()
    assert j["estimate"] is True and j["risk_class"] in ("Low", "Medium", "High") and 0 < j["confidence"] <= 1


def test_t10_schema_rejected(client, operator):
    r = client.post("/predict", json={"panel_id": 1, "features": {"bogus": 1.0}}, headers=operator)
    assert r.status_code == 400


def test_t5_recommendation_has_reason_and_assumptions(client, operator):
    j = client.post("/recommend", json={"panel_id": 1, "horizon_days": 7}, headers=operator).json()
    assert j["decision"] in ("clean", "wait", "insufficient_data")
    assert j["reason"] and "tariff_rs_per_kwh" in j["assumptions"] and j["confidence"]


def test_t4_t6_cost_rule_and_config(client, operator, manager):
    base = client.get("/config/costs", headers=manager).json()
    body = {k: base[k] for k in ("tariff_rs_kwh", "labour_rs", "water_rs", "equipment_rs", "mobilization_rs", "risk_low_pct",
                                  "risk_high_pct", "rain_threshold_mm", "min_quality", "low_irradiance_wm2")}
    body["site_id"] = 1
    r = client.put("/config/costs", json={**body, "labour_rs": 10_000_000}, headers=manager)
    assert r.status_code == 200
    j = client.post("/recommend", json={"panel_id": 1}, headers=operator).json()
    assert j["decision"] == "wait" and j["assumptions"]["cleaning_cost_rs"] > 10_000_000       # T4 + T6
    client.put("/config/costs", json={**body, "labour_rs": 0, "water_rs": 0, "equipment_rs": 0, "mobilization_rs": 0,
                                      "rain_threshold_mm": 1000}, headers=manager)
    j2 = client.post("/recommend", json={"panel_id": 1}, headers=operator).json()
    assert j2["decision"] == "clean" and j2["value_rs"] >= j2["cost_rs"]
    client.put("/config/costs", json=body, headers=manager)                                         # restore
    assert client.put("/config/costs", json={**body, "tariff_rs_kwh": -1}, headers=manager).status_code == 400
    assert client.put("/config/costs", json=body, headers=operator).status_code == 403


def test_scheduler_rain_wait():
    cfg = dict(config.DEFAULT_CONFIG)
    p = scheduler.plan(14.0, 0.3, 500.0, [20.0, 0, 0, 0, 0, 0, 0], cfg, 1)
    assert p["decision"] == "wait" and p["rain_block"]


def test_t2_negative_power_rejected(client, admin):
    csv = b"timestamp,panel_id,energy_kwh,irradiance_wm2\n2026-11-27,1,-5,600\n"
    r = client.post("/data/upload", headers=admin, files={"file": ("a.csv", csv)}, data={"type": "output"})
    assert r.status_code == 200 and r.json()["rejected"] == 1 and "negative" in r.json()["issues"][0]["message"]


def test_t1_t3_missing_and_low_irradiance(client, admin):
    csv = (b"timestamp,panel_id,energy_kwh,irradiance_wm2\n2026-11-27,1,450,640\n2026-11-29,1,30,90\n2026-11-30,1,455,650\n")
    r = client.post("/data/upload", headers=admin, files={"file": ("a.csv", csv)}, data={"type": "output"})
    j = r.json()
    assert r.status_code == 200 and j["flagged"] >= 2
    msgs = " ".join(i["message"] for i in j["issues"])
    assert "2026-11-28" in msgs and "low irradiance" in msgs
    s = client.get("/panels/1/series?days=10", headers=admin).json()
    by = {x["date"]: x for x in s}
    assert by["2026-11-28"]["flag"] == "missing" and by["2026-11-29"]["flag"] == "low_irradiance"
    assert by["2026-11-28"]["measured_kwh"] is None            # not silently filled


def test_upload_wrong_columns_and_roles(client, admin, operator):
    r = client.post("/data/upload", headers=admin, files={"file": ("a.csv", b"a,b\n1,2\n")}, data={"type": "weather"})
    assert r.status_code == 400
    assert client.post("/data/upload", headers=operator, files={"file": ("a.csv", b"a\n")}, data={"type": "weather"}).status_code == 403


def test_t14_cleaning_resets(client, maint, operator):
    r = client.post("/cleaning-events", json={"panel_id": 1, "date": "2026-11-27", "type": "manual", "cost_rs": 2500}, headers=maint)
    assert r.status_code == 201
    from app.db import SessionLocal, Panel
    from app import services
    db = SessionLocal()
    p = db.get(Panel, 1)
    df = services.panel_frame(db, p, services.get_config(db, 1))
    db.close()
    assert df.loc["2026-11-27", "days_since_clean"] == 0.0
    assert client.post("/cleaning-events", json={"panel_id": 1, "date": "2026-11-27", "type": "manual", "cost_rs": 1}, headers=operator).status_code == 403
    assert client.post("/cleaning-events", json={"panel_id": 1, "date": "2026-11-27", "type": "bad", "cost_rs": 1}, headers=maint).status_code == 400
    assert client.post("/cleaning-events", json={"panel_id": 1, "date": "2026-11-27", "type": "manual", "cost_rs": -5}, headers=maint).status_code == 400


def test_t12_model_beats_persistence(client, operator):
    m = client.get("/model/metrics", headers=operator).json()["metrics"]
    assert m["gradient_boosting"]["mae"] < m["persistence"]["mae"] and m["classifier"]["f1_macro"] >= 0.75


def test_t13_fallback_when_model_missing(client, operator):
    reg = ml.versions()
    f = config.MODEL_DIR / f"{reg['active']}.joblib"
    ml._cache.clear()
    f.rename(f.with_suffix(".bak"))
    try:
        j = client.post("/recommend", json={"panel_id": 1}, headers=operator).json()
        assert j["fallback"] is True and j["model_version"] == "baseline-persistence" and any("baseline" in w for w in j["warnings"])
    finally:
        f.with_suffix(".bak").rename(f)
        ml._cache.clear()


def test_t15_history_alerts_reports(client, operator, manager):
    h = client.get("/history/1", headers=operator).json()
    assert h["predictions"] and h["cleaning_events"] and isinstance(h["alerts"], list)
    assert isinstance(client.get("/alerts", headers=operator).json(), list)
    rep = client.get("/reports?site_id=1", headers=manager).json()
    assert rep["cleanings"] >= 1
    assert client.get("/reports?format=csv", headers=manager).headers["content-type"].startswith("text/csv")


def test_chatbot(client, operator, owner):
    r = client.post("/chat", json={"message": "Should I clean the panels now?", "panel_id": 1}, headers=operator)
    assert r.status_code == 200 and r.json()["answer"] and r.json()["mode"] == "rules"
    assert client.post("/chat", json={"message": "hi", "panel_id": 1}, headers=owner).status_code == 403
    assert client.post("/chat", json={"message": "How do I record a cleaning?"}, headers=operator).status_code == 200
    assert client.post("/chat", json={"message": "x"}).status_code == 401
