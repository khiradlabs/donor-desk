"""Data check: does a baseline model find signal in the synthetic data?

Usage: uv run check_synthetic.py [--data ../data/synthetic]

1. Donor return: features from gifts before the cutoff, label = gave in the 12 months after.
2. Order forecast: monthly pounds per agency and category, last 6 months held out,
   model compared against "same month last year".
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

CUTOFF = pd.Timestamp("2025-11-30")


def donor_features(donors, gifts, cutoff):
    past = gifts[gifts.gift_date <= cutoff]
    g = past.groupby("donor_id")
    f = pd.DataFrame({
        "recency_days": (cutoff - g.gift_date.max()).dt.days,
        "tenure_days": (cutoff - g.gift_date.min()).dt.days,
        "gift_count": g.size(),
        "total_amount": g.amount.sum(),
        "avg_amount": g.amount.mean(),
        "last_amount": g.amount.last(),
        "gifts_last_12m": past[past.gift_date > cutoff - pd.Timedelta(days=365)].groupby("donor_id").size(),
        "december_gifts": past[past.gift_date.dt.month == 12].groupby("donor_id").size(),
    }).fillna(0)
    d = donors.set_index("donor_id")
    f["is_recurring"] = d.is_recurring.astype(int)
    f["email_opt_in"] = d.email_opt_in.astype(int)
    f["is_individual"] = (d.donor_type == "individual").astype(int)
    f["channel_online"] = (d.acquisition_channel == "online").astype(int)
    return f.dropna(subset=["recency_days"])


def top_decile_lift(y, score):
    k = max(1, len(y) // 10)
    top = np.argsort(-score)[:k]
    return y[top].mean() / y.mean()


def check_donors(data):
    donors = pd.read_csv(data / "donors.csv")
    gifts = pd.read_csv(data / "gifts.csv", parse_dates=["gift_date"]).sort_values("gift_date")
    X = donor_features(donors, gifts, CUTOFF)
    after = gifts[gifts.gift_date > CUTOFF].donor_id.unique()
    y = X.index.isin(after).astype(int)
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.3, random_state=0, stratify=y)
    model = HistGradientBoostingClassifier(max_depth=4, learning_rate=0.06, max_iter=200, random_state=0)
    model.fit(Xtr, ytr)
    p = model.predict_proba(Xte)[:, 1]
    # Simple rule to beat: rank by recency alone.
    rule = -Xte.recency_days.to_numpy()
    print("DONOR RETURN (synthetic)")
    print(f"  donors with history before cutoff: {len(X):,}   gave again within 12 months: {y.mean():.1%}")
    print(f"  model        AUC {roc_auc_score(yte, p):.3f}   top-tenth lift {top_decile_lift(yte, p):.2f}x")
    print(f"  recency rule AUC {roc_auc_score(yte, rule):.3f}   top-tenth lift {top_decile_lift(yte, rule):.2f}x")


def wape(actual, pred):
    return np.abs(actual - pred).sum() / actual.sum()


def check_orders(data):
    orders = pd.read_csv(data / "orders.csv", parse_dates=["order_date"])
    orders["month"] = orders.order_date.dt.to_period("M")
    m = orders.groupby(["agency_id", "category", "month"]).pounds.sum().reset_index()
    full = (m.set_index(["agency_id", "category", "month"]).pounds
            .unstack("month").stack(future_stack=True).rename("pounds").reset_index())
    full = full.sort_values(["agency_id", "category", "month"])
    grp = full.groupby(["agency_id", "category"]).pounds
    for lag in (1, 2, 3, 12):
        full[f"lag_{lag}"] = grp.shift(lag)
    full["roll_3"] = grp.transform(lambda s: s.shift(1).rolling(3).mean())
    full["month_of_year"] = full.month.dt.month
    full["cat_code"] = full.category.astype("category").cat.codes
    full = full.dropna(subset=["pounds", "lag_12", "lag_1"])
    months = sorted(full.month.unique())
    test_months = months[-6:]
    tr, te = full[~full.month.isin(test_months)], full[full.month.isin(test_months)]
    cols = ["lag_1", "lag_2", "lag_3", "lag_12", "roll_3", "month_of_year", "cat_code"]
    model = HistGradientBoostingRegressor(max_depth=5, learning_rate=0.06, max_iter=300, random_state=0)
    model.fit(tr[cols], tr.pounds)
    # Note: this is a one-month-ahead forecast. Lags use the true prior month.
    pred = model.predict(te[cols])
    print("ORDER FORECAST (synthetic, one month ahead, last 6 months held out)")
    print(f"  agency-category series: {full.groupby(['agency_id', 'category']).ngroups:,}   test rows: {len(te):,}")
    print(f"  model                  error (WAPE) {wape(te.pounds, pred):.1%}")
    print(f"  same month last year   error (WAPE) {wape(te.pounds, te.lag_12):.1%}")
    print(f"  last month             error (WAPE) {wape(te.pounds, te.lag_1):.1%}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(Path(__file__).parent.parent / "data" / "synthetic"))
    data = Path(ap.parse_args().data)
    check_donors(data)
    print()
    check_orders(data)


if __name__ == "__main__":
    main()
