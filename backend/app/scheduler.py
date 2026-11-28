"""Cost-aware cleaning scheduler (FR-5.x, BR-1, BR-3). Pure functions, no I/O."""
from datetime import timedelta
import numpy as np
from . import config

NATURAL_WASH_FACTOR = 0.3     # assumed share of soiling left after rain >= threshold (stated in assumptions)
LIGHT_RAIN_FACTOR = 0.85      # rain of 1 mm up to the threshold removes ~15 %


def cleaning_cost(cfg):
    return cfg["labour_rs"] + cfg["water_rs"] + cfg["equipment_rs"] + cfg["mobilization_rs"]


def _project(loss0, rate, rain, n, thr, clean_at=None):
    """Loss trajectory (pp) for days 0..n-1. Day 0 loss = loss0 (or 0 if cleaned at day 0)."""
    L = np.zeros(n)
    cur = 0.0 if clean_at == 0 else loss0
    L[0] = cur
    for j in range(1, n):
        cur = cur + rate
        r = rain[j] if j < len(rain) else 0.0
        if r >= thr:
            cur *= NATURAL_WASH_FACTOR
        elif r >= 1.0:
            cur *= LIGHT_RAIN_FACTOR
        if clean_at is not None and j == clean_at:
            cur = 0.0
        L[j] = cur
    return L


def plan(loss0, rate, exp_daily_kwh, rain, cfg, horizon_days=7, benefit_days=None, _counterfactual=False):
    """Evaluate candidate cleaning days d = 0..horizon-1 (day 0 = first decision day).

    rain[j] is the forecast rainfall (mm) on day j. A candidate is feasible when
    V_recovered = E_recovered x Tariff >= C_clean (BR-1) and no rain >= threshold is forecast on the
    cleaning day or the next one (BR-3). Returns the earliest feasible day, else 'Wait' with a reason.
    """
    benefit_days = benefit_days or config.BENEFIT_HORIZON_DAYS
    thr = cfg["rain_threshold_mm"]
    tariff = cfg["tariff_rs_kwh"]
    cost = cleaning_cost(cfg)
    horizon_days = int(max(1, min(horizon_days, 14)))
    n = horizon_days + benefit_days
    base = _project(loss0, rate, rain, n, thr)
    cands = []
    for d in range(horizon_days):
        # trajectory if cleaned on day d, compared with no cleaning, over [d, d+benefit_days)
        cl = _project(loss0, rate, rain, n, thr, clean_at=d)
        end = d + benefit_days
        e_rec = float(np.sum(exp_daily_kwh * (base[d:end] - cl[d:end]) / 100.0))
        value = e_rec * tariff
        rain_block = any((j < len(rain) and rain[j] >= thr) for j in range(d, d + config.RAIN_WINDOW_DAYS))   # rain within 72 h of the wash
        cands.append(dict(day=d, e_recovered_kwh=e_rec, value_rs=value, rain_block=rain_block,
                          feasible=(value >= cost and not rain_block)))
    feasible = [c for c in cands if c["feasible"]]
    breakeven_kwh = cost / tariff if tariff > 0 else float("inf")
    if feasible:
        c = feasible[0]
        return dict(decision="clean", start_day=c["day"], end_day=min(c["day"] + 1, horizon_days - 1) if horizon_days > 1 else c["day"],
                    e_recovered_kwh=c["e_recovered_kwh"], value_rs=c["value_rs"], cost_rs=cost,
                    breakeven_kwh=breakeven_kwh, rain_block=False, candidates=cands)
    best = max(cands, key=lambda c: c["value_rs"])
    # 'delayed by rain' = a wash WOULD be justified in a no-rain world, but the forecast changes the answer
    rain_delay = False
    if not _counterfactual and any(r >= thr for r in rain[: horizon_days + config.RAIN_WINDOW_DAYS]):
        rain_delay = plan(loss0, rate, exp_daily_kwh, [], cfg, horizon_days, benefit_days, _counterfactual=True)["decision"] == "clean"
    return dict(decision="wait", start_day=None, end_day=None, e_recovered_kwh=best["e_recovered_kwh"],
                value_rs=best["value_rs"], cost_rs=cost, breakeven_kwh=breakeven_kwh,
                rain_block=rain_delay, candidates=cands)


def estimate_rate(loss_series):
    """Soiling accumulation rate (pp/day): median of positive daily increments over recent valid days."""
    s = np.asarray(loss_series, dtype=float)
    s = s[~np.isnan(s)]
    if len(s) < 4:
        return 0.15
    d = np.diff(s)
    d = d[(d > 0) & (d < 1.5)]
    if len(d) < 3:
        return 0.15
    return float(np.clip(np.median(d), 0.05, 0.6))


def explain(p, d0, rain, cfg, confidence, quality, fallback=False):
    """Plain-language reason, shown with the recommendation (FR-5.4, NFR-9, NFR-14)."""
    thr = cfg["rain_threshold_mm"]
    cost = p["cost_rs"]
    val = p["value_rs"]
    kwh = p["e_recovered_kwh"]
    if p["decision"] == "clean":
        start = d0 + timedelta(days=p["start_day"])
        when = "today" if p["start_day"] == 0 else f"from {start:%d %b}"
        return (f"Clean {when}: cleaning would recover an estimated {kwh:,.0f} kWh worth Rs {val:,.0f}, which is at least the "
                f"cleaning cost of Rs {cost:,.0f}. No rain of {thr:g} mm or more is forecast within 72 hours of that date.")
    if p["rain_block"]:
        rain_days = [d0 + timedelta(days=j) for j, r in enumerate(rain) if r >= thr]
        when = f"{rain_days[0]:%d %b}" if rain_days else "soon"
        return (f"Wait: rain of {thr:g} mm or more is forecast around {when} (within 72 hours), which would partly clean the panels naturally, "
                f"so a wash now could be wasted. Cleaning is delayed until after the rain; re-check then.")
    return (f"Wait: cleaning would recover only about {kwh:,.0f} kWh worth Rs {val:,.0f}, which is below the cleaning cost "
            f"of Rs {cost:,.0f} (break-even about {p['breakeven_kwh']:,.0f} kWh). Washing now would cost more than it saves.")
