# 1. Near-date food

**Getting food that's close to its date to the right place while it's still good**

Grocery stores give the food bank food near its date every day. It's picked up, weighed, logged and offered to partners, and some of it has days, not weeks.

## How it works today

1. About 70 stores donate. More than one food bank truck runs store pickups. Some stores are collected by partner agencies directly.
2. Pickups are written on the driver's daily sheet by hand.
3. Back at the dock, food is weighed, logged in Primarius (the warehouse system) and tagged with a pallet ID. Volunteers sort mixed loads into boxes.
4. A sorted box becomes a new item but keeps the original donation date, so "oldest first" can pick the wrong pallet.
5. Food is posted to the ordering portal. Partners order up to about two weeks ahead, first come, first served, and orders are processed 48 hours before delivery. Bread, fruit and other short-life food can't wait that long.
6. So short-life food moves by what staff know. They add it to the orders of partners they know can hand it out quickly, or send it to a mobile market. When no one can take it, or it goes bad first, it goes to waste. There is no set system for this.
7. When there's more than the food bank can move, staff offer it to Houston Food Bank and other food banks, or push it to partners by phone and email.
8. Every store's pounds, by category, also go into Houston Food Bank's system (Meal Connect). The food bank already has its own project for that entry step, so it isn't one to build for.

## Who feels it

- The Retail Sourcing Coordinator and the Sourcing and Procurement manager
- The Operations and Inventory manager and the warehouse team
- The Transportation Supervisor
- Programs staff who push surplus to partners

## Questions worth answering

- Each morning, which pallets are closest to their date, and which partners could use them before then? Who distributes in the next two days, who has a cooler or freezer, who already has a truck coming?
- How would a partner hear about a same-day offer and say yes without a round of phone calls?
- Bread and fruit picked up today won't last weeks, and placing them depends on who staff happen to know can take them. What would a dependable system look like, so less goes to waste?

## Where a tool would plug in

| | |
|---|---|
| **In** | The warehouse's pallet list (an export), the partner list with storage, the distribution calendar, the store pickup log |
| **Out** | A short ranked offer list a staff member approves, and message drafts staff send |
| **Who runs it** | Sourcing and Operations office staff, who have Claude. Warehouse leads don't, so their part is a printout |

## What you can't change

- **Nothing writes into Primarius.**
- **Data arrives as exports, not live.**
- **Food safety calls and the final "where does it go" stay with staff.**

## Places to start

Different teams can take different pieces of this. A few angles:

- **The morning list.** From the pallet export, rank what needs to move today and say why.
- **The match.** For each short-life pallet, suggest the partners who could take it, using storage, distribution days and trucks already going that way.
- **The offer.** Draft the message a staff member would send to a partner about a same-day offer, and a simple way for the partner to say yes.
- **The date problem.** Sorted boxes keep the original donation date. Show which pallets "oldest first" gets wrong.
- **The printout.** A one-page sheet a warehouse lead could work from without a screen.
- **No code needed:** design the dependable system for bread and fruit, step by step, in a form a team could build.

## Data

In [`data/`](../data/README.md):

- `p1_inventory_on_hand.csv`: 309 pallets in the warehouse on the morning of Friday, December 11
- `p1_store_pickups_week.csv`: a week of grocery store pickups from 70 stores
- `p1_category_map_ILLUSTRATIVE.csv`: how the food bank's categories might map to Houston Food Bank's
- `shared_partners.csv`: 95 partner agencies, with storage and distribution days
- `shared_distribution_calendar.csv`: every partner distribution from December 11 to 31

## Not known yet

Good questions for the food bank's team in the room:

- How much short-life food goes to waste today?
- Which date fields does a real pallet record hold?
- How do partners report the pounds they collect themselves?
