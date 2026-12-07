"""N-number tenures from the registry intervals (config.json amendment_1.registry_tenure).

A tenure is one airframe's (normalized serial's) holding of one N-number.
Output data/interim/tenures.csv.gz: n_norm, serial_norm, airframe_id, mmc, model, year_mfr, cert_class,
in_master, eff_start, eff_end (eff_end empty = open), unknown (True if the holder has no serial).
"""
import io
import zipfile

import numpy as np
import pandas as pd

import registry
from common import INTERIM, RAW

FAR_PAST = pd.Timestamp("1900-01-01")


def build_tenures(r, bridge="full"):
    """bridge: "full" (amendment_1), "no_bridge_between" or "no_bridge_any".
    r: registry interval rows (airframe_id, n_norm, serial_norm, mmc, model, year_mfr, cert_class,
    source, start, end). Returns one row per tenure with bridged effective dates."""
    r = r.copy()
    for c in ("serial_norm", "airframe_id", "mmc", "model", "cert_class"):
        r[c] = r[c].replace("", None)
    r["unknown"] = r.serial_norm.isna()
    # records without serial: each is its own unknown holder
    r["skey"] = r.serial_norm.where(~r.unknown, "?" + r.index.astype(str))
    r = r.sort_values(["n_norm", "skey", "start"], na_position="first")
    g = r.groupby(["n_norm", "skey"], sort=False)
    t = g.agg(serial_norm=("serial_norm", "first"), unknown=("unknown", "first"),
              start=("start", "min"), end=("end", "max"),
              in_master=("source", lambda s: bool((s == "MASTER").any()))).reset_index()
    last = r.drop_duplicates(["n_norm", "skey"], keep="last").set_index(["n_norm", "skey"])
    for c in ("airframe_id", "mmc", "model", "year_mfr", "cert_class"):
        t[c] = last.loc[list(zip(t.n_norm, t.skey)), c].to_numpy()
    t.loc[t.in_master, "end"] = pd.NaT
    # order tenures within an N-number by start (missing start sorts by end)
    t["ord"] = t.start.fillna(t.end).fillna(FAR_PAST)
    t = t.sort_values(["n_norm", "ord"]).reset_index(drop=True)
    starts = t.start.to_numpy(dtype="datetime64[ns]")
    ends = t.end.to_numpy(dtype="datetime64[ns]")
    inm = t.in_master.to_numpy()
    ymf = t.year_mfr.to_numpy(dtype=float)
    n = t.n_norm.to_numpy()
    eff_s = starts.copy()
    eff_e = ends.copy()
    nat = np.datetime64("NaT")
    i = 0
    N = len(t)
    while i < N:
        j = i
        while j < N and n[j] == n[i]:
            j += 1
        # tenures i..j-1 share an N-number
        for k in range(i, j):
            if bridge == "no_bridge_any" or (bridge == "no_bridge_between" and k > i):
                eff_s[k] = starts[k]
            elif k == i:
                eff_s[k] = (np.datetime64(f"{int(ymf[k])}-01-01") if not np.isnan(ymf[k]) and ymf[k] > 1900
                            else np.datetime64(FAR_PAST))
                if not np.isnat(starts[k]) and starts[k] < eff_s[k]:
                    eff_s[k] = starts[k]
            else:
                prev_end = eff_e[k - 1]
                if np.isnat(starts[k]):
                    eff_s[k] = prev_end if not np.isnat(prev_end) else nat
                elif not np.isnat(prev_end) and starts[k] > prev_end:
                    eff_s[k] = prev_end
                else:
                    eff_s[k] = starts[k]
            if np.isnat(ends[k]) and not inm[k]:
                if k + 1 < j:
                    nxt = starts[k + 1]
                    eff_e[k] = nxt if not np.isnat(nxt) else (starts[k] if not np.isnat(starts[k]) else nat)
                else:
                    eff_e[k] = starts[k] if not np.isnat(starts[k]) else eff_s[k]
        i = j
    t["eff_start"] = pd.to_datetime(eff_s)
    t["eff_end"] = pd.to_datetime(eff_e)
    # a closed tenure whose end is unknown and start unknown has no usable interval
    bad = t.eff_start.isna() | ((~t.in_master) & t.eff_end.isna())
    t.loc[bad, ["eff_start", "eff_end"]] = pd.NaT
    t["open_end"] = t.in_master
    return t[["n_norm", "serial_norm", "unknown", "airframe_id", "mmc", "model", "year_mfr", "cert_class",
              "in_master", "open_end", "eff_start", "eff_end"]]


def acftref_mfr():
    with zipfile.ZipFile(RAW / "registry" / "ReleasableAircraft.zip") as z:
        raw = z.read("ACFTREF.txt")
    df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False, encoding="utf-8-sig",
                     encoding_errors="replace", usecols=lambda c: c.strip() in ("CODE", "MFR"))
    df.columns = [c.strip() for c in df.columns]
    return df.apply(lambda s: s.str.strip()).rename(columns={"CODE": "mmc", "MFR": "mfr_full"})


def load():
    t = pd.read_csv(INTERIM / "tenures.csv.gz", dtype=str, keep_default_na=False)
    for c in ("eff_start", "eff_end"):
        t[c] = pd.to_datetime(t[c].replace("", None), errors="coerce")
    for c in ("unknown", "in_master", "open_end"):
        t[c] = t[c] == "True"
    t["year_mfr"] = pd.to_numeric(t.year_mfr, errors="coerce")
    for c in ("serial_norm", "airframe_id"):
        t[c] = t[c].replace("", None)
    return t


if __name__ == "__main__":
    t = build_tenures(registry.load())
    t = t.merge(acftref_mfr(), on="mmc", how="left")
    t.to_csv(INTERIM / "tenures.csv.gz", index=False, date_format="%Y-%m-%d")
    print("tenures", len(t), "N-numbers", t.n_norm.nunique(), "unknown holders", int(t.unknown.sum()),
          "no usable interval", int(t.eff_start.isna().sum()))
