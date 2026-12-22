"""
Checks which stations and networks have enough data for the ranking, following the
data sufficiency rules of the Mexican standards (runs offline).

Criteria by station and year:
- O3 (NOM-020-SSA1-2021, 5.2.2): an 8-hour moving average needs 6 valid hours;
  a day, 18 moving averages; a year, 75% of its days.
- PM2.5 (NOM-025-SSA1-2021, 4.2.2): a day needs 18 valid hours; a quarter,
  75% of its days; a year, 3 valid quarters.

Usage:  python data_coverage.py                  (both pollutants, about 2 minutes)
        python data_coverage.py --pollutant O3

Output in data/:  station_coverage_O3.csv, station_coverage_PM25.csv (station and year) and
network_coverage_O3.csv, network_coverage_PM25.csv (sufficient stations by network and year).
"""

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from sinaica_download import DATA_DIR, LOG_FILE, STATIONS_FILE, file_path


def read_measurements(pollutant: str) -> pd.DataFrame:
    """Read the monthly files that have measurements and return one row per valid hour."""
    log = pd.read_csv(LOG_FILE, encoding="utf-8-sig")
    log = log[(log["pollutant"] == pollutant) & (log["data_type"] == "validated")
              & (log["records"] > 0)]

    def read(f):
        with open(file_path(f.station_id, pollutant, f.year, f.month, f.data_type),
                  encoding="utf-8-sig", newline="") as h:
            # For some stations the portal includes an "hour 24" labeled as hour 0
            # (id ending in 24) that repeats midnight: it is discarded.
            return [(f.station_id, x["date"], int(x["hour"]), float(x["value"]))
                    for x in csv.DictReader(h)
                    if x["value"] != "" and not x["id"].endswith("24")]

    with ThreadPoolExecutor(6) as pool:
        rows = [x for part in pool.map(read, log.itertuples()) for x in part]
    df = pd.DataFrame(rows, columns=["station_id", "date", "hour", "value"])
    df = df[df["value"] >= 0]  # a negative concentration is not valid
    df["timestamp"] = pd.to_datetime(df["date"]) + pd.to_timedelta(df["hour"], unit="h")
    return df


def find_valid_days(df: pd.DataFrame, pollutant: str) -> pd.DataFrame:
    """Return station_id and day for every day that meets the minimum amount of data."""
    parts = []
    for station_id, g in df.groupby("station_id"):
        series = g.set_index("timestamp")["value"].sort_index()
        if pollutant == "O3":
            hours = pd.date_range(series.index.min().normalize(),
                                  series.index.max().normalize() + pd.Timedelta(hours=23), freq="h")
            series = series.reindex(hours).rolling(8, min_periods=6).mean()
        counts = series.groupby(series.index.normalize()).count()
        parts.append(pd.DataFrame({"station_id": station_id, "day": counts.index[counts >= 18]}))
    return pd.concat(parts, ignore_index=True)


def days_in_quarter(year: int, quarter: int) -> int:
    period = pd.Period(f"{year}Q{quarter}")
    return (period.end_time.normalize() - period.start_time).days + 1


def evaluate_coverage(pollutant: str, df: pd.DataFrame = None) -> pd.DataFrame:
    """Sufficiency table by station and year. Pass `df` to avoid rereading the measurements."""
    if df is None:
        df = read_measurements(pollutant)
    days = find_valid_days(df, pollutant)
    days["year"], days["quarter"] = days["day"].dt.year, days["day"].dt.quarter

    log = pd.read_csv(LOG_FILE, encoding="utf-8-sig")
    years = sorted(log.loc[log["pollutant"] == pollutant, "year"].unique())
    stations = pd.read_csv(STATIONS_FILE, encoding="utf-8-sig")
    table = stations.merge(pd.DataFrame({"year": years}), how="cross")

    by_quarter = days.groupby(["station_id", "year", "quarter"]).size().unstack("quarter", fill_value=0)
    by_quarter = by_quarter.reindex(columns=[1, 2, 3, 4], fill_value=0)
    summary = pd.DataFrame({"valid_days": by_quarter.sum(axis=1)})
    row_year = by_quarter.index.get_level_values("year")
    summary["valid_quarters"] = sum(
        (by_quarter[q] >= 0.75 * row_year.map(lambda y, q=q: days_in_quarter(y, q))).astype(int)
        for q in [1, 2, 3, 4])
    table = table.merge(summary.reset_index(), on=["station_id", "year"], how="left")
    table[["valid_days", "valid_quarters"]] = (
        table[["valid_days", "valid_quarters"]].fillna(0).astype(int))
    days_in_year = table["year"].map(lambda y: 366 if pd.Timestamp(y, 1, 1).is_leap_year else 365)
    table["pct_days"] = (100 * table["valid_days"] / days_in_year).round(1)
    table["sufficient"] = (table["valid_days"] >= 0.75 * days_in_year if pollutant == "O3"
                           else table["valid_quarters"] >= 3)
    return table


def main():
    ap = argparse.ArgumentParser(description="Data sufficiency by station and network")
    ap.add_argument("--pollutant", nargs="+", default=["O3", "PM2.5"], choices=["O3", "PM2.5"])
    for pollutant in ap.parse_args().pollutant:
        name = pollutant.replace(".", "")
        table = evaluate_coverage(pollutant)
        table.to_csv(DATA_DIR / f"station_coverage_{name}.csv", index=False, encoding="utf-8-sig")
        networks = table.pivot_table(index="network", columns="year", values="sufficient",
                                     aggfunc="sum").astype(int)
        networks["sufficient_years"] = (networks > 0).sum(axis=1)
        networks = networks.sort_values(["sufficient_years"], ascending=False, kind="stable")
        networks.to_csv(DATA_DIR / f"network_coverage_{name}.csv", encoding="utf-8-sig")
        print(f"\n{pollutant}: stations with sufficient data by network and year")
        print(networks[networks["sufficient_years"] > 0].to_string())
        print("Networks with at least one sufficient station:")
        print((networks.drop(columns="sufficient_years") > 0).sum().to_string())


if __name__ == "__main__":
    main()
