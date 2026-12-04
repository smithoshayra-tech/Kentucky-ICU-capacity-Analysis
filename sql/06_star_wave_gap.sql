-- The headline wave comparison, rebuilt from the star schema instead of the flat file.
-- Share of weeks each hospital's adult ICU was 90% full or more inside a wave, averaged across hospitals,
-- Kentucky vs border states. Same rules as scripts/02_analyze.py (per-wave version): stable reporters only,
-- staffed ICU beds > 0, valid ICU value, and at least 8 valid weeks in the wave.
WITH per_hospital AS (
    SELECT d.covid_wave,
           s.state_group,
           h.hospital_key,
           COUNT(*)                                              AS valid_weeks,
           AVG(CASE WHEN f.icu_occ >= 0.90 THEN 1.0 ELSE 0.0 END) AS share_ge90
    FROM fact_hospital_week f
    JOIN dim_hospital h ON h.hospital_key = f.hospital_key
    JOIN dim_state   s ON s.state_key    = h.state_key
    JOIN dim_date    d ON d.week_key     = f.week_key
    WHERE d.covid_wave <> 'Outside waves'
      AND h.stable_reporter = 1
      AND f.icu_occ IS NOT NULL
      AND f.icu_beds > 0
    GROUP BY d.covid_wave, s.state_group, h.hospital_key
    HAVING COUNT(*) >= 8
)
SELECT covid_wave,
       state_group,
       COUNT(*)                   AS hospitals,
       ROUND(AVG(share_ge90), 4)  AS mean_share_ge90
FROM per_hospital
GROUP BY covid_wave, state_group
ORDER BY covid_wave, state_group;
