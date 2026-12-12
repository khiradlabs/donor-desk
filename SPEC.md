# SPEC (DRAFT): Food Bank Foresight

Status: draft, 2026-12-11. Not yet approved by Faraz. Read WRITEUP.md first for the why.
Event: Claude Code Impact Lab, Saturday 2026-12-12, University of Houston.

## Goal

A working web app that answers food bank problem 2, donor outreach. It ranks donors by chance of giving again, explains each rank, and drafts the outreach message. A forecast of next month's pantry orders is the second module. Both are planned. The forecast is cut at 1:00 PM if it is not working.

## The four moves that set this apart

Every session keeps these in view. Order is by priority.

1. **Rank by value at risk, not by likelihood.** A donor almost sure to give needs no call. The call list holds "winnable" donors only and sorts them by value at risk. Value at risk = (1 - return probability) x expected yearly gift. Segments: safe (probability 0.75 or more), winnable (0.15 to 0.75), long gone (under 0.15). The thresholds are a starting rule, not a tested one. The app must say "value at risk". It must never say "proven effect of a call", because we have no records of past calls.
2. **Time machine proof.** Train on gifts up to 2025-11-30. Take the model's top 100 names. Count how many gave in the next 12 months, next to 100 names picked at random. Show both counts on screen.
3. **Forecast joined to the ask.** The donor page header shows next month's forecast need in pounds. Claude's draft message cites that need. If the forecast is cut at 1:00 PM, the header and the citation are removed.
4. **Usable on Monday.** One button exports the call list as CSV. One print view fits a page. Staff can upload a donor file in the canonical schema and get a list back.

Meals figure: if food bank staff give their own "meals per dollar" number, set it in `.env` as `MEALS_PER_DOLLAR` and show value in meals. If unset, show dollars only. Never invent it.

## Constraints

- Submission closes 3:30 PM. Feature freeze 2:15 PM. Recording starts 2:45 PM. Submit by 3:15 PM.
- Deliverable: the project plus a 90-second screen recording with voiceover.
- Sample and synthetic data only. No real personal records. Label synthetic data on screen.
- Never quote a synthetic-data accuracy number as real. The only real number is from KDD Cup 1998. Do not name that dataset's sponsoring charity.
- No secrets in code or chat. The API key lives in `.env` (ignored by git).
- Sessions share this one folder. Each session edits only its own folder (see below).

## Open decisions (settle in the morning)

1. Are outside public data and pre-written code allowed? If not, `prep/` stays out of the submission and the generator is rewritten on the day.
2. Does the food bank's donor sample have gift dates and amounts? If not, use `data/synthetic/`.
3. Git: local repository on branch `main`, no remote. Each session may work in its own worktree and branch. Nothing is pushed without Faraz's yes.

## Layout and ownership

| Folder | Owner session | Contents |
|---|---|---|
| `prep/`, `data/` | done tonight | generator, checks, synthetic and real data |
| `contracts/` | frozen | sample output files. Change only with Faraz's yes. |
| `intake/` | Session 1 | map the food bank's sample columns to our schema |
| `models/donor/` | Session 2 | donor return model, writes `artifacts/donor_scores.json` |
| `models/forecast/` | Session 3 | order forecast, writes `artifacts/forecast.json` |
| `app/` | Session 4 | web server and pages |
| `drafting/`, `demo/` | Session 5 | Claude message drafting, demo script, final check |

## Canonical schema (files in `data/synthetic/`)

- `donors.csv`: donor_id, name, donor_type, zip, acquisition_channel, email_opt_in, is_recurring, first_gift_date
- `gifts.csv`: gift_id, donor_id, gift_date, amount, campaign, channel
- `agencies.csv`: agency_id, name, agency_type, zip, households_served, has_cold_storage
- `orders.csv`: order_id, agency_id, order_date, category, pounds
- `stores.csv`: store_id, name, zip
- `pickups.csv`: pickup_id, store_id, pickup_date, category, pounds, shelf_life_days

History runs 2023-12-01 to 2026-11-30. Dates are YYYY-MM-DD.

## Contracts

The app reads two JSON files. Their shapes are fixed by `contracts/donor_scores.sample.json` and `contracts/forecast.sample.json`. Session 4 builds against the samples and never waits for a model.

## Stack

Python 3.12 with uv. One project at the folder root, with every package already installed. Run everything with `uv run` from the root. Do not add packages without telling Faraz, because five sessions share one lock file. pandas and scikit-learn for models. FastAPI serving JSON and static pages, no front-end build step. Claude API for drafting, model `claude-sonnet-5-5`.

## Session briefs

Each session reads this file and WRITEUP.md first.

**Session 1, intake.** Read the food bank's sample files. Write `intake/map.py` that converts them into the canonical CSV files under `data/working/`. Where a column is missing, fill from `data/synthetic/` and print what was filled. Done when: `uv run intake/map.py` writes six CSV files that pass a schema check, and the output lists every filled column.

**Session 2, donor model.** Build features from gifts before an as-of date (recency, frequency, amounts, December habit, recurring). Train a gradient boosting classifier with a time split. Score every donor as of 2026-11-30. Add the segment and value at risk (move 1). Run the time machine backtest (move 2) and write it into the same file. Write plain-language reasons from the strongest features per donor. Start from `prep/check_synthetic.py`. Done when: `artifacts/donor_scores.json` validates against the sample shape, and the script prints AUC and top-tenth lift against a recency-only rule.

**Session 3, forecast (cut at 1:00 PM if not working).** Monthly pounds per agency and category. Forecast December 2026 with lag features. Give a low and high range. Done when: `artifacts/forecast.json` validates against the sample shape, and the script prints its error next to "same month last year". If it does not beat that baseline, say so in the output.

**Session 4, app.** FastAPI app in `app/`. Page 1: call list of winnable donors sorted by value at risk, with filters, reasons, a "Draft message" button, the time machine panel, CSV export and a print view. A file upload re-runs the list. Page 2: forecast chart and table. A visible "synthetic data" label on every page. It loads `artifacts/*.json` and falls back to `contracts/*.sample.json`. Done when: both pages render in the browser with no console errors, checked by screenshot.

**Session 5, drafting and demo.** `drafting/draft.py` takes one donor record, plus the forecast need when present, and returns a short outreach message through the Claude API. It must also run with no API key, from a fixed stub, so the app works before credits are claimed. Then fill the brackets in `demo/VIDEO-PLAN.md` for the 90-second video and run the final end-to-end check at 2:15 PM. Done when: a draft appears in the app for a real key and for the stub, and the full flow runs from a clean start with one command.

## Final check (before recording)

1. `prep/run_all.sh` prints row counts and baseline numbers.
2. Models write both artifact files.
3. The app starts, both pages load, one message drafts.
4. Every page shows the synthetic label.
