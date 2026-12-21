"""East vs West Kentucky: one set of definitions for strain, room to place patients and data completeness.
East/West = nearest hub (UK or UofL), an analyst rule from step 1.12, NOT an official RMOCC boundary."""
from pathlib import Path
import sqlite3
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "east_west"; OUT.mkdir(parents=True, exist_ok=True)
HIGH, LOW, MIN_BEDS, RADIUS = 0.90, 0.80, 2, 60
WAVES = {"Winter 2020-21": ("2020-10-18", "2021-02-28"), "Delta 2021": ("2021-07-25", "2021-11-14"),
         "Omicron 2021-22": ("2021-12-12", "2022-03-06")}
SIDE = {"Lexington-side": "East", "Louisville-side": "West"}

h = pd.read_csv(ROOT / "data_clean" / "hospital_week_clean.csv.gz", low_memory=False,
                parse_dates=["collection_week"], dtype={"hospital_pk": str})
ky = h[h.state == "KY"].copy()
ky["side"] = ky.ky_side.map(SIDE)
ky["wave"] = None
for k, (a, b) in WAVES.items():
    ky.loc[ky.collection_week.between(a, b), "wave"] = k

def miles(a, b, c, d):
    p1, p2 = np.radians(a), np.radians(c)
    x = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(d - b) / 2) ** 2
    return 2 * 3958.8 * np.arcsin(np.sqrt(x))

use = ky[ky.icu_occ.notna() & (ky.icu_beds > 0) & ky.lat.notna()].copy()
use["open"] = (use.icu_beds - use.icu_used).clip(lower=0)
rows, latest_list = [], []
last_week = use.collection_week.max()
for wk, g in use.groupby("collection_week"):
    for r in g[g.icu_occ >= HIGH].itertuples():
        d = miles(r.lat, r.lon, g.lat.values, g.lon.values)
        near = g.assign(miles=d)
        near = near[(near.hospital_pk != r.hospital_pk) & (near.miles <= RADIUS) & (near.icu_occ < LOW)]
        own, total = near[near.side == r.side].open.sum(), near.open.sum()
        rows.append({"week": wk, "wave": r.wave, "hospital_pk": r.hospital_pk, "side": r.side,
                     "no_room": total < MIN_BEDS, "only_across": total >= MIN_BEDS and own < MIN_BEDS})
        if wk == last_week:
            for n in near[near.open >= MIN_BEDS].nsmallest(3, "miles").itertuples():
                latest_list.append({"week": wk.date(), "strained_hospital": r.hospital_name, "side": r.side,
                                    "option": n.hospital_name, "option_side": n.side, "miles": round(n.miles, 1),
                                    "open_icu_beds_weekly_avg": round(n.open, 1)})
s = pd.DataFrame(rows)
s.to_csv(OUT / "strained_hospital_weeks.csv", index=False)
pd.DataFrame(latest_list, columns=["week", "strained_hospital", "side", "option", "option_side", "miles",
             "open_icu_beds_weekly_avg"]).to_csv(OUT / "placement_options_latest_week.csv", index=False)

def summary(d):
    return d.groupby("side").agg(hospitals=("hospital_pk", "nunique"), strained_weeks=("week", "size"),
                                 no_room=("no_room", "sum"), only_across=("only_across", "sum"))
parts = [summary(s).assign(period="All weeks")] + [summary(s[s.wave == k]).assign(period=k) for k in WAVES]
t = pd.concat(parts).reset_index()
t["no_room_share"] = t.no_room / t.strained_weeks
t["only_across_share"] = t.only_across / t.strained_weeks
t.to_csv(OUT / "side_summary.csv", index=False)

# permutation test over hospitals (side labels shuffled between hospitals)
def perm(d, col, n=10000, seed=7):
    g = d.groupby("hospital_pk").agg(side=("side", "first"), x=(col, "sum"), n=(col, "size"))
    east = (g.side == "East").values
    stat = lambda m: g.x.values[m].sum() / g.n.values[m].sum() - g.x.values[~m].sum() / g.n.values[~m].sum()
    obs = stat(east); rng = np.random.default_rng(seed)
    hits = sum(abs(stat(rng.permutation(east))) >= abs(obs) - 1e-12 for _ in range(n))
    return obs, (hits + 1) / (n + 1)
tests = []
for label, d in [("All weeks", s), ("Delta 2021", s[s.wave == "Delta 2021"]),
                 ("Omicron 2021-22", s[s.wave == "Omicron 2021-22"])]:
    for col in ["no_room", "only_across"]:
        o, p = perm(d, col); tests.append({"period": label, "measure": col, "east_minus_west": o, "perm_p": p})
pd.DataFrame(tests).to_csv(OUT / "tests.csv", index=False)

# completeness only for hospitals that reported ICU occupancy at least once
icu_ids = ky[ky.icu_occ.notna()].hospital_pk.unique()
q = ky[ky.hospital_pk.isin(icu_ids)].assign(missing=lambda d: d.icu_occ.isna()).groupby("side").agg(hospitals=("hospital_pk", "nunique"),
        hospital_weeks=("missing", "size"), missing_icu=("missing", "sum"))
q["missing_share"] = q.missing_icu / q.hospital_weeks
q.to_csv(OUT / "data_completeness.csv")

# independent SQL recount of the summary
con = sqlite3.connect(":memory:")
s.assign(week=s.week.astype(str)).to_sql("s", con, index=False)
sql = pd.read_sql("SELECT side, COUNT(*) strained_weeks, SUM(no_room) no_room, SUM(only_across) only_across FROM s GROUP BY side ORDER BY side", con)
a = t[t.period == "All weeks"].set_index("side")[["strained_weeks", "no_room", "only_across"]].sort_index()
assert (sql.set_index("side").values == a.values).all()
delta = s[s.wave == "Delta 2021"]
assert len(delta) == 510 and int(delta.no_room.sum()) == 198, "does not reproduce the earlier Delta figures"

fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
for i, (col, title) in enumerate([("no_room_share", "No room within 60 miles"),
                                  ("only_across_share", "Room only across the East/West line")]):
    p = t[t.period != "All weeks"].pivot(index="period", columns="side", values=col).loc[list(WAVES)] * 100
    p.plot.bar(ax=ax[i], rot=0, color=["#1f4e79", "#c58b2b"])
    ax[i].set_title(title); ax[i].set_xlabel(""); ax[i].set_ylabel("% of strained hospital-weeks")
    for c in ax[i].containers: ax[i].bar_label(c, fmt="%.0f%%", fontsize=8)
    ax[i].set_xticklabels(["Winter\n2020-21", "Delta\n2021", "Omicron\n2021-22"])
fig.text(0.01, 0.01, "Strained = 90%+ of staffed ICU beds. East/West = nearest of UK or UofL (analyst rule). Public HHS data; shows beds, not transfers.", fontsize=8)
plt.tight_layout(rect=(0, 0.04, 1, 1)); plt.savefig(OUT / "east_west.png", dpi=150)

print(t.to_string()); print(pd.DataFrame(tests).to_string()); print(q.to_string())
print("last week", last_week.date(), "options rows", len(latest_list))
