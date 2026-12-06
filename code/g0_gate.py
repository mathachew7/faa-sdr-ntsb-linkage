"""Day-1 data gate G0. Writes results/g0_*.csv and results/g0_gate.json."""
import json

import pandas as pd

from common import INTERIM, RAW, RESULTS, load_config, norm_nnumber, norm_serial

AIRCRAFT_SUBCATS = {"02", "03", "04", "05", "07"}


def ntsb_cases():
    ev = pd.read_csv(INTERIM / "ntsb_events.csv.gz", dtype=str, keep_default_na=False)
    ac = pd.read_csv(INTERIM / "ntsb_aircraft.csv.gz", dtype=str, keep_default_na=False)
    fi = pd.read_csv(INTERIM / "ntsb_findings.csv.gz", dtype=str, keep_default_na=False)
    ev["ev_year"] = pd.to_numeric(ev["ev_year"], errors="coerce")
    df = ac.merge(ev[["ev_id", "ev_type", "ev_year", "ev_date", "ev_country"]], on="ev_id", how="left")
    df["n_norm"] = df["regis_no"].map(norm_nnumber)
    df["serial_norm"] = df["acft_serial_no"].map(norm_serial)
    df["has_aircraft_finding"] = df.set_index(["ev_id", "Aircraft_Key"]).index.isin(
        fi[(fi.category_no == "01") & fi.subcategory_no.isin(AIRCRAFT_SUBCATS)]
        .set_index(["ev_id", "Aircraft_Key"]).index)
    return df


def main():
    cfg = load_config()["g0"]
    sdr = pd.read_csv(INTERIM / "sdr.csv.gz", dtype=str, keep_default_na=False)
    sdr["dd"] = pd.to_datetime(sdr["DifficultyDate"], format="%m/%d/%Y", errors="coerce")
    sdr["year"] = sdr["dd"].dt.year
    sdr["n_ok"] = sdr["RegistryNNumber"].map(norm_nnumber).notna()
    sdr["s_ok"] = sdr["AircraftSerialNumber"].map(norm_serial).notna()
    sdr["either"] = sdr.n_ok | sdr.s_ok
    s = sdr[sdr.year.between(2008, 2026)]
    comp = (s.groupby(["year", "SDRType"]).agg(rows=("either", "size"), n_ok=("n_ok", "mean"),
                                               serial_ok=("s_ok", "mean"), either_ok=("either", "mean"))
            .reset_index())
    comp.to_csv(RESULTS / "g0_sdr_completeness.csv", index=False, float_format="%.4f")

    df = ntsb_cases()
    pool = df[(df.ev_type == "ACC") & (df.ev_year >= 2008)]
    us = pool[pool.n_norm.notna()]
    cases = us[us.has_aircraft_finding]
    ntsb_fields = pd.DataFrame([
        {"population": "accident aircraft 2008+", "rows": len(pool),
         "regis_no_valid_us": pool.n_norm.notna().mean(), "serial_filled": pool.serial_norm.notna().mean()},
        {"population": "US accident aircraft 2008+ with aircraft finding", "rows": len(cases),
         "regis_no_valid_us": 1.0, "serial_filled": cases.serial_norm.notna().mean()},
    ])
    ntsb_fields.to_csv(RESULTS / "g0_ntsb_fields.csv", index=False, float_format="%.4f")

    reg_files = sorted(p.name for p in (RAW / "registry").glob("*") if p.is_file())
    registry_ok = "ReleasableAircraft.zip" in reg_files
    share = float(s.either.mean())
    checks = {
        "sdr_downloaded": len(list((RAW / "sdr").glob("SDR-*.csv"))) == 23,
        "ntsb_downloaded": (RAW / "ntsb" / "avall.zip").exists(),
        "registry_downloaded": registry_ok,
        "sdr_share_nnumber_or_serial_2008on": share,
        "sdr_share_pass": share >= cfg["min_share_sdr_with_nnumber_or_serial"],
        "sdr_rows_2008on": int(len(s)),
        "us_accident_aircraft_2008on_with_aircraft_finding": int(len(cases)),
        "cases_pass": len(cases) >= cfg["min_us_accident_aircraft_2008on_with_aircraft_finding"],
        "ntsb_serial_field": "aircraft.acft_serial_no (varchar 20, eADMSPUB_DataDictionary)",
        "ntsb_serial_fill_cases": float(cases.serial_norm.notna().mean()),
    }
    data_ok = checks["sdr_downloaded"] and checks["ntsb_downloaded"]
    if not (data_ok and checks["sdr_share_pass"] and checks["cases_pass"]):
        verdict = "FAIL"
    elif not registry_ok:
        verdict = "BLOCKED: registry file missing (registry.faa.gov refuses automated download)"
    else:
        verdict = "PASS"
    checks["verdict"] = verdict
    (RESULTS / "g0_gate.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
