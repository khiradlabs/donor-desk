# 4. Sensitive records

**Putting AI to work on sensitive records, responsibly**

The food bank's numbers (people served, ZIP codes reached, gifts received) start as records about real people. The job is making the numbers trustworthy without putting those people at risk.

There are two tracks. Pick one.

## Track A: monthly partner reports

### How it works today

1. Each month partners report households and people served, ages, veterans, ethnicity and people by ZIP code. About 20 report through Link2Feed (intake software). Most fill in an Airtable form. A few use paper.
2. Staff keep a checklist of who has reported and chase the rest by text, email and phone.
3. Staff check numbers by eye: households against people, against last month, ZIP totals against the total. Typos like 300,000 for 3,000 happen.
4. Totals go to leadership by the 8th, to Houston Food Bank's survey by the 10th, and a ZIP-level file goes to Houston by the 15th.
5. Only Link2Feed can count people once rather than visits, and only for its partners.

### Questions worth answering

- Which reports look wrong, and why, before a person spends an hour on them?
- Who hasn't reported?
- From de-identified visits, how many different people were reached in each ZIP code?

## Track B: mailed checks

### How it works today

1. In the holiday season the mail brings dozens of checks a day. One mailing brought 85. Each comes with a reply slip carrying the appeal code. A few slips have a barcode.
2. Each check is matched to a donor and typed into Raiser's Edge by hand. Scanning tools tried so far couldn't pull the fields out reliably.

### Questions worth answering

- Given a check's scanned fields, which donor is it, how sure are we, and which ones need a person?
- The catch: under today's data rules, real donor names can't go into Claude, so the food bank can't use AI on this step yet. Is there a way to match checks that stays inside those rules?

## Who feels it

- Track A: the Programs Manager, Programs Facilitator and Senior Manager of Programs
- Track B: a Development Coordinator and Accounting

## Where a tool would plug in

| | |
|---|---|
| **In** | Exports only: report rows, de-identified visits, scanned check fields, donor IDs |
| **Out** | A flagged list for staff to check, with the reason for each flag. Never an automatic change to a record |
| **Who runs it** | Programs and Development staff, all of whom have Claude |

## What can go into Claude, and what stays out

This is where the food bank draws the line today. The same lines apply to problem 2.

Can go in:

- Public information and the food bank's published reports
- Operations data with no personal details: inventory, pounds, order totals, schedules
- Partner agency business records, by partner ID
- Totals and de-identified records, where a random code stands in for each person

Stays out:

- Anything that identifies a neighbor or a household: intake records, route lists, rosters
- Anything from benefits applications, and any health information
- Check images, bank and card numbers, Social Security and ID numbers
- Donor names, addresses and contact details. Work on donor IDs and giving patterns

The names in the sample donor and check files are invented so you can test matching.

## What you can't change

- **No real check images.** Made-up scan fields only.
- **No names of neighbors and nothing from benefits paperwork, ever.**
- **A person reviews every flag.** Any real version needs a named food bank owner and an agreed list of what data it may see.

## Places to start

Different teams can take different pieces of this. A few angles:

- **The report checker (A).** Flag November's reports that look wrong, with a plain reason for each.
- **Who hasn't reported (A).** Compare what was owed with what came in, and draft the reminder.
- **Count people once (A).** From de-identified visits, work out how many different people were reached in each ZIP code.
- **The check matcher (B).** Match each scanned check to a donor ID, with a confidence level and a short list for a person to review.
- **Inside the rules (B).** Design a way to match checks that never sends a real donor name to Claude.
- **No code needed:** write how a flag should be explained so a leader trusts it.

## Data

In [`data/`](../data/README.md):

- `p4a_partner_reports_nov.csv`: November's monthly partner reports, some with mistakes planted on purpose
- `p4a_partner_reports_nov_by_zip.csv`: people served by ZIP code for each form report
- `p4a_expected_reports_nov.csv`: who owed a report for November
- `p4a_visits_deidentified.csv`: about 12,000 visits, September to November 2026, with a random key for each person
- `p4b_check_scans.csv`: 120 mailed checks as fields a scanner might read. No images, no bank numbers
- `p2_constituents.csv`: the donor file track B matches against
- `shared_zip_codes.csv`: the 21 ZIP codes in the service area

**Answer keys** are in [`data/answer-keys/`](../data/answer-keys/): the planted mistakes for track A and the correct donor for each check in track B. Build first, then check your work against them.

## Not known yet

Good questions for the food bank's team in the room:

- How do leaders want a flag explained?
- What would a scan of a real slip and check together look like?
