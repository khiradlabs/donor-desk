"""Data check on real donors: KDD Cup 1998 learning file.

Usage: uv run python -I check_kdd.py [--file ../data/real-kdd98/cup98LRN.txt]

Every donor in the file had lapsed (no gift in the prior 12 months) and was mailed.
TARGET_B = 1 if they gave in response. Both target columns are dropped from the features.
"""
import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

DROP = ["TARGET_B", "TARGET_D", "CONTROLN"]
# Gift history only: what a food bank's own donor file would hold.
GIFT_COLS = ["RAMNTALL", "NGIFTALL", "CARDGIFT", "MINRAMNT", "MAXRAMNT", "LASTGIFT", "AVGGIFT",
             "TIMELAG", "LASTDATE", "FISTDATE", "MAXRDATE", "MINRDATE", "RFA_2F"]


def top_decile_lift(y, score):
    k = max(1, len(y) // 10)
    top = np.argsort(-score)[:k]
    return y[top].mean() / y.mean()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=str(Path(__file__).parent.parent / "data" / "real-kdd98" / "cup98LRN.txt"))
    df = pd.read_csv(ap.parse_args().file, low_memory=False, encoding="latin-1")
    y = df.TARGET_B.to_numpy()
    wide = df.drop(columns=DROP).select_dtypes(include="number")
    gift_cols = GIFT_COLS + [c for c in wide.columns if re.fullmatch(r"(RAMNT|RDATE)_\d+", c)]
    assert not set(DROP) & set(wide.columns), "target leaked into features"
    print("DONOR RETURN (real, KDD Cup 1998)")
    print(f"  lapsed donors: {len(df):,}   gave again: {y.mean():.2%}   3 random splits, mean (min to max)")

    def fit_score(X, seed):
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.3, random_state=seed, stratify=y)
        m = HistGradientBoostingClassifier(max_depth=4, learning_rate=0.04, max_iter=250,
                                           l2_regularization=1.0, random_state=seed)
        m.fit(Xtr, ytr)
        return yte, m.predict_proba(Xte)[:, 1], Xte

    rows = {"model, gift history only": [], "model, all 404 columns": [],
            "rule: most gifts first": [], "rule: most recent gift first": []}
    for seed in (0, 1, 2):
        yte, p, Xte = fit_score(wide[gift_cols], seed)
        rows["model, gift history only"].append((roc_auc_score(yte, p), top_decile_lift(yte, p)))
        for name, col in (("rule: most gifts first", "NGIFTALL"), ("rule: most recent gift first", "LASTDATE")):
            r = Xte[col].fillna(0).to_numpy()
            rows[name].append((roc_auc_score(yte, r), top_decile_lift(yte, r)))
        yte, p, _ = fit_score(wide, seed)
        rows["model, all 404 columns"].append((roc_auc_score(yte, p), top_decile_lift(yte, p)))
    print(f"  gift-history features used: {len(gift_cols)}")
    for name, vals in rows.items():
        a = np.array(vals)
        print(f"  {name:30s} AUC {a[:,0].mean():.3f}   top-tenth lift {a[:,1].mean():.2f}x ({a[:,1].min():.2f} to {a[:,1].max():.2f})")

if __name__ == "__main__":
    main()
