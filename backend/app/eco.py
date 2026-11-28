"""Eco-impact tracker: money, water (L) and CO2 saved, relative to a fixed 14-day cleaning schedule.

Honest scope: 'saved' compares what was actually recorded (cleaning events) with a fixed-schedule baseline, plus washes the
rain-aware scheduler postponed. It assumes the platform's advice was followed, and uses stated assumptions for water per wash
and the grid emission factor - treat all figures as estimates.
"""
from datetime import date, timedelta
from . import config


def episodes(dates, gap_days=3):
    """Group consecutive 'wait because of rain' dates into distinct postponed-wash episodes."""
    out, last = 0, None
    for d in sorted(set(dates)):
        if last is None or (d - last).days > gap_days:
            out += 1
        last = d
    return out


def months(d_from: date, d_to: date):
    cur = date(d_from.year, d_from.month, 1)
    while cur <= d_to:
        nxt = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
        yield cur, min(nxt - timedelta(days=1), d_to), max(cur, d_from)
        cur = nxt


def compute(panels, events, clean_cost_rs, recovered_kwh, rain_dates_by_panel, d_from, d_to):
    """panels: [(panel_id, name, capacity_kwp)]; events: {panel_id: [event dates]} within the period."""
    days = (d_to - d_from).days + 1
    L = config.WATER_L_PER_KWP
    baseline_each = days // config.FIXED_SCHEDULE_DAYS
    tot = dict(actual=0, baseline=0, water_actual=0.0, water_baseline=0.0, delayed=0, water_delay=0.0)
    for pid, name, cap in panels:
        a = len(events.get(pid, []))
        tot["actual"] += a
        tot["baseline"] += baseline_each
        tot["water_actual"] += a * cap * L
        tot["water_baseline"] += baseline_each * cap * L
        ep = episodes(rain_dates_by_panel.get(pid, []))
        tot["delayed"] += ep
        tot["water_delay"] += ep * cap * L
    avoided = tot["baseline"] - tot["actual"]
    water_saved = tot["water_baseline"] - tot["water_actual"]
    rs_saved_cleaning = avoided * clean_cost_rs
    co2 = recovered_kwh * config.GRID_EF_KG_PER_KWH
    by_month = []
    for m0, m1, start in months(d_from, d_to):
        n = (m1 - start).days + 1
        ev = sum(1 for lst in events.values() for e in lst if start <= e <= m1)
        by_month.append(dict(month=m0.strftime("%b %Y"), baseline=round(n / config.FIXED_SCHEDULE_DAYS * len(panels), 1), actual=ev))
    return dict(
        period=dict(**{"from": str(d_from), "to": str(d_to)}, days=days),
        cleanings=dict(actual=tot["actual"], fixed_schedule_baseline=tot["baseline"], avoided=avoided),
        money=dict(cleaning_cost_avoided_rs=round(rs_saved_cleaning), wasted_washes_avoided_rs=round(tot["delayed"] * clean_cost_rs),
                   total_rs=round(rs_saved_cleaning + tot["delayed"] * clean_cost_rs)),
        water=dict(saved_l=round(water_saved), postponed_by_rain_l=round(tot["water_delay"]), total_l=round(water_saved + tot["water_delay"]),
                   baseline_l=round(tot["water_baseline"]), actual_l=round(tot["water_actual"])),
        carbon=dict(energy_recovered_kwh=round(recovered_kwh), co2_saved_kg=round(co2, 1), trees_equivalent=round(co2 / config.KG_CO2_PER_TREE_YEAR, 1)),
        rain_delays=dict(episodes=tot["delayed"]),
        by_month=by_month,
        assumptions=dict(water_l_per_kwp_per_wash=L, grid_emission_kg_per_kwh=config.GRID_EF_KG_PER_KWH, baseline=f"fixed {config.FIXED_SCHEDULE_DAYS}-day schedule",
                         kg_co2_per_tree_per_year=config.KG_CO2_PER_TREE_YEAR,
                         note="Estimates. Assumes recommendations were followed; energy recovered is an estimate from recorded cleanings."),
    )
