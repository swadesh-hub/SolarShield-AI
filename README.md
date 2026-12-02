<p align="center"><img src="frontend/public/logo.png" alt="SolarShield AI" width="320"></p>

# SolarShield AI – Predictive Solar Panel Soiling & Maintenance System

Implementation of the SRS v1.0 (release 1.0, pilot array): FastAPI backend +ML engine + React dashboard + **AI assistant**.

## Links

| What | Link |
|---|---|
| **Working app (dashboard)** | http://localhost:5173 - runs on your own machine after the steps in *Run* below |
| **Live API + interactive docs (Swagger UI)** | http://localhost:8000/docs |
| API docs (ReDoc) | http://localhost:8000/redoc |
| API health check | http://localhost:8000/health |
| OpenAPI schema (JSON) | http://localhost:8000/openapi.json |
| Source code | https://github.com/swadesh-hub/SolarShield-AI |

> There is **no public hosted deployment** yet, so the `localhost` links work only while you run the app locally (backend on port 8000, dashboard on port 5173). Demo logins are listed under *Run*.

### API endpoints (base URL `http://localhost:8000`)
All except `/auth/login` and `/health` need `Authorization: Bearer <token>`.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/auth/login` | Sign in, get a token |
| GET | `/panels`, `/panels/{id}/series` | Panels you can see, and their daily output series |
| POST | `/predict` | Predicted loss, risk class, confidence |
| POST | `/recommend` | Clean-or-wait decision with reason, cost vs value, rain check (`rain_override` for a what-if) |
| GET | `/panels/{id}/loss-breakdown` | Heat vs dust loss (XGBoost-corrected physics) |
| GET | `/eco` | Money, water and CO2 saved |
| POST | `/vision/analyze` | Photo check: dust map + 0-100 health score |
| GET | `/history/{id}`, `/alerts`, `/reports` | History, alerts, cost report (CSV with `?format=csv`) |
| POST | `/cleaning-events` | Log a cleaning |
| POST | `/data/upload` | Admin CSV upload (weather / output / cleaning) |
| GET / PUT | `/config/costs` | Tariff, costs, thresholds |
| GET / POST | `/model/metrics`, `/model/train` | Model accuracy and retraining (admin) |
| POST | `/chat` | AI assistant |
| GET | `/data/info`, `/sites/{id}/weather` | Data-source notes, site weather |

External data APIs used: [NASA POWER](https://power.larc.nasa.gov/docs/services/api/) and [Open-Meteo](https://open-meteo.com/en/docs) (forecast and [air quality](https://open-meteo.com/en/docs/air-quality-api)).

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

Demo logins (change before real use): `operator@solarshield.ai / operator123`, `maintenance@… / maint123`, `owner@… / owner123`, `admin@… / admin123`.

## AI assistant ("Ask AI" button, bottom-right)
Answers questions about the selected panel (clean or wait and why, risk, break-even, rain, data quality, model accuracy, how to record cleanings / upload data), grounded in the panel's live recommendation and configuration.
* **Without a key** it uses built-in rules over the system's own data – fully offline.
* **With `ANTHROPIC_API_KEY`** (backend `.env`, never sent to the browser) it uses a Claude model. In that mode the selected panel's data and cost settings are sent to the Anthropic API; leave the key empty to keep everything local.
* Advisory only; always calls soiling figures *estimates* (NFR-14)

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

## Data sources
| Source | Status | Used for |
|---|---|---|
| **NASA POWER** (power.larc.nasa.gov) | **used** - real daily weather, 2023-2026, cached in `backend/data/` | irradiance, temperature, humidity, wind, rain for both demo sites |
| **Open-Meteo** forecast + **Air Quality (CAMS PM10)** | **used** - live rain forecast; real daily PM10 | rain-aware scheduler; PM10 drives the simulated dust build-up |
| **Kaggle: Solar Power Generation Data** (Ani Kannal) | **used** - real inverter + sensor data of two Indian plants, 34 days (May-Jun 2020); downloaded via Kaggle's public endpoint, loaded through the CSV importer (`python -m app.kaggle_plants`) | two extra "real data" sites to run the platform on real readings |
| **Kaggle: Solar Panel Defect Classification** (MIT, ~890 photos, 6 classes) | **used** - trains the YOLOv11 classifier behind the Photo-check health score (`python train_yolo_cls.py`) | dust, bird droppings, physical damage, electrical damage, snow, clean |
| Kaggle: dust-detection set (1.3 GB), AQI sets, pythonafroz images (same photos as the defect set) | downloadable, **not used** | possible extra training data / PM10 history |
| DeepSolarEye (IBM), Mendeley Jaipur | **not used** - request-based / server refused automated access | - |

**Important:** for the main demo site, weather and PM10 are real but **panel output and soiling are simulated** on top of that weather. The two Kaggle sites use real inverter data but only 34 days, with estimated capacity, no rain/humidity/wind/cleaning records, and (Plant 2) known faulty strings - so the platform attributes *all* missing power to dust there (SRS open issue OI-2) and warns when a loss is unusually high. The dashboard shows a data note for each site. `DATA_SOURCE=sim` forces fully simulated data; `python -m app.seed --reset` rebuilds the demo database (downloads once, then uses the cache). NASA POWER data lags about 5 days, so advice is based on the latest available day and a warning says so. NASA POWER is gridded (about 50 km): regional weather, not a site sensor. CAMS PM10 tends to under-read city air. Credit: NASA POWER; Open-Meteo.com (CC BY 4.0) with Copernicus CAMS data.

## Results (real weather + simulated panel output - re-validate on real plant data, OI-1)
* Chronological 70/30 split. Gradient Boosting MAE **0.58 pp** vs persistence **0.65 pp** (Random Forest is slightly better at 0.56); classifier macro-F1 **0.87** (>= 0.75). Models predict *next-day* loss.
* Strategy replay over the ~329-day test period (Rs 5/kWh, Rs 2,500/clean): SolarShield **Rs 34,448 (2 cleanings)**, reactive-8 % Rs 34,770 (2), fixed-14-day Rs 70,730 (24). **SolarShield is about even with the reactive strategy here (1 % better)**; both are about half the cost of a fixed schedule. The payback horizon (10 days) was chosen earlier on fully simulated data, so treat it as tuned, not validated.

## Deviations / notes
* Numbers differ from the SRS prototype figures (e.g. 0.54 vs 1.07 pp, Rs 53,117) because the panel-output simulator here is our own. Train rows are 688/295 (not 766/329) since missing, outlier and low-irradiance days are excluded rather than filled.
* When the model cannot be loaded, the API returns 200 with the baseline (persistence) prediction and a warning (use case UC-03 alt. flow 3a); HTTP 503 is returned only when no prediction is possible at all.
* Sessions expire after `TOKEN_MINUTES` (30) from login (fixed expiry, not sliding inactivity).
* Rain forecast comes from Open-Meteo when reachable; otherwise a clearly labelled offline climatology placeholder. `WEATHER_ENABLED=0` forces offline.
* Out of scope (SRS 1.4): equipment control, fault/shade separation, auto-retraining, multi-plant deployment. MySQL is supported through `DATABASE_URL` (install `pymysql`); only SQLite was exercised.

## Training the photo classifier
```bash
mkdir -p backend/data_raw/kaggle_defects && cd backend
curl -L -o data_raw/kaggle_defects/archive.zip "https://www.kaggle.com/api/v1/datasets/download/salonipandagale/solar-panel-defect-classification-dl-project"
# unzip it inside data_raw/kaggle_defects/ (it creates a Data/ folder), then:
pip install -r requirements-yolo.txt
python train_yolo_cls.py --epochs 15      # about 8 minutes on CPU; writes models/yolo11_solar_cls.pt + models/yolo11_cls_metrics.json
```
Weights and datasets are not stored in the repository (`.gitignore`). Without them the Photo check uses the basic colour/edge detector and says so.
## Future Scope
- Real-time IoT sensor integration for live panel monitoring.
- Automated alert notifications for detected panel defects.
- Added real-time monitoring support.
