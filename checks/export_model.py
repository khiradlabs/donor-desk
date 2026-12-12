"""Export the trained confidence model so the offline page can use it.

    uv run export_model.py        # run in checks/, writes ../package/src/model.json

Trains exactly as match_checks.py does (same seed), then writes every tree of
the gradient boosting model as plain numbers. Also writes test vectors so the
JavaScript port can prove it gives the same similarity scores and the same
probabilities. No donor name is written: vectors use made-up strings and
feature numbers only.
"""
import json
import math
import random
from pathlib import Path

import numpy as np

import match_checks as m

OUT = Path(__file__).resolve().parent.parent / "package" / "src"


def main() -> None:
    donors, surnames = m.load_donors(m.DATA / "p2_constituents.csv")
    model, auto_at, stats = m.train(donors, surnames)

    trees = []
    for est in model.estimators_[:, 0]:
        t = est.tree_
        trees.append({"f": t.feature.tolist(), "t": t.threshold.tolist(),
                      "l": t.children_left.tolist(), "r": t.children_right.tolist(),
                      "v": t.value[:, 0, 0].tolist()})
    prior = float(model.init_.class_prior_[1])
    init = math.log(prior / (1 - prior))

    def walk(x):
        x32 = np.asarray(x, dtype=np.float32)   # scikit-learn compares float32 features
        raw = init
        for tr in trees:
            n = 0
            while tr["l"][n] != -1:
                n = tr["l"][n] if x32[tr["f"][n]] <= tr["t"][n] else tr["r"][n]
            raw += model.learning_rate * tr["v"][n]
        return 1 / (1 + math.exp(-raw))

    # Check the plain tree walk against scikit-learn on feature rows built from
    # the sample checks. Only feature numbers are kept.
    import csv
    scans = list(csv.DictReader(open(m.DATA / "p4b_check_scans.csv", newline="", encoding="utf-8")))
    rows = []
    for s in scans:
        cands = m.candidates(m.Name(s["payer_name_printed"], surnames), s["payer_zip"].strip(), donors)
        rows += [[f[k] for k in m.FEATURES] for _, f in cands]
    want = model.predict_proba(rows)[:, 1]
    got = [walk(r) for r in rows]
    worst = max(abs(a - b) for a, b in zip(want, got))
    assert worst < 1e-12, worst
    print(f"plain tree walk matches scikit-learn on {len(rows)} pairs, largest gap {worst:.1e}")

    rng = random.Random(7)
    alphabet = "ABCDEILNORST "
    sims = []
    for _ in range(400):
        a = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 14)))
        b = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 14))) if rng.random() < 0.5 \
            else "".join(c for c in a if rng.random() > 0.2) + rng.choice(alphabet)
        sims.append([a, b, m.sim(a, b)])
    step = max(len(rows) // 300, 1)
    probes = [[rows[i], float(want[i])] for i in range(0, len(rows), step)]

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "model.json").write_text(json.dumps({
        "features": m.FEATURES, "init": init, "learning_rate": model.learning_rate,
        "trees": trees, "auto_at": auto_at, "margin": m.MARGIN, "new_below": m.NEW_BELOW,
        "medium_at": m.MEDIUM_AT, "stale_days": m.STALE_DAYS, "default_appeal": m.DEFAULT_APPEAL,
        "id_confidence": m.ID_CONFIDENCE, "id_conflict_confidence": m.ID_CONFLICT_CONFIDENCE,
        "suffixes": sorted(m.SUFFIXES), "person_types": sorted(m.PERSON_TYPES),
        "held_out": {"checks": stats["held_out_checks"], "auto": stats["held_auto"],
                     "wrong": stats["held_wrong"], "levels": stats["held_levels"]},
        "trained_on": "made-up pairs built from the 906 invented sample donors",
    }, separators=(",", ":")))
    (OUT / "test_vectors.json").write_text(json.dumps({"sims": sims, "probes": probes}))
    print(f"wrote {OUT / 'model.json'} ({(OUT / 'model.json').stat().st_size // 1024} KB), "
          f"auto-match line {auto_at}")


if __name__ == "__main__":
    main()
