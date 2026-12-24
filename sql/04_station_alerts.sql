-- =====================================================================
-- Sensor alerts: "Which stations should be checked before trusting their data?"
-- Four rules, one view per rule, and v_station_alerts as the summary.
-- An alert is a reason to check a station, not proof that its sensor failed.
-- Ozone, 2019-2023. Only station-years with sufficient data are evaluated.
-- This file can be run on its own, as many times as needed.
-- =====================================================================

DROP VIEW  IF EXISTS v_station_alerts;
DROP VIEW  IF EXISTS v_alert_neighbors;
DROP VIEW  IF EXISTS v_alert_frozen;
DROP VIEW  IF EXISTS v_alert_drift;
DROP VIEW  IF EXISTS v_alert_jump;
DROP VIEW  IF EXISTS v_station_year;
DROP TABLE IF EXISTS alert_rule;

-- Thresholds in one place: change a number here and every view uses it.
CREATE TABLE alert_rule (
    rule       TEXT PRIMARY KEY,
    threshold  REAL NOT NULL,
    unit       TEXT NOT NULL,
    meaning    TEXT NOT NULL
);

INSERT INTO alert_rule (rule, threshold, unit, meaning) VALUES
 ('jump',      1.35, 'times',  'Larger yearly average divided by the smaller one, two years in a row'),
 ('drift',     1.35, 'times',  'Same, between the first and last of 4 years that always move in one direction'),
 ('frozen',    5,    'days',   'Days in a row with exactly the same 8-hour and 1-hour maximum'),
 ('neighbors', 35,   'points', 'Gap between the change of a station and the average change of its neighbors');


-- ---------------------------------------------------------------------
-- v_station_year (helper view)
-- One row per station and year: average of the daily 8-hour maximum, next to
-- the average of the year before and of three years before (LAG).
-- change_pct is the usual percentage change, to read the result. ratio is the larger
-- year divided by the smaller one, to compare with the threshold: a rise from 0.030 to
-- 0.045 (+50%) and a fall from 0.045 to 0.030 (-33%) are the same jump, 1.5 times.
-- ---------------------------------------------------------------------
CREATE VIEW v_station_year AS
WITH yearly AS (
    SELECT station_id, year, AVG(max_8h) AS avg_8h
    FROM daily_measurement
    WHERE pollutant = 'O3' AND year BETWEEN 2019 AND 2023
    GROUP BY station_id, year
),
with_previous AS (
    SELECT station_id, year, avg_8h,
           LAG(year)      OVER w AS prev_year,
           LAG(avg_8h)    OVER w AS prev_avg,
           LAG(year, 3)   OVER w AS year_3_back,
           LAG(avg_8h, 3) OVER w AS avg_3_back
    FROM yearly
    WINDOW w AS (PARTITION BY station_id ORDER BY year)
)
SELECT station_id, year, avg_8h, prev_avg, year_3_back, avg_3_back,
       -- NULL if the year before is missing: 2019 and 2021 are not compared
       CASE WHEN prev_year = year - 1
            THEN 100.0 * (avg_8h - prev_avg) / prev_avg END              AS change_pct,
       CASE WHEN prev_year = year - 1
            THEN MAX(avg_8h, prev_avg) / MIN(avg_8h, prev_avg) END       AS ratio
FROM with_previous;


-- ---------------------------------------------------------------------
-- Rule 1. v_alert_jump: one year is 1.35 times the previous one, or more
-- (a rise of 35% or a fall of 26%).
-- size_rank = 1 marks the largest change of each station.
-- ---------------------------------------------------------------------
CREATE VIEW v_alert_jump AS
SELECT station_id, year,
       ROUND(prev_avg, 4)   AS prev_avg,
       ROUND(avg_8h, 4)     AS avg_8h,
       ROUND(change_pct, 2) AS change_pct,
       ROUND(ratio, 2)      AS ratio,
       CASE WHEN ratio >= (SELECT threshold FROM alert_rule WHERE rule = 'jump')
            THEN 1 ELSE 0 END AS is_alert,
       ROW_NUMBER() OVER (PARTITION BY station_id ORDER BY ratio DESC) AS size_rank
FROM v_station_year
WHERE change_pct IS NOT NULL;


-- ---------------------------------------------------------------------
-- Rule 2. v_alert_drift: the average rises (or falls) three times in a row and
-- the first and last of those 4 years differ 1.35 times or more. Each row is a window of 4
-- consecutive years; steps_up counts how many of its 3 changes were rises.
-- ---------------------------------------------------------------------
CREATE VIEW v_alert_drift AS
WITH four_years AS (
    SELECT station_id, year, year_3_back, avg_8h, avg_3_back,
           100.0 * (avg_8h - avg_3_back) / avg_3_back         AS total_change_pct,
           MAX(avg_8h, avg_3_back) / MIN(avg_8h, avg_3_back)  AS ratio,
           SUM(change_pct > 0) OVER last_3                    AS steps_up,
           SUM(change_pct < 0) OVER last_3                    AS steps_down
    FROM v_station_year
    WINDOW last_3 AS (PARTITION BY station_id ORDER BY year
                      ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
),
evaluated AS (
    SELECT *,
           CASE WHEN (steps_up = 3 OR steps_down = 3)
                 AND ratio >= (SELECT threshold FROM alert_rule WHERE rule = 'drift')
                THEN 1 ELSE 0 END AS is_alert
    FROM four_years
    WHERE year_3_back = year - 3
)
SELECT station_id,
       year_3_back                AS first_year,
       year                       AS last_year,
       ROUND(avg_3_back, 4)       AS first_avg,
       ROUND(avg_8h, 4)           AS last_avg,
       ROUND(total_change_pct, 1) AS total_change_pct,
       ROUND(ratio, 2)            AS ratio,
       steps_up, steps_down, is_alert,
       ROW_NUMBER() OVER (PARTITION BY station_id
                          ORDER BY is_alert DESC, ratio DESC) AS size_rank
FROM evaluated;


-- ---------------------------------------------------------------------
-- Rule 3. v_alert_frozen: the same daily values 5 or more days in a row.
-- "Gaps and islands": date minus row number stays constant while the days are
-- consecutive, so it works as the label of each streak. Both maximums must repeat,
-- because the 8-hour one alone can repeat by chance (it has only 3 decimals).
-- One row per streak of 2 days or more.
-- ---------------------------------------------------------------------
CREATE VIEW v_alert_frozen AS
WITH labeled AS (
    SELECT station_id, date, max_8h, max_1h,
           JULIANDAY(date) - ROW_NUMBER() OVER (
               PARTITION BY station_id, max_8h, max_1h ORDER BY date) AS streak
    FROM daily_measurement
    WHERE pollutant = 'O3' AND year BETWEEN 2019 AND 2023
      AND max_1h IS NOT NULL
),
streaks AS (
    SELECT station_id, max_8h, max_1h,
           MIN(date) AS first_date,
           MAX(date) AS last_date,
           COUNT(*)  AS days
    FROM labeled
    GROUP BY station_id, max_8h, max_1h, streak
    HAVING COUNT(*) >= 2
)
SELECT station_id, first_date, last_date, days, max_8h, max_1h,
       CASE WHEN days >= (SELECT threshold FROM alert_rule WHERE rule = 'frozen')
            THEN 1 ELSE 0 END AS is_alert,
       ROW_NUMBER() OVER (PARTITION BY station_id ORDER BY days DESC, first_date) AS size_rank
FROM streaks;


-- ---------------------------------------------------------------------
-- Rule 4. v_alert_neighbors: the station changes very differently from the other
-- stations of its city in the same year (gap of 35 points or more).
-- Needs at least 2 neighbors: with only one, nobody knows which of the two is wrong.
-- ---------------------------------------------------------------------
CREATE VIEW v_alert_neighbors AS
WITH changes AS (
    SELECT s.city_id, y.station_id, y.year, y.change_pct
    FROM v_station_year y
    JOIN station s ON s.station_id = y.station_id
    WHERE y.change_pct IS NOT NULL
),
compared AS (
    SELECT a.station_id, a.year, a.change_pct,
           COUNT(*)                            AS neighbors,
           AVG(b.change_pct)                   AS neighbors_change_pct,
           a.change_pct - AVG(b.change_pct)    AS gap_points
    FROM changes a
    JOIN changes b ON b.city_id = a.city_id
                  AND b.year = a.year
                  AND b.station_id <> a.station_id
    GROUP BY a.station_id, a.year, a.change_pct
    HAVING COUNT(*) >= 2
)
SELECT station_id, year, neighbors,
       ROUND(change_pct, 2)           AS change_pct,
       ROUND(neighbors_change_pct, 2) AS neighbors_change_pct,
       ROUND(gap_points, 1)           AS gap_points,
       CASE WHEN ABS(gap_points) >= (SELECT threshold FROM alert_rule WHERE rule = 'neighbors')
            THEN 1 ELSE 0 END AS is_alert,
       ROW_NUMBER() OVER (PARTITION BY station_id ORDER BY ABS(gap_points) DESC) AS size_rank
FROM compared;


-- ---------------------------------------------------------------------
-- v_station_alerts
-- One row per station of the catalog: the rules it triggered, its largest value in
-- each rule, and a priority:
--   'High'          -> 2 or more rules, or a frozen sensor (hard to explain by the weather)
--   'Medium'        -> 1 rule
--   'No alert'      -> no rule
--   'Not evaluated' -> no year with sufficient data
-- rules_evaluated says how many of the 4 rules had enough data to be applied:
-- "No alert" with 1 rule evaluated is weaker than "No alert" with 4.
-- ---------------------------------------------------------------------
CREATE VIEW v_station_alerts AS
WITH measured AS (
    SELECT DISTINCT station_id
    FROM daily_measurement
    WHERE pollutant = 'O3' AND year BETWEEN 2019 AND 2023
),
flags AS (
    SELECT s.station_id, s.name AS station, s.city_id, c.name AS city,
           m.station_id IS NOT NULL       AS has_data,
           COALESCE(j.is_alert, 0)        AS jump,
           COALESCE(d.is_alert, 0)        AS drift,
           COALESCE(f.is_alert, 0)        AS frozen,
           COALESCE(n.is_alert, 0)        AS neighbors,
           (m.station_id IS NOT NULL) + (j.station_id IS NOT NULL)
             + (d.station_id IS NOT NULL) + (n.station_id IS NOT NULL) AS rules_evaluated,
           j.year AS jump_year,           j.change_pct       AS jump_pct,
           d.first_year AS drift_from,    d.last_year        AS drift_to,
           d.total_change_pct AS drift_pct,
           f.first_date AS frozen_from,   f.days             AS frozen_days,
           n.year AS neighbors_year,      n.gap_points       AS neighbors_gap,
           n.change_pct AS own_change,    n.neighbors_change_pct AS neighbors_change
    FROM station s
    JOIN city c ON c.city_id = s.city_id
    LEFT JOIN measured          m ON m.station_id = s.station_id
    LEFT JOIN v_alert_jump      j ON j.station_id = s.station_id AND j.size_rank = 1
    LEFT JOIN v_alert_drift     d ON d.station_id = s.station_id AND d.size_rank = 1
    LEFT JOIN v_alert_frozen    f ON f.station_id = s.station_id AND f.size_rank = 1
    LEFT JOIN v_alert_neighbors n ON n.station_id = s.station_id AND n.size_rank = 1
)
SELECT station_id, station, city_id, city,
       CASE WHEN has_data = 0                              THEN 'Not evaluated'
            WHEN frozen = 1 OR jump + drift + neighbors >= 2 THEN 'High'
            WHEN jump + drift + neighbors = 1              THEN 'Medium'
            ELSE 'No alert' END                            AS priority,
       CASE WHEN has_data = 0                              THEN 4
            WHEN frozen = 1 OR jump + drift + neighbors >= 2 THEN 1
            WHEN jump + drift + neighbors = 1              THEN 2
            ELSE 3 END                                     AS priority_order,
       jump + drift + frozen + neighbors                   AS rules_triggered,
       rules_evaluated,
       jump, drift, frozen, neighbors,
       jump_year, jump_pct, drift_from, drift_to, drift_pct,
       frozen_from, frozen_days, neighbors_year, neighbors_gap,
       -- Text for the dashboard: the rules triggered and what triggered them
       CASE WHEN jump + drift + frozen + neighbors > 0 THEN RTRIM(
            CASE WHEN jump = 1      THEN 'Jump, '      ELSE '' END
         || CASE WHEN drift = 1     THEN 'Drift, '     ELSE '' END
         || CASE WHEN frozen = 1    THEN 'Frozen, '    ELSE '' END
         || CASE WHEN neighbors = 1 THEN 'Neighbors, ' ELSE '' END, ', ') END AS alert_rules,
       CASE WHEN jump + drift + frozen + neighbors > 0 THEN RTRIM(
            CASE WHEN jump = 1
                 THEN PRINTF('%+.0f%% in %d; ', jump_pct, jump_year) ELSE '' END
         || CASE WHEN drift = 1
                 THEN PRINTF('%+.0f%% from %d to %d; ', drift_pct, drift_from, drift_to) ELSE '' END
         || CASE WHEN frozen = 1
                 THEN PRINTF('Same value %d days in a row, from %s; ', frozen_days, frozen_from) ELSE '' END
         || CASE WHEN neighbors = 1
                 THEN PRINTF('%+.0f%% in %d while its neighbors changed %+.0f%%; ',
                             own_change, neighbors_year, neighbors_change) ELSE '' END, '; ') END AS alert_reason
FROM flags;
