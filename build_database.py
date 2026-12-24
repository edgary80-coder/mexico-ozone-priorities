"""
Creates the SQLite database data/air_quality.db from the clean CSV files in data/ (offline).

Steps:
1. Runs sql/01_schema.sql: drops and creates the tables, and loads the legal limits.
2. Loads the catalogs (municipality, city, station) and the facts (daily_measurement,
   station_coverage) from station_city.csv, stations_geo.csv, municipalities_2020.csv,
   daily_O3.csv and station_coverage_O3.csv.
3. Runs sql/02_views.sql: creates the summary views.
4. Checks that v_ranking matches ranking_O3.csv.
5. Runs sql/04_station_alerts.sql: creates the sensor alert rules and v_station_alerts.
6. Exports three CSV files for Power BI to data/powerbi/ (city, city_year, station).

Before running: run exceedance_days.py so the CSV files are up to date. stations_geo.csv
and municipalities_2020.csv come from enrich_catalog.py (it only needs to run once).

Sources of the location and population data:
- Coordinates, state and municipality of each station: SINAICA station record (INECC).
- Population: INEGI, 2020 Population and Housing Census (ITER, municipality totals).
- Regions: the four regions used by Banco de México (Report on the Regional Economies).
Usage in Spyder:  %runfile build_database.py --wdir
Example queries: sql/03_queries.sql (open them in DB Browser for SQLite).
"""

import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SQL = ROOT / "sql"
DATABASE = DATA / "air_quality.db"
POWERBI = DATA / "powerbi"

# Queries exported for the dashboard (ozone only, 2019-2023).
EXPORTS = {
    "city": "SELECT * FROM v_city ORDER BY city",
    # One row per city and year, including years without sufficient data (empty days_*).
    "city_year": """
        SELECT k.city_id, k.year, k.stations, k.stations_with_data,
               k.sufficient_stations, k.is_sufficient,
               d.equivalent_days, d.pct_over, d.pct_over_2022,
               CAST(ROUND(d.pct_over_2022 * 3.65) AS INTEGER) AS days_over_2022,
               d.days_any_station
        FROM v_city_year_coverage k
        LEFT JOIN v_days_over_limit d
               ON d.city_id = k.city_id AND d.pollutant = k.pollutant AND d.year = k.year
        WHERE k.pollutant = 'O3'
        ORDER BY k.city_id, k.year""",
    "station": """
        SELECT s.station_id, s.code, s.name AS station, s.network, s.city_id,
               m.name AS municipality, m.state, s.latitude, s.longitude, s.altitude_m,
               s.coord_warning,
               SUM(CASE WHEN sc.year BETWEEN 2019 AND 2023 THEN sc.is_sufficient END) AS sufficient_years,
               SUM(CASE WHEN sc.year BETWEEN 2019 AND 2023 THEN sc.valid_days END) AS valid_days,
               a.priority AS alert_priority, a.priority_order AS alert_order,
               a.rules_triggered, a.alert_rules, a.alert_reason
        FROM station s
        LEFT JOIN municipality m ON m.mun_code = s.mun_code
        LEFT JOIN station_coverage sc ON sc.station_id = s.station_id AND sc.pollutant = 'O3'
        LEFT JOIN v_station_alerts a ON a.station_id = s.station_id
        GROUP BY s.station_id
        ORDER BY s.city_id, s.name""",
}


# Banco de México regions, with INEGI's state names.
REGIONS = {
    "North": ["Baja California", "Chihuahua", "Coahuila de Zaragoza", "Nuevo León",
              "Sonora", "Tamaulipas"],
    "North Central": ["Aguascalientes", "Baja California Sur", "Colima", "Durango", "Jalisco",
                      "Michoacán de Ocampo", "Nayarit", "San Luis Potosí", "Sinaloa", "Zacatecas"],
    "Central": ["Ciudad de México", "México", "Guanajuato", "Hidalgo", "Morelos", "Puebla",
                "Querétaro", "Tlaxcala"],
    "South": ["Campeche", "Chiapas", "Guerrero", "Oaxaca", "Quintana Roo", "Tabasco",
              "Veracruz de Ignacio de la Llave", "Yucatán"],
}
REGION_OF = {state: region for region, states in REGIONS.items() for state in states}


def read_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(DATA / name, encoding="utf-8-sig")


def run_sql(con: sqlite3.Connection, file: str) -> None:
    con.executescript((SQL / file).read_text(encoding="utf-8"))


def load_tables(con: sqlite3.Connection) -> None:
    stations = read_csv("station_city.csv").merge(
        read_csv("stations_geo.csv").drop(columns=["state", "municipality"]),
        on="station_id", how="left", validate="1:1")
    mun = read_csv("municipalities_2020.csv")
    mun["mun_code"] = mun["mun_code"].astype(str).str.zfill(5)
    stations["mun_code"] = stations["mun_code"].astype("Int64").astype(str).str.zfill(5)
    no_location = stations.loc[stations["latitude"].isna(), "station_id"].tolist()
    if no_location:
        print(f"Warning: stations without a location (run enrich_catalog.py): {no_location}")

    used = mun[mun["mun_code"].isin(stations["mun_code"])]
    used.rename(columns={"municipality": "name"}).to_sql("municipality", con, if_exists="append",
                                                         index=False)

    # City: state of most of its stations, population of the municipalities with a station,
    # and map point = median of the stations with reliable coordinates.
    s = stations.merge(used[["mun_code", "state", "population"]], on="mun_code", how="left")
    reliable = s[s["coord_warning"].isna()]
    city = (s.groupby("city")
              .agg(state=("state", lambda x: x.mode().iat[0]))
              .join(s.drop_duplicates(["city", "mun_code"]).groupby("city")
                     .agg(population=("population", "sum"), municipalities=("mun_code", "size")))
              .join(reliable.groupby("city")[["latitude", "longitude"]].median()))
    city.loc["Ensenada", ["latitude", "longitude"]] = [31.8667, -116.5964]  # downtown Ensenada
    city[["latitude", "longitude"]] = city[["latitude", "longitude"]].round(6)
    city["region"] = city["state"].map(REGION_OF)
    city = city.rename_axis("name").reset_index().sort_values("name")
    city.insert(0, "city_id", range(1, len(city) + 1))
    city[["city_id", "name", "state", "region", "population", "municipalities",
          "latitude", "longitude"]].to_sql("city", con, if_exists="append", index=False)

    ids = dict(zip(city["name"], city["city_id"]))
    station = pd.DataFrame({"station_id": stations["station_id"], "code": stations["code"],
                            "name": stations["station"], "network": stations["network"],
                            "city_id": stations["city"].map(ids), "mun_code": stations["mun_code"],
                            "latitude": stations["latitude"], "longitude": stations["longitude"],
                            "altitude_m": stations["altitude_m"],
                            "coord_warning": stations["coord_warning"]})
    station.to_sql("station", con, if_exists="append", index=False)

    d = read_csv("daily_O3.csv")
    measurement = pd.DataFrame({"station_id": d["station_id"], "pollutant": "O3",
                                "date": d["date"], "year": d["year"],
                                "max_8h": d["indicator"], "max_1h": d["max_1h"]})
    measurement.to_sql("daily_measurement", con, if_exists="append", index=False, chunksize=20000)

    c = read_csv("station_coverage_O3.csv")
    coverage = pd.DataFrame({"station_id": c["station_id"], "pollutant": "O3",
                             "year": c["year"], "valid_days": c["valid_days"],
                             "pct_days": c["pct_days"],
                             "is_sufficient": c["sufficient"].astype(int)})
    coverage.to_sql("station_coverage", con, if_exists="append", index=False)

    print(f"municipality: {len(used)}  city: {len(city)}  station: {len(station)}  "
          f"daily_measurement: {len(measurement):,}  station_coverage: {len(coverage):,}")


def check_ranking(con: sqlite3.Connection) -> bool:
    """Compare v_ranking with ranking_O3.csv column by column."""
    sql = pd.read_sql("SELECT * FROM v_ranking WHERE pollutant = 'O3' ORDER BY rank", con)
    csv = read_csv("ranking_O3.csv")
    columns = [c for c in csv.columns if c not in ("rank", "city")]
    a = sql.set_index("city").loc[csv["city"], columns].reset_index(drop=True)
    b = csv[columns]
    same_order = list(sql["city"]) == list(csv["city"])
    differences = (a - b).abs() > 0.0015
    print(f"\nv_ranking: {len(sql)} cities; ranking_O3.csv: {len(csv)} cities")
    if same_order and not differences.any().any():
        print("OK: v_ranking gives the same order and the same values as ranking_O3.csv")
        return True
    print("Differences found:")
    print(pd.concat([csv["city"], a.where(differences), b.where(differences)], axis=1)
          .dropna(how="all", subset=a.columns).to_string())
    return False


def export_powerbi(con: sqlite3.Connection) -> None:
    POWERBI.mkdir(exist_ok=True)
    for name, query in EXPORTS.items():
        df = pd.read_sql(query, con)
        df.to_csv(POWERBI / f"{name}.csv", index=False, encoding="utf-8-sig")
        print(f"powerbi/{name}.csv: {len(df)} rows")


def main():
    DATABASE.unlink(missing_ok=True)
    with sqlite3.connect(DATABASE) as con:
        run_sql(con, "01_schema.sql")
        load_tables(con)
        run_sql(con, "02_views.sql")
        check_ranking(con)
        print("\nTrend 2019 to 2023:")
        print(pd.read_sql("SELECT city, days_2019, days_2023, change_days, trend "
                          "FROM v_trend ORDER BY rank", con).to_string(index=False))
        run_sql(con, "04_station_alerts.sql")
        print("\nStations to check before trusting their data:")
        print(pd.read_sql("SELECT priority, station, city, jump, drift, frozen, neighbors "
                          "FROM v_station_alerts WHERE rules_triggered > 0 "
                          "ORDER BY priority_order, rules_triggered DESC, city", con)
              .to_string(index=False))
        print()
        export_powerbi(con)
    print(f"\nDatabase ready: {DATABASE}")


if __name__ == "__main__":
    main()
