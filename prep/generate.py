"""Generate synthetic food bank data. Every name and number here is invented.

Usage: uv run generate.py [--seed 42] [--out ../data/synthetic]

Writes six CSV files in the canonical schema (see ../SPEC.md):
  donors.csv, gifts.csv            donor outreach (problem 2)
  agencies.csv, orders.csv         partner agency ordering and forecasting (problems 1, 4)
  stores.csv, pickups.csv          retail pickups (problem 3)

History runs 2023-12-01 to 2026-11-30 (36 months).
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

START = pd.Timestamp("2023-12-01")
END = pd.Timestamp("2026-11-30")
MONTHS = pd.period_range(START, END, freq="M")
N_MONTHS = len(MONTHS)  # 36

ZIPS = ["77301", "77302", "77303", "77304", "77306", "77316", "77318", "77354",
        "77355", "77356", "77357", "77362", "77365", "77372", "77378", "77380",
        "77381", "77382", "77384", "77385", "77386", "77389"]

CATEGORIES = ["produce", "dairy", "protein", "bakery", "canned goods",
              "grains and pasta", "frozen meals", "beverages"]

# Month-of-year multipliers, January first.
GIVING_SEASON = np.array([0.8, 0.7, 0.8, 0.9, 0.9, 0.8, 0.7, 0.8, 1.0, 1.1, 1.6, 2.6])
ORDER_SEASON = np.array([1.05, 0.95, 0.95, 0.97, 1.0, 1.12, 1.18, 1.1, 0.98, 1.0, 1.15, 1.2])
STORM_MONTH = pd.Period("2024-07", freq="M")  # one demand shock month


def random_day(rng, period):
    return period.start_time + pd.Timedelta(days=int(rng.integers(0, period.days_in_month)))


def make_donors(rng, n=6000):
    first = ["Avery", "Jordan", "Casey", "Riley", "Morgan", "Quinn", "Reese", "Skyler",
             "Devon", "Harper", "Rowan", "Emerson", "Sage", "Parker", "Finley", "Dakota"]
    last = ["Alder", "Birch", "Cedar", "Dunmore", "Ellery", "Fenwick", "Garland", "Hollis",
            "Ingram", "Juniper", "Kestrel", "Larkin", "Marlow", "Norwood", "Oakes", "Pruitt"]
    orgs = ["Pinewood Hardware", "Lakeside Dental", "Conroe Creek Church", "Woodland Rotary",
            "Tall Pines Realty", "San Jacinto Feed Co", "Magnolia Family Fund", "Piney Trails Bank"]

    types = rng.choice(["individual", "business", "church", "foundation"], n, p=[0.86, 0.08, 0.04, 0.02])
    channels = rng.choice(["mail", "online", "event", "workplace"], n, p=[0.35, 0.40, 0.15, 0.10])
    # Donors join over time: a third existed before the window, the rest arrive during it.
    join_month = np.where(rng.random(n) < 0.35, 0, rng.integers(0, N_MONTHS - 1, n))
    recurring = rng.random(n) < np.where(channels == "online", 0.18, 0.05)
    loyalty = rng.beta(2, 3, n)  # hidden trait, drives giving and staying
    base_amount = np.exp(rng.normal(3.7, 0.8, n)) * np.where(types == "individual", 1, 6)

    names = [
        f"{rng.choice(first)} {rng.choice(last)}" if t == "individual"
        else f"{rng.choice(orgs)} #{rng.integers(1, 90)}"
        for t in types
    ]
    donors = pd.DataFrame({
        "donor_id": [f"D{100000 + i}" for i in range(n)],
        "name": names,
        "donor_type": types,
        "zip": rng.choice(ZIPS, n),
        "acquisition_channel": channels,
        "email_opt_in": rng.random(n) < 0.62,
        "is_recurring": recurring,
    })

    rows = []
    campaigns = {11: "Holiday Meals", 12: "Year End", 6: "Summer Kids", 7: "Summer Kids", 9: "Hunger Action Month"}
    for i in range(n):
        active = True
        # Monthly chance of lapsing for good. Loyal and recurring donors lapse less.
        lapse = 0.075 * (1.25 - loyalty[i]) * (0.35 if recurring[i] else 1.0)
        give_p = 0.9 if recurring[i] else 0.03 + 0.22 * loyalty[i]
        for m in range(join_month[i], N_MONTHS):
            period = MONTHS[m]
            first_month = m == join_month[i]
            if not first_month:
                if active and rng.random() < lapse:
                    active = False
                elif not active and rng.random() < 0.006:  # a few come back on their own
                    active = True
            if not active:
                continue
            p = 1.0 if first_month else (give_p if recurring[i] else min(0.95, give_p * GIVING_SEASON[period.month - 1]))
            if rng.random() < p:
                amount = base_amount[i] * np.exp(rng.normal(0, 0.35))
                if period.month == 12 and not recurring[i]:
                    amount *= 1.4
                rows.append((donors.donor_id[i], random_day(rng, period), round(max(5.0, amount), 2),
                             campaigns.get(period.month, "General Fund"),
                             channels[i] if rng.random() < 0.8 else "online"))

    gifts = pd.DataFrame(rows, columns=["donor_id", "gift_date", "amount", "campaign", "channel"])
    gifts = gifts.sort_values("gift_date").reset_index(drop=True)
    gifts.insert(0, "gift_id", [f"G{500000 + i}" for i in range(len(gifts))])
    first_gift = gifts.groupby("donor_id").gift_date.min().rename("first_gift_date")
    donors = donors.merge(first_gift, on="donor_id")
    return donors, gifts


def make_agencies_orders(rng, n=70):
    places = ["Conroe", "Willis", "Magnolia", "Montgomery", "Splendora", "New Caney", "Porter",
              "Cut and Shoot", "Oak Ridge", "Panorama", "Pinehurst", "Dobbin", "Grangerland", "Tamina"]
    kinds = {"pantry": "Community Pantry", "school": "School Backpack Program",
             "senior": "Senior Center", "shelter": "Shelter Kitchen", "mobile": "Mobile Market"}
    types = rng.choice(list(kinds), n, p=[0.55, 0.15, 0.12, 0.08, 0.10])
    agencies = pd.DataFrame({
        "agency_id": [f"A{200 + i}" for i in range(n)],
        "name": [f"{rng.choice(places)} {kinds[t]} {i + 1}" for i, t in enumerate(types)],
        "agency_type": types,
        "zip": rng.choice(ZIPS, n),
        "households_served": np.round(np.exp(rng.normal(5.3, 0.7, n))).astype(int),
        "has_cold_storage": rng.random(n) < 0.6,
    })
    start_m = np.where(rng.random(n) < 0.8, 0, rng.integers(1, 24, n))
    growth = rng.normal(0.006, 0.006, n)  # monthly trend per agency

    cat_share = np.array([0.20, 0.10, 0.14, 0.08, 0.20, 0.14, 0.08, 0.06])
    rows = []
    for i in range(n):
        share = rng.dirichlet(cat_share * 40)
        if not agencies.has_cold_storage[i]:  # no cooler: little dairy, protein, frozen
            share[[1, 2, 6]] *= 0.15
            share /= share.sum()
        if types[i] == "school":
            season_adj = np.array([1.1, 1.1, 1.1, 1.1, 1.0, 0.3, 0.2, 0.8, 1.2, 1.2, 1.1, 0.9])
        else:
            season_adj = ORDER_SEASON
        monthly_base = agencies.households_served[i] * 55  # pounds per month
        for m in range(start_m[i], N_MONTHS):
            period = MONTHS[m]
            level = monthly_base * season_adj[period.month - 1] * (1 + growth[i]) ** m
            if period == STORM_MONTH:
                level *= 1.6
            for week in range(4):
                if rng.random() < 0.06:  # skipped week
                    continue
                day = period.start_time + pd.Timedelta(days=week * 7 + int(rng.integers(0, 5)))
                for c, cat in enumerate(CATEGORIES):
                    lbs = level / 4 * share[c] * np.exp(rng.normal(0, 0.22))
                    if lbs >= 10:
                        rows.append((agencies.agency_id[i], day, cat, int(round(lbs))))
    orders = pd.DataFrame(rows, columns=["agency_id", "order_date", "category", "pounds"])
    orders = orders.sort_values("order_date").reset_index(drop=True)
    orders.insert(0, "order_id", [f"O{700000 + i}" for i in range(len(orders))])
    return agencies, orders


def make_stores_pickups(rng, n=25):
    chains = ["Pine Market", "Lone Star Grocer", "FreshWay", "Bayou Foods", "Valu Corner"]
    stores = pd.DataFrame({
        "store_id": [f"S{300 + i}" for i in range(n)],
        "name": [f"{rng.choice(chains)} #{rng.integers(100, 999)}" for _ in range(n)],
        "zip": rng.choice(ZIPS, n),
    })
    shelf = {"produce": 3, "dairy": 5, "bakery": 2, "meat": 2, "deli": 1, "dry goods": 60}
    mean_lbs = {"produce": 180, "dairy": 90, "bakery": 110, "meat": 60, "deli": 35, "dry goods": 70}
    weekday_adj = np.array([1.3, 1.0, 0.9, 1.0, 1.1, 0.8, 0.5])  # Monday first
    size = np.exp(rng.normal(0, 0.4, n))
    days = pd.date_range(START, END, freq="D")
    rows = []
    for i in range(n):
        for d in days:
            if rng.random() < 0.12:  # no pickup that day
                continue
            for cat, mu in mean_lbs.items():
                if rng.random() < 0.25:  # category absent today
                    continue
                lbs = mu * size[i] * weekday_adj[d.day_of_week] * np.exp(rng.normal(0, 0.6))
                life = max(1, shelf[cat] + int(rng.integers(-1, 2)))
                rows.append((stores.store_id[i], d, cat, int(round(lbs)), life))
    pickups = pd.DataFrame(rows, columns=["store_id", "pickup_date", "category", "pounds", "shelf_life_days"])
    pickups.insert(0, "pickup_id", [f"P{900000 + i}" for i in range(len(pickups))])
    return stores, pickups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(Path(__file__).parent.parent / "data" / "synthetic"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    tables = {}
    tables["donors"], tables["gifts"] = make_donors(rng)
    tables["agencies"], tables["orders"] = make_agencies_orders(rng)
    tables["stores"], tables["pickups"] = make_stores_pickups(rng)
    for name, df in tables.items():
        df.to_csv(out / f"{name}.csv", index=False, date_format="%Y-%m-%d")
        print(f"{name:9s} {len(df):>8,} rows  -> {out / (name + '.csv')}")


if __name__ == "__main__":
    main()
