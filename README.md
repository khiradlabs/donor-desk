# Donor Desk

**Team:** Donor Desk (solo)
**Problems:** Two. Sensitive records (problem 4, track B: mailed checks) and donors to call (problem 2). Each has its own trained model.
**Video:** [Watch the two-minute demo](https://khiradlabs.github.io/donor-desk/demo/) (AI-generated voice)

[![Watch the Donor Desk demo video](demo/video-poster.jpg)](https://khiradlabs.github.io/donor-desk/demo/)
**Built at:** Houston Claude Code Impact Lab, December 12, 2026

## In one line

For the Development Coordinator at the Montgomery County Food Bank: mailed checks are matched to donor IDs with no typing and no lookup, and the same donor data produces a weekly list of 20 donors to contact, all on the staff member's own computer.

## Why we trained our own models

A chatbot is machine learning too, but it is a generalist. Our models are specialists, each built for one job.

| | A chatbot (LLM): the generalist | Our models: the specialists |
|---|---|---|
| Where it runs | At an AI company, online | On the staff laptop, with no internet |
| Donor names | One way: mask names going out, unmask coming back | Nothing to mask. They never leave the building |
| Cost | A fee for every use | Nothing per check |
| Same answer twice? | Not always | Always |
| How sure is it? | No number you can rely on | A number: 95% or more means ready |

The food bank owns the result. There is no subscription, no AI company changing versions, and no special hardware. The check model is 150 small decision trees reading 17 signals, small enough to live inside one web page. It learned from damaged copies of the donor names, so no real check data was needed. It can keep improving: add signals, retrain on better data. Retraining on staff-confirmed matches is a next step and is not built yet.

## Who it's for

**The Development Coordinator**, with Accounting. In the holiday season the mail brings dozens of checks a day, and one mailing brought 85. Each check is matched to a donor and typed into Raiser's Edge by hand. Under the food bank's data rules, donor names cannot go into Claude, so AI could not help with this step.

With Donor Desk, most checks arrive already matched, with the appeal code and amount filled in. Staff time goes to the few that are unclear.

The second step is for **the part-time Donor Relations Coordinator**, who works Tuesday to Thursday and needs to know who is worth a call, card or visit this week.

## What it does

**Problem 4B, Check Matcher.** Staff drop two spreadsheets onto one offline page: the check details (one row per check, from a scanner or typed in) and the donor list exported from Raiser's Edge. The page looks for a donor ID first. If there is none, the model compares the name and ZIP with every donor and gives a probability. At 95% or more, with no close second, the check is "Ready to enter". Anything less is "Needs a person", with a one-line reason.

**Problem 2, Weekly Call List.** What goes in: gift history and the contact log from Raiser's Edge, by donor ID, with no names. A second model scores each donor's chance of not giving again. That chance times the donor's usual yearly gift is the dollars at risk. The food bank's rules then remove do-not-contact donors and anyone reached in the last 30 days. What comes out: one page with 20 donor IDs for the week, each with an action, a one-line reason and the dollars at risk. Staff look the names up in Raiser's Edge and make the calls.

Both tools run on the staff member's own computer and hand back donor IDs, not names. Nothing writes into Raiser's Edge. A person makes every change.

## How to try it

**Check Matcher (no install):**

1. Download `package/dist/check-matcher.zip` and unzip it.
2. Double-click `check-matcher.html`. It opens in your browser. No install, no login, no internet needed.
3. Click "Try with sample data", then "Match checks".
4. Read the counts and the review list. Download the results spreadsheet.

The printable one-page staff guide is `guide.html` in the same zip, next to the one-day trial plan, `trial-plan.html`. `package/how-it-works.html` shows the steps as a diagram.

**Weekly Call List (needs Python and uv):**

1. `uv sync`
2. `uv run models/donor/build_mcfb.py`
3. Open `artifacts/weekly_call_list.html`, or the spreadsheet `artifacts/weekly_call_list.csv`.

Finished outputs from the sample data are already in `artifacts/`.

## What's real and what's faked

**Works today:**

- Matching 120 sample checks to 906 sample donors, on the organizers' invented files.
- Three match steps, strongest first: barcode donor ID, printed slip ID, then name and ZIP.
- A confidence level (High, Medium, Low, or No match found), a "fields agree" check and a plain reason for every check.
- Scored once against the organizers' answer key, after the matcher was frozen:
  - 72 of 120 checks marked ready to enter. 0 of those 72 were wrong.
  - 48 of 120 sent to a person. 36 of those carried the right suggestion.
  - All 15 new donors were sent to a person as possible new donors.
  - Appeal code and amount to record were right on 120 of 120.
  - Every suggestion at the High level was right: 83 of 83.
- The offline page gives the same answer as the Python matcher on 120 of 120 checks (`sh package/parity_test`).
- The page forbids every network connection, and the browser enforces that.
- The weekly call list: 20 donor IDs, none marked "do not solicit", none contacted in the last 30 days.

**Faked or stubbed for the demo:**

- All data is invented. No real check, donor or bank number was used.
- Reading the details off a paper check is not solved here. The food bank told us on the day that reading and matching are two problems. Donor Desk solves matching. Until scanning works, check details are typed into a spreadsheet first.
- The check file is the organizers' sample shape. Nobody has seen the food bank's real scanner output, so the page lets staff map their own column names.
- The confidence model learned from made-up near-miss names built from the sample donor file. It has not seen real names. Zero wrong will not hold forever on real files, which is why a person reviews.
- Business, foundation and group checks were not tested. The sample checks are all people or family trusts.
- The call list model is only modestly better than a simple rule on this small sample. Most of the list's value comes from the brief's own signals and gift size. In a hide-the-last-year test on the invented data, 23 of its top 25 picks gave again, against 17 for a simple most-recent-givers rule and 9 for random picks. That shows the workflow runs, not real accuracy.
- The call list is a script, not yet a double-click page. It is a working first version, not a finished staff tool.
- "Capacity" on the call list comes from the donor's own largest gift. An optional mock wealth lookup exists in the code and invents its results. It looks nobody up.
- Opening the page on Windows and printing the guide on paper were not tested.
- `data/synthetic/`, `prep/` and the forecast files in `artifacts/` are from preparation before the briefs were published. They are not part of the submission.

**Data:** `data/mcfb/`, copied from the organizers' repository. Step 1 uses `p4b_check_scans.csv` and `p2_constituents.csv`. Step 2 uses `p2_constituents.csv`, `p2_gifts.csv` and `p2_contact_log.csv`.

## How it works

Claude Code built all of it in one day: both models, the made-up training checks, the offline page, the test that proves the page matches the Python version, the call list, the staff guide and the demo video.

Claude is deliberately absent when the tools run. The food bank's rule is that donor names stay out of Claude. So the matching is plain code plus a small statistical model that runs inside the page, and the call list is a script that runs on the laptop. AI built the tool, and no AI service sees a donor.

The model gives the confidence for name-and-ZIP matches. It learned to tell a true match from a near miss: a dropped middle initial, one spouse only, swapped word order, a typo, a wrong ZIP.

## What the food bank would need to use this

- A named owner. We suggest the Development Coordinator for step 1 and the Donor Relations Coordinator for step 2.
- An agreed list of what data each tool may see. Step 1: donor ID, name and ZIP, plus the check fields. No bank numbers and no check images. Step 2: donor IDs, gifts and the contact log.
- The donor export from Raiser's Edge, refreshed before each deposit batch.
- The check fields as a spreadsheet. Column names can differ; the page maps them.
- A trial on one real deposit day, with a person checking every row, before anyone trusts "Ready to enter".

## How the food bank can test it before trusting it

The printable plan is `package/trial-plan.html`, also inside the zip. In short:

1. Name one staff owner and agree what data the tool may see.
2. Pick one real deposit day and enter every check by hand, as today.
3. Run the tool beside it on the same checks, on the same computer. Nothing leaves it.
4. Compare the two lists and count: ready and right, ready and wrong, sent to a person.
5. If any "Ready to enter" check was wrong, do not rely on it yet. Send that kind of check to a person every time.
6. After a clean week, use "Ready to enter" as a head start, and spot-check ten a week.

The tool only suggests. A person types every gift, so the trial cannot change a record.

## What we'd build next

- Package the call list as a double-click page, like the check matcher.
- Retrain the check model on staff-confirmed matches, so it improves with use.
- Wire the two steps together, so gifts confirmed in step 1 update the call list the same day.
- A name-change helper for checks with no slip ID and a new surname. Those were 9 of the 12 wrong suggestions, and all 12 went to a person.

## What is in this repository

| Path | What it is |
|---|---|
| `package/` | The Check Matcher: the offline page, staff guide, trial plan, how-it-works diagram, build script and parity test |
| `package/dist/check-matcher.zip` | The download for staff |
| `checks/` | The Python matcher, the model training and the scoring script |
| `models/donor/` | The weekly call list model and builder |
| `artifacts/` | Finished outputs from the sample data |
| `data/mcfb/` | The organizers' invented sample files |
| `demo/` | The demo video and the scripts that recorded it |
| `docs/` | The event briefs and our early planning notes |
| `prep/`, `data/synthetic/`, `models/forecast/` | Preparation from before the briefs were published. Not part of the submission |

## How to check our numbers

1. `cd checks && uv run score.py` prints the answer-key score: 0 wrong of 72 marked ready.
2. `sh package/parity_test` proves the offline page gives the same answer as the Python matcher on 120 of 120 checks.
3. `uv run models/donor/build_mcfb.py` rebuilds the call list and prints the hide-the-last-year test.

## Team

- Faraz Syed, solo. Talked to food bank staff, chose the problem, directed the build with Claude Code, and checked the results.
