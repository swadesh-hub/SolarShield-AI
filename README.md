<p align="center"><img src="frontend/public/logo.png" alt="SolarShield AI" width="320"></p>

# SolarShield AI – Predictive Solar Panel Soiling & Maintenance System

Implementation of the SRS v1.0 (release 1.0, pilot array): FastAPI backend + ML engine + React dashboard + **AI assistant**.

## UI (how it is organised)
Built around what a user wants to do, in plain words. Sidebar: **Home** (one clear "clean or wait" answer, six task tiles, charts, panel list), **My panels** (each panel page answers four questions: *Should I clean? / Why is power lost? / Rain plan / History*), **Photo check** (health score), **Savings & reports** (eco impact + cost report), **Alerts & cleaning log**, and Settings. Every page has a one-line explanation, there is a first-visit guided tour (also under the account menu), and an AI helper button. Light/dark themes, five colour palettes, phone layout with a bottom tab bar.

## Run

```bash
# 1) Backend (Python 3.x)
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000     # first start seeds the DB, simulates 3 years of data and trains the models (~30 s)
# API docs: http://localhost:8000/docs

# 2) Dashboard
cd frontend
npm install
npm run dev                                   # http://localhost:5173  (proxies /api -> :8000)

# Tests (SRS T1–T15)
cd backend && python -m pytest tests -q
```

Demo logins (change before real use): `operator@solarshield.ai / operator123`, `maintenance@… / maint123`, `manager@… / manager123`, `owner@… / owner123`, `admin@… / admin123`.

## AI assistant ("Ask AI" button, bottom-right)
Answers questions about the selected panel (clean or wait and why, risk, break-even, rain, data quality, model accuracy, how to record cleanings / upload data), grounded in the panel's live recommendation and configuration.
* **Without a key** it uses built-in rules over the system's own data – fully offline.
* **With `ANTHROPIC_API_KEY`** (backend `.env`, never sent to the browser) it uses a Claude model. In that mode the selected panel's data and cost settings are sent to the Anthropic API; leave the key empty to keep everything local.
* Advisory only; always calls soiling figures *estimates* (NFR-14).

## Photo check & panel health score (extension beyond the SRS)
Dashboard > **Photo check**: take/upload a photo (normal or thermal) and get a **0-100 Health Score** from four defect types - dust, bird droppings, cracks, hotspots - plus an annotated image, per-defect actions and the usual cost-aware clean/wait decision for the dust part. Scores below 60 raise a "Poor panel health" alert.
* **Detector:** `backend/app/health.py`. If trained weights exist at `backend/models/yolo11_solar_defects.pt` (or `$YOLO_WEIGHTS`) it runs **YOLOv11 (PyTorch/Ultralytics)**; otherwise it falls back to a classical-CV heuristic (colour, edges, blobs). **No solar-defect weights are shipped** - a stock YOLO11 model does not know these classes. Train your own with `python backend/train_yolo.py --data dataset/solar.yaml` (needs a labelled dataset; `pip install -r backend/requirements-yolo.txt`).
* The heuristic engine is only validated on synthetic images and will produce false alarms/misses on real photos. Hotspots are checked only on thermal photos. Cracks/hotspots cap the grade at "Needs attention".

## Thermal vs soiling loss breakdown (extension)
Panel > **Heat vs dust**. Splits lost energy into **heat loss** (cannot be cleaned away) and **dust loss** (recoverable), with Rs values, a donut, daily stacked bars and a plain-language insight such as "most of this week's drop is heat, so washing would waste money and water". `backend/app/thermal.py`: physics (cell temperature, -0.4 %/degC) multiplied by an **XGBoost** correction learned from clean days (soon after a wash or heavy rain). On the simulated data the correction cut held-out clean-day error a lot, but that dataset is generated from a simple formula, so re-check on real data. Needs recorded cleanings; ignores shading/degradation/faults.

## Rain-aware scheduler & Eco-impact tracker (extension)
* **72 h rain rule:** a wash is blocked if rain >= the threshold (default 5 mm) is forecast within 72 h after it; the cleaning moves to the next safe date, with water and money not wasted shown. Panel > **Rain & eco** has a **Try a forecast** simulator (never stored, no alerts). Forecast: Open-Meteo, else a labelled offline estimate.
* **Eco impact** page (`GET /eco`): money, water (L) and CO2 saved versus a fixed 14-day schedule, trees-equivalent, monthly chart. Assumptions (`WATER_L_PER_KWP`=10, `GRID_EF_KG_PER_KWH`=0.82) are in `backend/app/config.py`. It assumes recommendations were followed; with the demo data the "saving" is mostly vs the simulated historical practice. Postponed-wash counts come from stored "Wait: rain" recommendations only.

## Where the SRS is implemented
| SRS | Code |
|---|---|
| 4.1–4.2 ingestion/validation (FR-1.x, 2.x) | `backend/app/ingestion.py` |
| 4.3 features (FR-3.x) | `backend/app/features.py` (shared by training & inference) |
| 4.4, 4.10 models (FR-4.x, 10.x) | `backend/app/ml.py`, `services.assess` |
| 4.5 scheduler, BR-1/BR-3 (FR-5.x) | `backend/app/scheduler.py` |
| 4.6–4.9, 7 API, auth/roles | `backend/app/main.py`, `security.py` |
| 6.1 data model | `backend/app/db.py` |
| 3.1 screens IF-UI-1…8 | `frontend/src/components/*` |
| 8 acceptance tests | `backend/tests/test_api.py` |

## Results on the simulated 3-year dataset (re-validate on real data – OI-1)
* Chronological 70/30 split. Gradient Boosting MAE **0.70 pp** vs persistence **0.84 pp**; classifier macro-F1 **0.94** (≥ 0.75). Models predict *next-day* loss.
* Strategy replay over the 329-day test period (Rs 5/kWh, Rs 2,500/clean): SolarShield **Rs 50,624 (7 cleanings)** vs reactive-8 % Rs 52,115 (9) vs fixed-14-day Rs 81,700 (24). The margin over the reactive strategy is small and depends on the simulation and on the payback horizon (set to 10 days after trying 10/14/21 on this same simulated data, so treat it as tuned, not independently validated).

## Deviations / notes
* Simulated numbers differ from the SRS prototype figures (e.g. 0.54 vs 1.07 pp, Rs 53,117) because the simulator here is our own. Train rows are 688/295 (not 766/329) since missing, outlier and low-irradiance days are excluded rather than filled.
* When the model cannot be loaded, the API returns 200 with the baseline (persistence) prediction and a warning (use case UC-03 alt. flow 3a); HTTP 503 is returned only when no prediction is possible at all.
* Sessions expire after `TOKEN_MINUTES` (30) from login (fixed expiry, not sliding inactivity).
* Rain forecast comes from Open-Meteo when reachable; otherwise a clearly labelled offline climatology placeholder. `WEATHER_ENABLED=0` forces offline.
* Out of scope (SRS 1.4): equipment control, fault/shade separation, auto-retraining, multi-plant deployment. MySQL is supported through `DATABASE_URL` (install `pymysql`); only SQLite was exercised.
