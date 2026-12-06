"""Extract needed columns from avall.mdb (mdb-export) and the SDR yearly CSVs into data/interim."""
import io
import subprocess
import zipfile

import pandas as pd

from common import INTERIM, RAW

MDB_EXPORT = "/opt/homebrew/bin/mdb-export"
NTSB_COLS = {
    "events": ["ev_id", "ntsb_no", "ev_type", "ev_date", "ev_year", "ev_country", "ev_highest_injury"],
    "aircraft": ["ev_id", "Aircraft_Key", "regis_no", "far_part", "acft_make", "acft_model",
                 "acft_serial_no", "acft_category", "homebuilt", "acft_year", "afm_hrs", "oper_name"],
    "Findings": ["ev_id", "Aircraft_Key", "finding_no", "finding_code", "category_no",
                 "subcategory_no", "Cause_Factor"],
}
SDR_COLS = ["OperatorControlNumber", "DifficultyDate", "SubmissionDate", "OperatorDesignator",
            "SDRType", "JASCCode", "RegistryNNumber", "AircraftMake", "AircraftModel",
            "AircraftSerialNumber", "AircraftTotalTime"]


def extract_ntsb():
    zp = RAW / "ntsb" / "avall.zip"
    xdir = RAW / "ntsb" / "x"
    mdb = xdir / "avall.mdb"
    if not mdb.exists():
        xdir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zp) as z:
            z.extract("avall.mdb", xdir)
    for t, cols in NTSB_COLS.items():
        out = subprocess.run([MDB_EXPORT, str(mdb), t], check=True, capture_output=True).stdout
        df = pd.read_csv(io.BytesIO(out), dtype=str, keep_default_na=False)
        df[cols].to_csv(INTERIM / f"ntsb_{t.lower()}.csv.gz", index=False)
    dd = subprocess.run([MDB_EXPORT, str(mdb), "eADMSPUB_DataDictionary"], check=True,
                        capture_output=True).stdout
    (INTERIM / "ntsb_data_dictionary.csv").write_bytes(dd)


def extract_sdr():
    frames = []
    for f in sorted((RAW / "sdr").glob("SDR-*.csv")):
        df = pd.read_csv(f, dtype=str, keep_default_na=False, encoding="latin-1", usecols=SDR_COLS)
        df["file_year"] = f.stem.split("-")[1]
        frames.append(df)
    pd.concat(frames, ignore_index=True).to_csv(INTERIM / "sdr.csv.gz", index=False)


if __name__ == "__main__":
    INTERIM.mkdir(parents=True, exist_ok=True)
    extract_ntsb()
    extract_sdr()
