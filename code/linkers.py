"""Linkers L0, L1, L2 and the three-class outcome.

The registry interval table has one row per (airframe, N-number assignment):
  airframe_id, n_norm, serial_norm, make_norm, start, end   (end NaT = still assigned)
Its construction from MASTER/DEREG waits for the registry file and for the field names in
ardata.pdf (condition C2); see load_registry_intervals.
"""
import pandas as pd

from common import RAW


def load_registry_intervals():
    zp = RAW / "registry" / "ReleasableAircraft.zip"
    if not zp.exists():
        raise FileNotFoundError(
            "data/raw/registry/ReleasableAircraft.zip missing; download it in a browser from "
            "https://www.faa.gov/licenses_certificates/aircraft_certification/aircraft_registry/"
            "releasable_aircraft_download (registry.faa.gov returns 403 to scripts)")
    raise NotImplementedError("Field names must first be read from ardata.pdf (condition C2).")


def holders(intervals, n_norm, date):
    """Airframe ids holding n_norm on date (start <= date and (end is NaT or date < end))."""
    r = intervals[intervals.n_norm == n_norm]
    m = (r.start <= date) & (r.end.isna() | (date < r.end))
    return sorted(r.loc[m, "airframe_id"].unique())


def l0_pairs(sdr, ntsb):
    """All (SDR row, NTSB aircraft row) pairs with equal normalized N-number."""
    a = sdr[sdr.n_norm.notna()]
    b = ntsb[ntsb.n_norm.notna()]
    return a.merge(b, on="n_norm", suffixes=("_sdr", "_ntsb"))


def classify(intervals, n_norm, sdr_date, ntsb_date):
    """Three-class outcome of one L0 link from registry intervals: same, different, unresolved."""
    hs = holders(intervals, n_norm, sdr_date)
    hn = holders(intervals, n_norm, ntsb_date)
    if len(hs) != 1 or len(hn) != 1:
        return "unresolved", None
    return ("same" if hs[0] == hn[0] else "different"), hs[0]


def l1_accept(intervals, n_norm, sdr_date, ntsb_date):
    outcome, _ = classify(intervals, n_norm, sdr_date, ntsb_date)
    return outcome == "same"


def l2_accept(intervals, n_norm, sdr_date, ntsb_date, sdr_serial, sdr_make, ntsb_serial, ntsb_make,
              use_ntsb_serial=True):
    outcome, af = classify(intervals, n_norm, sdr_date, ntsb_date)
    if outcome != "same":
        return False
    reg = intervals[intervals.airframe_id == af].iloc[0]
    if sdr_serial is None or sdr_serial != reg.serial_norm or sdr_make != reg.make_norm:
        return False
    if use_ntsb_serial and (ntsb_serial is None or ntsb_serial != reg.serial_norm
                            or ntsb_make != reg.make_norm):
        return False
    return True


def m1_rate(outcomes):
    """M1 = different / (same + different), plus best and worst case with unresolved."""
    s = pd.Series(outcomes).value_counts()
    same, diff, unr = int(s.get("same", 0)), int(s.get("different", 0)), int(s.get("unresolved", 0))
    tot = same + diff
    return {
        "same": same, "different": diff, "unresolved": unr,
        "m1": diff / tot if tot else float("nan"),
        "m1_best": diff / (tot + unr) if tot + unr else float("nan"),
        "m1_worst": (diff + unr) / (tot + unr) if tot + unr else float("nan"),
    }


def band(m1, bands):
    if m1 < bands["negligible_below"]:
        return "negligible"
    if m1 < bands["small_below"]:
        return "small"
    return "material"
