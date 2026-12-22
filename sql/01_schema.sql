-- =====================================================================
-- Air quality database (SINAICA), star schema
--   Dimensions: municipality, city, station, standard
--   Facts:      daily_measurement (one valid day per station and pollutant)
--               station_coverage  (data sufficiency by station and year)
-- Engine: SQLite. Rebuilt from scratch every time build_database.py runs.
-- =====================================================================

PRAGMA foreign_keys = ON;

DROP VIEW  IF EXISTS v_city;
DROP VIEW  IF EXISTS v_trend;
DROP VIEW  IF EXISTS v_ranking;
DROP VIEW  IF EXISTS v_days_over_limit;
DROP VIEW  IF EXISTS v_city_year_coverage;
DROP VIEW  IF EXISTS v_station_days;
DROP TABLE IF EXISTS daily_measurement;
DROP TABLE IF EXISTS station_coverage;
DROP TABLE IF EXISTS station;
DROP TABLE IF EXISTS city;
DROP TABLE IF EXISTS municipality;
DROP TABLE IF EXISTS standard;

-- Municipalities from the 2020 Census (INEGI) with at least one station.
CREATE TABLE municipality (
    mun_code    TEXT PRIMARY KEY,             -- 5-digit INEGI code (state + municipality)
    state       TEXT NOT NULL,
    name        TEXT NOT NULL,
    population  INTEGER NOT NULL              -- total population, 2020 Census
);

-- A city groups one or more monitoring networks (see CITIES in exceedance_days.py).
-- state: that of most of its stations. region: Banco de México regions.
-- population: sum of the municipalities with a station (2020 Census), that is, the
-- people who live where air is already measured. latitude and longitude: median of its stations.
CREATE TABLE city (
    city_id        INTEGER PRIMARY KEY,
    name           TEXT NOT NULL UNIQUE,
    state          TEXT,
    region         TEXT,
    population     INTEGER,
    municipalities INTEGER,                   -- how many municipalities population adds up
    latitude       REAL,
    longitude      REAL
);

-- Stations in the SINAICA catalog, with the location from their record in the portal.
CREATE TABLE station (
    station_id    INTEGER PRIMARY KEY,        -- SINAICA's station id
    code          TEXT,
    name          TEXT NOT NULL,
    network       TEXT NOT NULL,
    city_id       INTEGER NOT NULL REFERENCES city (city_id),
    mun_code      TEXT REFERENCES municipality (mun_code),
    latitude      REAL,
    longitude     REAL,
    altitude_m    REAL,                       -- NULL if SINAICA does not report it
    coord_warning TEXT                        -- note if the coordinates do not match the city
);

-- Limits set by NOM-020-SSA1-2021 (ozone). The standard lowers the 8-hour limit in stages.
-- is_criterion = 1 marks the limits this analysis uses to say a day "exceeds".
CREATE TABLE standard (
    standard_id      INTEGER PRIMARY KEY,
    pollutant        TEXT NOT NULL,              -- 'O3', 'PM2.5'
    averaging_period TEXT NOT NULL,              -- '1h', '8h'
    limit_value      REAL NOT NULL,
    unit             TEXT NOT NULL,
    stage            TEXT NOT NULL,
    is_criterion     INTEGER NOT NULL DEFAULT 0, -- 1 = main limit of the analysis
    is_2022_ref      INTEGER NOT NULL DEFAULT 0, -- 1 = limit in force in 2022-2023
    note             TEXT
);

INSERT INTO standard (pollutant, averaging_period, limit_value, unit, stage, is_criterion, is_2022_ref, note) VALUES
 ('O3', '1h', 0.090, 'ppm', 'All stages', 1, 1, '1-hour maximum; the day needs 18 measured hours'),
 ('O3', '8h', 0.065, 'ppm', 'Year 1 (from 2021-12-27)', 0, 1, 'Maximum of the 8-hour moving averages'),
 ('O3', '8h', 0.060, 'ppm', 'Year 3', 0, 0, 'Maximum of the 8-hour moving averages'),
 ('O3', '8h', 0.051, 'ppm', 'Year 5 (final)', 1, 0, 'Ranking criterion: compares every year against the same limit');

-- Facts: one valid day per station (18 or more 8-hour moving averages).
-- Only station-years with sufficient data, 2019-2023 (as produced by exceedance_days.py).
CREATE TABLE daily_measurement (
    station_id  INTEGER NOT NULL REFERENCES station (station_id),
    pollutant   TEXT    NOT NULL,
    date        TEXT    NOT NULL,             -- 'YYYY-MM-DD'
    year        INTEGER NOT NULL,
    max_8h      REAL,                         -- ppm, rounded to 3 decimals
    max_1h      REAL,                         -- ppm; NULL if the day had fewer than 18 hours
    PRIMARY KEY (station_id, pollutant, date)
);

-- Sufficiency by station and year (from data_coverage.py). Includes every station,
-- even those that did not measure, so the monitoring gaps are visible.
CREATE TABLE station_coverage (
    station_id         INTEGER NOT NULL REFERENCES station (station_id),
    pollutant          TEXT    NOT NULL,
    year               INTEGER NOT NULL,
    valid_days         INTEGER NOT NULL,
    pct_days           REAL    NOT NULL,
    is_sufficient      INTEGER NOT NULL,      -- 1 if it has 75% of the days of the year
    PRIMARY KEY (station_id, pollutant, year)
);

CREATE INDEX ix_measurement_year ON daily_measurement (pollutant, year);
CREATE INDEX ix_station_city ON station (city_id);
