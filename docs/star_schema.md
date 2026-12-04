# Star schema

Built by `scripts/07_star_schema.py` from `data_clean/hospital_week_clean.csv.gz`. DDL is in `sql/05_star_schema.sql`.

**Grain of the fact table:** one row per hospital per reporting week (Sunday start). 165,935 rows, 877 hospitals, 195 weeks.

```mermaid
erDiagram
    dim_state ||--o{ dim_hospital : "state_key"
    dim_hospital ||--o{ fact_hospital_week : "hospital_key"
    dim_date ||--o{ fact_hospital_week : "week_key"
    dim_state { text state_key PK  text state_group }
    dim_hospital { int hospital_key PK  text hospital_pk  text state_key FK  text ownership  text ky_side  int stable_reporter }
    dim_date { int week_key PK  text week_start  int year  int quarter  text covid_wave }
    fact_hospital_week { int hospital_key FK  int week_key FK  real icu_beds  real icu_used  real icu_occ  real inp_occ  int main_ok }
```

| Table | Rows | Key | Holds |
|---|---|---|---|
| fact_hospital_week | 165,935 | hospital_key + week_key | Bed counts, occupancy and the cleaning flags |
| dim_hospital | 877 | hospital_key (hospital_pk is the HHS key) | Name, location, ownership, CMS rating, Kentucky side, reporter status |
| dim_state | 8 | state_key | Kentucky vs border-states group |
| dim_date | 195 | week_key (yyyymmdd) | Year, month, quarter, COVID wave label |

## Design choices
- Measures stay on the fact table exactly as cleaned. Occupancy is blank when the source rule blanks it, so ratios are averaged or summed the same way as in the earlier scripts.
- Hospital attributes sit in the dimension because the check in `sql/07_star_checks.sql` shows they never change across weeks for a hospital.
- The wave dates are analyst choices carried over from `scripts/02_analyze.py`, not official definitions.
- State-level files (`state_week_clean.csv`, staffing shortage) are a different grain and are not part of this star.

## Checks (all must return 0)
Row count and grain, orphan keys in both directions, conflicting hospital attributes, bed totals reconcile between staging and fact, occupancy within the 150% cap, Sunday weeks, and no missing weeks. Two results are then rebuilt from the star and compared with the earlier outputs: the wave comparison (max gap 0.00005) and weekly ICU occupancy by state (max gap 0).
