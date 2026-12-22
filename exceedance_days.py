"""
Counts the days over the limit by station and by city, 2019-2023 (runs offline).

Rules:
- O3 (NOM-020-SSA1-2021): a day exceeds the standard if the maximum 8-hour moving
  average is above 0.051 ppm or the 1-hour maximum is above 0.090 ppm.
- PM2.5 (NOM-025-SSA1-2021): a day exceeds the standard if the 24-hour average is
  above 25 µg/m³.
- Today's limits (year 5 of the standards) are applied to every year, so that years
  can be compared with each other; this is not an assessment of legal compliance at
  the time, when the limits were higher. The *_2022 columns repeat the count with the
  2022-2023 limits (0.065 ppm and 41 µg/m³).
- Only stations with sufficient data in the year count (see data_coverage.py) and,
  within them, only valid days. For O3 (NOM-020, 5.2.2) a daily maximum needs 18
  records: the day is valid with 18 eight-hour moving averages, and its 1-hour
  maximum is used only if the day has 18 measured hours.

Usage:  python exceedance_days.py                  (both pollutants, about 2 minutes)
        python exceedance_days.py --pollutant O3

Output in data/ (NAME = O3 or PM25):
- daily_NAME.csv          one row per station and valid day
- station_days_NAME.csv   one row per station and year
- city_days_NAME.csv      one row per city and year
- ranking_NAME.csv        cities with all five years complete
- city_coverage_NAME.csv  one row per city: how many years have sufficient data
                          and whether the city enters the ranking
- station_city.csv        station catalog with its city (used by the database)
"""

import argparse

import numpy as np
import pandas as pd

from data_coverage import evaluate_coverage, read_measurements
from sinaica_download import DATA_DIR, STATIONS_FILE

YEARS = range(2019, 2024)

# Networks that measure the same city.
CITIES = {
    "Ciudad Juárez 2": "Ciudad Juárez",
    "Municipio de Juárez": "Ciudad Juárez",
    "Municipio de Mexicali": "Mexicali",
    "CHIH1": "Chihuahua",
    "CHIH2": "Chihuahua",
    "Centro": "Villahermosa",
    "San Luis Potosí Estatal": "San Luis Potosí",
    "Zona Metropolitana de Querétaro": "Querétaro",
}


def round_half_up(series: pd.Series, decimals: int) -> pd.Series:
    """Rounding used by the standards: .5 goes up (1e-6 absorbs floating point error)."""
    f = 10 ** decimals
    return np.floor(series * f + 0.5 + 1e-6) / f


def daily_indicators(df: pd.DataFrame, pollutant: str) -> pd.DataFrame:
    parts = []
    for station_id, g in df.groupby("station_id"):
        series = g.set_index("timestamp")["value"].sort_index()
        if pollutant == "O3":
            hours = pd.date_range(series.index.min().normalize(),
                                  series.index.max().normalize() + pd.Timedelta(hours=23), freq="h")
            series = series.reindex(hours)
            moving = series.rolling(8, min_periods=6).mean()
            day = moving.index.normalize()
            d = pd.DataFrame({"n": moving.groupby(day).count(),
                              "hours": series.groupby(day).count(),
                              "indicator": round_half_up(moving.groupby(day).max(), 3),
                              "max_1h": round_half_up(series.groupby(day).max(), 3)})
            # The 1-hour maximum needs 18 measured hours; otherwise it is not evaluated.
            d.loc[d["hours"] < 18, "max_1h"] = np.nan
            d = d.drop(columns="hours")
            d["exceeds"] = (d["indicator"] > 0.051 + 1e-9) | (d["max_1h"] > 0.090 + 1e-9)
            d["exceeds_2022"] = (d["indicator"] > 0.065 + 1e-9) | (d["max_1h"] > 0.090 + 1e-9)
        else:
            by_day = series.groupby(series.index.normalize())
            d = pd.DataFrame({"n": by_day.count(), "indicator": round_half_up(by_day.mean(), 0)})
            d["exceeds"] = d["indicator"] > 25
            d["exceeds_2022"] = d["indicator"] > 41
        d = d[d["n"] >= 18].drop(columns="n")
        d.insert(0, "station_id", station_id)
        parts.append(d.rename_axis("date").reset_index())
    return pd.concat(parts, ignore_index=True)


def compute_tables(pollutant: str) -> dict:
    stations = pd.read_csv(STATIONS_FILE, encoding="utf-8-sig")
    stations["city"] = stations["network"].replace(CITIES)

    measurements = read_measurements(pollutant)
    daily = daily_indicators(measurements, pollutant)
    daily["year"] = daily["date"].dt.year
    all_coverage = evaluate_coverage(pollutant, measurements)
    sufficient = all_coverage.loc[all_coverage["sufficient"] & all_coverage["year"].isin(YEARS),
                                  ["station_id", "year"]]
    daily = daily.merge(sufficient, on=["station_id", "year"]).merge(stations, on="station_id")

    by_station = daily.groupby(["city", "network", "station_id", "station", "year"]).agg(
        valid_days=("exceeds", "size"), days_over=("exceeds", "sum"),
        days_over_2022=("exceeds_2022", "sum")).reset_index()
    by_station["pct_over"] = 100 * by_station["days_over"] / by_station["valid_days"]
    by_station["pct_over_2022"] = 100 * by_station["days_over_2022"] / by_station["valid_days"]

    # Two measures per city: the average of its stations (does not depend on how many
    # there are) and the days when at least one station exceeded (grows with stations).
    city = by_station.groupby(["city", "year"]).agg(
        stations=("station_id", "nunique"), pct_over=("pct_over", "mean"),
        pct_over_2022=("pct_over_2022", "mean")).reset_index()
    any_station = daily.groupby(["city", "year", "date"])["exceeds"].any().groupby(["city", "year"])
    city = city.merge(any_station.agg(days_with_data="size", days_any_station="sum").reset_index(),
                      on=["city", "year"])
    city.insert(3, "equivalent_days", (city["pct_over"] * 3.65).round().astype(int))

    complete = city.groupby("city").filter(lambda g: len(g) == len(YEARS))
    ranking = complete.pivot(index="city", columns="year", values="equivalent_days")
    ranking.columns = [f"days_{y}" for y in ranking.columns]
    averages = complete.groupby("city").agg(
        avg_pct_over=("pct_over", "mean"), avg_pct_over_2022=("pct_over_2022", "mean"),
        min_stations=("stations", "min"), max_stations=("stations", "max"))
    ranking.insert(0, "avg_days", (averages["avg_pct_over"] * 3.65).round().astype(int))
    ranking = ranking.join(averages).sort_values("avg_pct_over", ascending=False).reset_index()
    ranking.insert(0, "rank", range(1, len(ranking) + 1))
    stations[["station_id", "station", "network", "city"]].to_csv(
        DATA_DIR / "station_city.csv", index=False, encoding="utf-8-sig")
    return {"daily": daily, "station_days": by_station, "city_days": city, "ranking": ranking,
            "city_coverage": summarize_city_coverage(all_coverage, stations, ranking)}


def summarize_city_coverage(coverage: pd.DataFrame, stations: pd.DataFrame,
                            ranking: pd.DataFrame) -> pd.DataFrame:
    """One row per city: years with at least one sufficient station, and coverage level."""
    c = coverage[coverage["year"].isin(YEARS)].merge(stations[["station_id", "city"]], on="station_id")
    by_year = c.groupby(["city", "year"])["sufficient"].sum()
    good_years = by_year[by_year > 0].reset_index().groupby("city")["year"]
    t = c.groupby("city").agg(
        networks=("network", lambda s: ", ".join(sorted(s.unique()))),
        stations=("station_id", "nunique"),
        valid_days=("valid_days", "sum"),
        avg_pct_days=("pct_days", "mean"))
    t["max_sufficient_stations"] = by_year.groupby("city").max()
    t["sufficient_years"] = good_years.size()
    t["year_list"] = good_years.agg(lambda y: ", ".join(map(str, y)))
    t["sufficient_years"] = t["sufficient_years"].fillna(0).astype(int)
    t["year_list"] = t["year_list"].fillna("")
    n = len(YEARS)
    t["coverage"] = np.select(
        [t["sufficient_years"] == n, t["sufficient_years"] >= 2, t["sufficient_years"] == 1,
         t["valid_days"] > 0],
        [f"Complete ({n} years)", "Partial (2 to 4 years)", "Minimal (1 year)",
         "Insufficient (data with gaps)"], "No validated data")
    t["in_ranking"] = t.index.isin(ranking["city"])
    return t.sort_values(["sufficient_years", "valid_days"], ascending=False).reset_index()


def main():
    ap = argparse.ArgumentParser(description="Days over the limit by city, 2019-2023")
    ap.add_argument("--pollutant", nargs="+", default=["O3", "PM2.5"], choices=["O3", "PM2.5"])
    for pollutant in ap.parse_args().pollutant:
        tables = compute_tables(pollutant)
        for name, df in tables.items():
            decimals = {c: 3 for c in df.select_dtypes("float").columns}
            df.round(decimals).to_csv(DATA_DIR / f"{name}_{pollutant.replace('.', '')}.csv",
                                      index=False, encoding="utf-8-sig")
        print(f"\n{pollutant}: days over the limit per year, station average")
        print(tables["ranking"].round(1).to_string(index=False))


if __name__ == "__main__":
    main()
