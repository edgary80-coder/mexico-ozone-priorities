# Ozone dashboard in Power BI: design and measures

**The dashboard's question:** which cities should we invest in first, in monitoring and in ozone control?

The finished dashboard is `powerbi/Ozone dashboard.pbip`. This guide explains its data, model, measures and layout, so that anyone can review it or rebuild it.

---

## 1. Data

Power BI cannot connect to SQLite without a separate ODBC driver, so `build_database.py` exports three CSV files to `data\powerbi\` every time it runs:

| File | One row per | Used for |
|---|---|---|
| `city.csv` | city (73) | Map, ranking, suggested action, population |
| `city_year.csv` | city and year, 2019-2023 (365) | Trend and coverage by year |
| `station.csv` | station (181) | Station details and sensor alerts (`alert_priority`, `alert_rules`, `alert_reason`, from `v_station_alerts`) |

The `DataFolder` parameter holds the path of that folder, with the trailing backslash. To change it: **Transform data → Edit parameters**. The project does not store data, so click **Refresh** the first time you open it.

Where the location and population data come from:

| Data | Table and column | Source |
|---|---|---|
| Station latitude, longitude and altitude | `station` | Station record in the SINAICA portal (INECC) |
| Station municipality and state | `station.mun_code` → `municipality` | SINAICA, matched to INEGI's names |
| 2020 population by municipality | `municipality.population` | INEGI, 2020 Population and Housing Census (ITER) |
| City state, region and population | `city` | Computed from the above |
| Region | `city.region` | Banco de México's 4 regions: North, North Central, Central and South |

How each city field is computed:

- **state:** that of most of its stations. Valle de México shows Ciudad de México, although 14 of its 30 stations are in Estado de México.
- **population:** sum of the municipalities **that have a station**. It is the population that already lives where air is measured, not that of the whole metropolitan area.
- **latitude and longitude:** the median of its stations, to place one point per city on the map.

Corrections to the SINAICA catalog (in `enrich_catalog.py`, each with its reason):

- 7 stations had no state or municipality, or had the wrong one; they were completed using their coordinates.
- 3 coordinates do not match their city: Ensenada (falls next to Mexicali), Bomberos in Irapuato (falls in León) and one in Oaxaca (40 km to the south). They are flagged in `station.coord_warning` and are not used for the city's point. Ensenada's city center was entered by hand.

Column types to watch:

- Decimal columns (`latitude`, `longitude`, `pct_over`…) are converted with the **en-US** locale, so the decimal point is read correctly on any computer.
- Empty cells (cities outside the ranking, years without data) must stay `null`, not 0.

---

## 2. Model

```
city[city_id]  1 ──── *  city_year[city_id]
city[city_id]  1 ──── *  station[city_id]
```

Both relationships are **one to many**, with **single** filter direction, from city to the others.

**Category order.** `city.csv` includes the columns `action_order` and `coverage_order`. `action` is sorted by `action_order`, `coverage` by `coverage_order`, and `station[alert_priority]` by `alert_order`. Do not replace them with DAX calculated columns: if the order column is computed from `action`, Power BI reports a circular dependency.

---

## 3. DAX measures

All of them are in the `city` table.

```DAX
Cities = DISTINCTCOUNT ( city[city_id] )

Cities with 5 complete years = CALCULATE ( [Cities], KEEPFILTERS ( city[in_ranking] = 1 ) ) + 0

Cities with no sufficient year =
CALCULATE ( [Cities], KEEPFILTERS ( city[action] = "Invest in monitoring" ) ) + 0

Total population = SUM ( city[population] )

People without complete monitoring =
CALCULATE ( [Total population], KEEPFILTERS ( city[action] <> "Reduce ozone" ) )

People without complete monitoring (millions) =
[People without complete monitoring] + 0

-- Days per year over the limit (0.051 ppm over 8 h or 0.090 ppm over 1 h), city average.
-- Only years with sufficient data count: blanks do not enter the average.
Days over the limit = AVERAGE ( city_year[equivalent_days] )

-- The same, but each city weighs according to its population: how many days over the
-- limit the typical resident lives through.
Days over the limit per resident =
DIVIDE (
    SUMX ( city_year, city_year[equivalent_days] * RELATED ( city[population] ) ),
    SUMX (
        FILTER ( city_year, NOT ISBLANK ( city_year[equivalent_days] ) ),
        RELATED ( city[population] )
    )
)

-- The same two measures, always for the 19 cities in the ranking.
Days over the limit (city average) =
CALCULATE ( [Days over the limit], KEEPFILTERS ( city[in_ranking] = 1 ) )

Days over the limit (typical resident) =
CALCULATE ( [Days over the limit per resident], KEEPFILTERS ( city[in_ranking] = 1 ) )

Days over the limit, typical resident, 2023 =
COALESCE ( CALCULATE ( [Days over the limit (typical resident)], city_year[year] = 2023 ), "No data" )

-- With the limit in force in 2022-2023 (0.065 ppm over 8 h), for comparison.
Days over the 2022 limit = AVERAGE ( city_year[days_over_2022] )

Days per year over the limit, 2019-2023 = AVERAGE ( city[avg_days] )

Change 2019-2023 (days) =
VAR d19 = CALCULATE ( [Days over the limit], city_year[year] = 2019, KEEPFILTERS ( city[in_ranking] = 1 ) )
VAR d23 = CALCULATE ( [Days over the limit], city_year[year] = 2023, KEEPFILTERS ( city[in_ranking] = 1 ) )
RETURN IF ( NOT ISBLANK ( d19 ) && NOT ISBLANK ( d23 ), d23 - d19 )

-- People times days over the limit: combines how bad the air is with how many people
-- breathe it. Useful to prioritize control measures.
Exposure (million person-days) =
DIVIDE ( SUMX ( city, city[avg_days] * city[population] ), 1000000 )

City-years with sufficient data = SUM ( city_year[is_sufficient] )

% of years with sufficient data =
DIVIDE ( [City-years with sufficient data], COUNTROWS ( city_year ) )

Stations with sufficient data = SUM ( city_year[sufficient_stations] )

-- 1 when every evaluated station of the city has a high-priority alert, so its trend
-- rests only on suspect data. Today only Tepeapulco meets it.
Suspect data =
VAR evaluated = CALCULATE ( COUNTROWS ( station ), KEEPFILTERS ( station[alert_priority] <> "Not evaluated" ) )
VAR high = CALCULATE ( COUNTROWS ( station ), KEEPFILTERS ( station[alert_priority] = "High" ) )
RETURN IF ( NOT ISBLANK ( high ) && high = evaluated, 1, 0 )

Trend color =
IF ( [Suspect data] = 1, "#E0A100",
    SWITCH ( SELECTEDVALUE ( city[trend] ),
        "Worsened", "#C0392B",
        "Improved", "#2E8B57",
        "#9E9E9E" ) )

Stations evaluated =
CALCULATE ( COUNTROWS ( station ), KEEPFILTERS ( station[alert_priority] <> "Not evaluated" ) ) + 0

Stations with an alert =
CALCULATE ( COUNTROWS ( station ), KEEPFILTERS ( station[rules_triggered] > 0 ) ) + 0

High-priority stations =
CALCULATE ( COUNTROWS ( station ), KEEPFILTERS ( station[alert_priority] = "High" ) ) + 0

Stations not evaluated =
CALCULATE ( COUNTROWS ( station ), KEEPFILTERS ( station[alert_priority] = "Not evaluated" ) ) + 0

-- Blank when no rule was triggered, so the table only lists stations with an alert.
Rules triggered =
CALCULATE ( SUM ( station[rules_triggered] ), KEEPFILTERS ( station[rules_triggered] > 0 ) )
```

The population measure is called `Total population` because Power BI does not allow a measure and a column of the same table to share a name, and `city` already has a `population` column.

### Values to check

With no filters selected:

| Measure | Expected value |
|---|---:|
| Cities | 73 |
| Cities with 5 complete years | 19 |
| Cities with no sufficient year | 28 |
| Total population | 56,409,901 |
| People without complete monitoring | 20,479,332 |
| Days over the limit (city average), year 2023 | 105 |
| Days over the limit, typical resident, 2023 | 174 |
| Stations evaluated | 123 |
| Stations with an alert | 10 |
| High-priority stations | 3 |
| Stations not evaluated | 58 |

If one does not match, the cause is almost always a wrong relationship or a column loaded as text.

---

## 4. Layout

16:9 canvas (1280 × 720).

### Page 1: "Where to act"

| Visual | Fields |
|---|---|
| Slicers (horizontal tiles, nothing selected = all cities) | `city[region]`, `city[action]` |
| Four cards | `Cities with 5 complete years`, `Cities with no sufficient year`, `People without complete monitoring (millions)` (format `0,,.0"M"`, display units: None), `Days over the limit, typical resident, 2023` |
| City map (scatter chart) | X `longitude`, Y `latitude`, size `Total population`, color `action` |
| Ranking (bar chart) | `city[city]` by `Days per year over the limit, 2019-2023`, colored with `Trend color` |
| Footnote | Warning about Tepeapulco, limits, sufficiency criterion and sources |

The map is a scatter chart with fixed axes: it works offline and does not depend on a map service.

### Page 2: "Trend and coverage"

| Visual | Fields |
|---|---|
| Slicer (horizontal tiles) | `city[region]` |
| Line chart | `city_year[year]` by `Days over the limit (city average)` and `Days over the limit (typical resident)` |
| Coverage matrix | Rows `city[city]`, columns `city_year[year]`, values `Stations with sufficient data` |
| Table "Where to invest in monitoring" | `city`, `coverage`, `People without complete monitoring` (shown as Population) |
| Change bars | `city[city]` by `Change 2019-2023 (days)`, colored with `Trend color` |

In the ranking and change charts, red means the city got worse between 2019 and 2023, green that it improved, gray that it stayed stable (a change of less than 10 days), and amber that its data is suspect.

### Page 3: "Stations to check"

| Visual | Fields |
|---|---|
| Slicer (horizontal tiles) | `city[region]` |
| Four cards | `Stations evaluated`, `Stations with an alert`, `High-priority stations`, `Stations not evaluated` |
| Table of alerts | `station[alert_priority]`, `station[station]`, `city[city]`, `station[alert_rules]`, `station[alert_reason]`, `Rules triggered` |
| Text | Hourly review of the three high-priority stations, next step and definition of each rule |
