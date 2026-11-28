"""Feature 2 (thermal vs soiling breakdown) and feature 3 (72 h rain-aware scheduler + eco impact)."""
from app import scheduler, config


def test_loss_breakdown(client, operator, owner):
    r = client.get("/panels/1/loss-breakdown?days=60", headers=operator)
    assert r.status_code == 200
    j = r.json(); s = j["summary"]
    assert s["thermal_loss_kwh"] >= 0 and s["soiling_loss_kwh"] >= 0 and len(j["series"]) == 60
    assert abs(s["potential_kwh"] - s["delivered_kwh"] - s["thermal_loss_kwh"] - s["soiling_loss_kwh"]) < 0.01 * s["potential_kwh"] + 1   # energy accounting adds up (clipping aside)
    assert j["model"]["mae_hybrid_pr"] < j["model"]["mae_physics_only_pr"] and j["insight"]
    assert client.get("/panels/1/loss-breakdown", headers=owner).status_code == 403


def test_hotter_day_has_more_thermal_loss(client, operator):
    s = client.get("/panels/1/loss-breakdown?days=365", headers=operator).json()["series"]
    hot = [x["thermal_kwh"] / x["potential_kwh"] for x in s if x["temperature_c"] > 33]
    cool = [x["thermal_kwh"] / x["potential_kwh"] for x in s if x["temperature_c"] < 22]
    assert hot and cool and sum(hot) / len(hot) > sum(cool) / len(cool)


def test_72h_rain_window_blocks_wash():
    cfg = dict(config.DEFAULT_CONFIG)
    rain = [0, 0, 12.0, 0, 0, 0, 0, 0, 0, 0]          # heavy rain on day 2 -> within 72 h of a wash on day 0
    p = scheduler.plan(14.0, 0.3, 500.0, rain, cfg, 1)
    assert p["decision"] == "wait" and p["rain_block"]
    p2 = scheduler.plan(14.0, 0.3, 500.0, [0] * 10, cfg, 1)
    assert p2["decision"] == "clean"


def test_recommend_has_rain_outlook(client, operator):
    j = client.post("/recommend", json={"panel_id": 1}, headers=operator).json()
    ro = j["rain_outlook"]
    assert ro["window_days"] == 3 and len(ro["days"]) >= 3 and "delayed_by_rain" in ro


def test_eco_endpoint_and_access(client, manager, owner, operator):
    r = client.get("/eco?site_id=1", headers=manager)
    assert r.status_code == 200
    j = r.json()
    assert j["water"]["baseline_l"] >= j["water"]["actual_l"] >= 0 and j["carbon"]["co2_saved_kg"] >= 0 and j["by_month"]
    assert j["assumptions"]["water_l_per_kwp_per_wash"] > 0
    assert client.get("/eco?site_id=1", headers=owner).status_code == 403
    assert client.get("/eco", headers=owner).status_code == 200       # owner's own site


def test_chat_new_topics(client, operator):
    a = client.post("/chat", json={"message": "How much of my loss is from heat?", "panel_id": 1}, headers=operator).json()["answer"]
    assert "heat" in a.lower() or "soiling" in a.lower()
    b = client.post("/chat", json={"message": "How much water and co2 are we saving?", "panel_id": 1}, headers=operator).json()["answer"]
    assert "Eco impact" in b


def test_simulated_forecast_delays_wash_and_is_not_stored(client, operator, manager):
    base = client.get("/config/costs", headers=manager).json()
    body = {k: base[k] for k in ("tariff_rs_kwh", "labour_rs", "water_rs", "equipment_rs", "mobilization_rs", "risk_low_pct",
                                  "risk_high_pct", "rain_threshold_mm", "min_quality", "low_irradiance_wm2")}
    body["site_id"] = 1
    client.put("/config/costs", json={**body, "labour_rs": 100, "water_rs": 0, "equipment_rs": 0, "mobilization_rs": 0}, headers=manager)   # cheap wash
    try:
        n0 = len(client.get("/history/1", headers=operator).json()["predictions"])
        dry = client.post("/recommend", json={"panel_id": 1, "rain_override": [0] * 14}, headers=operator).json()
        wet = client.post("/recommend", json={"panel_id": 1, "rain_override": [0, 25, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]}, headers=operator).json()
        assert dry["decision"] == "clean" and dry["rain_outlook"]["source"].startswith("simulated")
        assert wet["rain_outlook"]["delayed_by_rain"] is True and wet["rain_outlook"]["water_saved_l"] > 0 and wet["rain_outlook"]["resume_date"]
        assert "72 hours" in wet["reason"]
        assert len(client.get("/history/1", headers=operator).json()["predictions"]) == n0     # simulations are never stored
        assert client.post("/recommend", json={"panel_id": 1, "rain_override": [1] * 20}, headers=operator).status_code == 400
    finally:
        client.put("/config/costs", json=body, headers=manager)


def test_site_weather(client, operator, owner):
    r = client.get("/sites/1/weather", headers=operator)
    assert r.status_code == 200
    j = r.json()
    assert len(j["days"]) == 5 and "temp" in j["current"] and j["site"]["name"]
    assert client.get("/sites/1/weather", headers=owner).status_code == 403
    assert client.get("/sites/1/weather").status_code == 401


def test_data_info(client, operator):
    j = client.get("/data/info", headers=operator).json()
    assert "SIMULATED" in j["output"] and j["weather_sources"] and client.get("/data/info").status_code == 401


def test_high_loss_warning_present():
    import inspect
    from app import services
    assert "unusually high for dust alone" in inspect.getsource(services.assess)


def test_missing_weather_defaults():
    import pandas as pd
    from app.features import build_frame
    from app import config
    days = pd.date_range("2024-01-01", periods=10)
    out = [dict(ts=d, measured_kwh=400.0, expected_kwh=None, quality_flag="ok") for d in days]
    wx = [dict(ts=d, rainfall_mm=None, humidity_pct=None, wind_ms=None, temperature_c=25.0, irradiance_wm2=500.0, pm10=None) for d in days]
    df = build_frame(out, wx, [], 100.0, dict(config.DEFAULT_CONFIG))
    assert set(df.attrs["assumed_weather"]) == {"humidity", "wind", "rainfall"} and df["humidity"].notna().all() and df["wind"].notna().all()
