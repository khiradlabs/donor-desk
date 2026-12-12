# SPEC: Food Bank Foresight (three models, no web app)

Status: revised 2026-12-12 at the event, on Faraz's decision "skip the app; donor, check and demand projection only". Read WRITEUP.md for the why. Where WRITEUP.md mentions a web app or Claude message drafting, this file wins.
Event: Claude Code Impact Lab, Saturday 2026-12-12, University of Houston.

## Goal

Three small models that each give the food bank a better outcome, each with one report page that can be shown in a 90-second video.

| Module | Question it answers | Folder | Output |
|---|---|---|---|
| Donor | Which donors are worth a call this week? | `models/donor/` | `artifacts/donor_scores.json`, `artifacts/call_list.csv`, `artifacts/donor_report.html` |
| Checks | Can a donation check be read and entered without typing, with nothing leaving the laptop? | `checks/` | reader function, accuracy table, `artifacts/check_report.html` |
| Demand | How many pounds will pantries order next month? | `models/forecast/` | `artifacts/forecast.json`, `artifacts/forecast_report.html` |

No web server. No Claude API call inside any module. Each report is one self-contained HTML file that opens by double-click, with charts drawn inline and no outside links.

## How the three join

Checks become gift records. Gift records feed the donor model. The demand forecast shows the need the donor ask pays for. The story in one line: "Checks in, call list out, and a forecast of what the money must cover."

## Rules for every module

- Submission closes 3:30 PM. Feature freeze 2:15 PM. Recording starts 2:45 PM. Submit by 3:15 PM.
- Sample and synthetic data only. No real personal records. Every report shows "synthetic data" at the top.
- Never quote a synthetic-data accuracy number as real. The only real number is from KDD Cup 1998 (1.99x top-tenth lift, gift history only). Do not name that dataset's sponsoring charity.
- Check images never leave the laptop. No cloud service reads a check. The bank-number strip is cropped away and never stored.
- A person confirms every check entry. The reader suggests, it does not save.
- No secrets in code or chat.
- Sessions share this one folder. Each session edits only its own folder. No session commits or switches branches.
- Run with `uv run` from the repo root. Do not add packages to the root `pyproject.toml`. The checks module has its own uv project in `checks/`.

## Donor module

- Features from gifts before an as-of date: recency, frequency, amounts, December habit, recurring.
- Gradient boosting classifier, time split. Score every donor as of 2026-11-30.
- Segments: safe (return probability 0.75 or more), winnable (0.15 to 0.75), long gone (under 0.15). Thresholds are a starting rule, not a tested one.
- Call list = winnable donors sorted by value at risk. Value at risk = (1 - return probability) x expected yearly gift. Say "value at risk". Never say "proven effect of a call".
- Time machine: train on gifts up to 2025-11-30, take the top 100 names, count how many gave in the next 12 months, next to 100 random names.
- Plain-language reasons per donor from the strongest features.
- JSON shape: `contracts/donor_scores.sample.json`.
- Start from `prep/check_synthetic.py`.
- Done when: the JSON validates against the sample shape; the script prints AUC and top-tenth lift against a recency-only rule; the report shows the call list top 25 with reasons, the segment counts and the time machine result.

## Checks module

Brief and state live in `checks/README.md`. A separate session owns it.

## Demand module

- Monthly pounds per agency and category from `data/synthetic/orders.csv`.
- Forecast December 2026 with lag features. Give a low and high range.
- Hold out the last 6 months. Print the error next to "same month last year" and "last month". If the model does not beat them, say so in the output and in the report.
- JSON shape: `contracts/forecast.sample.json`.
- Start from `prep/check_synthetic.py`.
- Done when: the JSON validates against the sample shape; the report shows history plus forecast as a chart, the category table with ranges, the top agencies by change, and the honest error comparison.

## Canonical schema (files in `data/synthetic/`)

- `donors.csv`: donor_id, name, donor_type, zip, acquisition_channel, email_opt_in, is_recurring, first_gift_date
- `gifts.csv`: gift_id, donor_id, gift_date, amount, campaign, channel
- `agencies.csv`: agency_id, name, agency_type, zip, households_served, has_cold_storage
- `orders.csv`: order_id, agency_id, order_date, category, pounds
- `stores.csv`: store_id, name, zip
- `pickups.csv`: pickup_id, store_id, pickup_date, category, pounds, shelf_life_days

History runs 2023-12-01 to 2026-11-30. Dates are YYYY-MM-DD.

## Open decisions

1. Are outside public data and pre-written code allowed? Not yet answered. If not, `prep/` stays out of the submission.
2. If the food bank hands over sample files, map them to the schema above and re-run. Until then, use `data/synthetic/`.

## Final check (before recording)

1. One command per module rebuilds its artifact and report from a clean start.
2. All three reports open by double-click and show the synthetic label.
3. No report shows a bank number.
4. The brackets in `demo/VIDEO-PLAN.md` are filled from the reports.
