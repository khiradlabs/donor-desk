"""Score the local check readers against the fake checks.

    uv run evaluate.py                  # all readers that are installed
    uv run evaluate.py vision           # one reader

All numbers are from SYNTHETIC checks drawn by make_fake_checks.py. They say
nothing certain about real handwriting on real checks.

Exact match rule: text is compared after lowercasing, collapsing spaces and
dropping . , ; : ' " characters. Dates are compared as YYYY-MM-DD. Amounts are
compared as numbers.
"""
from __future__ import annotations

import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

from read_check import read_check

FAKE = Path(__file__).resolve().parent / "fake"
FIELDS = ["payer_name", "payer_address", "payee", "date", "amount_digits",
          "amount_words", "amount_words_value", "check_number", "memo"]
NAMES = {"vision": "Apple Vision, whole check then fields",
         "vision-crops": "Apple Vision, field crops one by one",
         "trocr": "TrOCR for hand-filled lines + Apple Vision for printed"}


def norm(s) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[.,;:'\"]", "", str(s or "").lower())).strip()


def num(s):
    return None if s is None else round(float(s), 2)


def truth_for(label: dict) -> dict:
    return {
        "payer_name": norm(label["payer_name"]),
        "payer_address": norm(label["payer_address"]),
        "payee": norm(label["payee"]),
        "date": label["date"],
        "amount_digits": num(label["amount"]),
        "amount_words": norm(label["amount_words_text"]),
        "amount_words_value": num(label["amount_words_value"]),
        "check_number": label["check_number"],
        "memo": norm(label["memo"]),
    }


def got_for(r: dict) -> dict:
    return {
        "payer_name": norm(r["payer_name"]),
        "payer_address": norm(r["payer_address"]),
        "payee": norm(r["payee"]),
        "date": r["date"],
        "amount_digits": num(r["amount_digits"]),
        "amount_words": norm(r["amount_words"]),
        "amount_words_value": num(r["amount_words_value"]),
        "check_number": r["check_number"],
        "memo": norm(r["memo"]),
    }


def run(reader: str, labels: list[dict]) -> dict:
    read_check(FAKE / labels[0]["file"], reader=reader)  # warm-up, not timed
    stats = {s: {"n": 0, "hit": defaultdict(int), "secs": 0.0, "wrong_amount": 0,
                 "wrong_caught": 0, "planted": 0, "planted_caught": 0,
                 "false_alarm": 0, "ok_amount": 0, "all_fields": 0, "misses": [],
                 "silent_errors": 0}
             for s in ("printed", "handwriting")}
    for label in labels:
        st = stats[label["style"]]
        t = time.perf_counter()
        result = read_check(FAKE / label["file"], reader=reader)
        st["secs"] += time.perf_counter() - t
        blob = json.dumps(result)
        assert label["strip_account_fake"] not in blob and "000000000" not in blob, \
            f"bank strip digits leaked into the output for {label['file']}"
        truth, got = truth_for(label), got_for(result)
        st["n"] += 1
        all_ok = True
        for f in FIELDS:
            if truth[f] == got[f]:
                st["hit"][f] += 1
            else:
                all_ok = False
                st["misses"].append(f"{label['file']} ({label['font']}) {f}: "
                                    f"wanted {truth[f]!r}, got {got[f]!r}")
                conf_key = "amount_words" if f == "amount_words_value" else f
                flagged = (conf_key in result["needs_review"]
                           or (f.startswith("amount") and not result["amounts_agree"]))
                if not flagged:
                    st["silent_errors"] += 1
        st["all_fields"] += all_ok
        amount_ok = truth["amount_digits"] == got["amount_digits"]
        if label["amount_mismatch"]:
            st["planted"] += 1
            st["planted_caught"] += not result["amounts_agree"]
        elif amount_ok:
            st["ok_amount"] += 1
            st["false_alarm"] += not result["amounts_agree"]
        if not amount_ok:  # counted on planted checks too
            st["wrong_amount"] += 1
            st["wrong_caught"] += not result["amounts_agree"]
    return stats


def report(reader: str, stats: dict) -> None:
    print(f"\n=== Reader: {reader} ({NAMES[reader]}) ===")
    cols = ["printed", "handwriting"]
    print(f"{'exact match per field':<34}" + "".join(f"{c + ' (n=' + str(stats[c]['n']) + ')':>20}" for c in cols))
    for f in FIELDS:
        print(f"  {f:<32}" + "".join(
            f"{str(stats[c]['hit'][f]) + ' of ' + str(stats[c]['n']):>20}" for c in cols))

    def row(name, fn):
        print(f"{name:<34}" + "".join(f"{fn(stats[c]):>20}" for c in cols))

    row("every field right", lambda s: f"{s['all_fields']} of {s['n']}")
    row("amount in digits right", lambda s: f"{s['hit']['amount_digits']} of {s['n']}")
    row("misread amounts flagged", lambda s: f"{s['wrong_caught']} of {s['wrong_amount']}")
    row("planted mismatches flagged", lambda s: f"{s['planted_caught']} of {s['planted']}")
    row("false alarms on good amounts", lambda s: f"{s['false_alarm']} of {s['ok_amount']}")
    row("wrong fields with no warning", lambda s: f"{s['silent_errors']}")
    row("seconds per check", lambda s: f"{s['secs'] / s['n']:.2f}")
    misses = stats["printed"]["misses"] + stats["handwriting"]["misses"]
    if misses:
        print("  misses:")
        for m in misses:
            print("   -", m)


def main() -> None:
    labels = json.loads((FAKE / "labels.json").read_text())["checks"]
    readers = sys.argv[1:] or ["vision", "vision-crops", "trocr"]
    print(f"SYNTHETIC DATA: {len(labels)} fake checks from make_fake_checks.py. "
          "Not a measure of real checks.")
    print("'misread amounts flagged' = the digits were read wrong and amounts_agree was false.")
    print("'planted mismatches' = fake checks whose digits and words differ on purpose.")
    results = {}
    for reader in readers:
        try:
            stats = run(reader, labels)
        except ImportError as e:
            print(f"\n=== Reader: {reader} skipped, not installed ({e.name}). "
                  "Install with: uv sync --group trocr ===")
            continue
        report(reader, stats)
        results[reader] = {s: {**v, "hit": dict(v["hit"])} for s, v in stats.items()}
    (FAKE / "eval_results.json").write_text(json.dumps(results, indent=2))
    print("\nBank strip check: no output contained the fake routing or account digits.")


if __name__ == "__main__":
    main()
