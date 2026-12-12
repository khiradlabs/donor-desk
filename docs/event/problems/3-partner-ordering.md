# 3. Partner ordering

**Making it easier for partner agencies to order**

Partners order through a portal that is part of Primarius, the warehouse system. Primarius is an older system, and so is the portal. Many partners are run by volunteers, and most of the trouble lands on one phone line.

## How it works today

1. A partner signs in, picks delivery or pickup, a date and a time. The screen warns these can't be changed after Continue.
2. It builds a cart from a list: item code, a short name ("MIXED GOODS", "PROTEIN ASST FRZ"), packing, weight per case, cases available. No photos.
3. Anything it needs but can't find goes in a comment box ("6 gallons milk, 4 boxes produce"). Warehouse staff open orders one at a time to read the comments and key them in.
4. Two days out, the warehouse processes orders. Items that ran out are removed. The partner may not find out until the truck arrives.
5. An order can't be edited once sent, so every change is a phone call.
6. About half the time partners choose 8:30 AM. Drivers work to their own two-hour windows, so "where's my truck?" is a call too.

## Who feels it

- More than 95 partner agencies
- The Programs Facilitator, who takes most partner calls
- The Operations and Inventory manager
- The Transportation Supervisor

## Questions worth answering

- What would a partner need to see to order right the first time?
- How could a partner learn, before the truck, what changed in its order?
- Could a comment box become order lines without someone retyping it?
- Which calls could a partner answer for itself?

## Where a tool would plug in

| | |
|---|---|
| **In** | The portal's Available Food List export, order and order-line exports, the delivery sheets |
| **Out** | Something partners read without another login (a page, an email or a text staff send), or help that lets staff answer a call faster |
| **Who runs it** | Programs staff, who have Claude. Warehouse staff don't. Partners are on their phones |

## What you can't change

- **Orders live in Primarius.** You can't change it or connect to it, so build beside it, starting from its exports. Whether it can take orders from outside is not known.
- **Partner phone numbers and some partner addresses are private** and aren't in the data.
- **No new app to learn.** Partners are small and often volunteer-run.

## Places to start

Different teams can take different pieces of this. A few angles:

- **A food list people can read.** Turn the Available Food List export into something a volunteer understands at a glance.
- **What changed in my order.** From the order lines, produce the note a partner should get before the truck: what was reduced, removed or added.
- **The comment box.** Turn free-text requests into order lines for staff to approve.
- **Where's my truck.** From the delivery sheets, tell each partner the window the driver is actually working to.
- **The phone line.** Help the person answering calls find the answer faster.
- **No code needed:** map the ordering steps as they are today, mark where partners get stuck, and design what a team could build.

## Data

In [`data/`](../data/README.md):

- `p3_available_food_list.csv`: what the partner portal offers on Friday, December 11
- `p3_orders.csv`: 325 portal orders placed November 30 to December 10
- `p3_order_lines.csv`: every line on those orders, with what happened to it
- `p3_delivery_sheets.csv`: the printed delivery sheets for December 7 to 11
- `p3_partner_calls_ILLUSTRATIVE.csv`: invented partner calls and texts. The food bank keeps no call log, so the mix of reasons is a guess
- `shared_partners.csv`: 95 partner agencies

## Not known yet

Good questions for the food bank's team in the room:

- How many calls come in a day, and why?
- What does a partner see when an item is removed?
- How does a partner learn its delivery window?
