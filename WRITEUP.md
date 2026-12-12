# Impact Lab: what we are building, why, and what it changes

Draft, 2026-12-11. Written before the food bank has shown its problems or sample data.

## In one sentence

We build a tool that tells the Montgomery County Food Bank what will happen next: which donors will give again, and how much food its pantries will order next month.

## What we are doing

The food bank brings four problems. We answer problem 2, donor outreach: "A small team has more donors than hours in the day. Help them see who to reach next and how."

The app has two parts.

1. **Who to call this week.** A model reads each donor's gift history and scores how likely they are to give again. Staff see a ranked list. Each name has a plain reason ("gave the last two Decembers, silent for 11 months") and a draft message written by Claude.
2. **What to stock next month.** A second model reads past pantry orders and forecasts pounds needed next month, by food category and by pantry. It supports the donor story: the forecast shows the need that the donor ask pays for. It is the second module, and it is cut at 1:00 PM if it is not working.

## Four things that set it apart

1. **It ranks by money at risk, not by likelihood.** A donor who is almost sure to give needs no call. The list points staff at good donors who are slipping away.
2. **It proves itself on screen.** We hide the last 12 months, let the model pick its top 100 names, then reveal who really gave.
3. **It joins two problems.** The forecast says how much food next month needs. The donor list says who is most worth asking to fund it. Claude's draft message cites that need.
4. **It works on Monday.** Staff export the call list as a spreadsheet or print it. No new system to learn.

## Why we are doing it this way

Many teams may build screens: a nicer order form, a dashboard, a chatbot. Those show the food bank what already happened.

We show what happens next. That is a different kind of help.

It also fits the problem as the food bank worded it. "Who to reach next" is a ranking question. A model answers a ranking question directly. A dashboard only gives staff more to read.

## What difference it makes

**For the donor team.** Today a small team picks who to contact by memory or by a simple list. With a ranked list, the same hours reach more donors who are ready to give.

We tested the same method on a real public dataset of 95,412 lapsed donors from a US charity (KDD Cup 1998). The model saw only gift history: dates, counts and amounts of past gifts. That is what a food bank's own donor file holds.

| How you pick the donors to contact | Returning donors found in the top tenth |
|---|---|
| At random | 1.0x (the average) |
| Simple rule: most recent gift first | 1.40x |
| Simple rule: most past gifts first | 1.45x |
| Same method as our model, gift history only | 1.99x (1.95 to 2.03 over three test splits) |

In plain words: if staff only have time for one donor in ten, the model's list held about twice as many donors who gave again.

**For the warehouse.** A forecast of next month's orders lets the food bank buy and collect ahead, not react. Less shortage for pantries, less fresh food wasted.

**For the food bank after the event.** The model can be retrained on their real history. We expect it to get sharper with their own data, and that is not yet tested.

## What is honest to claim, and what is not

- The 1.99x number is real. It comes from a different charity and from 1997 mail appeals. It shows the method works on real donors. It does not predict the food bank's own result.
- The demo data is synthetic. We made it up, with realistic patterns such as a December giving spike. Numbers from synthetic data prove the workflow only.
- On synthetic orders the forecast was off by 18.5 percent, against 20.0 percent for "same month last year". That gap is small. We present the forecast as a planning aid, not a precise number.
- We say "synthetic data" on screen and in the video.
- "Value at risk" is a ranking rule we chose. It is not a measured effect of a phone call. Measuring that needs records of past calls, which we do not have.
- Any "meals per dollar" figure comes from the food bank's own staff, or we leave it out.

## What is ready tonight

| Item | State |
|---|---|
| Synthetic data: 6,000 donors, 23,550 gifts, 70 pantries, 70,295 order lines, 25 stores, 108,553 pickup lines | Generated, repeatable from one command |
| Real donor data: KDD Cup 1998, 95,412 donors | Downloaded, listed in `.gitignore` |
| Baseline models on all three | Ran, numbers above |
| One shared Python environment with every package the app needs | Installed, imports checked |
| The app | Not built. Built tomorrow from SPEC.md. |

## What could change the plan tomorrow

- The food bank's donor sample may lack gift dates and amounts. Then we use our synthetic donors and say so.
- The organizers may not allow code written before the day. The prep folder holds only data scripts, and the app is built fresh on the day.
- If problem 2 is crowded or the sample data favors another problem, the forecast becomes the lead and attaches to problem 3 or 4.

## The 90-second demo

1. The problem in the food bank's own words (10 seconds).
2. The forecast: what next month needs (10 seconds).
3. The call list: donors worth the most who are slipping away, with reasons (20 seconds).
4. One click: Claude drafts the message and cites the need (15 seconds).
5. The time machine: the model's picks, then who really gave (15 seconds).
6. The proof: the same method, tested on 95,000 real donors, found about twice as many returning donors in the top tenth (10 seconds).
7. Close: export the list, use it Monday (10 seconds).
