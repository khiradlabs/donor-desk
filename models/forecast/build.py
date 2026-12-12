"""Demand module: forecast next month's pounds ordered, per agency and category.

Usage (from the repo root):
    uv run models/forecast/build.py [--data data/synthetic] [--out artifacts] [--label synthetic]

What it does
1. Reads orders.csv and agencies.csv and sums pounds per agency, category and month.
2. Builds lag features. The model predicts a ratio to the recent three-month level,
   so it can follow growth that a tree model cannot extrapolate.
3. Picks one blend weight (model against growth-adjusted "same month last year") on
   an inner split that ends before the held-out months. Then it scores the last
   6 months once, next to "same month last year" and "last month".
4. Refits on all months and forecasts the month after the last month in the data.
5. Writes artifacts/forecast.json and artifacts/forecast_report.html.

No network, no outside files. The report is one self-contained HTML page.
"""
import argparse
import html
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

ROOT = Path(__file__).resolve().parents[2]
HOLDOUT = 6          # months held out for the final score
INNER = 6            # months before the holdout, used only to pick the blend weight
SURGE_RATIO = 1.35   # a month this far above its neighbours is treated as a one-off
FEATURES = ["r_lag1", "r_lag2", "r_lag3", "r_lag12", "r_seasonal", "growth", "log_scale",
            "month_of_year", "cat_code", "type_code", "households", "cold_storage"]


# ---------------------------------------------------------------- data

def load(data):
    orders = pd.read_csv(data / "orders.csv", parse_dates=["order_date"])
    agencies = pd.read_csv(data / "agencies.csv")
    orders["month"] = orders.order_date.dt.to_period("M")
    wide = orders.groupby(["agency_id", "category", "month"]).pounds.sum().unstack("month")
    months = pd.period_range(wide.columns.min(), wide.columns.max(), freq="M")
    wide = wide.reindex(columns=months)
    # Months before a series' first order mean "not ordering yet": keep them empty.
    # Empty months after the first order mean "ordered nothing": count them as zero.
    started = wide.notna().cumsum(axis=1) > 0
    wide = wide.where(~started, wide.fillna(0.0))
    return wide, agencies


def find_surges(totals):
    """Months where the total is far above the median of the 3 months on each side."""
    v = totals.to_numpy()
    out = []
    for i in range(len(v)):
        near = np.r_[v[max(0, i - 3):i], v[i + 1:i + 4]]
        if len(near) >= 3 and v[i] > SURGE_RATIO * np.median(near):
            out.append(i)
    return out


def nanmean_min(a, min_count):
    """Row mean that ignores gaps, empty when fewer than min_count values exist."""
    cnt = (~np.isnan(a)).sum(axis=1)
    s = np.nansum(a, axis=1)
    return np.where(cnt >= min_count, s / np.maximum(cnt, 1), np.nan)


def col(M, i):
    if 0 <= i < M.shape[1]:
        return M[:, i]
    return np.full(M.shape[0], np.nan)


def frame_for(i, W, Wf, Af, a_idx, meta, months):
    """Feature rows for target month index i (i == number of months means next month).

    W  = pounds per series and month.
    Wf = W with one-off surge months blanked, used for features only.
    Af = agency totals built from Wf.
    """
    lag = {k: col(Wf, i - k) for k in (1, 2, 3, 12)}
    scale = nanmean_min(np.c_[lag[1], lag[2], lag[3]], 1)
    recent = nanmean_min(np.c_[col(Af, i - 1), col(Af, i - 2), col(Af, i - 3)], 2)
    year_ago = nanmean_min(np.c_[col(Af, i - 13), col(Af, i - 14), col(Af, i - 15)], 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        growth = np.clip(np.where(year_ago > 0, recent / year_ago, np.nan), 0.5, 2.0)[a_idx]
        seasonal = lag[12] * growth          # same month last year, moved by agency growth
        f = pd.DataFrame({
            "row": np.arange(W.shape[0]),
            "t": i,
            "lag_1": col(W, i - 1),          # raw values, for the plain baselines
            "lag_12": col(W, i - 12),
            "scale": scale,
            "seasonal": seasonal,
            "r_lag1": lag[1] / scale, "r_lag2": lag[2] / scale, "r_lag3": lag[3] / scale,
            "r_lag12": lag[12] / scale, "r_seasonal": seasonal / scale,
            "growth": growth,
            "log_scale": np.log1p(scale),
        })
    month = months[i] if i < len(months) else months[-1] + 1
    f["month_of_year"] = month.month
    for c in ("cat_code", "type_code", "households", "cold_storage"):
        f[c] = meta[c].to_numpy()
    f["pounds"] = col(W, i)
    return f.replace([np.inf, -np.inf], np.nan)


def fit(train):
    ok = train.pounds.notna() & (train.scale > 0)
    tr = train[ok]
    model = HistGradientBoostingRegressor(max_depth=4, learning_rate=0.05, max_iter=300,
                                          min_samples_leaf=30, l2_regularization=1.0, random_state=0)
    model.fit(tr[FEATURES], (tr.pounds / tr.scale).clip(0, 5), sample_weight=tr.scale)
    return model


def predict(model, f, weight):
    """Returns (model only, growth-adjusted seasonal, blend). Every row gets a number."""
    scale = f.scale.fillna(0).to_numpy()
    m = np.clip(model.predict(f[FEATURES]), 0, 5) * scale
    s = f.seasonal.to_numpy()
    s = np.where(np.isnan(s), m, s)
    return m, s, weight * m + (1 - weight) * s


def wape(actual, pred):
    return float(np.abs(actual - pred).sum() / actual.sum())


# ---------------------------------------------------------------- report

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f5f6f4;color:#1c2421;font:17px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:0 28px 56px}
.flag{background:#8a5a00;color:#fff;text-align:center;font-weight:700;letter-spacing:.06em;padding:9px 12px;font-size:15px}
h1{font-size:30px;margin:30px 0 2px;letter-spacing:-.01em}
.sub{color:#5a6661;margin:0 0 22px}
h2{font-size:21px;margin:0 0 4px}
.note{color:#5a6661;font-size:15px;margin:0 0 14px}
.card{background:#fff;border:1px solid #dfe3df;border-radius:12px;padding:24px 26px;margin:0 0 22px}
.hero{display:flex;flex-wrap:wrap;gap:28px;align-items:flex-end}
.big{font-size:76px;font-weight:750;line-height:1;letter-spacing:-.03em;color:#0f5c46}
.big small{font-size:24px;font-weight:600;color:#1c2421;letter-spacing:0;margin-left:8px}
.lab{font-size:14px;text-transform:uppercase;letter-spacing:.08em;color:#5a6661;font-weight:650;margin-bottom:8px}
.chips{display:flex;gap:14px;flex-wrap:wrap}
.chip{border:1px solid #dfe3df;border-radius:10px;padding:10px 16px;min-width:170px}
.chip b{display:block;font-size:28px;line-height:1.15}
.chip span{font-size:14px;color:#5a6661}
.up{color:#0f5c46}.down{color:#a23b2a}
table{border-collapse:collapse;width:100%}
th{font-size:13.5px;text-transform:uppercase;letter-spacing:.06em;color:#5a6661;text-align:right;padding:8px 10px;border-bottom:2px solid #dfe3df;font-weight:650}
td{padding:9px 10px;border-bottom:1px solid #edf0ed;text-align:right;font-variant-numeric:tabular-nums}
th:first-child,td:first-child{text-align:left}
td.strong{font-weight:700}
td.nw{white-space:nowrap}
@media(max-width:900px){.bar{display:none}}
td.bar{width:190px;padding-right:0}
tr:last-child td{border-bottom:0}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:22px}
@media(max-width:860px){.grid{grid-template-columns:1fr}.big{font-size:58px}}
.verdict{font-size:19px;font-weight:650;margin:0 0 14px}
.foot{color:#5a6661;font-size:14px;margin-top:6px}
svg{display:block;width:100%;height:auto}
svg text{font-family:inherit}
"""


def n0(x):
    return f"{x:,.0f}"


def pct(x):
    return f"{x:+.1f}%"


def cls(x):
    return "up" if x >= 0 else "down"


def history_chart(hist, surge_months, fc_label, fc, low, high):
    Wd, Ht, L, R, T, B = 1020, 400, 74, 96, 26, 46
    vals = [p for _, p in hist]
    n = len(hist) + 1
    top = max(max(vals), high) * 1.06
    step = 250_000 if top > 1_000_000 else 100_000 if top > 400_000 else 25_000
    ticks = np.arange(0, top + 1, step)

    def x(i):
        return L + (Wd - L - R) * i / (n - 1)

    def y(v):
        return T + (Ht - T - B) * (1 - v / top)

    s = [f'<svg viewBox="0 0 {Wd} {Ht}" role="img" aria-label="Monthly pounds ordered, with the forecast">']
    for t in ticks:
        s.append(f'<line x1="{L}" x2="{Wd - R}" y1="{y(t):.1f}" y2="{y(t):.1f}" stroke="#e6e9e6"/>')
        lab = f"{t / 1e6:.2f}M".replace(".00M", "M") if step >= 250_000 else f"{t / 1e3:.0f}k"
        s.append(f'<text x="{L - 10}" y="{y(t) + 5:.1f}" text-anchor="end" font-size="14" fill="#5a6661">{lab}</text>')
    for i, (m, _) in enumerate(hist):
        if m.endswith("-12") or m.endswith("-06"):
            s.append(f'<text x="{x(i):.1f}" y="{Ht - 16}" text-anchor="middle" font-size="14" fill="#5a6661">'
                     f'{pd.Period(m).strftime("%b %Y")}</text>')
            s.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{Ht - B}" y2="{Ht - B + 6}" stroke="#9aa5a0"/>')
    pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(vals))
    area = f"{x(0):.1f},{y(0):.1f} {pts} {x(len(vals) - 1):.1f},{y(0):.1f}"
    s.append(f'<polygon points="{area}" fill="#0f5c46" opacity=".07"/>')
    s.append(f'<polyline points="{pts}" fill="none" stroke="#0f5c46" stroke-width="3" stroke-linejoin="round"/>')
    for i, (m, v) in enumerate(hist):
        if m in surge_months:
            s.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="6" fill="#fff" stroke="#8a5a00" stroke-width="2.5"/>')
            s.append(f'<text x="{x(i) + 12:.1f}" y="{y(v) + 2:.1f}" font-size="14" fill="#8a5a00">'
                     f'one-off surge, {pd.Period(m).strftime("%b %Y")} (left out of training)</text>')
    xf, xl = x(n - 1), x(n - 2)
    s.append(f'<line x1="{xl:.1f}" y1="{y(vals[-1]):.1f}" x2="{xf:.1f}" y2="{y(fc):.1f}" stroke="#d2691e" '
             f'stroke-width="3" stroke-dasharray="7 6"/>')
    s.append(f'<line x1="{xf:.1f}" x2="{xf:.1f}" y1="{y(high):.1f}" y2="{y(low):.1f}" stroke="#d2691e" stroke-width="3"/>')
    for v in (low, high):
        s.append(f'<line x1="{xf - 9:.1f}" x2="{xf + 9:.1f}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#d2691e" stroke-width="3"/>')
    s.append(f'<circle cx="{xf:.1f}" cy="{y(fc):.1f}" r="7.5" fill="#d2691e" stroke="#fff" stroke-width="2"/>')
    s.append(f'<text x="{xf + 14:.1f}" y="{y(fc) + 5:.1f}" font-size="15" font-weight="700" fill="#d2691e">{fc / 1e6:.2f}M</text>')
    s.append(f'<text x="{xf + 14:.1f}" y="{min(y(high), y(fc) - 18) + 5:.1f}" font-size="13" fill="#5a6661">{high / 1e6:.2f}M</text>')
    s.append(f'<text x="{xf + 14:.1f}" y="{max(y(low), y(fc) + 18) + 5:.1f}" font-size="13" fill="#5a6661">{low / 1e6:.2f}M</text>')
    s.append(f'<text x="{xf:.1f}" y="{Ht - 16}" text-anchor="middle" font-size="14" font-weight="700" fill="#d2691e">{fc_label}</text>')
    s.append("</svg>")
    return "".join(s)


def range_bar(low, mid, high, last, top):
    Wd, Ht = 180, 26

    def x(v):
        return 4 + (Wd - 8) * v / top

    return (f'<svg viewBox="0 0 {Wd} {Ht}" style="width:{Wd}px" aria-hidden="true">'
            f'<line x1="4" x2="{Wd - 4}" y1="13" y2="13" stroke="#e6e9e6" stroke-width="2"/>'
            f'<rect x="{x(low):.1f}" y="8" width="{max(x(high) - x(low), 2):.1f}" height="10" rx="5" fill="#d2691e" opacity=".3"/>'
            f'<line x1="{x(last):.1f}" x2="{x(last):.1f}" y1="4" y2="22" stroke="#0f5c46" stroke-width="2.5"/>'
            f'<circle cx="{x(mid):.1f}" cy="13" r="5.5" fill="#d2691e"/></svg>')


def error_chart(rows):
    Wd, row_h, L = 960, 50, 300
    top = max(v for _, v, _ in rows) * 1.18
    s = [f'<svg viewBox="0 0 {Wd} {row_h * len(rows) + 6}" role="img" aria-label="Held-out error by method">']
    for i, (name, v, ours) in enumerate(rows):
        yy = i * row_h + 8
        w = (Wd - L - 90) * v / top
        s.append(f'<text x="{L - 14}" y="{yy + 22}" text-anchor="end" font-size="16" '
                 f'font-weight="{700 if ours else 500}" fill="#1c2421">{html.escape(name)}</text>')
        s.append(f'<rect x="{L}" y="{yy}" width="{w:.1f}" height="32" rx="5" fill="{"#0f5c46" if ours else "#b8c1bc"}"/>')
        s.append(f'<text x="{L + w + 10:.1f}" y="{yy + 22}" font-size="17" font-weight="700" '
                 f'fill="{"#0f5c46" if ours else "#4a5651"}">{v:.1%}</text>')
    s.append("</svg>")
    return "".join(s)


def write_report(path, out, ctx):
    t, m = out["totals"], out["model"]
    fc_p = pd.Period(out["forecast_month"])
    fc_name, last_name = fc_p.strftime("%B %Y"), (fc_p - 1).strftime("%B %Y")
    ly_name = (fc_p - 12).strftime("%B %Y")
    hist = [(h["month"], h["pounds"]) for h in out["history"]][-36:]
    cat_top = max(max(c["high"], c["last_month"]) for c in out["by_category"]) * 1.03
    cat_rows = "".join(
        f'<tr><td>{html.escape(c["category"].capitalize())}</td><td class="strong">{n0(c["pounds"])}</td>'
        f'<td class="nw">{n0(c["low"])} to {n0(c["high"])}</td><td>{n0(c["last_month"])}</td>'
        f'<td class="{cls(c["pounds"] - c["last_month"])}">{pct(100 * (c["pounds"] / c["last_month"] - 1))}</td>'
        f'<td class="bar">{range_bar(c["low"], c["pounds"], c["high"], c["last_month"], cat_top)}</td></tr>'
        for c in out["by_category"])
    movers = sorted(out["by_agency"], key=lambda a: -abs(a["pounds"] - a["last_month"]))[:10]
    ag_rows = "".join(
        f'<tr><td>{html.escape(a["name"])}</td><td>{n0(a["last_month"])}</td><td class="strong">{n0(a["pounds"])}</td>'
        f'<td class="{cls(a["pounds"] - a["last_month"])} strong">{a["pounds"] - a["last_month"]:+,.0f}</td>'
        f'<td class="{cls(a["change_pct"])}">{pct(a["change_pct"])}</td></tr>' for a in movers)
    err_rows = [("This forecast", m["error_wape"], True),
                ("Same month last year", m["baseline_same_month_last_year_wape"], False),
                ("Last month", m["baseline_last_month_wape"], False)]
    best_base = min(m["baseline_same_month_last_year_wape"], m["baseline_last_month_wape"])
    best_name = "same month last year" if best_base == m["baseline_same_month_last_year_wape"] else "last month"
    if m["error_wape"] < best_base:
        verdict = (f'The forecast beat both simple rules on the {HOLDOUT} held-out months. Its error was '
                   f'{m["error_wape"]:.1%}. The best simple rule, "{best_name}", was {best_base:.1%}.')
    else:
        verdict = (f'The forecast did not beat the best simple rule on the {HOLDOUT} held-out months. Its error was '
                   f'{m["error_wape"]:.1%}. The rule "{best_name}" was {best_base:.1%}. Use the simple rule until this improves.')
    label = html.escape(out["data_label"].upper())
    surge_note = ""
    if ctx["surge_months"]:
        names = ", ".join(pd.Period(s).strftime("%B %Y") for s in ctx["surge_months"])
        surge_note = f" {names} was a one-off surge in every category. It was left out of training."
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Demand forecast, {fc_name}</title><style>{CSS}</style></head><body>
<div class="flag">{label} DATA. Not real food bank records. Do not quote these numbers as real results.</div>
<div class="wrap">
<h1>How many pounds will pantries order next month?</h1>
<p class="sub">Demand forecast for {fc_name}. {ctx["n_agencies"]} partner agencies, {len(out["by_category"])} food categories, {len(hist)} months of order history.</p>

<div class="card"><div class="hero">
  <div><div class="lab">Forecast for {fc_name}</div>
    <div class="big">{n0(t["pounds"])}<small>pounds</small></div>
    <div class="foot">Likely range {n0(t["low"])} to {n0(t["high"])} pounds</div></div>
  <div class="chips">
    <div class="chip"><b class="{cls(t["change_vs_last_month_pct"])}">{pct(t["change_vs_last_month_pct"])}</b><span>against {last_name}</span></div>
    <div class="chip"><b class="{cls(t["change_vs_same_month_last_year_pct"])}">{pct(t["change_vs_same_month_last_year_pct"])}</b><span>against {ly_name}</span></div>
  </div>
</div></div>

<div class="card"><h2>{len(hist)} months of orders, plus the forecast</h2>
<p class="note">Total pounds ordered per month by all agencies. The orange point is the forecast. The bar on it is the likely range.{surge_note}</p>
{history_chart(hist, set(ctx["surge_months"]), fc_p.strftime("%b %Y"), t["pounds"], t["low"], t["high"])}</div>

<div class="card"><h2>By food category</h2>
<p class="note">Orange dot: forecast. Orange band: likely range. Green line: {last_name}.</p>
<table><tr><th>Category</th><th>Forecast (lb)</th><th>Likely range</th><th>{last_name}</th><th>Change</th><th class="bar"></th></tr>{cat_rows}</table></div>

<div class="card"><h2>Ten agencies with the biggest change</h2>
<p class="note">Ranked by change in pounds against {last_name}, up or down. All {ctx["n_agencies"]} agencies are in forecast.json.</p>
<table><tr><th>Agency</th><th>{last_name}</th><th>Forecast (lb)</th><th>Change (lb)</th><th>Change</th></tr>{ag_rows}</table></div>

<div class="card"><h2>Honest check: how wrong was it on months it never saw?</h2>
<p class="verdict">{verdict}</p>
{error_chart(err_rows)}
<p class="foot">Error is total pounds missed divided by total pounds ordered (WAPE), per agency and category, one month ahead. Held-out months: {ctx["holdout_span"]}. All three methods were scored on the same {ctx["test_rows"]:,} rows. {ctx["blend_note"]} These are results on {html.escape(out["data_label"])} data. Results on real food bank data are not yet known.</p>
<p class="foot">How the ranges are made: on the held-out months we compared actual orders with the forecast. The category range covers the middle 80 percent of those {ctx["n_cat_ratios"]} misses. The total range covers the largest miss in either direction over the {HOLDOUT} held-out months. It is a guide from past misses, not a guarantee.</p>
</div>
<p class="foot">Built {html.escape(out["generated_at"])} by models/forecast/build.py. Model: {html.escape(m["name"])}. This page is one file with no outside links.</p>
</div></body></html>"""
    path.write_text(page, encoding="utf-8")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default=str(ROOT / "data" / "synthetic"), help="folder with orders.csv and agencies.csv")
    ap.add_argument("--out", default=str(ROOT / "artifacts"))
    ap.add_argument("--label", default="synthetic", help="data label shown in the JSON and on the report")
    args = ap.parse_args()
    data, out_dir = Path(args.data), Path(args.out)

    wide, agencies = load(data)
    months = list(wide.columns)
    n = len(months)
    if n < 12 + HOLDOUT + INNER + 1:
        raise SystemExit(f"Need at least {12 + HOLDOUT + INNER + 1} months of orders, found {n}.")
    W = wide.to_numpy(dtype=float)
    totals = pd.Series(np.nansum(W, axis=0), index=months)
    surges = find_surges(totals)
    Wf = W.copy()
    Wf[:, surges] = np.nan

    idx = wide.index.to_frame(index=False)
    ag_ids = sorted(idx.agency_id.unique())
    a_idx = idx.agency_id.map({a: k for k, a in enumerate(ag_ids)}).to_numpy()
    Af = np.vstack([nanmean_min(Wf[a_idx == k].T, 1) * (~np.isnan(Wf[a_idx == k])).sum(axis=0)
                    for k in range(len(ag_ids))])
    ag = agencies.set_index("agency_id").reindex(idx.agency_id)
    meta = pd.DataFrame({
        "cat_code": idx.category.astype("category").cat.codes.to_numpy(),
        "type_code": ag.agency_type.astype("category").cat.codes.to_numpy(),
        "households": ag.households_served.to_numpy(dtype=float),
        "cold_storage": ag.has_cold_storage.astype(str).str.lower().eq("true").astype(float).to_numpy(),
    })

    frames = {i: frame_for(i, W, Wf, Af, a_idx, meta, months) for i in range(1, n + 1)}
    test_idx = list(range(n - HOLDOUT, n))
    inner_idx = list(range(n - HOLDOUT - INNER, n - HOLDOUT))

    def stack(ix):
        return pd.concat([frames[i] for i in ix if i not in surges], ignore_index=True)

    def scorable(f):
        return f[f.pounds.notna() & f.lag_1.notna() & f.lag_12.notna()]

    # Step 1: pick the blend weight on months before the holdout. The holdout is not touched.
    inner_model = fit(stack(range(1, inner_idx[0])))
    val = scorable(stack(inner_idx))
    vm, vs, _ = predict(inner_model, val, 1.0)
    grid = np.round(np.arange(0, 1.01, 0.1), 1)
    val_err = [wape(val.pounds.to_numpy(), w * vm + (1 - w) * vs) for w in grid]
    weight = float(grid[int(np.argmin(val_err))])

    # Step 2: score the held-out months once, with the weight frozen.
    hold_model = fit(stack(range(1, test_idx[0])))
    te_all = stack(test_idx)
    te_all = te_all[te_all.pounds.notna()].reset_index(drop=True)
    pm, ps, pb = predict(hold_model, te_all, weight)
    te_all["pred"] = pb
    mask = (te_all.lag_1.notna() & te_all.lag_12.notna()).to_numpy()
    te = te_all[mask]
    y = te.pounds.to_numpy()
    err = {"blend": wape(y, pb[mask]), "model": wape(y, pm[mask]), "seasonal_growth": wape(y, ps[mask]),
           "ly": wape(y, te.lag_12.to_numpy()), "lm": wape(y, te.lag_1.to_numpy())}

    span = lambda ix: f"{months[ix[0]].strftime('%b %Y')} to {months[ix[-1]].strftime('%b %Y')}"
    print(f"ORDER FORECAST ({args.label} data, one month ahead, last {HOLDOUT} months held out)")
    print(f"  months: {months[0]} to {months[-1]}   series: {W.shape[0]:,}   agencies: {len(ag_ids)}")
    if surges:
        print(f"  one-off surge months left out of training: {', '.join(str(months[i]) for i in surges)}")
    print(f"  blend weight chosen on {span(inner_idx)} (not the holdout): {weight:.1f} model, {1 - weight:.1f} growth-adjusted last year")
    print(f"  held-out months: {span(test_idx)}   rows scored (same rows for every method): {len(te):,}")
    print(f"  forecast                         error (WAPE) {err['blend']:.1%}")
    print(f"  same month last year             error (WAPE) {err['ly']:.1%}")
    print(f"  last month                       error (WAPE) {err['lm']:.1%}")
    print(f"    parts: model alone {err['model']:.1%}, growth-adjusted last year alone {err['seasonal_growth']:.1%}")
    best = min(err["ly"], err["lm"])
    if err["blend"] < best:
        print(f"  RESULT: the forecast beats both simple rules ({err['blend']:.1%} against {best:.1%}).")
    else:
        print(f"  RESULT: the forecast does NOT beat the best simple rule ({err['blend']:.1%} against {best:.1%}).")

    # Step 3: ranges from held-out misses (actual divided by forecast).
    te_all["category"] = idx.category.to_numpy()[te_all.row]
    cm = te_all.groupby(["category", "t"])[["pounds", "pred"]].sum()
    cat_ratio = (cm.pounds / cm.pred).to_numpy()
    q_lo, q_hi = np.quantile(cat_ratio, [0.10, 0.90])
    tm = te_all.groupby("t")[["pounds", "pred"]].sum()
    tot_ratio = (tm.pounds / tm.pred).to_numpy()
    t_lo, t_hi = min(tot_ratio.min(), 1.0), max(tot_ratio.max(), 1.0)
    print(f"  held-out total, actual over forecast, by month: {', '.join(f'{r:.3f}' for r in tot_ratio)}")

    # Step 4: refit on every month and forecast the next one.
    final_model = fit(stack(range(1, n)))
    nxt = frames[n]
    _, _, fc = predict(final_model, nxt, weight)
    fc = np.rint(np.clip(np.nan_to_num(fc), 0, None)).astype(int)
    fc_month = months[-1] + 1
    last = np.nan_to_num(W[:, -1])
    year_ago = np.nan_to_num(W[:, n - 12])
    s = idx.assign(pounds=fc, last_month=last)

    by_cat = s.groupby("category")[["pounds", "last_month"]].sum().sort_values("pounds", ascending=False)
    by_ag = s.groupby("agency_id")[["pounds", "last_month"]].sum()
    names = agencies.set_index("agency_id").name
    total = int(fc.sum())
    out = {
        "generated_at": datetime.now(timezone(timedelta(hours=-6))).isoformat(timespec="seconds"),
        "data_label": args.label,
        "forecast_month": str(fc_month),
        "model": {
            "name": "order-forecast-v1",
            "error_wape": round(err["blend"], 3),
            "baseline_same_month_last_year_wape": round(err["ly"], 3),
            "baseline_last_month_wape": round(err["lm"], 3),
            "beats_baselines": bool(err["blend"] < best),
            "holdout_months": [str(months[i]) for i in test_idx],
            "blend_weight_model": weight,
        },
        "totals": {
            "pounds": total,
            "low": int(round(total * t_lo)),
            "high": int(round(total * t_hi)),
            "change_vs_last_month_pct": round(100 * (total / last.sum() - 1), 1),
            "change_vs_same_month_last_year_pct": round(100 * (total / year_ago.sum() - 1), 1),
        },
        "by_category": [
            {"category": c, "pounds": int(r.pounds), "low": int(round(r.pounds * q_lo)),
             "high": int(round(r.pounds * q_hi)), "last_month": int(r.last_month)}
            for c, r in by_cat.iterrows()],
        "by_agency": sorted(
            [{"agency_id": a, "name": str(names.get(a, a)), "pounds": int(r.pounds), "last_month": int(r.last_month),
              "change_pct": round(100 * (r.pounds / r.last_month - 1), 1) if r.last_month > 0 else 0.0}
             for a, r in by_ag.iterrows()], key=lambda d: -d["pounds"]),
        "history": [{"month": str(m), "pounds": int(v)} for m, v in totals.items()],
    }
    assert sum(c["pounds"] for c in out["by_category"]) == total == sum(a["pounds"] for a in out["by_agency"])

    if weight >= 1.0:
        blend_note = (f"A blend with growth-adjusted last year was tested on earlier months ({span(inner_idx)}). "
                      "It did not help, so the model is used alone.")
    else:
        blend_note = (f"The forecast blends the model ({weight:.0%}) with growth-adjusted last year. "
                      f"The weight was chosen on earlier months ({span(inner_idx)}), then frozen.")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "forecast.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    ctx = {"n_agencies": len(ag_ids), "surge_months": [str(months[i]) for i in surges], "test_rows": len(te),
           "blend_note": blend_note, "holdout_span": span(test_idx), "inner_span": span(inner_idx), "n_cat_ratios": len(cat_ratio)}
    write_report(out_dir / "forecast_report.html", out, ctx)

    t = out["totals"]
    print(f"FORECAST {fc_month}: {total:,} pounds (likely range {t['low']:,} to {t['high']:,})")
    print(f"  against last month {t['change_vs_last_month_pct']:+.1f}%   against same month last year {t['change_vs_same_month_last_year_pct']:+.1f}%")
    for c in out["by_category"]:
        print(f"  {c['category']:<18}{c['pounds']:>9,}   range {c['low']:,} to {c['high']:,}")
    print(f"Wrote {out_dir / 'forecast.json'} and {out_dir / 'forecast_report.html'}")


if __name__ == "__main__":
    main()
