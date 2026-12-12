"""Weekly donor list for the Montgomery County Food Bank sample files (problem 2).

Usage (from the repo root):
    uv run models/donor/build_mcfb.py [--data data/mcfb] [--n 20] [--as-of 2026-12-08]

In:   a Raiser's Edge style export: p2_constituents.csv, p2_gifts.csv, p2_contact_log.csv
Out:  artifacts/weekly_call_list.csv      the list staff act on, by donor ID
      artifacts/weekly_call_list.html     the same list as one printable page
      artifacts/donor_scores_mcfb.json    every scored donor, by ID

Rules this module keeps:
    - IDs only by default. The name and ZIP columns are not loaded unless staff pass --names.
    - No network and no API call by default. Everything runs on the laptop. The optional
      --prospect api lookup is off unless staff turn it on and confirm with --confirm-real-donors.
    - Nothing is written back to Raiser's Edge. A person decides every contact.
    - Never list a donor marked do_not_solicit. Skip anyone staff touched in the last 30 days.

Honest time split (no donor's future is seen by the model that ranks them):
    Time machine model  features as of one year before the test date, label = gave in the next 12 months.
                        It then ranks donors as of 12 months before the export date and is checked
                        against the 12 months it never saw.
    Final model         the same recipe trained on both labelled snapshots, scoring as of the export date.

Fields that only exist as "today's" values in the export (monthly_status, volunteer hours) are NOT model
features, because using them in the past-dated check would leak the future. They are used as list
signals and in the reasons, where today's value is exactly what staff need.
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
from sklearn.metrics import roc_auc_score

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prospect  # noqa: E402  (the prospect-search step; mock provider only for now)

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "artifacts"
LABEL = "sample data, all invented"
YEAR = pd.Timedelta(days=365)
SAFE_MIN, WINNABLE_MIN = 0.75, 0.15
PICKS = 25
SEED = 42
TOUCH_DAYS = 30
SEASON_START = (10, 15)  # the brief: most gifts arrive between mid-October and Christmas
RECENT_GIFT_DAYS = 30   # someone who gave this month needs a thank-you, not an ask (first gifts excepted)
SLIPPING_MIN_DAYS = 120  # "giving has slowed" needs at least this long without a gift
OTHER_OWNER_SHARE = 0.2  # at most a fifth of the list may sit in another staff member's portfolio
COORDINATOR = "Donor Relations"
# Giving capacity, from the food bank's own records only. Nobody is looked up anywhere.
CAPACITY_WEIGHT = {"High": 2.0, "Medium": 1.3, "Standard": 1.0}  # a chosen rule: how much capacity lifts a row
HIGH_GIFT, MEDIUM_GIFT = 5000.0, 1000.0
ACTION_CATEGORY = {"call": "Phone Call", "card": "Mailing", "visit": "Meeting"}
VISIT_MIN_YEARLY = 5000.0
CALL_MIN_YEARLY = 250.0

# Never load display_name or zip.
CONSTITUENT_COLS = ["constituent_id", "constituent_type", "has_email", "has_phone", "do_not_solicit",
                    "assigned_to", "monthly_status", "monthly_amount", "volunteer_hours_last_12_mo",
                    "giving_society_fy26"]
GIFT_COLS = ["gift_id", "constituent_id", "gift_date", "amount", "payment_method", "gift_type"]

FEATURES = [
    "recency_days", "tenure_days", "gifts_per_year", "gifts_last_12m", "amount_last_12m", "gifts_prev_12m",
    "avg_amount", "last_amount", "max_amount", "gave_last_december", "gave_last_fy", "gave_this_fy",
    "monthly_now", "monthly_stopped", "days_since_touch", "personal_touches_12m",
    "is_org", "has_email", "has_phone",
]

SIGNALS = {  # key: (label on the list, question in the brief it answers)
    "card_failed": "Monthly card failed",
    "lapsed_fy": "Gave last fiscal year, not yet this one",
    "first_time": "First gift this season",
    "volunteer": "Volunteers and gives",
    "slipping": "Giving has slowed",
}


# ---------------------------------------------------------------- features

def fy_start(d):
    return pd.Timestamp(year=d.year if d.month >= 7 else d.year - 1, month=7, day=1)


def fy_label(start):
    return f"FY{(start.year + 1) % 100:02d}"


def build_features(cons, gifts, log, cutoff):
    """One row per donor with at least one money gift on or before the cutoff. Uses dated records only."""
    past = gifts[(gifts.gift_date <= cutoff) & (gifts.amount > 0)]
    g = past.groupby("constituent_id")
    last12 = past[past.gift_date > cutoff - YEAR]
    prev12 = past[(past.gift_date > cutoff - 2 * YEAR) & (past.gift_date <= cutoff - YEAR)]
    this_fy = fy_start(cutoff)
    last_fy = this_fy - pd.DateOffset(years=1)
    in_last_fy = past[(past.gift_date >= last_fy) & (past.gift_date < this_fy)]
    in_this_fy = past[past.gift_date >= this_fy]
    rec = past[past.gift_type == "Recurring"]
    f = pd.DataFrame({
        "last_gift_date": g.gift_date.max(),
        "first_gift_date": g.gift_date.min(),
        "gift_count": g.size(),
        "total_amount": g.amount.sum(),
        "avg_amount": g.amount.mean(),
        "last_amount": g.amount.last(),
        "max_amount": g.amount.max(),
    })
    f["gifts_last_12m"] = last12.groupby("constituent_id").size()
    f["amount_last_12m"] = last12.groupby("constituent_id").amount.sum()
    f["gifts_prev_12m"] = prev12.groupby("constituent_id").size()
    f["gifts_last_fy"] = in_last_fy.groupby("constituent_id").size()
    f["amount_last_fy"] = in_last_fy.groupby("constituent_id").amount.sum()
    f["gifts_this_fy"] = in_this_fy.groupby("constituent_id").size()
    for c in ("gifts_last_12m", "amount_last_12m", "gifts_prev_12m", "gifts_last_fy", "amount_last_fy",
              "gifts_this_fy"):
        f[c] = f[c].fillna(0)
    f["gave_last_fy"] = (f.gifts_last_fy > 0).astype(int)
    f["gave_this_fy"] = (f.gifts_this_fy > 0).astype(int)
    dec_year = cutoff.year - 1  # the last complete December before a December export
    dec = past[(past.gift_date.dt.month == 12) & (past.gift_date.dt.year == dec_year)]
    f["gave_last_december"] = f.index.isin(dec.constituent_id).astype(int)
    f["recency_days"] = (cutoff - f.last_gift_date).dt.days
    f["tenure_days"] = (cutoff - f.first_gift_date).dt.days
    f["tenure_years"] = np.maximum(f.tenure_days / 365.0, 1.0)
    f["gifts_per_year"] = f.gift_count / f.tenure_years
    last_rec = rec.groupby("constituent_id").gift_date.max().reindex(f.index)
    f["last_recurring_date"] = last_rec
    f["monthly_now"] = (last_rec > cutoff - pd.Timedelta(days=45)).astype(int)
    f["monthly_stopped"] = (last_rec.notna() & (f.monthly_now == 0)).astype(int)
    seen = log[log.date <= cutoff]
    f["last_touch_date"] = seen.groupby("constituent_id").date.max().reindex(f.index)
    f["days_since_touch"] = (cutoff - f.last_touch_date).dt.days  # blank = never touched; the model accepts blanks
    personal = seen[(seen.contact_type != "Thank-you card") & (seen.date > cutoff - YEAR)]
    f["personal_touches_12m"] = personal.groupby("constituent_id").size().reindex(f.index).fillna(0)
    c = cons.set_index("constituent_id").reindex(f.index)
    f["is_org"] = (~c.constituent_type.isin(["Individual", "Household"])).astype(int)
    f["has_email"] = (c.has_email == "yes").astype(int)
    f["has_phone"] = (c.has_phone == "yes").astype(int)
    return f


def gave_after(index, gifts, cutoff):
    w = gifts[(gifts.gift_date > cutoff) & (gifts.gift_date <= cutoff + YEAR) & (gifts.amount > 0)]
    return index.isin(w.constituent_id.unique()).astype(int)


def new_model():
    # Small file, so a small model: shallow trees, few rounds.
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.06, max_iter=120, random_state=0)


def top_tenth_lift(y, score):
    k = max(1, len(y) // 10)
    top = np.argsort(-score, kind="stable")[:k]
    return float(y[top].mean() / y.mean())


# ---------------------------------------------------------------- list rules

def money(v):
    return f"${v:,.0f}"


def months_ago(days):
    if days < 45:
        return f"{int(days)} day{'s' if days != 1 else ''}"
    m = max(1, int(round(days / 30.44)))
    return f"{m} month{'s' if m != 1 else ''}"


def signals_for(r, as_of, season_start):
    """Every brief signal this donor matches, strongest first. Built from the donor's own records."""
    out = []
    if r.monthly_status == "Card failed":
        out.append("card_failed")
    if r.gave_last_fy and not r.gave_this_fy:
        out.append("lapsed_fy")
    if r.first_gift_date >= season_start:
        out.append("first_time")
    if r.volunteer_hours > 0:
        out.append("volunteer")
    if r.recency_days >= SLIPPING_MIN_DAYS:
        out.append("slipping")
    return out


def reason_for(r, signal, as_of, last_fy_name):
    last = f"last gift {money(r.last_amount)} on {r.last_gift_date.date()}"
    vol = f"; volunteered {r.volunteer_hours:g} hours this year" if r.volunteer_hours > 0 else ""
    if signal == "card_failed":
        amt = f"{money(r.monthly_amount)} " if r.monthly_amount > 0 else ""
        when = f", last monthly gift {r.last_recurring_date.date()}" if pd.notna(r.last_recurring_date) else ""
        return f"Monthly {amt}card failed{when}; {int(r.gift_count)} gifts, {money(r.total_amount)} since 2024{vol}"
    if signal == "lapsed_fy":
        n = int(r.gifts_last_fy)
        total = f", {money(r.total_amount)} since 2024" if r.total_amount > r.amount_last_fy else ""
        return (f"Gave {money(r.amount_last_fy)} in {last_fy_name} ({n} gift{'s' if n != 1 else ''}){total}, "
                f"nothing since July 1; {last}{vol}")
    if signal == "first_time":
        return (f"First gift on record: {money(r.last_amount)} on {r.first_gift_date.date()}; "
                f"no staff contact in the last {TOUCH_DAYS} days{vol}")
    if signal == "volunteer":
        return (f"Volunteered {r.volunteer_hours:g} hours in the last 12 months; {last}, "
                f"{months_ago(r.recency_days)} ago")
    n = int(r.gift_count)
    return (f"{n} gift{'s' if n != 1 else ''}, {money(r.total_amount)} since {r.first_gift_date.year}; "
            f"none in {months_ago(r.recency_days)} ({last})")


def action_for(r, signal):
    if r.expected_yearly_gift_usd >= VISIT_MIN_YEARLY:
        return "visit"
    wants_call = signal in ("card_failed", "lapsed_fy") or r.expected_yearly_gift_usd >= CALL_MIN_YEARLY
    return "call" if (wants_call and r.has_phone) else "card"


def pick_weekly(pool, n):
    """Mix the brief's lists, then fill by value at risk. Returns the picked rows with their signal."""
    pool = pool.sort_values(["priority_score", "constituent_id"], ascending=[False, True])
    quota = max(1, round(n * 0.2))  # up to a fifth of the list for each of the three smaller lists
    other_cap = max(1, round(n * OTHER_OWNER_SHARE))
    other = dict(zip(pool.constituent_id, ~pool.assigned_to.isin(["", COORDINATOR])))
    chosen = {}

    def take(cid, sig):
        if cid in chosen or len(chosen) >= n:
            return False
        if other[cid] and sum(other[c] for c in chosen) >= other_cap:
            return False
        chosen[cid] = sig
        return True

    for sig in ("card_failed", "first_time", "volunteer"):
        got = 0
        for cid, s in zip(pool.constituent_id, pool.signals):
            if got < quota and s[0] == sig and take(cid, sig):
                got += 1
    for cid, s in zip(pool.constituent_id, pool.signals):  # the rest: highest value at risk, any list
        take(cid, s[0])
    out = pool[pool.constituent_id.isin(chosen)].copy()
    out["signal"] = out.constituent_id.map(chosen)
    return out.sort_values(["priority_score", "constituent_id"], ascending=[False, True]).reset_index(drop=True)


# ---------------------------------------------------------------- pipeline

def capacity_for(r):
    """Capacity tier and its basis, from gift records the food bank already holds."""
    if r.gives_daf_or_stock:
        return "High", "gives through a donor-advised fund or stock"
    if r.max_amount >= HIGH_GIFT:
        return "High", f"largest gift {money(r.max_amount)}"
    if r.max_amount >= MEDIUM_GIFT:
        return "Medium", f"largest gift {money(r.max_amount)}"
    if r.giving_society:
        return "Medium", f"giving society {r.giving_society}"
    if r.sponsor:
        return "Medium", "event sponsor"
    return "Standard", ""


def load_wealth(path):
    """Optional file from a licensed wealth-screening service: constituent_id, capacity_rating[, source]."""
    w = pd.read_csv(path, dtype=str).fillna("")
    w["capacity_rating"] = w.capacity_rating.str.strip().str.title()
    bad = sorted(set(w.capacity_rating) - set(CAPACITY_WEIGHT))
    if bad:
        raise SystemExit(f"--wealth: capacity_rating must be High, Medium or Standard; found {bad}")
    src = w.source if "source" in w else pd.Series("", index=w.index)
    return {i: (r, f"wealth screening{': ' + s2 if s2 else ''}") for i, r, s2 in zip(w.constituent_id, w.capacity_rating, src)}


SAMPLE_FOLDERS = {"mcfb", "synthetic"}  # folders of invented donors; real lookups on them would hit strangers


def check_real_lookup_allowed(data, provider, confirmed):
    """Gate for providers that send donor names off this laptop."""
    if not getattr(provider, "needs_identity", False):
        return
    if Path(data).resolve().name in SAMPLE_FOLDERS:
        raise SystemExit(
            f"--prospect {provider.name}: refused. The donors in '{Path(data).name}' are invented, so a web "
            "search would return real strangers who share a name. Use --prospect mock on sample files.")
    if not confirmed:
        raise SystemExit(
            f"--prospect {provider.name}: this sends each searched donor's name and ZIP to an outside "
            "lookup service. Add --confirm-real-donors only if this is the food bank's real export and the food bank "
            "has approved sending donor names off this laptop.")


def run(data, n, as_of, wealth=None, prospect_name=None, prospect_top=None, confirm_real=False,
        provider=None):
    cons = pd.read_csv(data / "p2_constituents.csv", usecols=CONSTITUENT_COLS, dtype=str)
    gifts = pd.read_csv(data / "p2_gifts.csv", usecols=GIFT_COLS, parse_dates=["gift_date"])
    gifts = gifts.sort_values(["gift_date", "gift_id"])
    log = pd.read_csv(data / "p2_contact_log.csv", usecols=["date", "constituent_id", "contact_type"],
                      parse_dates=["date"])
    as_of = pd.Timestamp(as_of) if as_of else gifts.gift_date.max()
    test_cut, early_cut = as_of - YEAR, as_of - 2 * YEAR

    # --- time machine
    x_early = build_features(cons, gifts, log, early_cut)
    y_early = gave_after(x_early.index, gifts, early_cut)
    x_test = build_features(cons, gifts, log, test_cut)
    y_test = gave_after(x_test.index, gifts, test_cut)
    bt_model = new_model().fit(x_early[FEATURES], y_early)
    p_test = bt_model.predict_proba(x_test[FEATURES])[:, 1]
    rules = {
        "most recent gift first": -x_test.recency_days.to_numpy(float),
        "most gifts in the last 12 months first": x_test.gifts_last_12m.to_numpy(float)
        - x_test.recency_days.to_numpy(float) / 1e5,
    }
    metrics = {
        "train_donors": int(len(x_early)), "test_donors": int(len(x_test)),
        "train_snapshot": str(early_cut.date()), "test_snapshot": str(test_cut.date()),
        "base_rate": float(y_test.mean()),
        "model": {"auc": float(roc_auc_score(y_test, p_test)), "top_tenth_lift": top_tenth_lift(y_test, p_test)},
        "rules": {k: {"auc": float(roc_auc_score(y_test, v)), "top_tenth_lift": top_tenth_lift(y_test, v)}
                  for k, v in rules.items()},
    }
    best_rule = max(metrics["rules"].values(), key=lambda m: m["auc"])
    metrics["model_beats_rules_auc"] = bool(metrics["model"]["auc"] > best_rule["auc"])
    metrics["model_beats_rules_lift"] = bool(
        metrics["model"]["top_tenth_lift"] > max(m["top_tenth_lift"] for m in metrics["rules"].values()))
    k = min(PICKS, len(x_test))
    top = np.argsort(-p_test, kind="stable")[:k]
    rand = np.random.default_rng(SEED).choice(len(x_test), size=k, replace=False)
    rec_top = np.argsort(-rules["most recent gift first"], kind="stable")[:k]
    backtest = {
        "trained_through": str(test_cut.date()), "revealed_through": str(as_of.date()), "picked": int(k),
        "model_picks_who_gave": int(y_test[top].sum()), "random_picks_who_gave": int(y_test[rand].sum()),
        "recency_picks_who_gave": int(y_test[rec_top].sum()), "random_seed": SEED,
    }

    # --- final scores as of the export date
    model = new_model().fit(pd.concat([x_early[FEATURES], x_test[FEATURES]]), np.concatenate([y_early, y_test]))
    s = build_features(cons, gifts, log, as_of)
    s["return_probability"] = model.predict_proba(s[FEATURES])[:, 1]
    c = cons.set_index("constituent_id").reindex(s.index)
    s["constituent_type"] = c.constituent_type
    s["do_not_solicit"] = (c.do_not_solicit == "yes")
    s["assigned_to"] = c.assigned_to.fillna("")
    s["monthly_status"] = c.monthly_status.fillna("")
    s["monthly_amount"] = pd.to_numeric(c.monthly_amount, errors="coerce").fillna(0.0)
    s["volunteer_hours"] = pd.to_numeric(c.volunteer_hours_last_12_mo, errors="coerce").fillna(0.0)
    s["segment"] = np.where(s.return_probability >= SAFE_MIN, "safe",
                            np.where(s.return_probability >= WINNABLE_MIN, "winnable", "long gone"))
    s["expected_yearly_gift_usd"] = s.total_amount / s.tenure_years
    failed = s.monthly_status == "Card failed"
    s.loc[failed, "expected_yearly_gift_usd"] = np.maximum(s.expected_yearly_gift_usd, s.monthly_amount * 12)[failed]
    s["value_at_risk_usd"] = (1 - s.return_probability) * s.expected_yearly_gift_usd
    s["touched_recently"] = s.days_since_touch <= TOUCH_DAYS
    paid = gifts[(gifts.gift_date <= as_of) & (gifts.amount > 0)]
    s["gives_daf_or_stock"] = s.index.isin(paid[paid.payment_method.isin(["DAF grant", "Stock"])].constituent_id)
    s["sponsor"] = s.index.isin(paid[paid.gift_type == "Sponsorship"].constituent_id)
    s["giving_society"] = c.giving_society_fy26.fillna("")
    cap = [capacity_for(r) for r in s.itertuples()]
    screened = load_wealth(wealth) if wealth else {}
    cap = [screened.get(i, v) for i, v in zip(s.index, cap)]
    s["capacity"], s["capacity_basis"] = [v[0] for v in cap], [v[1] for v in cap]
    s["priority_score"] = s.value_at_risk_usd * s.capacity.map(CAPACITY_WEIGHT)
    season_start = pd.Timestamp(year=as_of.year, month=SEASON_START[0], day=SEASON_START[1])
    s = s.reset_index()
    s["signals"] = [signals_for(r, as_of, season_start) for r in s.itertuples()]
    # Winnable by the model, or a failed monthly card: a known fact the model cannot see.
    s["candidate"] = (s.segment == "winnable") | failed.to_numpy()
    s["gave_recently"] = (s.recency_days < RECENT_GIFT_DAYS).to_numpy() & np.array(
        [x[:1] not in (["card_failed"], ["first_time"]) for x in s.signals])
    s["has_signal"] = np.array([len(x) > 0 for x in s.signals])
    s["eligible"] = s.candidate & s.has_signal & ~s.do_not_solicit & ~s.touched_recently & ~s.gave_recently

    # Optional prospect search, only for the strongest eligible donors (a real service charges per lookup).
    searched, findings = 0, {}
    s["prospect_searched"] = False
    if prospect_name:
        if provider is None:  # tests pass a ready-made provider
            tmp = prospect.PROVIDERS.get(prospect_name)
            check_real_lookup_allowed(data, tmp, confirm_real) if tmp else None
            provider = prospect.get_provider(prospect_name)
        needs_identity = getattr(provider, "needs_identity", False)
        identity = {}
        if needs_identity:  # only a real lookup ever loads names and ZIPs into the search step
            ident = pd.read_csv(data / "p2_constituents.csv", dtype=str,
                                usecols=["constituent_id", "display_name", "zip"]).fillna("")
            identity = {r.constituent_id: {"display_name": r.display_name, "zip": r.zip} for r in ident.itertuples()}
        if prospect_top is None:
            prospect_top = getattr(provider, "default_top", 40)
        top_ids = s[s.eligible].sort_values(["priority_score", "constituent_id"],
                                            ascending=[False, True]).constituent_id.head(prospect_top)
        for i in s.index[s.constituent_id.isin(top_ids)]:
            try:
                res = provider.search({"constituent_id": s.at[i, "constituent_id"],
                                       "constituent_type": s.at[i, "constituent_type"],
                                       **identity.get(s.at[i, "constituent_id"], {})})
            except NotImplementedError as e:
                raise SystemExit(f"--prospect {prospect_name}: {e}")
            s.at[i, "prospect_searched"] = True
            searched += 1
            if not provider.is_mock:
                findings[res.constituent_id] = {
                    "capacity_rating": res.capacity_rating, "match_confidence": res.match_confidence,
                    "indicators": res.indicators, "sources": res.sources, "note": res.note,
                    "match_confirmed_by_person": False}
            if res.capacity_rating != "Standard":
                own, own_basis = s.at[i, "capacity"], s.at[i, "capacity_basis"]
                s.at[i, "capacity"] = prospect.stronger(own, res.capacity_rating)
                s.at[i, "capacity_basis"] = "; ".join(x for x in (own_basis, res.basis()) if x)
        s["priority_score"] = s.value_at_risk_usd * s.capacity.map(CAPACITY_WEIGHT)

    weekly = pick_weekly(s[s.eligible], n)
    last_fy_name = fy_label(fy_start(as_of) - pd.DateOffset(years=1))
    weekly["reason"] = [reason_for(r, r.signal, as_of, last_fy_name) for r in weekly.itertuples()]
    weekly["suggested_action"] = [action_for(r, r.signal) for r in weekly.itertuples()]
    weekly["rank"] = np.arange(1, len(weekly) + 1)
    days = ["Tue", "Wed", "Thu"]
    per_day = -(-len(weekly) // 3) if len(weekly) else 1
    weekly["suggested_day"] = [days[min(i // per_day, 2)] for i in range(len(weekly))]
    next_tue = as_of + pd.Timedelta(days=((1 - as_of.weekday()) % 7) or 7)  # the Tuesday after the export
    weekly["action_date"] = [str((next_tue + pd.Timedelta(days=days.index(d))).date()) for d in weekly.suggested_day]

    def list_row(r):
        return {
            "rank": int(r.rank), "constituent_id": r.constituent_id, "suggested_day": r.suggested_day,
            "action_date": r.action_date, "capacity": r.capacity, "capacity_basis": r.capacity_basis,
            "priority_score": round(float(r.priority_score), 2),
            "suggested_action": r.suggested_action, "reason": r.reason,
            "value_at_risk_usd": round(float(r.value_at_risk_usd), 2),
            "signal": SIGNALS[r.signal], "assigned_to": r.assigned_to,
            "return_probability": round(float(r.return_probability), 3),
            "expected_yearly_gift_usd": round(float(r.expected_yearly_gift_usd), 2),
        }

    on_list = set(weekly.constituent_id)
    donors = [{
        "constituent_id": r.constituent_id, "constituent_type": r.constituent_type,
        "return_probability": round(float(r.return_probability), 4), "segment": r.segment,
        "last_gift_date": str(r.last_gift_date.date()), "gift_count": int(r.gift_count),
        "total_given_usd": round(float(r.total_amount), 2),
        "expected_yearly_gift_usd": round(float(r.expected_yearly_gift_usd), 2),
        "value_at_risk_usd": round(float(r.value_at_risk_usd), 2),
        "capacity": r.capacity, "capacity_basis": r.capacity_basis,
        "priority_score": round(float(r.priority_score), 2),
        "signals": [SIGNALS[x] for x in r.signals],
        "do_not_solicit": bool(r.do_not_solicit), "touched_last_30_days": bool(r.touched_recently),
        "assigned_to": r.assigned_to, "eligible_for_list": bool(r.eligible),
        "on_weekly_list": r.constituent_id in on_list,
    } for r in s.sort_values(["priority_score", "constituent_id"], ascending=[False, True]).itertuples()]

    elig = s[s.eligible]
    out = {
        "generated_at": datetime.now(timezone(timedelta(hours=-6))).isoformat(timespec="seconds"),
        "as_of_date": str(as_of.date()),
        "data_label": LABEL,
        "for": "Donor Relations Coordinator (part-time, Tuesday to Thursday)",
        "model": {"name": "donor-return-mcfb-v1", "horizon_months": 12, "check_on_sample_data": metrics,
                  "real_data_validation": {"dataset": "KDD Cup 1998", "auc": None, "top_tenth_lift": 1.99,
                                           "features": "gift history only"}},
        "summary": {
            "donors_in_file": int(len(cons)), "donors_scored": int(len(s)),
            "segments": {k2: int((s.segment == k2).sum()) for k2 in ("safe", "winnable", "long gone")},
            "candidates": int(s.candidate.sum()),
            "removed_do_not_solicit": int((s.candidate & s.do_not_solicit).sum()),
            "removed_touched_last_30_days": int((s.candidate & ~s.do_not_solicit & s.touched_recently).sum()),
            "removed_gave_in_last_30_days_or_no_signal": int(
                (s.candidate & ~s.do_not_solicit & ~s.touched_recently & ~s.eligible).sum()),
            "eligible": int(len(elig)),
            "list_rows_in_another_portfolio": int((~weekly.assigned_to.isin(["", COORDINATOR])).sum()),
            "eligible_by_signal": {SIGNALS[k2]: int(sum(k2 in x for x in elig.signals))
                                   for k2 in SIGNALS if k2 != "slipping"},
            "list_size": int(len(weekly)),
            "list_value_at_risk_usd": round(float(weekly.value_at_risk_usd.sum()), 2),
            "list_by_signal": {SIGNALS[k2]: int((weekly.signal == k2).sum()) for k2 in SIGNALS},
            "list_by_action": {a: int((weekly.suggested_action == a).sum()) for a in ("call", "card", "visit")},
            "list_by_capacity": {k2: int((weekly.capacity == k2).sum()) for k2 in CAPACITY_WEIGHT},
            "scored_by_capacity": {k2: int((s.capacity == k2).sum()) for k2 in CAPACITY_WEIGHT},
            "capacity_source": " plus ".join(
                ["own gift records"]
                + (["a wealth-screening file"] if wealth else [])
                + ([("a MOCK prospect search (invented results)" if provider.is_mock
                     else f"the {provider.name} prospect search")] if provider else [])),
            "prospect_search": {"provider": provider.name if provider else None,
                                "mock": bool(provider.is_mock) if provider else False,
                                "donors_searched": int(searched),
                                "sends_names_off_laptop": bool(getattr(provider, "needs_identity", False)),
                                "findings": findings if provider and not provider.is_mock else {}},
        },
        "rules": {
            "safe_min_probability": SAFE_MIN, "winnable_min_probability": WINNABLE_MIN,
            "never_list_do_not_solicit": True, "skip_if_touched_within_days": TOUCH_DAYS,
            "skip_if_gave_within_days_unless_first_gift_or_failed_card": RECENT_GIFT_DAYS,
            "slipping_min_days_without_gift": SLIPPING_MIN_DAYS,
            "max_share_of_list_in_another_portfolio": OTHER_OWNER_SHARE,
            "season_start": str(season_start.date()), "visit_min_yearly_usd": VISIT_MIN_YEARLY,
            "call_min_yearly_usd": CALL_MIN_YEARLY,
            "value_at_risk": "(1 - return probability) x expected yearly gift; a ranking rule, not a measured effect",
            "priority_score": "value at risk x capacity weight", "capacity_weight": CAPACITY_WEIGHT,
            "capacity_high_gift_usd": HIGH_GIFT, "capacity_medium_gift_usd": MEDIUM_GIFT,
        },
        "backtest": backtest,
        "weekly_list": [list_row(r) for r in weekly.itertuples()],
        "donors": donors,
    }
    return out


# ---------------------------------------------------------------- outputs

CSV_COLS = ["rank", "constituent_id", "suggested_day", "action_date", "suggested_action", "reason",
            "value_at_risk_usd", "capacity", "capacity_basis", "signal", "assigned_to", "done", "note"]


def load_names(data):
    """Only called with --names. Names are read on this laptop and written to the list files, nowhere else."""
    n = pd.read_csv(data / "p2_constituents.csv", usecols=["constituent_id", "display_name"], dtype=str)
    return dict(zip(n.constituent_id, n.display_name.fillna("")))


def write_csv(out, path, names):
    cols = CSV_COLS[:2] + (["display_name"] if names else []) + CSV_COLS[2:]
    with path.open("w", newline="", encoding="utf-8-sig") as fh:  # the marker makes Excel read it cleanly
        w = csv.writer(fh)
        w.writerow(cols)
        for r in out["weekly_list"]:
            w.writerow([names.get(r["constituent_id"], "") if c == "display_name" else r.get(c, "") for c in cols])


def write_actions_import(out, path):
    """One row per suggested contact, shaped like a Raiser's Edge action import. Staff choose whether to import it."""
    cols = ["Constituent ID", "Action Date", "Action Category", "Action Type", "Action Status", "Solicitor",
            "Action Notes"]
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in out["weekly_list"]:
            w.writerow([r["constituent_id"], r["action_date"], ACTION_CATEGORY[r["suggested_action"]],
                        r["signal"], "Open", r["assigned_to"] or COORDINATOR,
                        f"Weekly list {out['as_of_date']}, rank {r['rank']}: {r['reason']}"])


def esc(v):
    return html.escape(str(v), quote=True)


def verdict(m):
    a, lift = m["model_beats_rules_auc"], m["model_beats_rules_lift"]
    if a and lift:
        return "The model beat both simple rules on this sample."
    if not a and not lift:
        return "The model did not beat the simple rules on this sample."
    return ("Mixed result: the model beat the simple rules on " + ("AUC" if a else "top-tenth lift")
            + " but not on " + ("top-tenth lift" if a else "AUC") + ".")


def render(out, names):
    sm, bt, m = out["summary"], out["backtest"], out["model"]["check_on_sample_data"]
    name_th = "<th>Name</th>" if names else ""
    ps = sm["prospect_search"]
    if ps["mock"]:
        lookup_note = (f"the prospect search is a mock for {ps['donors_searched']} donors: it invents results from "
                       "the donor ID, and nobody was looked up.")
        mock_tag = ' <span class="mock">Prospect search results are mocked</span>'
    elif ps["provider"]:
        lookup_note = (f"{ps['donors_searched']} donors were searched on the public web through the "
                       f"{ps['provider']} provider; a person must confirm each match before trusting it.")
        mock_tag = ' <span class="mock">Web findings are unconfirmed: check each match</span>'

    else:
        lookup_note, mock_tag = "nobody is looked up online.", ""
    if names:
        privacy = ("Runs on this laptop, no network or API call. Names are read from the export on this laptop "
                   "and printed here only; no donor name goes to Claude or any outside service.")
    else:
        privacy = ("Runs on this laptop, no network or API call. Reads donor IDs and giving patterns only; names, "
                   "addresses and ZIP codes are never loaded, and no donor name goes to Claude.")
    if ps["provider"] and ps["sends_names_off_laptop"]:
        privacy = ("The scoring runs on this laptop. The prospect search is NOT local: it sent the name and "
                   f"ZIP of {ps['donors_searched']} donors to an outside lookup service.")
    rows = "".join(
        f'<tr><td class="c">{r["rank"]}</td><td class="c">{esc(r["suggested_day"])}</td>'
        f'<td class="id">{esc(r["constituent_id"])}</td>'
        + (f'<td class="nm">{esc(names.get(r["constituent_id"], ""))}</td>' if names else "") +
        f'<td><span class="act {esc(r["suggested_action"])}">{esc(r["suggested_action"])}</span></td>'
        f'<td class="why">{esc(r["reason"])}</td><td class="sig">{esc(r["signal"])}</td>'
        f'<td class="cap"><b class="{esc(r["capacity"]).lower()}">{esc(r["capacity"])}</b>'
        f'{(": " + esc(r["capacity_basis"])) if r["capacity_basis"] else ""}</td>'
        f'<td class="n">${r["value_at_risk_usd"]:,.0f}</td><td class="own">{esc(r["assigned_to"]) or "&nbsp;"}</td>'
        f'<td class="c"><span class="box"></span></td></tr>'
        for r in out["weekly_list"])
    mix = " · ".join(f"{v} {esc(k.lower())}" for k, v in sm["list_by_signal"].items() if v)
    acts = ", ".join(f"{v} {k}{'s' if v != 1 else ''}" for k, v in sm["list_by_action"].items() if v)
    best = max(m["rules"].items(), key=lambda kv: kv[1]["auc"])
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Weekly donor list: {esc(out["as_of_date"])}</title>
<style>
  :root {{ color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  @page {{ size: letter landscape; margin: 0.3in; }}
  body {{ margin: 0; background: #fff; color: #1c2328;
         font: 15px/1.35 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
  main {{ max-width: 1240px; margin: 0 auto; padding: 14px 20px 20px; }}
  .banner {{ background: #fff3c4; border: 1.5px solid #e0b100; color: #4a3b00; text-align: center;
            padding: 4px 10px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; font-size: 13px;
            border-radius: 6px; }}
  header {{ display: flex; justify-content: space-between; align-items: flex-end; gap: 20px; margin: 10px 0 6px; }}
  h1 {{ font-size: 25px; line-height: 1.1; margin: 0; }}
  .for {{ font-size: 15px; color: #3a444d; margin-top: 3px; }}
  .decide {{ font-weight: 700; border: 1.5px solid #1c2328; border-radius: 6px; padding: 5px 10px; white-space: nowrap;
            font-size: 14px; }}
  .mix {{ color: #3a444d; margin: 0 0 8px; font-size: 14px; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th {{ text-align: left; font-size: 11.5px; text-transform: uppercase; letter-spacing: .04em; color: #4a545e;
       padding: 4px 7px; border-bottom: 2px solid #1c2328; white-space: nowrap; }}
  td {{ padding: 4px 7px; border-bottom: 1px solid #d5d9dd; vertical-align: middle; }}
  .c {{ text-align: center; }}
  .n, th.n {{ text-align: right; font-variant-numeric: tabular-nums; font-weight: 700; white-space: nowrap; }}
  .id {{ font: 700 14.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; white-space: nowrap; }}
  .why {{ font-size: 14px; }}
  .sig {{ font-size: 13px; color: #3a444d; }}
  .own {{ font-size: 13px; }}
  .nm {{ font-size: 14px; font-weight: 600; }}
  .mock {{ background: #fff3c4; border: 1px solid #e0b100; color: #4a3b00; border-radius: 5px; padding: 0 6px;
          font-weight: 700; white-space: nowrap; }}
  .cap {{ font-size: 12.5px; color: #3a444d; }}
  .cap b.high {{ color: #a3440f; }} .cap b.medium {{ color: #174f78; }} .cap b.standard {{ font-weight: 400; }}
  .act {{ display: inline-block; min-width: 46px; text-align: center; font-weight: 700; font-size: 13px;
         border-radius: 5px; padding: 1px 7px; border: 1.5px solid; text-transform: uppercase; }}
  .act.call {{ color: #174f78; border-color: #174f78; }}
  .act.card {{ color: #2a6b4a; border-color: #2a6b4a; }}
  .act.visit {{ color: #fff; background: #a3440f; border-color: #a3440f; }}
  .box {{ display: inline-block; width: 15px; height: 15px; border: 1.5px solid #1c2328; border-radius: 3px;
         vertical-align: middle; }}
  footer {{ margin-top: 8px; font-size: 12px; color: #3a444d; line-height: 1.4; }}
  footer p {{ margin: 0 0 3px; }}
  @media screen {{ .banner {{ position: sticky; top: 0; z-index: 2; }} .why {{ min-width: 190px; }} th {{ white-space: normal; }} }}
  @media print {{
    body {{ font-size: 11px; line-height: 1.2; }}
    main {{ max-width: none; padding: 0; }}
    header {{ margin: 4px 0 2px; }}
    h1 {{ font-size: 17px; }}
    .for, .decide, .mix {{ font-size: 11px; }}
    .mix {{ margin-bottom: 3px; }}
    .decide {{ padding: 3px 8px; }}
    .banner {{ font-size: 10px; padding: 1px 8px; }}
    th {{ font-size: 8.5px; padding: 2px 5px; }}
    td {{ padding: 1px 4px; }}
    .why {{ font-size: 10.5px; }}
    .sig, .own, .nm {{ font-size: 9.5px; }}
    .cap {{ font-size: 9px; line-height: 1.15; }}
    .sig {{ line-height: 1.15; }}
    .act {{ font-size: 9.5px; min-width: 38px; padding: 0 5px; }}
    .id {{ font-size: 11.5px; }}
    .box {{ width: 11px; height: 11px; }}
    footer {{ font-size: 8.5px; margin-top: 3px; line-height: 1.2; }}
    footer p {{ margin-bottom: 1px; }}
    tr {{ break-inside: avoid; }}
    .with-names .why {{ font-size: 9.5px; line-height: 1.15; }}
    .with-names .nm {{ font-size: 9px; line-height: 1.15; }}
    .with-names footer {{ font-size: 8px; }}
    .with-names .cap, .with-names .sig, .with-names .own {{ font-size: 8.5px; }}
    .with-names td {{ padding: 0.5px 4px; }}
  }}
</style>
</head>
<body class="{"with-names" if names else "ids-only"}">
<main>
  <div class="banner">{esc(out["data_label"])}</div>
  <header>
    <div>
      <h1>This week's donor list: {sm["list_size"]} donor IDs to call, card or visit</h1>
      <div class="for">For the <b>Donor Relations Coordinator</b> (Tuesday to Thursday) · from the Raiser's Edge
      export dated {esc(out["as_of_date"])} · look each ID up in Raiser's Edge</div>
    </div>
    <div class="decide">A person decides every contact</div>
  </header>
  <p class="mix">On this list: {mix}. Suggested: {acts}. Value at risk on the list: <b>${sm["list_value_at_risk_usd"]:,.0f}</b>.{mock_tag}</p>
  <table>
    <thead><tr><th class="c">#</th><th class="c">Day</th><th>Donor ID</th>{name_th}<th>Do</th><th>Why this donor</th>
    <th>List</th><th>Giving capacity</th><th class="n">Value at risk</th><th>Looked after by</th><th class="c">Done</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
  <footer>
    <p><b>How the list is made.</b> {sm["donors_scored"]} donors scored on gift history and the contact log;
    {sm["candidates"]} are winnable or have a failed monthly card. Removed: {sm["removed_do_not_solicit"]} do not
    solicit, {sm["removed_touched_last_30_days"]} touched by staff in the last {TOUCH_DAYS} days,
    {sm["removed_gave_in_last_30_days_or_no_signal"]} who gave this month or match no list. Ranked by value at risk
    = (1 − return chance) × expected yearly gift, lifted for giving capacity (High ×{CAPACITY_WEIGHT["High"]:g},
    Medium ×{CAPACITY_WEIGHT["Medium"]:g}): a ranking rule, not a measured effect of a call. Capacity comes from
    {esc(sm["capacity_source"])}; {esc(lookup_note)}</p>
    <p><b>Time machine, invented sample.</b> Seeing gifts only up to {esc(bt["trained_through"])}, the model picked
    {bt["picked"]} IDs: {bt["model_picks_who_gave"]} gave again within 12 months, against {bt["random_picks_who_gave"]}
    of {bt["picked"]} random IDs. All {m["test_donors"]} test donors: model AUC {m["model"]["auc"]:.3f}, best simple
    rule {best[1]["auc"]:.3f}. {verdict(m)} This shows the workflow runs, not real accuracy. The one real
    number: 1.99x top-tenth lift on 95,412 real lapsed donors (KDD Cup 1998, gift history only).</p>
    <p><b>Privacy.</b> {privacy} Nothing is written back to Raiser's Edge. Built {esc(out["generated_at"])}.</p>
  </footer>
</main>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(ROOT / "data" / "mcfb"), help="folder with the p2_*.csv export files")
    ap.add_argument("--n", type=int, default=20, help="donor IDs on the weekly list (the brief asks for 15 to 25)")
    ap.add_argument("--as-of", default=None, help="export date, YYYY-MM-DD (default: the last gift date in the file)")
    ap.add_argument("--names", action="store_true",
                    help="add the donor name to the list files (read and written on this laptop only)")
    ap.add_argument("--wealth", default=None,
                    help="optional CSV from a wealth-screening service: constituent_id, capacity_rating[, source]")
    ap.add_argument("--prospect", default=None, choices=sorted(prospect.PROVIDERS),
                    help="prospect search provider. 'mock' invents results and looks nobody up")
    ap.add_argument("--prospect-top", type=int, default=None,
                    help="how many of the strongest donors to search (default: 40 for mock)")
    ap.add_argument("--confirm-real-donors", action="store_true",
                    help="required for any real (non-mock) provider: confirms real data and approval to send names out")
    args = ap.parse_args()
    out = run(Path(args.data), args.n, args.as_of, args.wealth, args.prospect, args.prospect_top,
              args.confirm_real_donors)
    out["names_on_list_files"] = bool(args.names)
    names = load_names(Path(args.data)) if args.names else {}

    ARTIFACTS.mkdir(exist_ok=True)
    write_csv(out, ARTIFACTS / "weekly_call_list.csv", names)
    write_actions_import(out, ARTIFACTS / "weekly_actions_import.csv")
    (ARTIFACTS / "donor_scores_mcfb.json").write_text(json.dumps(out, indent=1, allow_nan=False))
    (ARTIFACTS / "weekly_call_list.html").write_text(render(out, names), encoding="utf-8")

    sm, bt, m = out["summary"], out["backtest"], out["model"]["check_on_sample_data"]
    print(f"DONOR RETURN ({LABEL}; time split)")
    print(f"  trained on {m['train_donors']} donors as of {m['train_snapshot']}; tested on {m['test_donors']} donors "
          f"as of {m['test_snapshot']}; {m['base_rate']:.1%} of them gave again within 12 months")
    print(f"  {'model':42s} AUC {m['model']['auc']:.3f}   top-tenth lift {m['model']['top_tenth_lift']:.2f}x")
    for k, v in m["rules"].items():
        print(f"  {'rule: ' + k:42s} AUC {v['auc']:.3f}   top-tenth lift {v['top_tenth_lift']:.2f}x")
    print(f"  {verdict(m)} Small invented sample: a workflow check, not real accuracy.")
    print(f"TIME MACHINE  top {bt['picked']} model picks who gave: {bt['model_picks_who_gave']}   "
          f"{bt['picked']} random IDs (seed {SEED}): {bt['random_picks_who_gave']}   "
          f"top {bt['picked']} by recency: {bt['recency_picks_who_gave']}")
    seg = sm["segments"]
    print(f"SCORED as of {out['as_of_date']}: {sm['donors_scored']} of {sm['donors_in_file']} donors   "
          f"safe {seg['safe']}   winnable {seg['winnable']}   long gone {seg['long gone']}")
    print(f"  candidates {sm['candidates']}   removed: do not solicit {sm['removed_do_not_solicit']}, "
          f"touched in last {TOUCH_DAYS} days {sm['removed_touched_last_30_days']}, gave this month or no signal {sm['removed_gave_in_last_30_days_or_no_signal']}   eligible {sm['eligible']}")
    print(f"  eligible by signal: {sm['eligible_by_signal']}")
    print(f"WEEKLY LIST  {sm['list_size']} IDs   value at risk ${sm['list_value_at_risk_usd']:,.0f}   "
          f"by list: {({k: v for k, v in sm['list_by_signal'].items() if v})}   by action: {sm['list_by_action']}")
    if sm["list_size"] < args.n:
        print(f"  NOTE: only {sm['list_size']} eligible donors, fewer than the {args.n} asked for.")
    print(f"  capacity on the list: {sm['list_by_capacity']}   all scored donors: {sm['scored_by_capacity']}   "
          f"source: {sm['capacity_source']}   names on list files: {'yes' if args.names else 'no'}")
    ps = sm["prospect_search"]
    if ps["provider"]:
        print(f"  prospect search: provider '{ps['provider']}'{' (MOCK, invented results, no lookups)' if ps['mock'] else ''}, "
              f"{ps['donors_searched']} donors searched")
    print("WROTE artifacts/weekly_actions_import.csv (for staff to import by hand),")
    print("WROTE artifacts/weekly_call_list.csv, artifacts/weekly_call_list.html, artifacts/donor_scores_mcfb.json")


if __name__ == "__main__":
    main()
