"""Registry airframe key and N-number assignment intervals from the FAA Releasable Aircraft Database.

Field names are read from the header rows of MASTER.txt, DEREG.txt and ACFTREF.txt (ardata.pdf was not
available; see code/DATA.md). Owner names and addresses are never read (condition C12).

Output data/interim/registry_intervals.csv.gz, one row per registration record:
  airframe_id, n_norm, serial_norm, make_norm, mfr_mdl_code, year_mfr, cert_class, source, start, end
An interval is [start, end); end is empty for current MASTER records.
"""
import io
import zipfile

import pandas as pd

from common import INTERIM, RAW, norm_make, norm_nnumber, norm_serial

ZIP = RAW / "registry" / "ReleasableAircraft.zip"

MASTER_COLS = {"N-NUMBER": "n", "SERIAL NUMBER": "serial", "MFR MDL CODE": "mmc", "YEAR MFR": "year_mfr",
               "CERT ISSUE DATE": "start", "CERTIFICATION": "cert", "STATUS CODE": "status"}
DEREG_COLS = {"N-NUMBER": "n", "SERIAL-NUMBER": "serial", "MFR-MDL-CODE": "mmc", "YEAR-MFR": "year_mfr",
              "CERT-ISSUE-DATE": "start", "CANCEL-DATE": "end", "CERTIFICATION": "cert",
              "STATUS-CODE": "status"}
ACFTREF_COLS = {"CODE": "mmc", "MFR": "mfr", "MODEL": "model"}


def _read(z, name, cols):
    raw = z.read(name)
    df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False, encoding="utf-8-sig",
                     encoding_errors="replace", usecols=lambda c: c.strip() in cols)
    df.columns = [cols[c.strip()] for c in df.columns]
    return df.apply(lambda s: s.str.strip())


def _date(s):
    return pd.to_datetime(s, format="%Y%m%d", errors="coerce")


def build():
    with zipfile.ZipFile(ZIP) as z:
        m = _read(z, "MASTER.txt", MASTER_COLS)
        d = _read(z, "DEREG.txt", DEREG_COLS)
        ref = _read(z, "ACFTREF.txt", ACFTREF_COLS)
    m["end"] = ""
    m["source"] = "MASTER"
    d["source"] = "DEREG"
    r = pd.concat([m, d], ignore_index=True)
    r = r.merge(ref, on="mmc", how="left")
    r["n_norm"] = r["n"].map(norm_nnumber)
    r["serial_norm"] = r["serial"].map(norm_serial)
    r["make_norm"] = r["mfr"].map(norm_make)
    r["start"] = _date(r["start"])
    r["end"] = _date(r["end"])
    r["airframe_id"] = None
    ok = r.serial_norm.notna() & r.make_norm.notna()
    r.loc[ok, "airframe_id"] = r.loc[ok, "make_norm"] + "|" + r.loc[ok, "serial_norm"]
    r["year_mfr"] = pd.to_numeric(r["year_mfr"], errors="coerce")
    r["cert_class"] = r["cert"].str[:1]
    keep = ["airframe_id", "n_norm", "serial_norm", "make_norm", "mmc", "model", "year_mfr", "cert_class",
            "status", "source", "start", "end"]
    r = r.loc[r.n_norm.notna(), keep]
    # end before start is a broken record: interval unknown
    bad = r.end.notna() & r.start.notna() & (r.end < r.start)
    r.loc[bad, ["start", "end"]] = pd.NaT
    return r.sort_values(["n_norm", "start", "airframe_id"], na_position="first").reset_index(drop=True)


def load():
    df = pd.read_csv(INTERIM / "registry_intervals.csv.gz", dtype=str, keep_default_na=False)
    for c in ("start", "end"):
        df[c] = pd.to_datetime(df[c].replace("", None), errors="coerce")
    df["year_mfr"] = pd.to_numeric(df["year_mfr"], errors="coerce")
    df["airframe_id"] = df["airframe_id"].replace("", None)
    return df


if __name__ == "__main__":
    out = build()
    out.to_csv(INTERIM / "registry_intervals.csv.gz", index=False, date_format="%Y-%m-%d")
    print(out.source.value_counts().to_dict(), "rows", len(out),
          "no airframe_id", int(out.airframe_id.isna().sum()), "no start", int(out.start.isna().sum()))
