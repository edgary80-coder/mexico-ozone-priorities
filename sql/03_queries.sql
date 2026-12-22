-- Example queries that answer the environment ministry's question:
-- "Which cities should we invest in first, in monitoring and in ozone control?"

-- 1. The 10 cities with the most days over the limit (2019-2023 average)
SELECT rank, city, avg_days, avg_pct_over
FROM v_ranking
WHERE pollutant = 'O3'
ORDER BY rank
LIMIT 10;

-- 2. Cities that got worse: candidates for urgent measures
SELECT city, days_2019, days_2023, change_days
FROM v_trend
WHERE trend = 'Worsened'
ORDER BY change_days DESC;

-- 3. Cities with stations but no sufficient year: candidates for monitoring investment
SELECT city,
       MAX(stations)                AS stations,
       SUM(valid_days)              AS valid_days_5_years,
       SUM(is_sufficient)           AS sufficient_years
FROM v_city_year_coverage
WHERE pollutant = 'O3'
GROUP BY city
HAVING SUM(is_sufficient) = 0
ORDER BY valid_days_5_years DESC;
