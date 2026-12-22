"""
Adds location and population to the station catalog (needs internet; runs only once).

Creates two files in data/ that build_database.py later reads offline:

1. stations_geo.csv: latitude, longitude, altitude, state and municipality of each station.
   Source: each station's record in the SINAICA portal (INECC), the same one shown by
   https://sinaica.inecc.gob.mx/data.php when a station is selected.
2. municipalities_2020.csv: total population by municipality.
   Source: INEGI, 2020 Population and Housing Census, main results by locality (ITER),
   rows with LOC = 0000 (municipality total).
   https://www.inegi.org.mx/programas/ccpv/2020/#datos_abiertos

The SINAICA catalog has a few errors; CORRECTIONS fixes them and COORD_WARNINGS
flags the coordinates that do not match their city.

Usage in Spyder:  %runfile enrich_catalog.py --wdir
Requirements: pip install requests pandas
"""

import io
import json
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
INFO_URL = "https://sinaica.inecc.gob.mx/lib/libd/cnxn.php"
ITER_URL = ("https://www.inegi.org.mx/contenidos/programas/ccpv/2020/datosabiertos/"
            "iter/iter_00_cpv2020_csv.zip")
PAUSE_SEC = 0.5

# Stations with no state or municipality in SINAICA, or with the wrong municipality
# (checked against their coordinates): station_id -> (state, municipality), INEGI names.
CORRECTIONS = {
    192: ("Tabasco", "Centro"),                    # Villahermosa, no municipality
    181: ("Sinaloa", "Ahome"),                     # Los Mochis, no state
    129: ("Michoacán de Ocampo", "Morelia"),       # no state
    243: ("México", "Atizapán de Zaragoza"),       # Atizapán, no state
    270: ("México", "Coacalco de Berriozábal"),    # Villa de las Flores, no state
    482: ("Chihuahua", "Juárez"),                  # UACJ: listed as Chihuahua, it is in Cd. Juárez
    306: ("Coahuila de Zaragoza", "Piedras Negras"),  # listed as Zaragoza
}

# Coordinates that fall far from their city: they are kept, but flagged for review.
COORD_WARNINGS = {
    504: "Coordinates fall next to Mexicali, not in Ensenada",
    72: "Coordinates fall in León, not in Irapuato",
    160: "Coordinates fall 40 km south of the city of Oaxaca",
}


def fetch_station_info(session: requests.Session, station_id: int) -> dict:
    r = session.post(INFO_URL, data={"metodo": "infoEstacion", "estacionId": station_id,
                                     "json": "true"}, timeout=60)
    r.raise_for_status()
    o = json.loads(r.text.replace("<pre>", "").replace("</pre>", ""))
    return {"station_id": o["id"], "code": o["codigo"], "latitude": o["lat"],
            "longitude": o["long"], "altitude_m": o["elevacion"] or None,
            "state": o["edo"] or None, "municipality": o["munc"] or None}


def build_stations_geo() -> pd.DataFrame:
    ids = pd.read_csv(DATA / "stations.csv", encoding="utf-8-sig")["station_id"]
    rows = []
    with requests.Session() as s:
        for i, station_id in enumerate(ids, 1):
            rows.append(fetch_station_info(s, int(station_id)))
            print(f"\r{i}/{len(ids)} stations", end="")
            time.sleep(PAUSE_SEC)
    print()
    geo = pd.DataFrame(rows)
    for station_id, (state, mun) in CORRECTIONS.items():
        geo.loc[geo["station_id"] == station_id, ["state", "municipality"]] = [state, mun]
    geo["coord_warning"] = geo["station_id"].map(COORD_WARNINGS)
    return geo


def fetch_municipalities_2020() -> pd.DataFrame:
    print("Downloading INEGI's ITER 2020 (about 40 MB)...")
    r = requests.get(ITER_URL, timeout=600)
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        name = next(n for n in z.namelist() if "conjunto_de_datos" in n and n.endswith(".csv"))
        with z.open(name) as f:
            iter_ = pd.read_csv(f, usecols=["ENTIDAD", "NOM_ENT", "MUN", "NOM_MUN", "LOC", "POBTOT"],
                                dtype=str, encoding="utf-8-sig")
    m = iter_[(iter_["LOC"] == "0000") & (iter_["MUN"] != "000")].copy()
    m["mun_code"] = m["ENTIDAD"].str.zfill(2) + m["MUN"].str.zfill(3)
    m = m.rename(columns={"NOM_ENT": "state", "NOM_MUN": "municipality", "POBTOT": "population"})
    m["population"] = m["population"].astype(int)
    return m[["mun_code", "state", "municipality", "population"]]


def main():
    mun = fetch_municipalities_2020()
    geo = build_stations_geo().merge(mun[["mun_code", "state", "municipality"]],
                                     on=["state", "municipality"], how="left")
    no_mun = geo[geo["mun_code"].isna()]
    if len(no_mun):
        print("Stations whose municipality was not found in INEGI (add them to CORRECTIONS):")
        print(no_mun[["station_id", "state", "municipality"]].to_string(index=False))
    geo.to_csv(DATA / "stations_geo.csv", index=False, encoding="utf-8-sig")
    mun.to_csv(DATA / "municipalities_2020.csv", index=False, encoding="utf-8-sig")
    print(f"Done: {len(geo)} stations in stations_geo.csv and "
          f"{len(mun):,} municipalities in municipalities_2020.csv")


if __name__ == "__main__":
    main()
