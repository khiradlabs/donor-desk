"""Match mailed checks to donor IDs. Plain code on this laptop: no API call,
no network, no donor name sent anywhere. Names are read from the two input
files, used in memory, and never written to the outputs (IDs only).

    uv run match_checks.py
    uv run match_checks.py --scans FILE --donors FILE --appeals FILE --out-dir DIR

Tiers, strongest first:
  barcode   donor ID from the reply slip barcode, and the printed name agrees
  slip_id   donor ID printed on the reply slip, and the printed name agrees
  name_zip  no usable ID: printed name and ZIP compared with every donor
  new       no donor is close enough: suggest NEW
An ID whose donor record does not fit the printed name is flagged and is never
matched without a person. The ID stays as the suggestion at confidence 0.50,
and the reason names the nearest record by name.

Confidence for the name_zip tier is the probability from a small scikit-learn
model. It is trained on pairs made by damaging names from the donor file
itself (initials, middle initials, one spouse only, swapped order, typos,
family trust, wrong ZIP). The answer key is never read here.

The tool writes a list for staff. It changes no donor record.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import html
import random
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "data" / "mcfb"
SEED = 20261212

# Fixed choices, made before any scoring.
ID_CONFIDENCE = {"barcode": 0.99, "slip_id": 0.97}
ID_CONFLICT_CONFIDENCE = 0.50   # slip ID present but the printed name differs
MARGIN = 0.25             # top candidate must beat the runner-up by this much
NEW_BELOW = 0.30          # best candidate under this -> suggest NEW
MAX_WRONG_AUTO = 0.005    # target share of wrong auto-matches on held-out data
MIN_AUTO = 0.80           # never auto-match under this, whatever calibration says
STALE_DAYS = 180          # a US check is usually stale after about six months
DEFAULT_APPEAL = "UNSOL"  # used when no reply slip came back
MEDIUM_AT = 0.60          # display only: splits Medium from Low, changes no decision
LEVELS = ["High", "Medium", "Low", "No match found"]
LEVEL_SCORES = HERE / "level_scores.json"   # written by score.py, shown in the report only


def level_of(tier: str, conf: float, auto_at: float) -> str:
    """Plain label for the donor-match probability. Display only."""
    if tier == "new":
        return "No match found"
    return "High" if conf >= auto_at else "Medium" if conf >= MEDIUM_AT else "Low"


# What disagrees between the scanned fields themselves, by flag wording.
FIELD_ISSUES = [("differs from written amount", "amount in numbers against amount in words"),
                ("different name", "slip ID against printed name"),
                ("printed slip ID", "barcode ID against printed slip ID"),
                ("no reply slip", "reply slip missing"),
                ("slip has no appeal", "appeal code missing on slip"),
                ("appeal", "appeal code"),
                ("stale check", "check date"), ("dated after", "check date"),
                ("date could not", "check date"), ("amount could not", "amount unreadable"),
                ("barcode could not", "barcode unreadable"), ("not in the donor file", "slip ID not in donor file")]

SUFFIXES = {"FAMILY", "TRUST", "LIVING", "REVOCABLE", "ESTATE", "LLC", "INC",
            "CO", "CORP", "COMPANY", "LTD", "LP", "LLP", "PLLC", "PC", "THE",
            "FOUNDATION", "FUND", "OF", "MR", "MRS", "MS", "DR", "JR", "SR",
            "II", "III"}
PERSON_TYPES = {"Individual", "Household"}
FEATURES = ["name_score", "surname_sim", "first_sim", "frac_exact", "frac_fuzzy",
            "initial_match", "has_initial_only", "donor_covered", "n_check",
            "n_donor", "zip_equal", "zip3_equal", "surname_only", "whole_sim",
            "twins", "twins_same_zip", "donor_is_person"]


# ---------------------------------------------------------------- names ----

@lru_cache(maxsize=None)
def sim(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return 1.0 if a == b else difflib.SequenceMatcher(None, a, b).ratio()


class Name:
    """A printed name broken into people: (first, surname). first may be a
    single letter (an initial) or empty (surname only, as on a family trust)."""

    def __init__(self, text: str, surnames: frozenset[str] = frozenset()):
        up = re.sub(r"[^A-Z0-9&,\s]", " ", (text or "").upper().replace(" AND ", " & "))
        self.whole = " ".join(t for t in re.sub(r"[&,]", " ", up).split() if t not in SUFFIXES)
        self.had_suffix = any(t in SUFFIXES for t in re.sub(r"[&,]", " ", up).split())
        self.people: list[tuple[str, str]] = []
        for part in up.split("&"):
            comma = "," in part
            toks = [t for t in part.replace(",", " ").split() if t not in SUFFIXES]
            if not toks:
                continue
            if len(toks) == 1:
                self.people.append(("", toks[0]) if (self.had_suffix or toks[0] in surnames)
                                   else (toks[0], ""))
                continue
            # "SURNAME, FIRST" or "SURNAME FIRST": put the surname last.
            if comma or (toks[0] in surnames and toks[-1] not in surnames):
                toks = toks[1:] + toks[:1]
            self.people.append((toks[0], toks[-1]))
        # "KAI & REMY MISTFLOWER": the first spouse takes the shared surname.
        last = next((s for _, s in reversed(self.people) if s), "")
        self.people = [(f, s or last) for f, s in self.people]
        self.surname_only = bool(self.people) and all(not f for f, _ in self.people)


def person_score(cp, dp) -> tuple[float, str]:
    """How well one printed person fits one donor person, and the kind of fit."""
    (cf, cs), (df, ds) = cp, dp
    ss = sim(cs, ds)
    if not cf:
        return 0.3 * ss, "surname"
    if len(cf) == 1:
        return (0.7 * ss, "initial") if df[:1] == cf else (0.0, "none")
    fs = sim(cf, df)
    if fs == 1.0 and ss == 1.0:
        return 1.0, "exact"
    return fs * ss, ("fuzzy" if fs >= 0.8 and ss >= 0.8 else "none")


def pair_features(c: Name, czip: str, d: dict) -> dict:
    dn: Name = d["name"]
    best = []
    for cp in c.people:
        scored = [person_score(cp, dp) + (i,) for i, dp in enumerate(dn.people)] or [(0.0, "none", -1)]
        best.append(max(scored))
    n = max(len(best), 1)
    kinds = [k for _, k, _ in best]
    covered = {i for s, k, i in best if k != "none" and i >= 0}
    return {
        "name_score": sum(s for s, _, _ in best) / n,
        "surname_sim": max((sim(cs, ds) for _, cs in c.people for _, ds in dn.people), default=0.0),
        "first_sim": max((sim(cf, df) for cf, _ in c.people for df, _ in dn.people
                          if len(cf) > 1), default=0.0),
        "frac_exact": kinds.count("exact") / n,
        "frac_fuzzy": (kinds.count("exact") + kinds.count("fuzzy")) / n,
        "initial_match": float("initial" in kinds),
        "has_initial_only": float(any(len(f) == 1 for f, _ in c.people)),
        "donor_covered": len(covered) / max(len(dn.people), 1),
        "n_check": float(len(c.people)),
        "n_donor": float(len(dn.people)),
        "zip_equal": float(bool(czip) and czip == d["zip"]),
        "zip3_equal": float(bool(czip) and czip[:3] == d["zip"][:3]),
        "surname_only": float(c.surname_only),
        "whole_sim": sim(c.whole, dn.whole),
        "donor_is_person": float(d["is_person"]),
    }


def candidates(c: Name, czip: str, pool: list[dict]) -> list[tuple[dict, dict]]:
    """Donors worth scoring, each with its features. 'twins' counts the other
    donors whose name fits the check at least as well."""
    out = []
    for d in pool:
        if d["is_person"]:
            if not any(sim(cs, ds) >= 0.75 for _, cs in c.people for _, ds in d["name"].people):
                continue
        elif sim(c.whole, d["name"].whole) < 0.6:
            continue
        out.append((d, pair_features(c, czip, d)))
    for d, f in out:
        rivals = [g for e, g in out if e is not d and g["name_score"] >= f["name_score"] - 0.02
                  and g["name_score"] > 0]
        f["twins"] = float(min(len(rivals), 10))
        f["twins_same_zip"] = float(min(sum(g["zip_equal"] for g in rivals), 10))
    return out


# ------------------------------------------------------------ training ----

def _typo(rng: random.Random, word: str) -> str:
    if len(word) < 4:
        return word
    i = rng.randrange(1, len(word) - 1)
    kind = rng.choice(["drop", "swap", "sub", "double"])
    if kind == "drop":
        return word[:i] + word[i + 1:]
    if kind == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    if kind == "sub":
        return word[:i] + rng.choice("AEIOULNRST") + word[i + 1:]
    return word[:i] + word[i] + word[i:]


def corrupt(rng: random.Random, donor: dict, zips: list[str]) -> tuple[str, str]:
    """Print a donor's name the way a check might show it."""
    people = [list(p) for p in donor["name"].people]
    zipc = donor["zip"] if rng.random() > 0.12 else rng.choice(zips)
    if not donor["is_person"] or not people:
        text = donor["display_name"].upper()
        if rng.random() < 0.4:
            text += rng.choice([" LLC", " INC", " CO"])
        if rng.random() < 0.2:
            text = _typo(rng, text)
        return text, zipc
    if len(people) == 2:
        r = rng.random()
        if r < 0.25:
            people = [rng.choice(people)]          # one spouse only
        elif r < 0.45:
            people.reverse()                        # swapped order
    r = rng.random()
    if r < 0.10:                                    # family trust
        return f"{people[0][1]} FAMILY TRUST", zipc
    out = []
    for first, last in people:
        r = rng.random()
        if r < 0.15:
            first = f"{first[0]}."                  # initial only
        elif r < 0.30:
            first = f"{first} {rng.choice('ABCDEJKLMRST')}"   # added middle initial
        elif r < 0.38:
            first = _typo(rng, first)
        if rng.random() < 0.07:
            last = _typo(rng, last)
        out.append((first, last))
    r = rng.random()
    if len(out) == 2 and r < 0.2 and out[0][1] == out[1][1]:
        return f"{out[0][0]} & {out[1][0]} {out[1][1]}", zipc
    if len(out) == 1 and r < 0.08:
        return f"{out[0][1]}, {out[0][0]}", zipc    # surname first
    return " & ".join(f"{f} {l}" for f, l in out), zipc


def stranger(rng: random.Random, firsts: list[str], lasts: list[str], zips: list[str]):
    """A person who is not in the donor file but has a local-sounding name."""
    first = rng.choice(firsts)
    if rng.random() < 0.15:
        first = f"{first[0]}."
    return f"{first} {rng.choice(lasts)}", rng.choice(zips)


def synthetic_cases(rng, donors_subset, pool, surnames, firsts, lasts, zips, per_donor=3):
    """(printed name, zip, true donor or None, pool to search)."""
    cases = []
    for d in donors_subset:
        for _ in range(per_donor):
            text, z = corrupt(rng, d, zips)
            if rng.random() < 0.2:      # the donor is missing from the file
                cases.append((text, z, None, [p for p in pool if p is not d]))
            else:
                cases.append((text, z, d, pool))
    for _ in range(len(donors_subset)):
        text, z = stranger(rng, firsts, lasts, zips)
        twin = {Name(text, surnames).whole}
        cases.append((text, z, None, [p for p in pool if p["name"].whole not in twin]))
    return cases


def decide(scored: list[tuple[dict, float]], auto_at: float):
    """scored = [(donor, probability)] best first. Returns (kind, donor, p, p2)."""
    if not scored:
        return "new", None, 0.0, 0.0
    (d, p), p2 = scored[0], (scored[1][1] if len(scored) > 1 else 0.0)
    if p < NEW_BELOW:
        return "new", d, p, p2
    if p >= auto_at and p - p2 >= MARGIN:
        return "auto", d, p, p2
    return "review", d, p, p2


def train(donors: list[dict], surnames: frozenset[str], log=print):
    from sklearn.ensemble import GradientBoostingClassifier

    rng = random.Random(SEED)
    zips = sorted({d["zip"] for d in donors if d["zip"]})
    firsts = sorted({f for d in donors if d["is_person"] for f, _ in d["name"].people if f})
    lasts = sorted(surnames)
    shuffled = donors[:]
    rng.shuffle(shuffled)
    cut = int(len(shuffled) * 0.8)

    def rows(cases):
        X, y, groups = [], [], []
        for text, z, truth, pool in cases:
            name = Name(text, surnames)
            cands = candidates(name, z, pool)
            X += [[f[k] for k in FEATURES] for _, f in cands]
            y += [int(d is truth) for d, _ in cands]
            groups.append((truth, cands))
        return X, y, groups

    Xtr, ytr, _ = rows(synthetic_cases(rng, shuffled[:cut], donors, surnames, firsts, lasts, zips))
    model = GradientBoostingClassifier(n_estimators=150, max_depth=3, learning_rate=0.1,
                                       subsample=0.8, random_state=SEED)
    model.fit(Xtr, ytr)

    # Calibrate the auto-match threshold on donors the model never saw.
    _, _, held = rows(synthetic_cases(rng, shuffled[cut:], donors, surnames, firsts, lasts, zips,
                                      per_donor=6))
    scored_cases = []
    for truth, cands in held:
        probs = model.predict_proba([[f[k] for k in FEATURES] for _, f in cands])[:, 1] if cands else []
        scored_cases.append((truth, sorted(zip((d for d, _ in cands), probs), key=lambda t: -t[1])))
    auto_at, table = 0.99, []
    for t in [x / 100 for x in range(99, 49, -1)]:
        auto = wrong = 0
        for truth, scored in scored_cases:
            kind, d, _, _ = decide(scored, t)
            if kind == "auto":
                auto += 1
                wrong += d is not truth
        table.append((t, auto, wrong))
        if t >= MIN_AUTO and auto and wrong / auto <= MAX_WRONG_AUTO:
            auto_at = t
    chosen = next(r for r in table if r[0] == auto_at)
    n = len(scored_cases)
    new_right = sum(1 for truth, s in scored_cases if truth is None and decide(s, auto_at)[0] != "auto")
    new_total = sum(1 for truth, _ in scored_cases if truth is None)
    log(f"trained on {len(ytr)} made-up pairs ({sum(ytr)} true) from {cut} donors")
    log(f"held-out test, {n} made-up checks from {len(shuffled) - cut} unseen donors: "
        f"auto-match threshold {auto_at:.2f} -> {chosen[1]} auto-matched, {chosen[2]} of them wrong; "
        f"{new_right} of {new_total} not-in-file payers kept away from auto-match")
    by_level = {k: [0, 0] for k in LEVELS}
    for truth, scored in scored_cases:
        if not scored or scored[0][1] < NEW_BELOW:
            lvl, right = "No match found", truth is None
        else:
            lvl, right = level_of("name_zip", scored[0][1], auto_at), scored[0][0] is truth
        by_level[lvl][0] += right
        by_level[lvl][1] += 1
    return model, auto_at, {"pairs": len(ytr), "held_out_checks": n, "held_auto": chosen[1],
                            "held_wrong": chosen[2], "threshold": auto_at, "held_levels": by_level}


# ------------------------------------------------------------- matching ----

def money(text: str):
    try:
        return Decimal(re.sub(r"[$,\s]", "", text or "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        from common import words_to_amount  # amount written in words
        v = words_to_amount(text or "")
        return None if v is None else Decimal(str(v)).quantize(Decimal("0.01"))


def name_agrees(c: Name, d: dict) -> bool:
    """Does the printed name fit this donor record? One spouse, an initial or a
    family trust with the right surname all count. A different first name with
    the same surname does not."""
    if not d["is_person"]:
        return sim(c.whole, d["name"].whole) >= 0.8
    for cp in c.people:
        fits = [person_score(cp, dp) for dp in d["name"].people]
        if any(k in ("exact", "fuzzy", "initial") for _, k in fits):
            return True
        if not cp[0] and any(sim(cp[1], ds) >= 0.85 for _, ds in d["name"].people):
            return True
    return False


def load_donors(path: Path):
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    surnames = frozenset(
        tok for r in rows if r["constituent_type"] in PERSON_TYPES
        for part in r["display_name"].upper().split("&") for tok in part.split()[-1:])
    donors = [{"id": r["constituent_id"], "display_name": r["display_name"],
               "zip": r["zip"].strip(), "is_person": r["constituent_type"] in PERSON_TYPES,
               "dns": r.get("do_not_solicit", "").strip().lower() == "yes",
               "name": Name(r["display_name"], surnames)} for r in rows]
    return donors, surnames


def match_all(scans, donors, surnames, appeals, model, auto_at):
    by_id = {d["id"]: d for d in donors}
    results = []
    for s in scans:
        flags, reason = [], ""
        name = Name(s["payer_name_printed"], surnames)
        czip = s["payer_zip"].strip()

        bar = re.fullmatch(r"\*?([A-Za-z]\d+)\|([^*|]*)\*?", s["reply_slip_barcode"].strip())
        bar_id, bar_appeal = (bar.group(1).upper(), bar.group(2).strip()) if bar else ("", "")
        if s["reply_slip_barcode"].strip() and not bar:
            flags.append("barcode could not be read")
        slip_id = s["reply_slip_id_printed"].strip().upper()
        if bar_id and slip_id and bar_id != slip_id:
            flags.append(f"barcode ID {bar_id} and printed slip ID {slip_id} differ")

        cands = candidates(name, czip, donors)
        probs = model.predict_proba([[f[k] for k in FEATURES] for _, f in cands])[:, 1] if cands else []
        scored = sorted(zip((d for d, _ in cands), (float(p) for p in probs)), key=lambda t: -t[1])
        kind, best, p, p2 = decide(scored, auto_at)

        suggested, tier, conf, auto = "NEW", "new", 0.0, False
        id_conflict = bool(bar_id and slip_id and bar_id != slip_id)
        used_id, conflict = "", None
        for tname, cid in (("barcode", bar_id), ("slip_id", slip_id)):
            if not cid:
                continue
            donor = by_id.get(cid)
            if donor is None:
                flags.append(f"{tname.replace('_', ' ')} {cid} is not in the donor file")
                continue
            if name_agrees(name, donor):
                suggested, tier, conf, used_id = cid, tname, ID_CONFIDENCE[tname], cid
                auto = not id_conflict
                reason = (f"{'Barcode' if tname == 'barcode' else 'Printed slip ID'} gives {cid} "
                          "and the printed name fits that record")
                break
            flags.append(f"{'barcode' if tname == 'barcode' else 'slip'} ID {cid} belongs to a "
                         "record with a different name")
            conflict = conflict or (tname, donor)
        if not used_id and conflict:
            # The slip carries an ID but the printed name does not fit it. Keep
            # the ID as the suggestion, never as a match: a person decides.
            tname, donor = conflict
            suggested, tier, conf = donor["id"], tname, ID_CONFLICT_CONFIDENCE
            same_first = any(cf and cf == df for cf, _ in name.people for df, _ in donor["name"].people)
            same_zip = bool(czip) and czip == donor["zip"]
            shared = " and ".join(x for x, ok in (("first name", same_first), ("ZIP", same_zip)) if ok)
            reason = (f"Slip points to {donor['id']} but the printed name differs"
                      + (f"; {shared} match, so this may be a name change" if shared else "")
                      + (f"; by name alone the nearest record is {best['id']} ({p:.0%})"
                         if best and p >= NEW_BELOW and best is not donor else
                         "; by name alone no record is close, so this may be a new donor"))
        elif not used_id:
            if kind == "new":
                suggested, tier, conf = "NEW", "new", round(1 - p, 3)
                reason = ("No donor record is close to the printed name and ZIP"
                          + (f" (nearest {best['id']} at {p:.0%})" if best else ""))
                flags.append("possible new donor")
            else:
                suggested, tier, conf = best["id"], "name_zip", round(p, 3)
                zip_note = "same ZIP" if best["zip"] == czip else "different ZIP"
                auto = kind == "auto" and not any("ID" in f for f in flags)
                if auto:
                    reason = f"Printed name fits {best['id']}, {zip_note}, no close second record"
                else:
                    rival = (f"; {scored[1][0]['id']} is also possible ({p2:.0%})"
                             if len(scored) > 1 and p2 >= 0.05 else "")
                    reason = f"Printed name is closest to {best['id']} ({p:.0%}, {zip_note}){rival}"
                    flags.append("name match is not certain")

        # Appeal
        slip = s["reply_slip_present"].strip().lower() == "yes"
        slip_appeal = s["reply_slip_appeal_code"].strip()
        appeal = bar_appeal or slip_appeal
        if bar_appeal and slip_appeal and bar_appeal != slip_appeal:
            flags.append(f"barcode appeal {bar_appeal} and slip appeal {slip_appeal} differ")
        if not slip:
            flags.append(f"no reply slip, appeal set to {DEFAULT_APPEAL}")
            appeal = appeal or DEFAULT_APPEAL
        elif not appeal:
            flags.append(f"slip has no appeal code, appeal set to {DEFAULT_APPEAL}")
            appeal = DEFAULT_APPEAL
        elif appeal not in appeals:
            flags.append(f"appeal code {appeal} is not in the appeals list")

        # Amount: record the written amount, flag a difference.
        num, written = money(s["amount_numeric"]), money(s["amount_written"])
        amount = written if written is not None else num
        if written is None or num is None:
            flags.append("an amount could not be read")
        elif num != written:
            flags.append(f"amount in numbers {num} differs from written amount {written}, "
                         "written amount recorded")

        # Check date
        try:
            age = (date.fromisoformat(s["deposit_date"]) - date.fromisoformat(s["check_date"])).days
            if age > STALE_DAYS:
                flags.append(f"stale check, dated {age} days before deposit")
            elif age < 0:
                flags.append("check is dated after the deposit date")
        except ValueError:
            flags.append("check date could not be read")

        if suggested != "NEW" and by_id[suggested]["dns"]:
            flags.append(f"{suggested} is marked do not solicit")

        note = s["reply_slip_handwritten"].strip().lower()
        slip_note = ("" if not note else "address change" if "address" in note
                     else "asks about monthly giving" if "monthly" in note
                     else "asks for no more mail" if "no more mail" in note
                     else "gift designation written on slip" if note.startswith("use for")
                     else "handwritten note on slip, read it")

        results.append({"_conf_raw": float(conf),
                        "scan_id": s["scan_id"], "suggested_constituent_id": suggested,
                        "confidence": f"{int(conf * 100 + 1e-9) / 100:.2f}",  # rounded down, never up
                        "tier": tier, "appeal_code": appeal,
                        "amount_to_record": "" if amount is None else f"{amount:.2f}",
                        "_auto": auto, "_reason": reason, "_flags": flags, "slip_note": slip_note,
                        "_dupkey": (s["check_number"].strip(), name.whole, str(num))})

    # Possible duplicates: same check number with the same payer or amount.
    seen = defaultdict(list)
    for r in results:
        seen[r["_dupkey"][0]].append(r)
    for group in seen.values():
        for r in group:
            twins = [o["scan_id"] for o in group if o is not r and
                     (o["_dupkey"][1] == r["_dupkey"][1] or o["_dupkey"][2] == r["_dupkey"][2])]
            if twins:
                r["_flags"].append("possible duplicate of " + ", ".join(twins))

    for r in results:
        review = bool(r["_flags"]) or not r["_auto"]
        r["needs_review"] = "yes" if review else "no"
        shown = [f for f in r["_flags"] if not (r["_reason"].startswith("Slip points")
                                                and "different name" in f)]
        r["reason"] = "; ".join(([r["_reason"]] if r["_reason"] else []) +
                                [f[0].upper() + f[1:] for f in shown])
        r["flags"] = " | ".join(r["_flags"])
        r["status"] = "Needs a person" if review else "Ready to enter"
        r["match_confidence_level"] = level_of(r["tier"], r["_conf_raw"], auto_at)
        if r["tier"] == "new":
            r["confidence"] = ""
        issues = []
        for f in r["_flags"]:
            hit = next((label for key, label in FIELD_ISSUES if key in f), None)
            if hit and hit not in issues:
                issues.append(hit)
        r["fields_agree"] = "no" if issues else "yes"
        r["fields_note"] = "; ".join(issues)
    return results


# --------------------------------------------------------------- output ----

COLUMNS = ["scan_id", "suggested_constituent_id", "confidence", "match_confidence_level", "tier",
           "appeal_code", "amount_to_record", "status", "needs_review", "fields_agree",
           "fields_note", "reason", "slip_note"]
TIER_LABEL = {"barcode": "Barcode donor ID", "slip_id": "Printed slip ID",
              "name_zip": "Name and ZIP", "new": "Suggested NEW"}


def write_report(results, path: Path, stats: dict) -> None:
    e = html.escape
    n = len(results)
    ready = [r for r in results if r["needs_review"] == "no"]
    review = [r for r in results if r["needs_review"] == "yes"]
    tiers = Counter(r["tier"] for r in results)
    tier_ready = Counter(r["tier"] for r in ready)
    notes = [r for r in results if r["slip_note"]]

    def table(rows, cols, heads):
        body = "".join("<tr>" + "".join(f"<td>{e(str(r[c]))}</td>" for c in cols) + "</tr>" for r in rows)
        return ('<table class="rows"><thead><tr>' + "".join(f"<th>{e(h)}</th>" for h in heads)
                + f"</tr></thead><tbody>{body}</tbody></table>")

    lv = Counter(r["match_confidence_level"] for r in results)
    lv_ready = Counter(r["match_confidence_level"] for r in ready)
    meaning = {"High": f"Donor-match probability {stats['threshold']:.0%} or more",
               "Medium": f"{MEDIUM_AT:.0%} to under {stats['threshold']:.0%}",
               "Low": f"Under {MEDIUM_AT:.0%}", "No match found": "No donor record is close; suggested NEW"}

    def share(pair):
        if not pair or not pair[1]:
            return "none in this set"
        pct = 100 * pair[0] / pair[1]
        return f"{pair[0]} of {pair[1]} ({pct:.0f}%)" if pct == int(pct) else f"{pair[0]} of {pair[1]} ({pct:.1f}%)"

    sample = stats.get("sample_levels")
    level_rows = "".join(
        f"<tr><td><b>{e(k)}</b></td><td>{e(meaning[k])}</td><td>{lv[k]}</td><td>{lv_ready[k]}</td>"
        f"<td>{e(share(stats['held_levels'].get(k)))}</td>"
        f"<td>{e(share(sample.get(k)) if sample else 'not scored yet, run score.py')}</td></tr>"
        for k in LEVELS)
    for r in results:
        r["_fields"] = "Agree" if r["fields_agree"] == "yes" else "Issue: " + r["fields_note"]
        r["_conf"] = (f"{r['match_confidence_level']} ({float(r['confidence']):.0%})"
                      if r["confidence"] else r["match_confidence_level"])
    tier_rows = "".join(
        f"<tr><td>{e(TIER_LABEL[t])}</td><td>{tiers[t]}</td><td>{tier_ready[t]}</td>"
        f"<td>{tiers[t] - tier_ready[t]}</td></tr>" for t in TIER_LABEL)
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mailed checks: match list</title>
<style>
body{{font-family:-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;font-size:16px;line-height:1.5;color:#1c2430;background:#f6f7f9;margin:0}}
main{{max-width:1100px;margin:0 auto;padding:24px 20px 60px}}
h1{{font-size:1.7rem;margin:.2em 0}} h2{{font-size:1.25rem;margin:1.8em 0 .5em}}
.label{{background:#fff3cd;border:2px solid #b58900;color:#5c4400;font-weight:700;padding:10px 14px;border-radius:6px;display:inline-block}}
.cards{{display:flex;flex-wrap:wrap;gap:14px;margin:18px 0}}
.card{{background:#fff;border:1px solid #d5dae1;border-radius:8px;padding:14px 18px;flex:1 1 200px}}
.card b{{display:block;font-size:2rem;line-height:1.2}}
.ok b{{color:#1b6e3c}} .person b{{color:#a13d00}}
.scroll{{overflow-x:auto;background:#fff;border:1px solid #d5dae1;border-radius:8px}}
table{{border-collapse:collapse;width:100%}}
th,td{{text-align:left;padding:8px 12px;border-bottom:1px solid #e3e7ec;vertical-align:top}}
th{{background:#eef1f5;font-size:.9rem}} td:first-child,.rows td:nth-child(2),.rows td:nth-child(5){{white-space:nowrap}}
p.small{{color:#4a5565;font-size:.95rem;max-width:75ch}}
@media print{{body{{background:#fff}} .scroll{{border:0;overflow:visible}}}}
</style></head><body><main>
<p class="label">Sample data, all invented. No real donor or check is in this report.</p>
<h1>Mailed checks: match list</h1>
<p class="small">{n} scanned checks were compared with the donor file on this computer. Nothing was sent to Claude or to any outside service. This page shows donor IDs only. It is a list for staff: it changes no record in Raiser's Edge.</p>
<div class="cards">
<div class="card"><b>{n}</b>checks in these batches</div>
<div class="card ok"><b>{len(ready)}</b>matched, ready to enter</div>
<div class="card person"><b>{len(review)}</b>need a person</div>
</div>
<h2>How each check was matched</h2>
<div class="scroll"><table><thead><tr><th>Tier</th><th>Checks</th><th>Ready to enter</th><th>Need a person</th></tr></thead><tbody>{tier_rows}</tbody></table></div>
<p class="small">Barcode and printed slip IDs are trusted only when the name printed on the check fits that donor record. For checks with no ID, a small model compares the printed name and ZIP with every donor. It was trained on {stats['pairs']:,} made-up pairs built by damaging names from the donor file. A name match is marked ready only at {stats['threshold']:.0%} confidence or more with no close second record. On {stats['held_out_checks']:,} made-up test checks that rule made {stats['held_wrong']} wrong matches out of {stats['held_auto']:,}.</p>
<h2>What the levels mean</h2>
<div class="scroll"><table><thead><tr><th>Match level</th><th>Meaning</th><th>Checks in this batch</th><th>Of those, ready to enter</th><th>Suggestion right on {stats['held_out_checks']:,} made-up test checks</th><th>Suggestion right on these {n} sample checks, measured after the freeze</th></tr></thead><tbody>{level_rows}</tbody></table></div>
<p class="small">The match level says how sure the tool is about <b>which donor</b>. It does not say the check is ready. A High match still goes to a person when the scanned fields disagree, for example the amount in numbers against the amount in words. NEW suggestions always go to a person. "Scanned fields" says whether the fields on the scan agree with each other. That is the only statement this tool can make about the scan itself, because the sample file carries no scanner confidence. The last column was measured once against the answer key after the matcher was frozen. No threshold was tuned on the answer key. The {MEDIUM_AT:.0%} line between Medium and Low is for display only.</p>
<h2>Review list: {len(review)} checks for a person</h2>
<div class="scroll">{table(review, ["scan_id", "suggested_constituent_id", "_conf", "_fields", "appeal_code", "amount_to_record", "reason"], ["Scan", "Suggested donor ID", "Match level", "Scanned fields", "Appeal", "Amount to record", "Why a person should look"])}</div>
<h2>Notes written on reply slips: {len(notes)}</h2>
<p class="small">These are follow-ups for staff, separate from the match. The words are not copied here; read the slip.</p>
<div class="scroll">{table(notes, ["scan_id", "suggested_constituent_id", "slip_note"], ["Scan", "Suggested donor ID", "Kind of note"])}</div>
<h2>Ready to enter: {len(ready)} checks</h2>
<div class="scroll">{table(ready, ["scan_id", "suggested_constituent_id", "_conf", "_fields", "appeal_code", "amount_to_record", "reason"], ["Scan", "Donor ID", "Match level", "Scanned fields", "Appeal", "Amount to record", "Basis"])}</div>
</main></body></html>
"""
    path.write_text(page, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scans", type=Path, default=DATA / "p4b_check_scans.csv")
    ap.add_argument("--donors", type=Path, default=DATA / "p2_constituents.csv")
    ap.add_argument("--appeals", type=Path, default=DATA / "p2_appeals.csv")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "artifacts")
    args = ap.parse_args()

    donors, surnames = load_donors(args.donors)
    scans = list(csv.DictReader(open(args.scans, newline="", encoding="utf-8")))
    appeals = {r["appeal_code"].strip() for r in csv.DictReader(open(args.appeals, newline="", encoding="utf-8"))}
    model, auto_at, stats = train(donors, surnames)
    results = match_all(scans, donors, surnames, appeals, model, auto_at)

    args.out_dir.mkdir(exist_ok=True)
    out_csv, out_html = args.out_dir / "check_matches.csv", args.out_dir / "check_report.html"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)
    # Display only: level accuracy that score.py measured on this exact output.
    # Read after every decision is made and written; it cannot change a match.
    import hashlib
    import json
    digest = hashlib.sha256(out_csv.read_bytes()).hexdigest()[:12]
    if LEVEL_SCORES.exists():
        saved = json.loads(LEVEL_SCORES.read_text())
        if saved.get("output_hash") == digest:
            stats["sample_levels"] = saved["levels"]
    write_report(results, out_html, stats)

    # Guard: no donor or payer name may reach the outputs.
    words = {t for d in donors if d["is_person"] for p in d["name"].people for t in p if len(t) > 2}
    words |= {t for s in scans for p in Name(s["payer_name_printed"], surnames).people for t in p if len(t) > 2}
    for path in (out_csv, out_html):
        text = path.read_text(encoding="utf-8").upper()
        leaked = sorted(w for w in words if re.search(rf"\b{re.escape(w)}\b", text))
        assert not leaked, f"name words leaked into {path.name}: {leaked[:5]}"
    page = out_html.read_text(encoding="utf-8").lower()
    assert "<script" not in page and "http" not in page and "src=" not in page

    tiers = Counter(r["tier"] for r in results)
    ready = sum(r["needs_review"] == "no" for r in results)
    print(f"{len(results)} checks: {ready} ready to enter, {len(results) - ready} need a person")
    print("by tier: " + ", ".join(f"{t} {tiers[t]}" for t in TIER_LABEL))
    lv = Counter(r["match_confidence_level"] for r in results)
    print("match level: " + ", ".join(f"{k} {lv[k]}" for k in LEVELS))
    print("held-out right by level: " + ", ".join(
        f"{k} {v[0]} of {v[1]}" for k, v in stats["held_levels"].items()))
    print(f"wrote {out_csv} and {out_html} (IDs only, name check passed)")


if __name__ == "__main__":
    main()
