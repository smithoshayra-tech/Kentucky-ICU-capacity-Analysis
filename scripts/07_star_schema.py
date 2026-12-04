"""
07_star_schema.py
Builds a star schema (fact_hospital_week plus dim_hospital, dim_state, dim_date) from the cleaned hospital-week file
in an in-memory SQLite database, then:
  1. runs the integrity checks in sql/07_star_checks.sql (every one must return 0),
  2. rebuilds two earlier results from the star and compares them with the earlier outputs
     (wave comparison from sql/06_star_wave_gap.sql vs outputs/ky_vs_peers_tests.csv,
      state-week ICU occupancy vs outputs/kpi_state_week.csv),
  3. writes one CSV per table to tableau_extracts/star/ so Tableau or Power BI can relate them.
The script stops with an error if any check or comparison fails.
"""
import re
import sqlite3
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql"
OUT = ROOT / "tableau_extracts" / "star"
OUT.mkdir(parents=True, exist_ok=True)

h = pd.read_csv(ROOT / "data_clean" / "hospital_week_clean.csv.gz", low_memory=False)
h = h.rename(columns={"collection_week": "week"})
h["week"] = h["week"].astype(str).str[:10]
h["hospital_pk"] = h["hospital_pk"].astype(str)
for c in ["stable_reporter", "main_ok", "flag_over100", "flag_spike", "flag_spike_inp", "flag_cap_shift", "is_metro_micro"]:
    h[c] = h[c].astype(int)

con = sqlite3.connect(":memory:")
h.to_sql("hospital_week", con, index=False)
con.executescript((SQL / "05_star_schema.sql").read_text())

# ---------------------------------------------------------------- 1. integrity checks
checks = re.findall(r"-- check: (.+?)\n(.*?;)", (SQL / "07_star_checks.sql").read_text(), flags=re.S)
failed = []
for name, query in checks:
    n = con.execute(query).fetchone()[0]
    print(f"{'OK  ' if n == 0 else 'FAIL'} {name} ({n})")
    if n != 0:
        failed.append(name)
assert not failed, f"star schema checks failed: {failed}"

# ---------------------------------------------------------------- 2. compare with earlier results
waves = pd.read_sql_query((SQL / "06_star_wave_gap.sql").read_text(), con)
tests = pd.read_csv(ROOT / "outputs" / "ky_vs_peers_tests.csv")
tests = tests[tests["metric"] == "share_ge90_in_wave"].set_index("comparison")
gaps = []
for _, r in waves.iterrows():
    col = "ky_mean" if r["state_group"] == "Kentucky" else "peers_mean"
    gaps.append(abs(r["mean_share_ge90"] - tests.loc[r["covid_wave"], col]))
    n_col = "n_ky" if r["state_group"] == "Kentucky" else "n_peers"
    assert r["hospitals"] == tests.loc[r["covid_wave"], n_col], f"hospital count differs in {r['covid_wave']}"
print(waves.to_string(index=False))
print(f"max gap, wave shares (star vs pandas): {max(gaps):.6f}")
assert max(gaps) < 1e-3, "wave comparison from the star does not match the earlier result"

star_k1 = pd.read_sql_query(
    """
    WITH ever_icu AS (SELECT DISTINCT hospital_key FROM fact_hospital_week WHERE icu_occ IS NOT NULL AND icu_beds > 0)
    SELECT h.state_key AS state, d.week_start AS week,
           ROUND(SUM(CASE WHEN f.icu_occ IS NOT NULL AND f.icu_beds > 0 THEN f.icu_used ELSE 0 END) * 1.0 /
                 NULLIF(SUM(CASE WHEN f.icu_occ IS NOT NULL AND f.icu_beds > 0 THEN f.icu_beds ELSE 0 END), 0), 4) AS k1
    FROM fact_hospital_week f
    JOIN dim_hospital h ON h.hospital_key = f.hospital_key
    JOIN dim_date d ON d.week_key = f.week_key
    WHERE f.hospital_key IN (SELECT hospital_key FROM ever_icu)
    GROUP BY h.state_key, d.week_start
    """, con)
ref = pd.read_csv(ROOT / "outputs" / "kpi_state_week.csv")
ref["week"] = ref["week"].astype(str).str[:10]
m = star_k1.merge(ref[["state", "week", "k1_icu_occupancy"]], on=["state", "week"], how="outer", indicator=True)
assert (m["_merge"] == "both").all(), "state-week rows differ between the star and kpi_state_week.csv"
gap_k1 = (m["k1"] - m["k1_icu_occupancy"]).abs().max()
print(f"max gap, K1 ICU occupancy by state-week (star vs earlier KPI table): {gap_k1:.6f}")
assert gap_k1 < 1e-3, "K1 from the star does not match the earlier KPI table"

# ---------------------------------------------------------------- 3. extracts for Tableau / Power BI
for t in ["dim_state", "dim_hospital", "dim_date", "fact_hospital_week"]:
    df = pd.read_sql_query(f"SELECT * FROM {t}", con)
    df.to_csv(OUT / f"{t}.csv", index=False)
    print(f"wrote tableau_extracts/star/{t}.csv ({len(df):,} rows)")
print("OK: star schema built, checked and reconciled with the earlier results")
