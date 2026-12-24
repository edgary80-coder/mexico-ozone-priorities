-- =====================================================================
-- Scenario: "Does the ranking change without the suspect sensor data?"
-- Leaves out the periods found in the hourly review of the 3 high-priority
-- stations. It does not touch the official views (v_ranking, v_trend).
-- Run after 04_station_alerts.sql. It can be run as many times as needed.
-- =====================================================================

DROP VIEW  IF EXISTS v_ranking_comparison;
DROP VIEW  IF EXISTS v_ranking_scenario;
DROP VIEW  IF EXISTS v_station_days_scenario;
DROP TABLE IF EXISTS suspect_period;

CREATE TABLE suspect_period (
    station_id  INTEGER NOT NULL REFERENCES station (station_id),
    first_date  TEXT NOT NULL,
    last_date   TEXT NOT NULL,
    certainty   TEXT NOT NULL,
    reason      TEXT NOT NULL,
    PRIMARY KEY (station_id, first_date)
);

INSERT INTO suspect_period VALUES
 (54,  '2022-03-23', '2022-03-30', 'Very high', 'Stuck at 0-1 ppb, day and night'),
 (54,  '2022-06-16', '2022-06-24', 'Very high', 'Stuck at 0-1 ppb, day and night'),
 (54,  '2022-08-12', '2022-08-30', 'Very high', 'Stuck at 0-1 ppb, day and night'),
 (145, '2021-03-03', '2021-10-27', 'High',      'Reads less than half of its neighbors; abrupt start and end'),
 (84,  '2020-03-01', '2023-07-31', 'Medium',    'Reads 50-80% of nearby cities in most months; gradual loss and recovery');

-- Same calculation as v_station_days, without the suspect days. The 75% rule is
-- applied again: a year left with too few days no longer counts.
CREATE VIEW v_station_days_scenario AS
WITH limits AS (
    SELECT pollutant,
           MAX(CASE WHEN averaging_period = '8h' THEN limit_value END) AS lim_8h,
           MAX(CASE WHEN averaging_period = '1h' THEN limit_value END) AS lim_1h
    FROM standard
    WHERE is_criterion = 1
    GROUP BY pollutant
)
SELECT s.city_id, m.station_id, m.year,
       COUNT(*) AS valid_days,
       100.0 * SUM(CASE WHEN m.max_8h > l.lim_8h + 1e-9
                          OR m.max_1h > l.lim_1h + 1e-9 THEN 1 ELSE 0 END) / COUNT(*) AS pct_over
FROM daily_measurement m
JOIN limits  l ON l.pollutant = m.pollutant
JOIN station s ON s.station_id = m.station_id
WHERE m.pollutant = 'O3' AND m.year BETWEEN 2019 AND 2023
  AND NOT EXISTS (SELECT 1 FROM suspect_period p
                  WHERE p.station_id = m.station_id
                    AND m.date BETWEEN p.first_date AND p.last_date)
GROUP BY s.city_id, m.station_id, m.year
HAVING COUNT(*) >= 0.75 * (CASE WHEN m.year % 4 = 0 THEN 366 ELSE 365 END);

-- Same rule as v_ranking: only cities with the 5 years.
CREATE VIEW v_ranking_scenario AS
WITH by_city AS (
    SELECT city_id, year, AVG(pct_over) AS pct_over
    FROM v_station_days_scenario
    GROUP BY city_id, year
),
summary AS (
    SELECT city_id,
           AVG(pct_over) AS avg_pct_over,
           CAST(ROUND(3.65 * MAX(CASE WHEN year = 2019 THEN pct_over END)) AS INTEGER) AS days_2019,
           CAST(ROUND(3.65 * MAX(CASE WHEN year = 2021 THEN pct_over END)) AS INTEGER) AS days_2021,
           CAST(ROUND(3.65 * MAX(CASE WHEN year = 2023 THEN pct_over END)) AS INTEGER) AS days_2023
    FROM by_city
    GROUP BY city_id
    HAVING COUNT(*) = 5
)
SELECT RANK() OVER (ORDER BY avg_pct_over DESC)    AS rank,
       c.name                                      AS city,
       CAST(ROUND(avg_pct_over * 3.65) AS INTEGER) AS avg_days,
       days_2019, days_2021, days_2023,
       days_2023 - days_2019                       AS change_days,
       ROUND(avg_pct_over, 3)                      AS avg_pct_over
FROM summary
JOIN city c ON c.city_id = summary.city_id;

-- Official ranking next to the scenario. Empty scenario columns = the city leaves the ranking.
CREATE VIEW v_ranking_comparison AS
SELECT r.rank     AS official_rank,  s.rank     AS scenario_rank, r.city,
       r.avg_days AS official_days,  s.avg_days AS scenario_days,
       r.days_2021 AS official_2021, s.days_2021 AS scenario_2021,
       r.days_2023 - r.days_2019 AS official_change, s.change_days AS scenario_change
FROM v_ranking r
LEFT JOIN v_ranking_scenario s ON s.city = r.city
WHERE r.pollutant = 'O3';
