-- Integrity checks for the star schema. Every query returns the number of violations; scripts/07_star_schema.py
-- stops with an error if any of them is not 0. Lines starting with "-- check:" name the query that follows.

-- check: fact row count equals staging row count
SELECT ABS((SELECT COUNT(*) FROM fact_hospital_week) - (SELECT COUNT(*) FROM hospital_week));

-- check: fact grain is one row per hospital per week
SELECT COUNT(*) - COUNT(DISTINCT hospital_key || '-' || week_key) FROM fact_hospital_week;

-- check: no fact rows without a hospital
SELECT COUNT(*) FROM fact_hospital_week f LEFT JOIN dim_hospital h ON h.hospital_key = f.hospital_key WHERE h.hospital_key IS NULL;

-- check: no fact rows without a week
SELECT COUNT(*) FROM fact_hospital_week f LEFT JOIN dim_date d ON d.week_key = f.week_key WHERE d.week_key IS NULL;

-- check: no hospitals without a state
SELECT COUNT(*) FROM dim_hospital h LEFT JOIN dim_state s ON s.state_key = h.state_key WHERE s.state_key IS NULL;

-- check: every hospital has one set of descriptive attributes in the source (so the dimension is not hiding conflicts)
SELECT COUNT(*) FROM (
    SELECT hospital_pk
    FROM hospital_week
    GROUP BY hospital_pk
    HAVING COUNT(DISTINCT COALESCE(hospital_name, '') || '|' || COALESCE(state, '') || '|' || COALESCE(ownership, '') || '|' ||
                          COALESCE(hospital_subtype, '') || '|' || COALESCE(ky_side, '') || '|' || stable_reporter) > 1
);

-- check: staffed ICU beds add up between staging and fact (difference rounded to whole beds)
SELECT CAST(ROUND(ABS((SELECT SUM(icu_beds) FROM fact_hospital_week) - (SELECT SUM(icu_beds) FROM hospital_week))) AS INTEGER);

-- check: ICU used adds up between staging and fact (difference rounded to whole beds)
SELECT CAST(ROUND(ABS((SELECT SUM(icu_used) FROM fact_hospital_week) - (SELECT SUM(icu_used) FROM hospital_week))) AS INTEGER);

-- check: ICU occupancy stays within the cleaning cap of 150%
SELECT COUNT(*) FROM fact_hospital_week WHERE icu_occ < 0 OR icu_occ > 1.5;

-- check: every week in dim_date starts on a Sunday
SELECT COUNT(*) FROM dim_date WHERE STRFTIME('%w', week_start) <> '0';

-- check: weeks are continuous, with no missing week between the first and last
SELECT (CAST((JULIANDAY(MAX(week_start)) - JULIANDAY(MIN(week_start))) / 7 AS INTEGER) + 1) - COUNT(*) FROM dim_date;
