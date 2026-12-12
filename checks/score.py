"""Score the frozen matcher output against the food bank's answer key.
Run once, after match_checks.py is finished. This is the only file that opens
the answer key.

    uv run score.py [--matches FILE] [--key FILE]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
from collections import Counter
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--matches", type=Path, default=ROOT / "artifacts" / "check_matches.csv")
    ap.add_argument("--key", type=Path,
                    default=ROOT / "data" / "mcfb" / "answer-keys" / "p4b_ANSWER_KEY_check_matches.csv")
    args = ap.parse_args()
    ours = {r["scan_id"]: r for r in csv.DictReader(open(args.matches, newline="", encoding="utf-8"))}
    key = {r["scan_id"]: r for r in csv.DictReader(open(args.key, newline="", encoding="utf-8"))}
    assert set(ours) == set(key), "scan IDs differ between output and key"

    print(f"matcher code {sha(HERE / 'match_checks.py')}  output {sha(args.matches)}  checks {len(key)}")
    tiers = ["barcode", "slip_id", "name_zip", "new"]
    t = {k: Counter() for k in tiers}
    wrong_auto, wrong_sugg = [], []
    appeal_ok = amount_ok = 0
    for sid, k in key.items():
        o = ours[sid]
        right = o["suggested_constituent_id"].strip() == k["true_constituent_id"].strip()
        auto = o["needs_review"] == "no"
        c = t[o["tier"]]
        c["n"] += 1
        c["right"] += right
        if auto:
            c["auto_right" if right else "auto_wrong"] += 1
            if not right:
                wrong_auto.append((sid, o, k))
        else:
            c["review_right" if right else "review_wrong"] += 1
            if not right:
                wrong_sugg.append((sid, o, k))
        appeal_ok += o["appeal_code"].strip() == k["appeal_code"].strip()
        try:
            amount_ok += Decimal(o["amount_to_record"]) == Decimal(k["amount_to_record"])
        except Exception:
            pass

    head = ["tier", "checks", "suggestion right", "ready+right", "ready+WRONG",
            "review, suggestion right", "review, suggestion wrong"]
    print("  ".join(f"{h:>14}" if i else f"{h:<9}" for i, h in enumerate(head)))
    tot = Counter()
    for name in tiers + ["ALL"]:
        c = tot if name == "ALL" else t[name]
        if name != "ALL":
            tot.update(c)
        vals = [c["n"], c["right"], c["auto_right"], c["auto_wrong"], c["review_right"], c["review_wrong"]]
        print(f"{name:<9}" + "".join(f"{v:>16}" for v in vals))
    n = len(key)
    print(f"\ncorrect suggestions (donor ID or NEW): {tot['right']} of {n}")
    print(f"WRONG AUTO-MATCHES (marked ready, wrong donor): {tot['auto_wrong']} of "
          f"{tot['auto_right'] + tot['auto_wrong']} marked ready")
    print(f"sent to a person: {tot['review_right'] + tot['review_wrong']} of {n} "
          f"({tot['review_right']} with the right suggestion)")
    print(f"appeal code right: {appeal_ok} of {n}    amount to record right: {amount_ok} of {n}")
    # Level accuracy for the report page. Counts only, tied to this exact output.
    import json
    levels: dict[str, list[int]] = {}
    for sid, k in key.items():
        o = ours[sid]
        pair = levels.setdefault(o.get("match_confidence_level", "") or "unlabelled", [0, 0])
        pair[0] += o["suggested_constituent_id"].strip() == k["true_constituent_id"].strip()
        pair[1] += 1
    print("suggestion right by match level: " + ", ".join(f"{k} {v[0]} of {v[1]}" for k, v in levels.items()))
    if args.matches == ROOT / "artifacts" / "check_matches.csv" and "ANSWER_KEY" in args.key.name:
        (HERE / "level_scores.json").write_text(json.dumps(
            {"output_hash": sha(args.matches), "levels": levels}, indent=2))
    for label, rows in (("wrong auto-matches", wrong_auto), ("wrong suggestions sent to review", wrong_sugg)):
        if rows:
            print(f"\n{label}:")
            for sid, o, k in rows:
                print(f"  {sid}: suggested {o['suggested_constituent_id']} ({o['tier']}, {o['confidence'] or 'no number'}), "
                      f"key says {k['true_constituent_id']}. Key note: {k.get('why_tricky', '')}")


if __name__ == "__main__":
    main()
