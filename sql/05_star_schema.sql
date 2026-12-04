-- Star schema for the cleaned hospital-week file.
-- Grain of the fact table: one row per hospital per reporting week (Sunday start).
-- Dimensions: dim_hospital (who), dim_state (where, and Kentucky vs border-state group), dim_date (when, with the three COVID waves).
-- Input: the staging table hospital_week, loaded from data_clean/hospital_week_clean.csv.gz by scripts/07_star_schema.py.
-- Wave dates are the same ones used in scripts/02_analyze.py. They are analyst choices, not official definitions.

DROP VIEW  IF EXISTS v_hospital_week;
DROP TABLE IF EXISTS fact_hospital_week;
DROP TABLE IF EXISTS dim_hospital;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_state;

CREATE TABLE dim_state (
    state_key    TEXT PRIMARY KEY,
    state_group  TEXT NOT NULL CHECK (state_group IN ('Kentucky', 'Border states'))
);

CREATE TABLE dim_hospital (
    hospital_key          INTEGER PRIMARY KEY,
    hospital_pk           TEXT NOT NULL UNIQUE,
    ccn                   TEXT,
    hospital_name         TEXT,
    city                  TEXT,
    zip                   TEXT,
    state_key             TEXT NOT NULL REFERENCES dim_state (state_key),
    county                TEXT,
    fips_code             REAL,
    hospital_subtype      TEXT,
    ownership             TEXT,
    emergency_services    TEXT,
    cms_rating            REAL,
    is_metro_micro        INTEGER,
    lat                   REAL,
    lon                   REAL,
    ky_side               TEXT,
    miles_to_nearest_hub  REAL,
    hosp_valid_icu_weeks  INTEGER,
    stable_reporter       INTEGER NOT NULL
);

CREATE TABLE dim_date (
    week_key    INTEGER PRIMARY KEY,      -- yyyymmdd of the Sunday that starts the week
    week_start  TEXT NOT NULL UNIQUE,
    year        INTEGER NOT NULL,
    month       INTEGER NOT NULL,
    quarter     INTEGER NOT NULL,
    covid_wave  TEXT NOT NULL
);

CREATE TABLE fact_hospital_week (
    hospital_key     INTEGER NOT NULL REFERENCES dim_hospital (hospital_key),
    week_key         INTEGER NOT NULL REFERENCES dim_date (week_key),
    inp_beds         REAL,
    inp_used         REAL,
    inp_covid        REAL,
    icu_beds         REAL,
    icu_used         REAL,
    icu_covid        REAL,
    inp_occ          REAL,
    icu_occ          REAL,
    flag_over100     INTEGER NOT NULL,
    flag_spike       INTEGER NOT NULL,
    flag_spike_inp   INTEGER NOT NULL,
    flag_cap_shift   INTEGER NOT NULL,
    main_ok          INTEGER NOT NULL,
    PRIMARY KEY (hospital_key, week_key)
);

INSERT INTO dim_state (state_key, state_group)
SELECT DISTINCT state, CASE WHEN state = 'KY' THEN 'Kentucky' ELSE 'Border states' END
FROM hospital_week;

INSERT INTO dim_hospital (hospital_key, hospital_pk, ccn, hospital_name, city, zip, state_key, county, fips_code,
                          hospital_subtype, ownership, emergency_services, cms_rating, is_metro_micro, lat, lon,
                          ky_side, miles_to_nearest_hub, hosp_valid_icu_weeks, stable_reporter)
SELECT ROW_NUMBER() OVER (ORDER BY hospital_pk), hospital_pk, MIN(ccn), MIN(hospital_name), MIN(city), MIN(zip), MIN(state),
       MIN(county), MIN(fips_code), MIN(hospital_subtype), MIN(ownership), MIN(emergency_services), MIN(cms_rating),
       MIN(is_metro_micro), MIN(lat), MIN(lon), MIN(ky_side), MIN(miles_to_nearest_hub), MIN(hosp_valid_icu_weeks),
       MIN(stable_reporter)
FROM hospital_week
GROUP BY hospital_pk;

INSERT INTO dim_date (week_key, week_start, year, month, quarter, covid_wave)
SELECT CAST(REPLACE(week, '-', '') AS INTEGER),
       week,
       CAST(STRFTIME('%Y', week) AS INTEGER),
       CAST(STRFTIME('%m', week) AS INTEGER),
       (CAST(STRFTIME('%m', week) AS INTEGER) + 2) / 3,
       CASE WHEN week BETWEEN '2020-10-18' AND '2021-02-28' THEN 'Winter 2020-21'
            WHEN week BETWEEN '2021-07-25' AND '2021-11-14' THEN 'Delta 2021'
            WHEN week BETWEEN '2021-12-12' AND '2022-03-06' THEN 'Omicron 2021-22'
            ELSE 'Outside waves' END
FROM (SELECT DISTINCT week FROM hospital_week);

INSERT INTO fact_hospital_week
SELECT h.hospital_key, CAST(REPLACE(w.week, '-', '') AS INTEGER),
       w.inp_beds, w.inp_used, w.inp_covid, w.icu_beds, w.icu_used, w.icu_covid, w.inp_occ, w.icu_occ,
       w.flag_over100, w.flag_spike, w.flag_spike_inp, w.flag_cap_shift, w.main_ok
FROM hospital_week w
JOIN dim_hospital h ON h.hospital_pk = w.hospital_pk;

-- Convenience view for analysts and BI tools that prefer one flat table.
CREATE VIEW v_hospital_week AS
SELECT f.hospital_key, h.hospital_pk, h.hospital_name, h.state_key AS state, s.state_group, h.ky_side,
       d.week_start AS week, d.year, d.quarter, d.covid_wave,
       f.icu_beds, f.icu_used, f.icu_occ, f.inp_beds, f.inp_used, f.inp_occ, f.main_ok, h.stable_reporter
FROM fact_hospital_week f
JOIN dim_hospital h ON h.hospital_key = f.hospital_key
JOIN dim_state s ON s.state_key = h.state_key
JOIN dim_date d ON d.week_key = f.week_key;
