"""Donor module: who is worth a call this week?

Usage (from the repo root):
    uv run models/donor/build.py [--data data/synthetic] [--label synthetic]

Writes:
    artifacts/donor_scores.json   shape of contracts/donor_scores.sample.json
    artifacts/call_list.csv       winnable donors, sorted by value at risk
    artifacts/donor_report.html   one self-contained page

How the time split works (no donor's future is ever seen by the model that ranks them):
    Time machine model  features as of 2024-11-30, label = gave in the next 12 months.
                        It then scores donors as of 2025-11-30 and is checked against
                        the 12 months it never saw (2025-12-01 to 2026-11-30).
    Final model         the same recipe, trained on the 2024-11-30 and 2025-11-30
                        snapshots, scoring every donor as of 2026-11-30.
"""
import argparse
import csv
import html
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "artifacts"
SAMPLE = ROOT / "contracts" / "donor_scores.sample.json"

AS_OF = pd.Timestamp("2026-11-30")
BACKTEST_CUTOFF = pd.Timestamp("2025-11-30")
EARLY_CUTOFF = pd.Timestamp("2024-11-30")
YEAR = pd.Timedelta(days=365)
SAFE_MIN, WINNABLE_MIN = 0.75, 0.15
PICKS = 100
SEED = 42

FEATURES = [
    "recency_days", "tenure_days", "gifts_per_year", "gifts_last_12m", "amount_last_12m",
    "gifts_prev_12m", "avg_amount", "last_amount", "max_amount", "gave_last_december",
    "is_recurring", "email_opt_in", "is_individual", "channel_online",
]


# ---------------------------------------------------------------- features

def last_december_year(cutoff):
    return cutoff.year if cutoff.month == 12 and cutoff.day == 31 else cutoff.year - 1


def build_features(donors, gifts, cutoff):
    """One row per donor with at least one gift on or before the cutoff."""
    past = gifts[gifts.gift_date <= cutoff]
    g = past.groupby("donor_id")
    last12 = past[past.gift_date > cutoff - YEAR]
    prev12 = past[(past.gift_date > cutoff - 2 * YEAR) & (past.gift_date <= cutoff - YEAR)]
    dec = past[past.gift_date.dt.month == 12]
    f = pd.DataFrame({
        "last_gift_date": g.gift_date.max(),
        "first_gift_date": g.gift_date.min(),
        "gift_count": g.size(),
        "total_amount": g.amount.sum(),
        "avg_amount": g.amount.mean(),
        "last_amount": g.amount.last(),
        "max_amount": g.amount.max(),
    })
    f["gifts_last_12m"] = last12.groupby("donor_id").size()
    f["amount_last_12m"] = last12.groupby("donor_id").amount.sum()
    f["gifts_prev_12m"] = prev12.groupby("donor_id").size()
    f["december_years"] = dec.groupby("donor_id").gift_date.agg(lambda s: tuple(sorted(set(s.dt.year))))
    for c in ("gifts_last_12m", "amount_last_12m", "gifts_prev_12m"):
        f[c] = f[c].fillna(0)
    f["december_years"] = f.december_years.apply(lambda v: v if isinstance(v, tuple) else ())
    f["recency_days"] = (cutoff - f.last_gift_date).dt.days
    f["tenure_days"] = (cutoff - f.first_gift_date).dt.days
    f["tenure_years"] = np.maximum(f.tenure_days / 365.0, 1.0)
    f["gifts_per_year"] = f.gift_count / f.tenure_years
    ldy = last_december_year(cutoff)
    f["gave_last_december"] = f.december_years.apply(lambda v: int(ldy in v))
    d = donors.set_index("donor_id").reindex(f.index)
    f["is_recurring"] = d.is_recurring.astype(bool).astype(int)
    f["email_opt_in"] = d.email_opt_in.astype(bool).astype(int)
    f["is_individual"] = (d.donor_type == "individual").astype(int)
    f["channel_online"] = (d.acquisition_channel == "online").astype(int)
    return f


def gave_after(index, gifts, cutoff):
    window = gifts[(gifts.gift_date > cutoff) & (gifts.gift_date <= cutoff + YEAR)]
    return index.isin(window.donor_id.unique()).astype(int)


def new_model():
    return HistGradientBoostingClassifier(max_depth=4, learning_rate=0.06, max_iter=200, random_state=0)


def top_tenth_lift(y, score):
    k = max(1, len(y) // 10)
    top = np.argsort(-score, kind="stable")[:k]
    return float(y[top].mean() / y.mean())


# ---------------------------------------------------------------- reasons

def months(days):
    return max(1, int(round(days / 30.44)))


def reason_candidates(r, as_of, large_gift):
    """Plain-language reason per feature group, or None when the feature says nothing notable."""
    ldy = last_december_year(as_of)
    decs = set(r.december_years)
    out = {}
    out["recency"] = (f"Last gift {int(r.recency_days)} days ago" if r.recency_days <= 75
                      else f"No gift in {months(r.recency_days)} months")
    n12 = int(r.gifts_last_12m)
    if n12 >= 2:
        out["frequency"] = f"Gave {n12} times in the last 12 months"
    elif n12 == 0 and r.gifts_prev_12m >= 1:
        n = int(r.gifts_prev_12m)
        out["frequency"] = f"Gave {n} time{'s' if n > 1 else ''} the year before, none since"
    elif r.gift_count == 1:
        out["frequency"] = "Only one gift on record"
    else:
        out["frequency"] = f"{int(r.gift_count)} gifts since {r.first_gift_date.year}"
    if {ldy, ldy - 1, ldy - 2} <= decs:
        out["december"] = "Gives every December"
    elif {ldy, ldy - 1} <= decs:
        out["december"] = "Gave the last two Decembers"
    elif ldy in decs:
        out["december"] = "Gave last December"
    elif decs:
        out["december"] = f"Gave in December {max(decs)}, not last December"
    if r.is_recurring:
        out["recurring"] = "Signed up as a monthly donor"
    if r.avg_amount >= large_gift:
        out["amount"] = f"Large average gift (${r.avg_amount:,.0f})"
    return out


FEATURE_GROUP = {
    "recency_days": "recency", "tenure_days": "frequency", "gifts_per_year": "frequency",
    "gifts_last_12m": "frequency", "amount_last_12m": "amount", "gifts_prev_12m": "frequency",
    "avg_amount": "amount", "last_amount": "amount", "max_amount": "amount",
    "gave_last_december": "december", "is_recurring": "recurring",
}


def suggest(r):
    org = r.donor_type != "individual"
    if r.segment == "winnable":
        action = "personal year-end ask"
        if org or r.expected_yearly_gift_usd >= 250:
            channel = "phone"
        elif r.email_opt_in:
            channel = "email"
        else:
            channel = "mail"
    elif r.segment == "safe":
        action = "thank-you call" if (org or r.expected_yearly_gift_usd >= 250) else "thank-you note"
        channel = "phone" if action == "thank-you call" else ("email" if r.email_opt_in else "mail")
    else:
        action = "keep on the newsletter list"
        channel = "email" if r.email_opt_in else "mail"
    return action, channel


# ---------------------------------------------------------------- pipeline

def run(data, label):
    donors = pd.read_csv(data / "donors.csv", dtype={"zip": str})
    gifts = pd.read_csv(data / "gifts.csv", parse_dates=["gift_date"]).sort_values(["gift_date", "gift_id"])

    # --- time machine: train on the 2024 snapshot, rank donors as of 2025-11-30
    x_early = build_features(donors, gifts, EARLY_CUTOFF)
    y_early = gave_after(x_early.index, gifts, EARLY_CUTOFF)
    x_bt = build_features(donors, gifts, BACKTEST_CUTOFF)
    y_bt = gave_after(x_bt.index, gifts, BACKTEST_CUTOFF)
    bt_model = new_model().fit(x_early[FEATURES], y_early)
    p_bt = bt_model.predict_proba(x_bt[FEATURES])[:, 1]
    rule_bt = -x_bt.recency_days.to_numpy(dtype=float)
    metrics = {
        "donors": int(len(x_bt)),
        "base_rate": float(y_bt.mean()),
        "model_auc": float(roc_auc_score(y_bt, p_bt)),
        "model_lift": top_tenth_lift(y_bt, p_bt),
        "rule_auc": float(roc_auc_score(y_bt, rule_bt)),
        "rule_lift": top_tenth_lift(y_bt, rule_bt),
    }
    top = np.argsort(-p_bt, kind="stable")[:PICKS]
    rng = np.random.default_rng(SEED)
    rand = rng.choice(len(x_bt), size=PICKS, replace=False)
    rule_top = np.argsort(-rule_bt, kind="stable")[:PICKS]
    backtest = {
        "trained_through": str(BACKTEST_CUTOFF.date()),
        "revealed_through": str((BACKTEST_CUTOFF + YEAR).date()),
        "picked": PICKS,
        "model_picks_who_gave": int(y_bt[top].sum()),
        "random_picks_who_gave": int(y_bt[rand].sum()),
    }
    recency_picks_who_gave = int(y_bt[rule_top].sum())

    # --- final model: both labelled snapshots, score as of 2026-11-30
    x_train = pd.concat([x_early[FEATURES], x_bt[FEATURES]])
    y_train = np.concatenate([y_early, y_bt])
    model = new_model().fit(x_train, y_train)
    s = build_features(donors, gifts, AS_OF)
    s["return_probability"] = model.predict_proba(s[FEATURES])[:, 1]
    imp = permutation_importance(model, x_train, y_train, n_repeats=3, random_state=0, scoring="roc_auc")
    ranked = [FEATURES[i] for i in np.argsort(-imp.importances_mean)]
    group_order = list(dict.fromkeys(FEATURE_GROUP[f] for f in ranked if f in FEATURE_GROUP))

    d = donors.set_index("donor_id").reindex(s.index)
    s["name"], s["donor_type"], s["zip"] = d.name, d.donor_type, d.zip
    s["segment"] = np.where(s.return_probability >= SAFE_MIN, "safe",
                            np.where(s.return_probability >= WINNABLE_MIN, "winnable", "long gone"))
    s["expected_yearly_gift_usd"] = s.total_amount / s.tenure_years
    s["value_at_risk_usd"] = (1 - s.return_probability) * s.expected_yearly_gift_usd
    s["on_call_list"] = s.segment == "winnable"
    large_gift = float(s.avg_amount.quantile(0.75))
    reasons, actions, channels = [], [], []
    for r in s.itertuples():
        cand = reason_candidates(r, AS_OF, large_gift)
        reasons.append([cand[g] for g in group_order if g in cand][:3])
        a, c = suggest(r)
        actions.append(a)
        channels.append(c)
    s["reasons"], s["suggested_action"], s["suggested_channel"] = reasons, actions, channels
    s = s.sort_values(["value_at_risk_usd", "return_probability"], ascending=[False, True])

    call = s[s.on_call_list]
    records = [{
        "donor_id": str(i),
        "name": str(r.name_),
        "donor_type": str(r.donor_type),
        "zip": str(r.zip),
        "return_probability": round(float(r.return_probability), 4),
        "segment": r.segment,
        "last_gift_date": str(r.last_gift_date.date()),
        "gift_count": int(r.gift_count),
        "total_given_usd": round(float(r.total_amount), 2),
        "reasons": list(r.reasons),
        "suggested_action": r.suggested_action,
        "suggested_channel": r.suggested_channel,
        "expected_yearly_gift_usd": round(float(r.expected_yearly_gift_usd), 2),
        "value_at_risk_usd": round(float(r.value_at_risk_usd), 2),
        "on_call_list": bool(r.on_call_list),
    } for i, r in zip(s.index, s.rename(columns={"name": "name_"}).itertuples(index=False))]

    funding = {"forecast_month": None, "pounds_needed": None, "source": "artifacts/forecast.json", "present": False}
    try:
        fc = json.loads((ARTIFACTS / "forecast.json").read_text())
        funding.update(forecast_month=str(fc["forecast_month"]),
                       pounds_needed=int(round(float(fc["totals"]["pounds"]))), present=True)
    except (OSError, ValueError, KeyError, TypeError):
        pass

    out = {
        "generated_at": datetime.now(timezone(timedelta(hours=-6))).isoformat(timespec="seconds"),
        "as_of_date": str(AS_OF.date()),
        "data_label": label,
        "model": {
            "name": "donor-return-v1",
            "horizon_months": 12,
            "validation": {
                "dataset": "KDD Cup 1998",
                "auc": None,  # the real-data AUC was not recorded; only the lift below is a checked figure
                "top_tenth_lift": 1.99,
                "features": "gift history only",
            },
        },
        "summary": {
            "donors_scored": int(len(s)),
            "winnable_donors": int(len(call)),
            "value_at_risk_usd": round(float(call.value_at_risk_usd.sum()), 2),
            "meals_at_risk": None,
        },
        "donors": records,
        "segment_rules": {"safe_min_probability": SAFE_MIN, "winnable_min_probability": WINNABLE_MIN},
        "funding_need": funding,
        "backtest": backtest,
    }
    extras = {
        "metrics": metrics,
        "recency_picks_who_gave": recency_picks_who_gave,
        "segments": {k: int((s.segment == k).sum()) for k in ("safe", "winnable", "long gone")},
        "mean_probability": float(s.return_probability.mean()),
        "reason_order": group_order,
    }
    return out, extras


# ---------------------------------------------------------------- shape check

def shape_errors(sample, got, path="$"):
    """Every key in the sample must exist in the output with a compatible type. null is allowed for numbers."""
    errs = []
    if isinstance(sample, dict):
        if not isinstance(got, dict):
            return [f"{path}: expected object"]
        for k, v in sample.items():
            if k.startswith("_"):
                continue
            if k not in got:
                errs.append(f"{path}.{k}: missing")
            else:
                errs += shape_errors(v, got[k], f"{path}.{k}")
    elif isinstance(sample, list):
        if not isinstance(got, list):
            return [f"{path}: expected list"]
        if sample:
            for i, item in enumerate(got):
                errs += shape_errors(sample[0], item, f"{path}[{i}]")
    elif isinstance(sample, bool):
        if not isinstance(got, bool):
            errs.append(f"{path}: expected true/false")
    elif isinstance(sample, (int, float)):
        if got is not None and (isinstance(got, bool) or not isinstance(got, (int, float))):
            errs.append(f"{path}: expected number or null")
    elif isinstance(sample, str):
        if got is not None and not isinstance(got, str):
            errs.append(f"{path}: expected text or null")
    return errs


# ---------------------------------------------------------------- outputs

def write_call_list(out, path):
    cols = ["rank", "donor_id", "name", "donor_type", "zip", "value_at_risk_usd", "return_probability",
            "expected_yearly_gift_usd", "last_gift_date", "gift_count", "total_given_usd",
            "suggested_action", "suggested_channel", "reasons"]
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        rank = 0
        for d in out["donors"]:
            if not d["on_call_list"]:
                continue
            rank += 1
            w.writerow([rank] + [("; ".join(d[c]) if c == "reasons" else d[c]) for c in cols[1:]])
    return rank


def esc(v):
    return html.escape(str(v), quote=True)


def dot_grid(gave, color):
    """10 x 10 grid, one dot per picked donor; filled = gave in the hidden 12 months."""
    dots = []
    for i in range(100):
        cx, cy = 13 + (i % 10) * 26, 13 + (i // 10) * 26
        if i < gave:
            dots.append(f'<circle cx="{cx}" cy="{cy}" r="9" fill="{color}"/>')
        else:
            dots.append(f'<circle cx="{cx}" cy="{cy}" r="8" fill="none" stroke="#b9c0c7" stroke-width="2"/>')
    return (f'<svg viewBox="0 0 260 260" width="260" height="260" role="img" '
            f'aria-label="{gave} of 100 dots filled">{"".join(dots)}</svg>')


def segment_chart(segments):
    total = sum(segments.values())
    spec = [("safe", "Safe", "likely to give again without a call", "#2f7d5b"),
            ("winnable", "Winnable", "could go either way: the call list", "#c2571a"),
            ("long gone", "Long gone", "unlikely to return this year", "#8a929b")]
    rows, y = [], 0
    width, x0 = 560, 0
    for key, title, note, color in spec:
        n = segments[key]
        w = max(4, round(width * n / total))
        rows.append(
            f'<text x="0" y="{y + 20}" class="seg-t">{title}</text>'
            f'<text x="118" y="{y + 20}" class="seg-n">{esc(note)}</text>'
            f'<rect x="{x0}" y="{y + 32}" width="{w}" height="30" rx="4" fill="{color}"/>'
            f'<text x="{x0 + w + 12}" y="{y + 54}" class="seg-v">{n:,}</text>'
            f'<text x="{x0 + w + 12 + 14 * len(f"{n:,}") + 8}" y="{y + 54}" class="seg-n">{n / total:.0%}</text>')
        y += 84
    return (f'<svg viewBox="0 0 760 {y - 12}" width="100%" role="img" aria-label="Donors per segment">'
            f'{"".join(rows)}</svg>')


def month_name(ym):
    try:
        return datetime.strptime(ym, "%Y-%m").strftime("%B %Y")
    except ValueError:
        return ym


def verdict_text(m):
    """Honest one-line comparison of the model against the recency-only rule."""
    lift_win, auc_win = m["model_lift"] > m["rule_lift"], m["model_auc"] > m["rule_auc"]
    if lift_win and auc_win:
        return "The model beat the recency-only rule on both measures."
    if not lift_win and not auc_win:
        return "The model did not beat the recency-only rule on either measure."
    if lift_win:
        return ("Mixed result: the model was better at the top of the list (top-tenth lift), "
                "the recency-only rule was slightly better across the whole list (AUC).")
    return ("Mixed result: the recency-only rule was better at the top of the list (top-tenth lift), "
            "the model was better across the whole list (AUC).")


def render_report(out, extras):
    sm, bt, m = out["summary"], out["backtest"], extras["metrics"]
    label = esc(out["data_label"]).upper()
    call = [d for d in out["donors"] if d["on_call_list"]][:25]
    rows = "".join(
        f'<tr><td class="num rank">{i}</td>'
        f'<td><div class="who">{esc(d["name"])}</div><div class="sub">ZIP {esc(d["zip"])} · '
        f'by {esc(d["suggested_channel"])}</div></td>'
        f'<td class="num strong">${d["value_at_risk_usd"]:,.0f}</td>'
        f'<td class="num">{d["return_probability"]:.0%}</td>'
        f'<td class="num">${d["expected_yearly_gift_usd"]:,.0f}</td>'
        f'<td class="why">{" · ".join(esc(r) for r in d["reasons"])}</td></tr>'
        for i, d in enumerate(call, 1))
    fn = out["funding_need"]
    if fn["present"]:
        need = (f'<p class="need">What the ask pays for: the demand forecast expects pantries to order '
                f'<b>{fn["pounds_needed"]:,} pounds</b> in {esc(month_name(fn["forecast_month"]))}.</p>')
    else:
        need = ""
    verdict = verdict_text(m)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Donor call list: Food Bank Foresight</title>
<style>
  :root {{ color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #f6f4ef; color: #1c2328;
         font: 17px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
  .banner {{ background: #fff3c4; border-bottom: 2px solid #e0b100; color: #4a3b00; text-align: center;
            padding: 10px 16px; font-weight: 700; letter-spacing: .04em;
            position: sticky; top: 0; z-index: 2; }}
  main {{ max-width: 1080px; margin: 0 auto; padding: 28px 28px 56px; }}
  h1 {{ font-size: 34px; line-height: 1.15; margin: 8px 0 6px; }}
  h2 {{ font-size: 23px; margin: 0 0 4px; }}
  .lede {{ font-size: 19px; color: #46505a; margin: 0 0 22px; max-width: 46em; }}
  .card {{ background: #fff; border: 1px solid #e2ddd2; border-radius: 12px; padding: 24px 26px; margin: 0 0 22px; }}
  .hint {{ color: #5a646e; margin: 0 0 16px; }}
  .tiles {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin: 0 0 22px; }}
  .tile {{ background: #fff; border: 1px solid #e2ddd2; border-radius: 12px; padding: 18px 22px; }}
  .tile .k {{ color: #5a646e; font-size: 15px; }}
  .tile .v {{ font-size: 38px; font-weight: 750; line-height: 1.15; font-variant-numeric: tabular-nums; }}
  .tile.accent .v {{ color: #c2571a; }}
  .seg-t {{ font: 700 18px -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; fill: #1c2328; }}
  .seg-n {{ font: 15px -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; fill: #5a646e; }}
  .seg-v {{ font: 700 24px -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; fill: #1c2328; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th {{ text-align: left; font-size: 13px; text-transform: uppercase; letter-spacing: .05em; color: #5a646e;
       padding: 8px 10px; border-bottom: 2px solid #d8d2c5; vertical-align: bottom; }}
  td {{ padding: 11px 10px; border-bottom: 1px solid #ece8de; vertical-align: top; }}
  tr:last-child td {{ border-bottom: 0; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  th.num {{ text-align: right; }}
  .rank {{ color: #8a929b; }}
  .strong {{ font-weight: 750; color: #c2571a; font-size: 19px; }}
  .who {{ font-weight: 650; }}
  .sub {{ color: #5a646e; font-size: 14.5px; }}
  .why {{ font-size: 15.5px; width: 40%; }}
  td {{ padding-top: 8px; padding-bottom: 8px; }}
  .who {{ white-space: nowrap; }}
  .tm {{ display: grid; grid-template-columns: 1fr 1fr; gap: 22px; }}
  .tm > div {{ border: 1px solid #e2ddd2; border-radius: 12px; padding: 20px 22px; display: flex; gap: 22px;
              align-items: center; }}
  .tm svg {{ flex: 0 0 auto; width: 200px; height: 200px; }}
  .big {{ font-size: 84px; font-weight: 800; line-height: 1; font-variant-numeric: tabular-nums; }}
  .big small {{ font-size: 26px; font-weight: 600; color: #5a646e; }}
  .model .big {{ color: #1f5f8b; }}
  .tm .t {{ font-weight: 700; font-size: 18px; margin-bottom: 6px; }}
  .proof {{ background: #17324a; color: #fff; border: 0; }}
  .proof .x {{ font-size: 64px; font-weight: 800; line-height: 1; }}
  .proof p {{ margin: 8px 0 0; font-size: 19px; max-width: 44em; }}
  .proof .fine {{ font-size: 15px; color: #c5d3df; }}
  .need {{ font-size: 18px; margin: 0 0 22px; padding: 14px 20px; background: #eaf2ec; border-radius: 10px;
          border: 1px solid #cfe1d4; }}
  .notes {{ color: #5a646e; font-size: 15px; }}
  .notes li {{ margin-bottom: 4px; }}
  .tag {{ font-size: 13px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; background: #fff3c4;
         color: #4a3b00; border: 1px solid #e0b100; border-radius: 6px; padding: 2px 8px; vertical-align: middle; }}
  .chk {{ font-size: 15.5px; color: #46505a; margin: 16px 0 0; }}
</style>
</head>
<body>
<div class="banner">{label} DATA · made-up donors, for demonstration only</div>
<main>
  <h1>Which donors are worth a call this week?</h1>
  <p class="lede">Each donor is scored on how likely they are to give again in the next 12 months, as of
  {esc(out["as_of_date"])}. The call list is the donors who could go either way, with the most money at stake first.</p>

  <div class="tiles">
    <div class="tile"><div class="k">Donors scored</div><div class="v">{sm["donors_scored"]:,}</div></div>
    <div class="tile"><div class="k">On the call list (winnable)</div><div class="v">{sm["winnable_donors"]:,}</div></div>
    <div class="tile accent"><div class="k">Value at risk on the call list</div><div class="v">${sm["value_at_risk_usd"]:,.0f}</div></div>
  </div>
  {need}
  <section class="card">
    <h2>Three groups of donors</h2>
    <p class="hint">Safe: return chance {SAFE_MIN:.0%} or more. Winnable: {WINNABLE_MIN:.0%} to {SAFE_MIN:.0%}.
    Long gone: under {WINNABLE_MIN:.0%}. These cut-offs are a starting rule, not a tested one.</p>
    {segment_chart(extras["segments"])}
  </section>

  <section class="card">
    <h2>Call list: top 25 of {sm["winnable_donors"]:,}</h2>
    <p class="hint">Sorted by value at risk = (1 − return chance) × expected yearly gift. The full list is in
    <code>call_list.csv</code>.</p>
    <table>
      <thead><tr><th class="num">#</th><th>Donor</th><th class="num">Value at risk</th>
      <th class="num">Return chance</th><th class="num">Yearly gift</th><th>Why this donor</th></tr></thead>
      <tbody>{rows}</tbody>
    </table>
  </section>

  <section class="card">
    <h2>Time machine <span class="tag">{esc(out["data_label"])} data</span></h2>
    <p class="hint">We hid the last 12 months. The model saw gifts only up to {esc(bt["trained_through"])} and
    picked its top {bt["picked"]} names. Then we revealed who really gave by {esc(bt["revealed_through"])}.</p>
    <div class="tm">
      <div class="model">{dot_grid(bt["model_picks_who_gave"], "#1f5f8b")}
        <div><div class="t">Model's top {bt["picked"]}</div>
        <div class="big">{bt["model_picks_who_gave"]}<small> of {bt["picked"]}</small></div>
        <div class="sub">gave again</div></div></div>
      <div>{dot_grid(bt["random_picks_who_gave"], "#8a929b")}
        <div><div class="t">{bt["picked"]} random names</div>
        <div class="big">{bt["random_picks_who_gave"]}<small> of {bt["picked"]}</small></div>
        <div class="sub">gave again</div></div></div>
    </div>
    <p class="chk">Same test, all {m["donors"]:,} donors with history: model top-tenth lift
    {m["model_lift"]:.2f}x (AUC {m["model_auc"]:.3f}); most-recent-gift-first rule {m["rule_lift"]:.2f}x
    (AUC {m["rule_auc"]:.3f}). {verdict} These are {esc(out["data_label"])}-data numbers. They show the
    workflow runs, not how accurate it will be on real donors.</p>
  </section>

  <section class="card proof">
    <div class="x">1.99x</div>
    <p>The one real number. On <b>95,412 real lapsed donors</b> (KDD Cup 1998, a public dataset), the same method
    using gift history only found 1.99 times as many returning donors in its top tenth as picking at random.</p>
    <p class="fine">A different charity and 1997 mail appeals. It shows the method works on real donors. It does not
    predict this food bank's result.</p>
  </section>

  <ul class="notes">
    <li>Value at risk is a ranking rule we chose. It is not a measured effect of a phone call.</li>
    <li>Expected yearly gift = total given ÷ years on file (at least one year).</li>
    <li>Reasons come from the donor's own gift history, ordered by the features the model leans on most.</li>
    <li>Built {esc(out["generated_at"])} by <code>models/donor/build.py</code>. No donor record leaves this laptop.</li>
  </ul>
</main>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(ROOT / "data" / "synthetic"), help="folder with donors.csv and gifts.csv")
    ap.add_argument("--label", default="synthetic", help="data label shown on every output")
    args = ap.parse_args()
    out, extras = run(Path(args.data), args.label)

    errs = shape_errors(json.loads(SAMPLE.read_text()), out)
    ARTIFACTS.mkdir(exist_ok=True)
    (ARTIFACTS / "donor_scores.json").write_text(json.dumps(out, indent=1, allow_nan=False))
    n_call = write_call_list(out, ARTIFACTS / "call_list.csv")
    (ARTIFACTS / "donor_report.html").write_text(render_report(out, extras), encoding="utf-8")

    m, bt, sm = extras["metrics"], out["backtest"], out["summary"]
    print(f"DONOR RETURN ({out['data_label']} data, time split: trained on the 2024-11-30 snapshot, "
          f"tested on donors as of {bt['trained_through']})")
    print(f"  donors tested: {m['donors']:,}   gave again within 12 months: {m['base_rate']:.1%}")
    print(f"  model        AUC {m['model_auc']:.3f}   top-tenth lift {m['model_lift']:.2f}x")
    print(f"  recency rule AUC {m['rule_auc']:.3f}   top-tenth lift {m['rule_lift']:.2f}x")
    print("  " + verdict_text(m))
    print(f"TIME MACHINE  top {bt['picked']} model picks who gave: {bt['model_picks_who_gave']}   "
          f"{bt['picked']} random names (seed {SEED}): {bt['random_picks_who_gave']}   "
          f"top {bt['picked']} by recency: {extras['recency_picks_who_gave']}")
    seg = extras["segments"]
    print(f"SCORED as of {out['as_of_date']}: {sm['donors_scored']:,} donors   safe {seg['safe']:,}   "
          f"winnable {seg['winnable']:,}   long gone {seg['long gone']:,}   "
          f"mean return probability {extras['mean_probability']:.1%}")
    print(f"  value at risk on the call list: ${sm['value_at_risk_usd']:,.0f}   reason order: "
          f"{', '.join(extras['reason_order'])}")
    print(f"  funding need from forecast.json: {'present' if out['funding_need']['present'] else 'not present yet'}")
    print(f"SHAPE CHECK against {SAMPLE.relative_to(ROOT)}: {'OK' if not errs else 'FAILED'}")
    for e in errs[:20]:
        print("  " + e)
    print(f"WROTE artifacts/donor_scores.json, artifacts/call_list.csv ({n_call:,} rows), artifacts/donor_report.html")
    raise SystemExit(1 if errs else 0)


if __name__ == "__main__":
    main()
