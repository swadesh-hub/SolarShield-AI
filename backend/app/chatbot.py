"""SolarShield AI assistant: answers questions grounded in the user's own panel data.

Two modes:
  * LLM mode  - if ANTHROPIC_API_KEY is set, the question plus a compact JSON context of the user's selected panel
                is sent to the Claude API (the key stays server-side, NFR-6). Panel/cost data leave the server only in this mode.
  * Rules mode - no key: built-in intent matching answers from the same context. Fully offline.
The assistant is advisory only and never controls equipment; scores are always called estimates (NFR-14).
"""
import json
import re
import httpx
from . import config

SYSTEM = (
    "You are SolarShield AI, the assistant inside a predictive solar-panel soiling & maintenance dashboard. "
    "Answer ONLY from the JSON context provided; if something is not in it, say you do not have it. Never invent numbers. "
    "Always call soiling loss an 'estimate' (it is inferred from performance and weather data, not a dust measurement). "
    "Explain in plain language for a non-technical plant operator, in under 120 words. State the decision (clean/wait), why, "
    "the recovered value vs cleaning cost, and the confidence when relevant. You are advisory: you cannot control cleaning "
    "equipment; remind about electrical-safety and working-at-height procedures if cleaning is discussed."
)

SUGGESTIONS = ["Should I clean the panels now?", "Why is the risk what it is?", "What is the break-even cost?",
               "How accurate is the model?", "How do I record a cleaning?", "Is rain coming?"]


def _fmt_rs(x):
    return "n/a" if x is None else f"Rs {x:,.0f}"


def rules_answer(q: str, ctx: dict) -> str:
    t = q.lower()
    a = ctx.get("assessment")
    cfg = ctx.get("config", {})
    has = lambda *w: any(re.search(r"\b" + x, t) for x in w)

    if has("hello", "hi\\b", "hey", "help", "what can you"):
        return ("I'm the SolarShield AI assistant. I can explain whether to clean or wait, the estimated soiling loss and risk, "
                "the cost break-even, rain checks, data quality, model accuracy and how to use the dashboard. Pick a panel and ask away.")
    if has("record", "log", "add") and has("clean"):
        return ("Open Maintenance history, fill in the date, type (manual / robotic / water-less) and cost, then save. "
                "This needs the Maintenance, Manager or Admin role. Saving resets 'days since last cleaning' to 0 for that panel.")
    if has("upload", "csv", "import"):
        return ("Admins can upload CSVs in Settings > Data upload. Weather: timestamp, site_id, rainfall_mm, humidity_pct, wind_ms, temperature_c, irradiance_wm2. "
                "Output: timestamp, panel_id, energy_kwh (or power_kw), irradiance_wm2, optional pm10. Cleaning: date, panel_id, type, cost_rs. "
                "Missing days are flagged, never filled; impossible values (e.g. negative power) are rejected.")
    if has("what is soiling", "soiling mean", "define soiling") or (has("soiling") and has("what is", "meaning")):
        return ("Soiling is dust, sand, pollution, pollen or bird droppings on the panel glass that reduces the light reaching the cells. "
                "Here it is shown as a percentage loss in output - an estimate inferred from performance and weather data.")
    if has("accura", "model", "mae", "f1", "metric", "reliable"):
        m = ctx.get("model_metrics") or {}
        if m:
            return (f"On the held-out test period ({m.get('n_test')} days) the Gradient Boosting model has MAE {m['gradient_boosting']['mae']:.2f} pp "
                    f"vs {m['persistence']['mae']:.2f} pp for the persistence baseline, and the risk classifier has macro F1 {m['classifier']['f1_macro']:.2f}. "
                    "These come from simulated data and must be re-validated on real site data before claiming savings.")
        return "No trained model metrics are available yet; an administrator can train a model in Settings."
    if has("thermal", "heat", "hot", "temperature", "garmi") and ctx.get("loss_breakdown_30d"):
        b = ctx["loss_breakdown_30d"]
        return (f"Over the last 30 days heat cost about {b['thermal_loss_pct']}% of potential output and soiling about {b['soiling_loss_pct']}% "
                f"({b['recoverable_share_pct']}% of all losses is recoverable by cleaning). {b['insight']}")
    if has("water", "co2", "carbon", "eco", "environment", "tree", "green") :
        ro = ctx.get("rain_outlook") or {}
        extra = (f" A wash is currently postponed for rain, saving about {ro.get('water_saved_l', 0):,} L of water and Rs {ro.get('cost_saved_rs', 0):,}." if ro.get("delayed_by_rain") else "")
        return ("Open the Eco impact page for money, water (L) and CO2 saved versus a fixed 14-day cleaning schedule. "
                "Fewer, better-timed washes use less water, and recovered energy displaces grid electricity." + extra)
    if not a:
        return "Please select a panel first so I can look at its latest data."
    if a.get("decision") == "insufficient_data":
        return f"I can't give a recommendation yet. {a.get('reason', '')}"

    if has("break", "cost", "price", "tariff", "worth", "money", "rs\\b", "rupee", "save", "saving"):
        return (f"One cleaning costs {_fmt_rs(cfg.get('cleaning_cost_rs'))} (labour + water + equipment + mobilization). At Rs {cfg.get('tariff_rs_kwh')}/kWh the break-even is "
                f"about {cfg.get('breakeven_kwh', 0):,.0f} kWh. Right now cleaning would recover roughly {a.get('recovered_kwh', 0):,.0f} kWh, worth {_fmt_rs(a.get('value_rs'))} - "
                f"so my advice is to {'clean' if a['decision'] == 'clean' else 'wait'}.")
    if has("rain", "weather", "forecast", "wash"):
        ass = a.get("assumptions", {})
        rain = [p for p in a.get("projection", []) if p["rain_mm"] >= ass.get("rain_threshold_mm", 5)]
        if rain:
            return (f"Yes - about {rain[0]['rain_mm']:.0f} mm of rain is forecast on {rain[0]['date']}. Rain of {ass.get('rain_threshold_mm')} mm or more partly cleans the panels, "
                    "so I avoid recommending a wash just before it. (Forecast source: " + ass.get("rain_forecast_source", "n/a") + ".)")
        return f"No rain of {ass.get('rain_threshold_mm')} mm or more is forecast in the next two weeks (source: {ass.get('rain_forecast_source')}), so rain isn't blocking a wash."
    if has("confiden", "sure", "trust", "quality", "missing", "data"):
        w = " ".join(a.get("warnings", [])) or "No data problems were flagged."
        return (f"Confidence is {a['confidence']:.0%} (model: {a.get('model_version')}). Data quality over the last 7 days is {a.get('data_quality', 0):.0%}. {w}")
    if has("risk", "loss", "soil", "dirty", "dust", "status", "how bad"):
        return (f"Estimated soiling loss is {a['current_loss_pct']:.1f}% today and about {a['predicted_loss_pct']:.1f}% tomorrow, so the risk is {a['risk_class']} "
                f"(Low < {a['assumptions']['risk_thresholds_pct'][0]:g}%, High > {a['assumptions']['risk_thresholds_pct'][1]:g}%). This is an estimate inferred from output and weather, not a dust measurement.")
    if has("clean", "when", "window", "schedule", "should", "recommend", "wait", "now"):
        extra = f" Window: {a['window_start']} to {a['window_end']}." if a.get("window_start") else ""
        return f"{a['reason']}{extra} Confidence {a['confidence']:.0%}. {a.get('safety_note', '')}"
    if has("why"):
        return a["reason"]
    return ("I can help with: whether to clean or wait, the estimated loss and risk, cost break-even, rain checks, data quality, "
            "model accuracy, and how to record cleanings or upload data. Try one of the suggested questions.")


def _llm(q: str, ctx: dict, history: list):
    msgs = [{"role": h["role"], "content": h["content"]} for h in history[-6:] if h.get("role") in ("user", "assistant") and h.get("content")]
    msgs.append({"role": "user", "content": f"CONTEXT (JSON):\n{json.dumps(ctx, default=str)[:12000]}\n\nQUESTION: {q}"})
    r = httpx.post("https://api.anthropic.com/v1/messages", timeout=20.0,
                   headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                   json={"model": config.ANTHROPIC_MODEL, "max_tokens": 400, "system": SYSTEM, "messages": msgs})
    r.raise_for_status()
    return "".join(b.get("text", "") for b in r.json()["content"]).strip()


def answer(q: str, ctx: dict, history=None):
    history = history or []
    if config.ANTHROPIC_API_KEY:
        try:
            return dict(answer=_llm(q, ctx, history), mode="llm", suggestions=SUGGESTIONS)
        except Exception:
            pass   # fall back to the offline rules so the assistant keeps working
    return dict(answer=rules_answer(q, ctx), mode="rules", suggestions=SUGGESTIONS)
