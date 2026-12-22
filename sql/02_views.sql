-- =====================================================================
-- Summary views. They store no data: they are recomputed when queried.
-- Analysis period: 2019-2023.
-- =====================================================================

-- ---------------------------------------------------------------------
-- v_station_days (helper view)
-- By station and year: valid days and how many exceed the standard.
-- A day exceeds if its 8-hour maximum is above the main limit (0.051 ppm)
-- or its 1-hour maximum is above 0.090 ppm. Limits come from the standard table.
-- The 1e-9 keeps a 0.051 stored as 0.05100000001 from counting as an exceedance.
-- ---------------------------------------------------------------------
CREATE VIEW v_station_days AS
WITH limits AS (
    SELECT pollutant,
           MAX(CASE WHEN averaging_period = '8h' AND is_criterion = 1 THEN limit_value END) AS lim_8h,
           MAX(CASE WHEN averaging_period = '8h' AND is_2022_ref = 1  THEN limit_value END) AS lim_8h_2022,
           MAX(CASE WHEN averaging_period = '1h' AND is_criterion = 1 THEN limit_value END) AS lim_1h
    FROM standard
    GROUP BY pollutant
),
evaluated AS (
    SELECT m.station_id, m.pollutant, m.year, m.date,
           CASE WHEN m.max_8h > l.lim_8h + 1e-9
                  OR m.max_1h > l.lim_1h + 1e-9 THEN 1 ELSE 0 END      AS exceeds,
           CASE WHEN m.max_8h > l.lim_8h_2022 + 1e-9
                  OR m.max_1h > l.lim_1h + 1e-9 THEN 1 ELSE 0 END      AS exceeds_2022
    FROM daily_measurement m
    JOIN limits l ON l.pollutant = m.pollutant
    WHERE m.year BETWEEN 2019 AND 2023
)
SELECT s.city_id, ev.station_id, ev.pollutant, ev.year,
       COUNT(*)                                    AS valid_days,
       SUM(ev.exceeds)                             AS days_over,
       SUM(ev.exceeds_2022)                        AS days_over_2022,
       100.0 * SUM(ev.exceeds)      / COUNT(*)     AS pct_over,
       100.0 * SUM(ev.exceeds_2022) / COUNT(*)     AS pct_over_2022
FROM evaluated ev
JOIN station s ON s.station_id = ev.station_id
GROUP BY s.city_id, ev.station_id, ev.pollutant, ev.year;


-- ---------------------------------------------------------------------
-- v_city_year_coverage
-- By city and year: how many stations it has, how many measured enough,
-- and whether the year counts (at least one station with 75% of the days).
-- ---------------------------------------------------------------------
CREATE VIEW v_city_year_coverage AS
SELECT c.city_id,
       c.name                                     AS city,
       sc.pollutant,
       sc.year,
       COUNT(*)                                   AS stations,
       SUM(CASE WHEN sc.valid_days > 0 THEN 1 ELSE 0 END) AS stations_with_data,
       SUM(sc.is_sufficient)                      AS sufficient_stations,
       SUM(sc.valid_days)                         AS valid_days,
       CASE WHEN SUM(sc.is_sufficient) > 0 THEN 1 ELSE 0 END AS is_sufficient
FROM station_coverage sc
JOIN station s ON s.station_id = sc.station_id
JOIN city    c ON c.city_id    = s.city_id
WHERE sc.year BETWEEN 2019 AND 2023
GROUP BY c.city_id, c.name, sc.pollutant, sc.year;


-- ---------------------------------------------------------------------
-- v_days_over_limit
-- By city and year: percentage of days over the limit, averaged across its stations
-- (so the number of stations does not weigh in), and its equivalent in days of a
-- 365-day year. Also counts the days when at least one station exceeded.
-- ---------------------------------------------------------------------
CREATE VIEW v_days_over_limit AS
WITH by_city AS (
    SELECT city_id, pollutant, year,
           COUNT(*)            AS stations,
           AVG(pct_over)       AS pct_over,
           AVG(pct_over_2022)  AS pct_over_2022
    FROM v_station_days
    GROUP BY city_id, pollutant, year
),
any_station AS (                            -- one row per city and date
    SELECT s.city_id, m.pollutant, m.year, m.date,
           MAX(CASE WHEN m.max_8h > l8.limit_value + 1e-9
                      OR m.max_1h > l1.limit_value + 1e-9 THEN 1 ELSE 0 END) AS exceeds
    FROM daily_measurement m
    JOIN station s ON s.station_id = m.station_id
    JOIN standard l8 ON l8.pollutant = m.pollutant AND l8.averaging_period = '8h' AND l8.is_criterion = 1
    JOIN standard l1 ON l1.pollutant = m.pollutant AND l1.averaging_period = '1h' AND l1.is_criterion = 1
    WHERE m.year BETWEEN 2019 AND 2023
    GROUP BY s.city_id, m.pollutant, m.year, m.date
)
SELECT c.city_id,
       c.name                            AS city,
       p.pollutant,
       p.year,
       p.stations,
       CAST(ROUND(p.pct_over * 3.65) AS INTEGER) AS equivalent_days,
       ROUND(p.pct_over, 3)              AS pct_over,
       ROUND(p.pct_over_2022, 3)         AS pct_over_2022,
       COUNT(a.date)                     AS days_with_data,
       SUM(a.exceeds)                    AS days_any_station
FROM by_city p
JOIN city c ON c.city_id = p.city_id
JOIN any_station a ON a.city_id = p.city_id AND a.pollutant = p.pollutant AND a.year = p.year
GROUP BY c.city_id, c.name, p.pollutant, p.year, p.stations, p.pct_over, p.pct_over_2022;


-- ---------------------------------------------------------------------
-- v_ranking
-- Only cities with all five years (2019-2023) sufficient. Sorted by the average
-- of the five yearly percentages; avg_days turns it into days per year.
-- ---------------------------------------------------------------------
CREATE VIEW v_ranking AS
WITH complete AS (
    SELECT city_id, pollutant
    FROM v_days_over_limit
    GROUP BY city_id, pollutant
    HAVING COUNT(DISTINCT year) = 5
),
summary AS (
    SELECT d.city, d.pollutant,
           AVG(d.pct_over)            AS avg_pct_over,
           AVG(d.pct_over_2022)       AS avg_pct_over_2022,
           MIN(d.stations)            AS min_stations,
           MAX(d.stations)            AS max_stations,
           MAX(CASE WHEN d.year = 2019 THEN d.equivalent_days END) AS days_2019,
           MAX(CASE WHEN d.year = 2020 THEN d.equivalent_days END) AS days_2020,
           MAX(CASE WHEN d.year = 2021 THEN d.equivalent_days END) AS days_2021,
           MAX(CASE WHEN d.year = 2022 THEN d.equivalent_days END) AS days_2022,
           MAX(CASE WHEN d.year = 2023 THEN d.equivalent_days END) AS days_2023
    FROM v_days_over_limit d
    JOIN complete k ON k.city_id = d.city_id AND k.pollutant = d.pollutant
    GROUP BY d.city, d.pollutant
)
SELECT RANK() OVER (PARTITION BY pollutant ORDER BY avg_pct_over DESC) AS rank,
       city, pollutant,
       CAST(ROUND(avg_pct_over * 3.65) AS INTEGER) AS avg_days,
       days_2019, days_2020, days_2021, days_2022, days_2023,
       ROUND(avg_pct_over, 3)       AS avg_pct_over,
       ROUND(avg_pct_over_2022, 3)  AS avg_pct_over_2022,
       min_stations, max_stations
FROM summary;


-- ---------------------------------------------------------------------
-- v_trend
-- For the cities in the ranking: how much they changed between 2019 and 2023 and
-- whether they improved or worsened. A 10-day threshold avoids calling noise a change.
-- ---------------------------------------------------------------------
CREATE VIEW v_trend AS
SELECT rank, city, pollutant,
       days_2019, days_2023,
       days_2023 - days_2019                           AS change_days,
       CASE WHEN days_2019 > 0
            THEN ROUND(100.0 * (days_2023 - days_2019) / days_2019, 1) END AS change_pct,
       CASE WHEN days_2023 - days_2019 >=  10 THEN 'Worsened'
            WHEN days_2023 - days_2019 <= -10 THEN 'Improved'
            ELSE 'Stable' END                          AS trend
FROM v_ranking;


-- ---------------------------------------------------------------------
-- v_city (for the dashboard)
-- One row per city for ozone: location, population, coverage, ranking position and
-- the suggested action for the environment ministry:
--   'Reduce ozone'         -> all 5 years complete (it is in the ranking)
--   'Complete monitoring'  -> 1 to 4 sufficient years
--   'Invest in monitoring' -> no sufficient year
-- ---------------------------------------------------------------------
CREATE VIEW v_city AS
WITH cov AS (
    SELECT city_id,
           MAX(stations)        AS stations,
           SUM(is_sufficient)   AS sufficient_years,
           SUM(valid_days)      AS valid_days
    FROM v_city_year_coverage
    WHERE pollutant = 'O3'
    GROUP BY city_id
)
SELECT c.city_id,
       c.name                      AS city,
       c.state, c.region, c.population, c.latitude, c.longitude,
       k.stations, k.sufficient_years, k.valid_days,
       CASE WHEN k.sufficient_years = 5 THEN 'Complete (5 years)'
            WHEN k.sufficient_years >= 2 THEN 'Partial (2 to 4 years)'
            WHEN k.sufficient_years = 1 THEN 'Minimal (1 year)'
            WHEN k.valid_days > 0       THEN 'Insufficient (data with gaps)'
            ELSE 'No validated data' END                     AS coverage,
       CASE WHEN k.sufficient_years = 5 THEN 1
            WHEN k.sufficient_years >= 2 THEN 2
            WHEN k.sufficient_years = 1 THEN 3
            WHEN k.valid_days > 0       THEN 4
            ELSE 5 END                                       AS coverage_order,
       CASE WHEN r.rank IS NOT NULL THEN 1 ELSE 0 END        AS in_ranking,
       r.rank, r.avg_days, r.avg_pct_over,
       t.days_2019, t.days_2023, t.change_days, t.trend,
       CASE WHEN r.rank IS NOT NULL      THEN 'Reduce ozone'
            WHEN k.sufficient_years >= 1 THEN 'Complete monitoring'
            ELSE 'Invest in monitoring' END                  AS action,
       CASE WHEN r.rank IS NOT NULL      THEN 1
            WHEN k.sufficient_years >= 1 THEN 2
            ELSE 3 END                                       AS action_order
FROM city c
JOIN cov k ON k.city_id = c.city_id
LEFT JOIN v_ranking r ON r.city = c.name AND r.pollutant = 'O3'
LEFT JOIN v_trend   t ON t.city = c.name AND t.pollutant = 'O3';
