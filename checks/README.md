# checks: match mailed checks to donor IDs, on the laptop

Status, 2026-12-12. Two things live here.

1. **The check matcher (current work).** `match_checks.py` answers problem 4, track B. It matches the food bank's 120 scanned check rows to donor IDs with plain code. No API call, no network, no donor name leaves the laptop. See "Check matcher" below.
2. **The check image reader (parked, what's next).** The real brief has no check images, so this work stopped. It stays as a next step: if the food bank later wants to read fields off a scan without a cloud service, Apple's on-device reader got 87 of 98 fake checks fully right and flagged every wrong digit amount. It was never tested on a real check. Everything from "Which reader to use for the demo" down describes it.

## Check matcher

```bash
uv run match_checks.py
```

Run it in `checks/`. Options: `--scans`, `--donors`, `--appeals`, `--out-dir`. Defaults are `data/mcfb/p4b_check_scans.csv`, `data/mcfb/p2_constituents.csv`, `data/mcfb/p2_appeals.csv` and `artifacts/`.

It writes two files, with donor IDs only and no names:

- `artifacts/check_matches.csv`: scan_id, suggested_constituent_id (or NEW), confidence, match_confidence_level, tier, appeal_code, amount_to_record, status, needs_review, fields_agree, fields_note, reason, slip_note.
- `artifacts/check_report.html`: one page for staff. Counts per tier, ready against needs-a-person, and the review list with reasons.

It changes no donor record. It is a list for a person to work from.

### How to read the columns

Two separate ideas, kept apart so "99%" never sits next to "needs a person" without a cause.

- `confidence` and `match_confidence_level` say how sure the tool is about **which donor**. High is 0.95 or more. Medium is 0.60 to under 0.95. Low is under 0.60. For a NEW suggestion the number is blank and the level is "No match found". The number is rounded down, never up.
- `fields_agree` says whether the scanned fields agree with each other. `fields_note` names what does not: amount in numbers against amount in words, slip ID against printed name, reply slip missing, appeal code, check date. This is the only statement the tool makes about the scan itself, because the sample file has no scanner confidence field.
- `status` is "Ready to enter" or "Needs a person". `needs_review` (yes or no) says the same thing and is kept for older readers of the file.

The 0.95 line is the auto-match line set on the held-out test. The 0.60 line is for display only and changes no decision.

| Level | Checks in the sample | Ready to enter | Right on 1,274 made-up test checks | Right on the 120 sample checks, measured after the freeze |
|---|---|---|---|---|
| High | 83 | 72 | 677 of 679 | 83 of 83 |
| Medium | 5 | 0 | 121 of 142 | 4 of 5 |
| Low | 6 | 0 | 21 of 53 | 6 of 6 |
| No match found | 26 | 0 | 373 of 400 | 15 of 26 |

- The made-up test column covers the name tier only. It has no barcode or slip ID checks.
- Five of the six Low checks in the sample are slip IDs that disagree with the printed name, held at a fixed 0.50.
- The 11 High checks that still need a person have a missing slip (7) or amounts that differ (4).
- No threshold was tuned on the answer key.

### How it decides

| Tier | Rule | Confidence |
|---|---|---|
| barcode | Donor ID from the slip barcode, and the printed name fits that record | 0.99, fixed |
| slip_id | Donor ID printed on the slip, and the printed name fits that record | 0.97, fixed |
| name_zip | No usable ID. Printed name and ZIP are compared with every donor | Model probability |
| new | Best candidate is under 0.30 | 1 minus that probability |

- "Fits" allows one spouse of a household, an initial, a middle initial, upper case, swapped order, a small typo, or a family trust with the right surname. A different first name with the same surname does not fit.
- If a slip or barcode ID points to a record with a different name, the check is never marked ready. The ID stays as the suggestion at confidence 0.50. The reason says what agrees and names the nearest record by name.
- A name match is marked ready only when the model gives 0.95 or more and beats the second-best record by 0.25. The 0.95 comes from a held-out test on made-up checks: 2 wrong out of 677 marked ready.
- NEW always goes to a person.

### The confidence model

A scikit-learn gradient boosting classifier on 17 pair features: first name and surname similarity, initial match, share of the household covered, ZIP match, and how many other donors fit the name as well. It trains in about 10 seconds on each run. Training pairs come from the donor file itself: each donor's name is damaged the way a check might print it (initial only, added middle initial, one spouse, swapped order, typo, family trust, wrong ZIP). Wrong pairs are other donors with a similar surname, plus made-up strangers with local surnames. The answer key is never read by `match_checks.py`.

### Flags that send a check to a person

Amount in numbers differs from the written amount (the written amount is recorded). No reply slip (appeal set to `UNSOL`). Appeal code not in the appeals list. Donor marked do not solicit. Same check number with the same payer or amount elsewhere in the file. Check dated more than 180 days before deposit, or after it. Barcode and slip disagree. Any name match that is not certain.

Handwritten slip notes are sorted into a kind (address change, no more mail, monthly giving, designation) in `slip_note`. The words are not copied.

### Score against the answer key

Scored once with `uv run score.py`, after the matcher was frozen (code hash 1a7626fb99d9, output hash ecdf5657b9dd, 2026-12-12 10:04). The match decisions were not changed after scoring. The sample data is invented, so this is not a measure on real donors.

| Tier | Checks | Suggestion right | Ready and right | Ready and WRONG | To a person, suggestion right | To a person, suggestion wrong |
|---|---|---|---|---|---|---|
| barcode | 27 | 27 | 22 | 0 | 5 | 0 |
| slip_id | 29 | 29 | 25 | 0 | 4 | 0 |
| name_zip | 38 | 37 | 25 | 0 | 12 | 1 |
| new | 26 | 15 | 0 | 0 | 15 | 11 |
| All | 120 | 108 | 72 | 0 | 36 | 12 |

- Wrong auto-matches: 0 of 72 marked ready.
- Sent to a person: 48 of 120. 36 of those carried the right suggestion.
- Appeal code right: 120 of 120. Amount to record right: 120 of 120.
- New donors: the key has 15 checks from people not in the file. All 15 were suggested NEW and all went to a person.
- The 12 wrong suggestions all went to a person. Nine are checks with no ID where the surname differs from the donor file (the key calls them possible name changes). The matcher suggested NEW for eight and another record for one. Two are family trust checks with no ID, suggested NEW. One is an initial-only name in a different ZIP, suggested NEW.
- All five checks where the slip ID and the printed name disagreed were held for a person, with the slip ID as the suggestion. The key agrees with the slip ID on all five.

Changed after scoring, display only: the columns `match_confidence_level`, `status`, `fields_agree` and `fields_note` were added, NEW rows lost their number, shown confidence is rounded down, and the report gained a "What the levels mean" table. The new file was compared with the scored one: suggestion, tier, appeal, amount, needs_review and reason are identical on all 120 rows, and 72 are still ready. `score.py` was run again to fill the levels table. It now also writes `level_scores.json` (counts per level, tied to the output hash). `match_checks.py` reads that file only after every decision is written, to show the last column of the levels table. The code hash is now different from the frozen one for these reasons only.

Known gap, not fixed because the score has been read: for a check with no ID, the matcher does not try "same first name and same ZIP, different surname". A change like that must be tested on new data, not on this key.

### No network

`match_checks.py` imports no network client of its own. Run inside a macOS sandbox that denies all network access, it trained and wrote the same two files. Python's standard `socket` and `ssl` modules do get loaded by scikit-learn's dependencies; the sandbox run shows no connection is needed.

```bash
sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv/bin/python match_checks.py
```

### What was not tested

- Real donor names. The sample uses about 120 invented surnames and 73 first names, so real files will have more near-twins and messier spellings.
- Business, foundation and group payers. The sample checks are all people or family trusts.
- A stale check, an unknown appeal code, a do-not-solicit donor and a duplicate were tested on planted rows only.
- Whether staff agree with the 0.95 line. It is a setting at the top of the file.

---

# Parked: check image reader

## Which reader to use for the demo

Use the default reader, `vision`. It is Apple's on-device text recognition, called through the `ocrmac` package. It reads the whole check once and then sorts the text into fields by position.

Do not use `trocr` for the demo. It was downloaded and measured, and it did much worse (table below).

## How to call it

From Python inside this folder's environment:

```python
from read_check import read_check
result = read_check("fake/check_02.png")   # path or PIL image; returns a dict
```

Other sessions run in the root environment, which does not have `ocrmac`. From the repo root, call it as a command and parse the JSON it prints:

```bash
uv run --project checks python checks/read_check.py checks/fake/check_02.png
```

That command may try to reach the network to sync packages. With no network, use the installed environment directly (one cold call takes about 0.6 seconds, most of it start-up). Parse stdout only.

```bash
checks/.venv/bin/python checks/read_check.py checks/fake/check_02.png
```

The result holds: `payer_name`, `payer_address`, `payee`, `date` (YYYY-MM-DD), `date_as_written`, `amount_digits`, `amount_digits_as_written`, `amount_words`, `amount_words_value`, `amounts_agree`, `check_number`, `memo`, `confidence` (one number from 0 to 1 per field), and `needs_review` (a list of fields a person should look at).

`amounts_agree` is true only when the digits and the words both parse and give the same sum. A field that fails to parse gets confidence 0 and lands in `needs_review`.

## Data protection

- The bottom strip with the routing and account numbers is cut off before any text recognition runs. It is never read, stored or returned.
- `read_check.py` imports no network client. `prove_offline.sh` runs it inside a macOS sandbox that denies all network access, and it still reads the checks.
- Python's standard `socket` module does get loaded by a dependency. No network client library is loaded, and the sandbox run shows no connection is needed.
- The only script that uses the network is `download_trocr.py`. It fetches the optional model once and never sees a check.
- Every check in `fake/` is invented. The strip uses routing number 000000000, which is not valid.

## Measured numbers (synthetic checks only)

These are from 14 fake checks drawn by `make_fake_checks.py`. Do not quote them as accuracy on real checks. Measured on this Mac on 2026-12-12 with `uv run evaluate.py`.

Printed = typed business checks, 7 images. Handwriting-style = personal checks filled in a script font, 7 images (Bradley Hand, Noteworthy, Marker Felt, Snell Roundhand, Apple Chancery, Chalkboard). Some images have rotation up to 1.5 degrees, blur and noise.

| Measure | vision, printed | vision, handwriting-style | trocr, printed | trocr, handwriting-style |
|---|---|---|---|---|
| Payer name | 7 of 7 | 7 of 7 | 7 of 7 | 7 of 7 |
| Payer address | 7 of 7 | 7 of 7 | 7 of 7 | 7 of 7 |
| Payee | 7 of 7 | 7 of 7 | 5 of 7 | 4 of 7 |
| Date | 7 of 7 | 7 of 7 | 2 of 7 | 3 of 7 |
| Amount in digits | 6 of 7 | 7 of 7 | 1 of 7 | 2 of 7 |
| Amount in words, text | 7 of 7 | 7 of 7 | 1 of 7 | 1 of 7 |
| Amount in words, value | 7 of 7 | 7 of 7 | 6 of 7 | 5 of 7 |
| Check number | 7 of 7 | 7 of 7 | 7 of 7 | 7 of 7 |
| Memo | 7 of 7 | 7 of 7 | 5 of 7 | 5 of 7 |
| Every field right | 6 of 7 | 7 of 7 | 0 of 7 | 0 of 7 |
| Misread amounts flagged by `amounts_agree` | 1 of 1 | 0 of 0 | 6 of 6 | 5 of 5 |
| Planted mismatches flagged | 1 of 1 | 1 of 1 | 1 of 1 | 1 of 1 |
| False alarms on good amounts | 0 of 6 | 0 of 6 | 0 of 0 | 0 of 2 |
| Wrong fields with no warning | 0 | 0 | 3 | 6 |
| Seconds per check | 0.10 | 0.11 | 1.66 | 1.65 |

Notes on the table:

- The payer block and check number are printed type on every check, as on real checks. Only date, payee, both amounts and memo are script-font fields in the handwriting-style columns.
- In the trocr columns, payer name, payer address and check number are read by Apple Vision. TrOCR reads only the hand-filled lines.
- The one `vision` miss: on `check_13.png` the amount box read as "340.0" plus stray characters. The reader returned no amount, set confidence 0 and flagged it.
- Two checks have digits and words that differ on purpose. Both were flagged.
- A third mode, `vision-crops`, reads each field crop alone. It got 11 of 14 checks fully right and is slower. It stays in the code for comparison only.
- TrOCR had about five minutes of tuning. It often adds stray digits at the end of a line and breaks on "00/100". More work might help it, but nothing here suggests it would beat Apple Vision.
- The TrOCR model download took 73 seconds on this network at 09:46 (1.2 GB on disk in `.hf_cache/`).

### Wider test: 98 fake checks from other seeds

The reader was built while looking at the 14 checks above. `uv run evaluate_big.py` draws 98 new fake checks from 7 other seeds and scores the `vision` reader. This is the fairer number. The same names, fonts and layout repeat, so it is still synthetic.

| Measure | vision, printed (49) | vision, handwriting-style (49) |
|---|---|---|
| Every field right | 47 of 49 | 40 of 49 |
| Amount in digits | 47 of 49 | 49 of 49 |
| Amount in words, value | 49 of 49 | 47 of 49 |
| Date | 49 of 49 | 47 of 49 |
| Memo | 49 of 49 | 47 of 49 |
| Misread digit amounts flagged | 2 of 2 | 0 of 0 |
| Planted mismatches flagged | 7 of 7 | 7 of 7 |
| False alarms on good amounts | 0 of 40 | 2 of 42 |
| Wrong fields with no warning | 0 | 8 |

- No wrong digit amount passed without a flag.
- The 8 unflagged errors are text slips. Most are in the words line ("00/100" read as "001100", or a dropped hyphen). The rest are memo typos and one address slip. Most are on the Snell Roundhand cursive font.
- So staff must still glance at every check. The reader fills the form; a person confirms it.

Exact match rule: lowercase, spaces collapsed, the characters `. , ; : ' "` dropped. Dates compared as YYYY-MM-DD, amounts as numbers.

## What was not tested

- Real handwriting on real checks. Script fonts are far more regular than a person's writing. Expect real handwriting to do worse.
- Any other check layout. The field boxes in `common.py` fit the one layout the generator draws. A real check with fields elsewhere will be cut wrong.
- Phone photos, skew above 1.5 degrees, folds, stamps, or a check not cropped to its edges.
- Confidence as a warning signal. Apple Vision reported 1.0 for almost every line here, so the number itself is weak. The parse checks and `amounts_agree` did the flagging.
- Turning wifi off by hand. The proof used a sandbox that blocks the network for the process.

## Commands

```bash
uv run make_fake_checks.py
```

```bash
uv run evaluate.py
```

```bash
sh prove_offline.sh
```

Optional second reader (adds PyTorch, about 780 MB of packages plus the 1.2 GB model):

```bash
uv sync --group trocr
```

```bash
uv run --group trocr python download_trocr.py
```

## Files

- `match_checks.py`: the check matcher (current work).
- `score.py`: scores the matcher output against the answer key. Run once, after the build.
- `common.py`: check layout and amount, date and words parsers.
- `make_fake_checks.py`: draws `fake/*.png` and `fake/labels.json`, fixed seed.
- `read_check.py`: the reader. Never opens `labels.json`.
- `evaluate.py`: the accuracy table. Also fails if any output holds the fake bank digits.
- `prove_offline.sh`: runs the reader with the network blocked.
- `download_trocr.py`: one-time model download for the optional reader.
