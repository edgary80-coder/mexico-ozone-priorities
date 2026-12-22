"""
Downloader for SINAICA, Mexico's national air quality information system
(Sistema Nacional de Información de la Calidad del Aire).

Replicates the request made by the portal's "Datos validados" page
(https://sinaica.inecc.gob.mx/data.php?tipo=V) to download hourly concentrations
by station, pollutant and month, without doing it by hand.

Based on the documented behavior of the R package `rsinaica`
(Diego Valle-Jones, MIT license).

Usage:
    # 1) List networks and stations (saved to data/stations.csv)
    python sinaica_download.py stations

    # 2) Test with a single station and month
    python sinaica_download.py test --station 32 --pollutant O3 --month 2019-08

    # 3) Bulk download by network (names as they appear in stations.csv)
    python sinaica_download.py download --networks "Puebla" "Guadalajara" \
        --pollutants PM2.5 O3 --start 2019-01 --end 2024-12

    #    All networks (if interrupted, run it again and it picks up where it left off):
    python sinaica_download.py download --networks all --start 2019-01 --end 2024-12

    # 4) Rebuild the log counts from the files already downloaded (offline)
    python sinaica_download.py recount

In the log, `records` counts only the hours with a measurement and `rows` counts
all the hours received: the portal fills hours without data with empty values.

Requirements: pip install requests pandas
"""

import argparse
import html
import json
import re
import shutil
import time
from calendar import monthrange
from datetime import date
from pathlib import Path

import pandas as pd
import requests

PORTAL_URL = "https://sinaica.inecc.gob.mx/data.php"
DATA_URL = "https://sinaica.inecc.gob.mx/pags/datGrafs.php"
DATA_TYPES = {"raw": "", "validated": "V", "manual": "M"}  # codes used by the portal

DATA_DIR = Path("data")
RAW_DIR = DATA_DIR / "raw"
STATIONS_FILE = DATA_DIR / "stations.csv"
LOG_FILE = DATA_DIR / "download_log.csv"

PAUSE_SEC = 1.0      # pause between requests, to avoid overloading the server
RETRIES = 3
MAX_CONSECUTIVE_ERRORS = 5  # stop after this many failures in a row
TIMEOUT_SEC = 60

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 (portfolio project, academic download)"})


# ---------------------------------------------------------------------------
# 1. Station catalog
# ---------------------------------------------------------------------------
def fetch_stations(data_type: str = "validated") -> pd.DataFrame:
    """Read the portal's station selector and return network, id and name.

    The selector groups stations by network ("Red: ..."). If the portal
    changes its HTML, check this function first.
    """
    params = {"tipo": DATA_TYPES[data_type]} if DATA_TYPES[data_type] else None
    r = session.get(PORTAL_URL, params=params, timeout=TIMEOUT_SEC)
    r.raise_for_status()
    page = r.text

    rows = []
    # Groups look like <optgroup label='Red: X'> ... </optgroup>
    # The portal uses single quotes; accept single or double in case that changes.
    for _, label, content in re.findall(
        r"""<optgroup[^>]*label=(["'])(.*?)\1[^>]*>(.*?)</optgroup>""", page, re.S | re.I
    ):
        if not re.match(r"\s*Red:", label):
            continue  # other selectors on the page group networks, not stations
        network = html.unescape(re.sub(r"^\s*Red:\s*", "", label)).strip()
        for station_id, name in re.findall(
            r"""<option[^>]*\svalue=["']?(\d+)["']?[^>]*>(.*?)</option>""", content, re.S | re.I
        ):
            rows.append({"network": network, "station_id": int(station_id),
                         "station": html.unescape(name).strip()})

    df = pd.DataFrame(rows).drop_duplicates()
    if df.empty:
        raise RuntimeError(
            "No stations found in the portal's HTML. "
            "Open the page with F12 and check how the selector is built."
        )
    DATA_DIR.mkdir(exist_ok=True)
    df.to_csv(STATIONS_FILE, index=False, encoding="utf-8-sig")
    return df


# ---------------------------------------------------------------------------
# 2. Downloading one period
# ---------------------------------------------------------------------------
def request_data(station_id: int, pollutant: str, start_date: str, date_range,
                 data_type: str = "validated") -> pd.DataFrame:
    """Send one request to the portal and return the hourly data.

    `date_range` is 4 (one month from start_date) or, for validated data only,
    the end date 'YYYY-MM-DD', which allows a full year in a single request.
    """
    payload = {  # field names expected by the portal
        "estacionId": station_id,
        "param": pollutant,
        "fechaIni": start_date,
        "rango": date_range,
        "tipoDatos": DATA_TYPES[data_type],
    }
    last_error = None
    for attempt in range(1, RETRIES + 1):
        try:
            r = session.post(DATA_URL, data=payload, timeout=TIMEOUT_SEC)
            r.raise_for_status()
            # The response is HTML with one line of JavaScript:  var dat = [ {...}, ... ];
            m = re.search(r"var\s+dat\s*=\s*(\[.*?\])\s*;", r.text, re.S)
            if not m:  # a response without data has `var dat = []`; this is a failure
                raise ValueError("unexpected response from the portal")
            records = json.loads(m.group(1))
            break
        except (requests.RequestException, ValueError) as e:
            last_error = e
            time.sleep(PAUSE_SEC * 3 * attempt)
    else:
        raise RuntimeError(f"Download failed after {RETRIES} attempts: {last_error}")

    df = pd.DataFrame(records)
    if df.empty:
        return df
    df = df.drop(columns=["bandO"], errors="ignore")
    # Expected columns (by position): id, date, hour, value, validity flag.
    names = ["id", "date", "hour", "value", "valid"]
    if len(df.columns) == len(names):
        df.columns = names
    df.insert(0, "station_id", station_id)
    df.insert(1, "pollutant", pollutant)
    df.insert(2, "data_type", data_type)
    return df


def filter_month(df: pd.DataFrame, year: int, month: int) -> pd.DataFrame:
    """Keep only the days of the requested month (the portal adds day 1 of the next)."""
    if df.empty:
        return df
    df = df[df["date"].str.startswith(f"{year:04d}-{month:02d}")].reset_index(drop=True)
    return df if len(df) else pd.DataFrame()


def download_month(station_id: int, pollutant: str, year: int, month: int,
                   data_type: str = "validated") -> pd.DataFrame:
    """Download one month of hourly data for one station and pollutant."""
    df = request_data(station_id, pollutant, f"{year:04d}-{month:02d}-01", 4, data_type)
    return filter_month(df, year, month)


# ---------------------------------------------------------------------------
# 3. Bulk download with incremental saving
# ---------------------------------------------------------------------------
def months_between(start: str, end: str):
    """Yield (year, month) from 'YYYY-MM' to 'YYYY-MM', inclusive."""
    y, m = map(int, start.split("-"))
    end_y, end_m = map(int, end.split("-"))
    while (y, m) <= (end_y, end_m):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def file_path(station_id, pollutant, year, month, data_type):
    p = pollutant.replace(".", "")
    return RAW_DIR / data_type / p / str(station_id) / f"{station_id}_{p}_{year:04d}-{month:02d}.csv"


def count_valid(df: pd.DataFrame) -> int:
    """Count the hours with a measurement (the portal sends null when there is no data)."""
    return int(df["value"].notna().sum()) if "value" in df.columns else 0


def recount_log() -> pd.DataFrame:
    """Recompute the log's `records` and `rows` from the files already downloaded.

    The first time, it keeps a copy of the previous log in download_log_original.csv.
    """
    log = pd.read_csv(LOG_FILE, encoding="utf-8-sig")
    # If a month was retried, keep only its latest result.
    log = log.drop_duplicates(["station_id", "pollutant", "year", "month", "data_type"],
                              keep="last").reset_index(drop=True)
    records, rows = [], []
    for f in log.itertuples():
        path = file_path(f.station_id, f.pollutant, f.year, f.month, f.data_type)
        try:
            df = pd.read_csv(path, encoding="utf-8-sig")
        except (FileNotFoundError, pd.errors.EmptyDataError):  # error or month without data
            df = pd.DataFrame()
        records.append(count_valid(df))
        rows.append(len(df))
    log["records"], log["rows"] = records, rows

    backup = LOG_FILE.with_name("download_log_original.csv")
    if not backup.exists():
        shutil.copy2(LOG_FILE, backup)
    log.to_csv(LOG_FILE, index=False, encoding="utf-8-sig")
    return log


def append_log(rows: list):
    is_new = not LOG_FILE.exists()
    LOG_FILE.parent.mkdir(exist_ok=True)
    try:
        pd.DataFrame(rows).to_csv(LOG_FILE, mode="a", header=is_new, index=False,
                                  encoding="utf-8-sig" if is_new else "utf-8")
    except PermissionError:
        raise SystemExit(f"Could not write to {LOG_FILE}. If it is open in Excel, "
                         "close it and run the same command again.")


def save_csv(df: pd.DataFrame, target: Path):
    """Write to a temporary file first, so an interruption never leaves half a file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    df.to_csv(temp, index=False, encoding="utf-8-sig")  # empty = month without data
    temp.replace(target)


def pending_requests(stations: pd.DataFrame, pollutants, start, end, data_type="validated"):
    """List the missing requests: (station_id, name, pollutant, year, [months]).

    A month is done if its file exists and the log records it as ok.
    Validated data is requested by full year; the other types, month by month.
    """
    done = set()
    if LOG_FILE.exists():
        log = pd.read_csv(LOG_FILE, encoding="utf-8-sig")
        log = log[log["status"] == "ok"]
        done = set(zip(log["station_id"], log["pollutant"], log["year"], log["month"],
                       log["data_type"]))

    tasks = []
    for row in stations.itertuples():
        for p in pollutants:
            by_year = {}
            for y, m in months_between(start, end):
                is_done = ((row.station_id, p, y, m, data_type) in done
                           and file_path(row.station_id, p, y, m, data_type).exists())
                if not is_done:
                    by_year.setdefault(y, []).append(m)
            for y, months in by_year.items():
                groups = [months] if data_type == "validated" else [[m] for m in months]
                tasks += [(row.station_id, row.station, p, y, g) for g in groups]
    return tasks


def download(stations: pd.DataFrame, pollutants, start, end, data_type="validated"):
    """Download whatever is missing and save one file per month. It can be interrupted:
    run the same command again and it picks up where it left off."""
    tasks = pending_requests(stations, pollutants, start, end, data_type)
    print(f"{len(stations)} stations. Pending requests: {len(tasks)}")
    t0, consecutive, errors = time.time(), 0, 0

    for i, (station_id, name, p, y, months) in enumerate(tasks, 1):
        try:
            if data_type == "validated":
                df = request_data(station_id, p, f"{y:04d}-{months[0]:02d}-01",
                                  f"{y:04d}-{months[-1]:02d}-{monthrange(y, months[-1])[1]}",
                                  data_type)
            else:
                df = request_data(station_id, p, f"{y:04d}-{months[0]:02d}-01", 4, data_type)
            parts = {m: filter_month(df, y, m) for m in months}
            status, consecutive = "ok", 0
        except RuntimeError as e:
            parts = {m: pd.DataFrame() for m in months}
            status = f"error: {e}"
            consecutive, errors = consecutive + 1, errors + 1

        log_rows = []
        for m, part in parts.items():
            if status == "ok":
                save_csv(part, file_path(station_id, p, y, m, data_type))
            log_rows.append(dict(
                download_date=date.today().isoformat(), station_id=station_id, station=name,
                pollutant=p, year=y, month=m, data_type=data_type, status=status,
                records=count_valid(part), rows=len(part)))
        append_log(log_rows)

        n = sum(f["records"] for f in log_rows)
        minutes_left = (time.time() - t0) / i * (len(tasks) - i) / 60
        print(f"[{i}/{len(tasks)}] {name} {p} {y}: {status} "
              f"({n} records with a value) | ~{minutes_left:.0f} min left", flush=True)
        if consecutive >= MAX_CONSECUTIVE_ERRORS:
            print(f"\n{consecutive} errors in a row: the portal or your connection seems to be down. "
                  "Run the same command later; it picks up where it left off.")
            return
        time.sleep(PAUSE_SEC)

    print("\nDownload finished." if not errors else
          f"\nFinished with {errors} failed requests. Run the same command to retry them.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="SINAICA data downloader")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("stations", help="Save the catalog of networks and stations")

    te = sub.add_parser("test", help="Download one month for one station and show the result")
    te.add_argument("--station", type=int, required=True)
    te.add_argument("--pollutant", default="PM2.5")
    te.add_argument("--month", default="2023-08", help="YYYY-MM")
    te.add_argument("--type", default="validated", choices=DATA_TYPES)

    do = sub.add_parser("download", help="Bulk download by network")
    do.add_argument("--networks", nargs="+", required=True,
                    help="Network names, or the word: all")
    do.add_argument("--pollutants", nargs="+", default=["PM2.5", "O3"])
    do.add_argument("--start", default="2019-01")
    do.add_argument("--end", default="2024-12")
    do.add_argument("--type", default="validated", choices=DATA_TYPES)

    sub.add_parser("recount", help="Recompute the log from the files already downloaded")

    args = ap.parse_args()

    if args.cmd == "stations":
        df = fetch_stations()
        print(df.groupby("network").size().sort_values(ascending=False).to_string())
        print(f"\n{len(df)} stations saved to {STATIONS_FILE}")

    elif args.cmd == "test":
        y, m = map(int, args.month.split("-"))
        df = download_month(args.station, args.pollutant, y, m, args.type)
        print(f"Columns received: {list(df.columns)}")
        print(df.head(15).to_string())
        print(f"\n{count_valid(df)} records with a value out of {len(df)} rows")

    elif args.cmd == "recount":
        log = recount_log()
        print(log.groupby(["pollutant", "year"])[["records", "rows"]].sum().to_string())
        print(f"\nLog updated in {LOG_FILE}")

    elif args.cmd == "download":
        stations = pd.read_csv(STATIONS_FILE) if STATIONS_FILE.exists() else fetch_stations()
        if [x.lower() for x in args.networks] == ["all"]:
            selected, missing = stations, set()
        else:
            selected = stations[stations["network"].isin(args.networks)]
            missing = set(args.networks) - set(selected["network"])
        if missing:
            print(f"Networks not found (check the names in {STATIONS_FILE}): {missing}")
        try:
            download(selected, args.pollutants, args.start, args.end, args.type)
        except KeyboardInterrupt:
            print("\nDownload interrupted. Run the same command to continue.")


if __name__ == "__main__":
    main()
