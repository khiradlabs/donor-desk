# 2. Donors to call

**Knowing which donors to call next**

Most gifts arrive between mid-October and Christmas, which is exactly when a small development team has the least time to decide who gets a call.

## How it works today

1. Gifts come in by mailed check with a coded reply slip, online, monthly card, workplace giving and donor-advised funds, PayPal and Venmo, events and food drives.
2. Every gift is recorded in Raiser's Edge, the donor database.
3. Scheduled emails send pieces of the picture to staff: large gifts each day, new and ended monthly donors, and once a month, new donors and donors who gave last year but not yet this year. A daily check looks for possible duplicates.
4. Donor Relations sends cards to donors of $100 or more and to new monthly donors, follows up failed monthly cards, and pulls other lists from Raiser's Edge by hand.
5. The Director of Development writes about ten internal reports a month, which takes time away from donors.

## Who feels it

- The Director of Development
- A part-time Donor Relations Coordinator, who works Tuesday to Thursday
- Two Development Coordinators
- The President and CEO

## Questions worth answering

- This week, which 15 to 25 people are worth a call, card or visit, and what is the one-line reason for each?
- Who gave last year and not yet this year? Whose monthly card failed? Who gave for the first time this season? Who volunteers and gives?
- What would a part-time coordinator actually act on in three days a week?

## Where a tool would plug in

| | |
|---|---|
| **In** | A Raiser's Edge export staff run: donors, gifts, contacts, appeals |
| **Out** | A weekly list (spreadsheet or email) by donor ID, with a reason for each. Staff look the names up in Raiser's Edge |
| **Who runs it** | Development staff, all of whom have Claude |

## What you can't change

- **Work on IDs and patterns, not names and addresses.** The food bank's rules for donor data in AI aren't settled yet.
- **Nothing that the data rules keep out of Claude.** See [what can go in and what stays out](../data/README.md#what-can-go-into-claude-and-what-stays-out).
- **Nothing writes back into Raiser's Edge.**
- **Don't look up real people.** The names in the sample file are invented. Don't search for anyone, and don't bring in outside data about individuals.

## Places to start

Different teams can take different pieces of this. A few angles:

- **The weekly list.** From giving history, produce 15 to 25 donor IDs to contact this week, each with a one-line reason.
- **Gave last year, not yet this year.** Find them and rank them by how likely a call is to matter.
- **The failed card.** Monthly donors whose card failed, in the order to follow up.
- **The first-time donor.** Who gave for the first time this season, and what the first 90 days of follow-up should look like.
- **Three days a week.** Shape the output around what one part-time coordinator can act on.
- **No code needed:** write the rules for who gets called first and why, in a form a team could turn into a tool.

## Data

In [`data/`](../data/README.md):

- `p2_constituents.csv`: 906 invented donors, households, businesses, foundations and groups
- `p2_gifts.csv`: about 3,000 invented gifts, January 2024 to December 8, 2026
- `p2_appeals.csv`: appeal codes for three fiscal years (the fiscal year runs July to June)
- `p2_contact_log.csv`: invented staff touches such as cards, calls, meetings and tours

## Not known yet

Good questions for the food bank's team in the room:

- Which signals do staff trust most?
- How many contacts a week can the team really make?
- How does a conversation with a donor get noted today?
