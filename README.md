# Where should Mexico act first on ozone?

**Monitoring and control priorities for 73 cities, 2019–2023**

> **Resumen en español.** Este proyecto responde a una secretaría de medio ambiente: ¿en qué ciudades conviene invertir primero, en medidas contra el ozono y en monitoreo? Con datos públicos del SINAICA, Valle de México, Toluca y Guadalajara van primero en medidas: rebasan el límite 226, 200 y 154 días al año en promedio. En monitoreo, 54 de las 73 ciudades no tienen un registro completo, y Morelia, Torreón, Veracruz, Tuxtla Gutiérrez y Mazatlán son las más pobladas sin un solo año con datos suficientes. Usé Python para la descarga y la limpieza, SQL (SQLite) para el modelo y las métricas, y Power BI para el tablero.

An environment ministry has a limited budget and two ways to spend it: reduce ozone where we already know it is high, or measure better where we don't know how much there is. This analysis uses public data from SINAICA, Mexico's national air quality information system, to say which cities come first in each case.

## Summary

- **Ozone control: Valle de México, Toluca and Guadalajara.** They exceed the limit on 226, 200 and 154 days a year on average.
- **Immediate attention: Guadalajara.** It went from 96 days in 2021 to 231 in 2023.
- **Monitoring: 54 of the 73 cities lack a complete ozone record.** Their municipalities with a station are home to 20.5 million people. Morelia, Torreón, Veracruz, Tuxtla Gutiérrez and Mazatlán are the most populated without a single year of sufficient data.
- **The ranking can leave out cities with severe pollution.** Zacatepec, Morelos, averaged 244 days over the limit from 2019 to 2021, against 222 in Valle de México over the same years, but it is missing two years of data.

![Dashboard page 1: map of cities by suggested action and ranking of days over the limit](images/page1.png)

## Background

Ground-level ozone irritates and inflames the airways. It does not come straight out of a tailpipe or a chimney: sunlight forms it from nitrogen oxides and volatile organic compounds. That is why control measures target those precursors.

The Mexican standard [NOM-020-SSA1-2021](https://sidof.segob.gob.mx/notas/docFuente/5633956) sets two limits, and the 8-hour one drops in stages down to 0.051 ppm. This analysis measures every city and every year against that final limit.

## Key metrics

| Metric | Value | What it means |
|---|---:|---|
| Cities with all 5 years complete | 19 of 73 | Only these enter the ranking |
| Cities with 1 to 4 sufficient years | 26 | 12.8 million residents* |
| Cities with no sufficient year | 28 | 7.6 million residents* |
| Days over the limit in 2023, average of the 19 cities | 105 | Down from 120 in 2019† |
| Days over the limit in 2023, weighted by population | 174 | Up from 164 in 2019 |

\* Population of the municipalities that have a station, not of the whole metropolitan area.

† Without Tepeapulco, whose sensor is suspect, it falls from 120 to 110 (see finding 5).

**Days over the limit** is the percentage of valid days on which a station exceeded any limit, averaged across the city's stations and scaled to a 365-day year.

## Findings

### 1. Three cities concentrate the problem

| Rank | City | Days per year (average) | 2019 | 2023 | Change | Residents* |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Valle de México | 226 | 226 | 237 | +11 | 14,605,374 |
| 2 | Toluca | 200 | 218 | 214 | −4 | 1,548,042 |
| 3 | Guadalajara | 154 | 163 | 231 | +68 | 5,079,762 |
| 4 | Tepeji | 140 | 136 | 222 | +86 | 90,546 |
| 5 | Celaya | 130 | 122 | 89 | −33 | 521,169 |
| 6 | Ciudad Juárez | 126 | 166 | 85 | −81 | 1,512,450 |
| 7 | Puebla | 118 | 72 | 130 | +58 | 2,363,860 |
| 8 | Monterrey | 110 | 101 | 92 | −9 | 4,913,193 |
| 9 | Atitalaquia | 101 | 120 | 74 | −46 | 31,525 |
| 10 | Querétaro | 99 | 151 | 134 | −17 | 1,262,344 |

<details>
<summary>See ranks 11 to 19</summary>

| Rank | City | Days per year (average) | 2019 | 2023 | Change | Residents* |
|---:|---|---:|---:|---:|---:|---:|
| 11 | Irapuato | 98 | 129 | 46 | −83 | 592,953 |
| 12 | Atotonilco | 93 | 114 | 52 | −62 | 62,470 |
| 13 | Tizayuca | 93 | 67 | 73 | +6 | 168,302 |
| 14 | Salamanca | 85 | 89 | 56 | −33 | 273,417 |
| 15 | Tulancingo | 68 | 82 | 101 | +19 | 168,369 |
| 16 | Huichapan | 60 | 142 | 56 | −86 | 47,425 |
| 17 | León | 54 | 49 | 12 | −37 | 1,721,215 |
| 18 | San Luis Potosí | 39 | 9 | 84 | +75 | 911,908 |
| 19 | Tepeapulco ⚠️ | 29 | 133 | 2 | −131 | 56,245 |

⚠️ Read with caution: Tepeapulco's only sensor probably lost sensitivity between 2020 and 2023, so its drop may not be real (see finding 5).

</details>

- Multiplying days over the limit by population, Valle de México, Toluca and Guadalajara add up to 75% of the exposure across the 19 cities. By that measure, Monterrey moves up from 8th to 3rd.
- The result does not depend on the limit chosen: at 0.065 ppm, the first 8-hour limit set by the standard, the top four cities are the same.

### 2. More cities are improving, but the typical resident is worse off

Between 2019 and 2023, 10 cities improved (one of them, Tepeapulco, with suspect data), 6 got worse and 3 stayed stable (a change of less than 10 days). However, three of those that got worse are large: Valle de México, Guadalajara and Puebla. That is why the simple average falls from 120 to 105 days while the population-weighted one rises from 164 to 174.

Because the number of stations changes from year to year, I repeated the comparison using only the stations with sufficient data in both 2019 and 2023:

| City | Comparable stations | 2019 | 2023 | Reading |
|---|---:|---:|---:|---|
| Guadalajara | 4 | 165 | 231 | The increase holds |
| Puebla | 2 | 72 | 155 | The increase holds |
| Valle de México | 13 | 220 | 246 | The increase holds |
| Tepeji | 1 | 136 | 222 | Sharp increase, from a single station |
| San Luis Potosí | 1 | 18 | 84 | Sharp increase, from a single station |
| Ciudad Juárez | 1 | 166 | 37 | Doubtful improvement: the other 3 stations show 82 to 123 days in 2023 |

### 3. Spring is the critical season

Across the 19 cities, stations exceeded the limit on 60% of days from March to May, against 32% in the rest of the year. May is the worst month, at 68%.

### 4. The monitoring gaps are a finding too

![Dashboard page 2: yearly trend and data coverage by city](images/page2.png)

- **None of the 11 cities in the South region has all five years complete.** Of the 19 that do, 15 are in the Central region.
- **18 cities do not have a single valid day of ozone** in the validated data from 2019 to 2023.
- **Some cities with partial data have very high levels:** Zacatepec (232 to 264 days, 2019–2021), Ocuituco (199 to 216 days, 2020–2021) and Apizaco (162 to 207 days, 2022–2023).

### 5. Ten stations need a check before trusting their data

![Dashboard page 3: stations with an alert, the rules they triggered and the hourly review](images/page3.png)

Four SQL rules look for abrupt jumps, slow drift, frozen values and stations that move against their neighbors. Of the 123 stations with sufficient data, 10 trigger at least one rule and 3 have high priority. The hourly data supports the suspicion in those three:

| Station | What the hourly data shows | Most likely explanation |
|---|---|---|
| Centro, Chihuahua | Three stretches of 7 to 18 days in 2022 stuck at 0 to 0.001 ppm, day and night | Equipment or transmission failure |
| García, Monterrey | From March 3 to October 27, 2021, it read less than half of what its neighbors did, with an abrupt start and end | Calibration or equipment error |
| Tepeapulco | It went from reading about the same as nearby cities in 2019 to half in spring 2022, and almost caught up by late 2023 | Gradual loss of sensitivity; a real change is still possible |

- **SINAICA marks all these records as valid.** Only each network's maintenance logs can confirm the cause.
- **The priorities hold.** Without the suspect periods, the other 18 cities keep their rank and Monterrey goes from 110 to 111 days. Tepeapulco would leave the ranking, with only one sufficient year; I keep it with a warning.

## Recommendations

Spend first on ozone control in Valle de México, Toluca and Guadalajara, and on monitoring in the large cities that still lack a complete record. The eight actions below are split into those two groups.

### Ozone control

1. **Start with Valle de México, Toluca and Guadalajara.** They have the highest levels and three quarters of the measured exposure. In Guadalajara, first find out what changed after 2021.
2. **Continue with Puebla and Monterrey.** Puebla is getting worse; Monterrey is stable, but 4.9 million people live there.
3. **Concentrate seasonal actions from March to May**, and prepare them before the season starts.

### Monitoring

4. **Recover the records of Morelia, Torreón, Veracruz, Tuxtla Gutiérrez and Mazatlán.** They hold 43% of the population of the 28 cities with no sufficient year. The first step is to ask each network why data is missing: it could be equipment that is switched off, lack of maintenance or data that was never validated, and each cause has a different cost.
5. **Complete the record of the seven largest cities with partial data:** Tijuana, Mexicali, Mérida, Aguascalientes, Chihuahua, Hermosillo and Saltillo. They add up to 60% of that group's population.
6. **Give priority to Zacatepec, Ocuituco and Apizaco even though they are small**, because the little that was measured there is very high.
7. **Have a second station with sufficient data in Tepeji and San Luis Potosí** to confirm the increase before committing to a larger expense.
8. **Check the 10 flagged stations before using their trends**, starting with Centro (Chihuahua), García (Monterrey) and Tepeapulco. Ask each network for its maintenance and calibration logs.

## What to look into next

- What explains Guadalajara's jump between 2021 and 2023: emissions, weather or changes in the equipment?
- Is Tepeapulco's drop real, from 133 days in 2019 to almost zero since 2021? The hourly data points to the sensor, but only its calibration records can confirm it.
- How much of the yearly change is due to temperature and solar radiation?
- Do the priorities change when PM2.5 particles are added? The data is already downloaded, but its coverage is low before 2023.

## Methodology

**Data.** I used Python to download the validated hourly measurements of ozone and PM2.5 from the 181 stations and 76 networks in [SINAICA](https://sinaica.inecc.gob.mx/) (INECC), from 2019 to 2024: 7.9 million measurements. The ranking uses only ozone and ends in 2023, because few networks have sufficient data in 2024. Population comes from INEGI's [2020 Census](https://www.inegi.org.mx/programas/ccpv/2020/), and the regions are those of Banco de México.

**When a day exceeds the standard.** When it meets at least one of these conditions:

| Indicator | Limit |
|---|---:|
| Daily maximum of the 8-hour moving averages | 0.051 ppm |
| Daily 1-hour maximum | 0.090 ppm |

**When there is sufficient data** (NOM-020-SSA1-2021, section 5.2.2):

- an 8-hour average needs at least 6 measured hours;
- a daily maximum needs at least 18 records;
- a year needs 75% of its days.

A year counts for a city if at least one station qualifies. Only cities with all five years enter the ranking. This leaves 125,432 valid station-days from 123 stations.

**Cleaning.** I discarded negative values and an "hour 24" that repeats midnight at some stations. I merged the networks that measure the same city, corrected the state or municipality of 7 stations and flagged 3 doubtful coordinates.

## Limitations

- **Population is that of the municipalities with a station**, not of the metropolitan area. In Valle de México that means 23 municipalities and boroughs.
- **This does not assess legal compliance.** I apply the final limit to every year so they can be compared, although higher limits were in force before. The standard also looks at the highest value of the year at each site, not at the number of days.
- **"No data" means no validated ozone in SINAICA.** The station may measure other pollutants or have data that was not validated.
- **Seven cities in the ranking depend on a single station in all five years**, and San Luis Potosí since 2021, so a change in the equipment can look like a change in the air.
- **A sensor alert is a suspicion, not a confirmed failure.** The thresholds are my own choice, and the neighbor rule only works in cities with three or more stations.
- **The analysis describes, it does not explain causes.** It does not include weather, emissions or the cost of the measures.
- **PM2.5 is still pending.**

## Tools

| Stage | Tool |
|---|---|
| Download and cleaning | Python (requests, pandas, NumPy) |
| Data model and metrics | SQLite and SQL: star schema, views, CTEs and window functions |
| Dashboard | Power BI and DAX |

## Project structure

```
├── README.md
├── sinaica_download.py        Downloads the hourly data from SINAICA
├── data_coverage.py           Checks data sufficiency by station and year
├── exceedance_days.py         Counts the days over the limit and builds the ranking
├── enrich_catalog.py          Adds coordinates, municipality and population
├── build_database.py          Creates the SQLite database and exports the dashboard CSVs
├── powerbi_guide.md           Dashboard design and DAX measures
├── sql/
│   ├── 01_schema.sql          Tables and legal limits
│   ├── 02_views.sql           Ranking, trend and coverage
│   ├── 03_queries.sql         Queries that answer the question
│   ├── 04_station_alerts.sql  Sensor alert rules and priority by station
│   └── 05_ranking_scenario.sql  Ranking without the suspect periods (optional)
├── data/
│   ├── air_quality.db         SQLite database
│   ├── powerbi/               CSVs read by the dashboard
│   └── raw/                   Raw data (not included because of its size)
├── powerbi/
│   └── Ozone dashboard.pbip   Power BI project
└── images/                    Dashboard screenshots
```

File, table and column names are in English. Place names and official names (NOM-020, SINAICA, INEGI) stay in Spanish.

## How to reproduce it

**Just explore the results:** open `data/air_quality.db` with [DB Browser for SQLite](https://sqlitebrowser.org/) and run the queries in `sql/03_queries.sql`.

**Repeat everything from scratch**, with Python 3 and from the project folder:

```bash
pip install requests pandas numpy

python sinaica_download.py stations
python sinaica_download.py download --networks all --start 2019-01 --end 2024-12
python data_coverage.py
python exceedance_days.py
python enrich_catalog.py
python build_database.py
```

The download pauses between requests to avoid overloading the portal. If it is interrupted, run the same command and it continues where it left off.

**Open the dashboard:** open `powerbi/Ozone dashboard.pbip` in Power BI Desktop. Under **Transform data → Edit parameters**, set `DataFolder` to the path of your `data\powerbi\` folder (with the trailing backslash) and click **Refresh**.
