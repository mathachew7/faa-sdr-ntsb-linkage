"""L0/L1/L2 linkage on real data, M1, cheap-rule ladder, chance null, serial sensitivity, M5, hand-check packet.

Rules: config.json amendment_1. Writes results/m1_*.csv|json, ladder.csv, chance_null.json, m5_*.csv,
results/handcheck/ and data/interim/l0_links.csv.gz, sdr_assigned.csv.gz.
"""
import json
import re

import numpy as np
import pandas as pd
from rapidfuzz.distance import Levenshtein

import tenure
from common import INTERIM, RESULTS, load_config, norm_make, norm_nnumber, norm_serial
from g0_gate import AIRCRAFT_SUBCATS  # noqa: F401  (case definition shared with G0)
from g0_gate import ntsb_cases


def tokens(x):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return []
    return [t for t in re.split(r"[^0-9A-Z]+", str(x).upper()) if len(t) >= 3]


def make_agree(a, b):
    """Any token (len >= 3) of one string is a prefix of a token of the other."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return False
    return any(y.startswith(x) or x.startswith(y) for x in ta for y in tb)


def holders(t, keys):
    """keys: DataFrame with n_norm, date. Returns keys plus n_hold, h_serial, h_unknown, h_airframe, h_mfr,
    h_mmc, h_year, h_cert, h_model (holder fields only when n_hold == 1)."""
    k = keys.drop_duplicates().reset_index(drop=True)
    tv = t[t.eff_start.notna()]
    m = k.merge(tv, on="n_norm", how="inner")
    inside = (m.eff_start <= m.date) & (m.open_end | (m.date < m.eff_end))
    m = m[inside]
    cnt = m.groupby(["n_norm", "date"]).size().rename("n_hold")
    one = m.drop_duplicates(["n_norm", "date"], keep=False).set_index(["n_norm", "date"])
    one = one[["serial_norm", "unknown", "airframe_id", "mfr_full", "mmc", "year_mfr", "cert_class", "model"]]
    one.columns = ["h_serial", "h_unknown", "h_airframe", "h_mfr", "h_mmc", "h_year", "h_cert", "h_model"]
    out = k.join(cnt, on=["n_norm", "date"]).join(one, on=["n_norm", "date"])
    out["n_hold"] = out.n_hold.fillna(0).astype(int)
    return out


def resolved_serial(h):
    """Holder serial when exactly one known holder, else None."""
    ok = (h.n_hold == 1) & (h.h_unknown != True)  # noqa: E712
    return h.h_serial.where(ok, None)


def load_sdr():
    s = pd.read_csv(INTERIM / "sdr.csv.gz", dtype=str, keep_default_na=False)
    s["sdr_row"] = np.arange(len(s))
    s["n_norm"] = s.RegistryNNumber.map(norm_nnumber)
    s["sdr_date"] = pd.to_datetime(s.DifficultyDate, format="%m/%d/%Y", errors="coerce")
    s["sub_date"] = pd.to_datetime(s.SubmissionDate.str[:10], format="%Y-%m-%d", errors="coerce")
    s["sdr_serial"] = s.AircraftSerialNumber.map(norm_serial)
    s = s[s.n_norm.notna() & s.sdr_date.notna()]
    return s[["sdr_row", "n_norm", "sdr_date", "sub_date", "sdr_serial", "AircraftMake", "AircraftModel",
              "AircraftTotalTime", "OperatorDesignator", "SDRType", "JASCCode", "OperatorControlNumber"]]


def load_ntsb():
    df = ntsb_cases()
    ev = pd.read_csv(INTERIM / "ntsb_events.csv.gz", dtype=str, keep_default_na=False, usecols=["ev_id", "ntsb_no"])
    df = df.merge(ev, on="ev_id", how="left")
    df["ntsb_date"] = pd.to_datetime(df.ev_date, format=load_config()["amendment_1"]["ntsb_ev_date_format"],
                                     errors="coerce")
    pool = df[(df.ev_type == "ACC") & (df.ev_year >= 2008) & df.n_norm.notna() & df.ntsb_date.notna()].copy()
    pool = pool.rename(columns={"serial_norm": "ntsb_serial"})
    return df, pool


def part_group(p):
    p = str(p)
    if p in ("121", "125", "129", "135"):
        return "commercial"
    if p == "091":
        return "part91"
    return "other"


def gap_bin(days, edges):
    y = np.abs(days) / 365.25
    lab = [f"{a}-{b}y" for a, b in zip(edges[:-1], edges[1:])]
    return pd.cut(y, bins=edges, right=False, labels=lab).astype(str)


def m1_counts(df, col="outcome"):
    vc = df[col].value_counts()
    same, diff, unr = int(vc.get("same", 0)), int(vc.get("different", 0)), int(vc.get("unresolved", 0))
    tot = same + diff
    return {"links": int(len(df)), "same": same, "different": diff, "unresolved": unr,
            "m1": diff / tot if tot else None,
            "m1_best": diff / (tot + unr) if tot + unr else None,
            "m1_worst": (diff + unr) / (tot + unr) if tot + unr else None}


def wilson_tuple(k, n):
    from common import wilson
    lo, hi = wilson(k, n)
    return lo, hi


def main():
    cfg = load_config()
    a1 = cfg["amendment_1"]
    seed = cfg["seed"]
    t = tenure.load()
    sdr = load_sdr()
    allntsb, ntsb = load_ntsb()
    ntsb["part_group"] = ntsb.far_part.map(part_group)

    # ---- L0 links
    L = sdr.merge(ntsb[["ev_id", "Aircraft_Key", "ntsb_no", "n_norm", "ntsb_date", "ntsb_serial", "acft_make",
                        "acft_model", "acft_year", "afm_hrs", "oper_name", "far_part", "part_group",
                        "has_aircraft_finding"]], on="n_norm")
    hs = holders(t, L[["n_norm", "sdr_date"]].rename(columns={"sdr_date": "date"}))
    hn = holders(t, L[["n_norm", "ntsb_date"]].rename(columns={"ntsb_date": "date"}))
    L = L.merge(hs.add_prefix("s_").rename(columns={"s_n_norm": "n_norm", "s_date": "sdr_date"}),
                on=["n_norm", "sdr_date"], how="left")
    L = L.merge(hn.add_prefix("a_").rename(columns={"a_n_norm": "n_norm", "a_date": "ntsb_date"}),
                on=["n_norm", "ntsb_date"], how="left")
    ss = L.s_h_serial.where((L.s_n_hold == 1) & (L.s_h_unknown != True), None)  # noqa: E712
    sa = L.a_h_serial.where((L.a_n_hold == 1) & (L.a_h_unknown != True), None)  # noqa: E712
    L["outcome"] = np.where(ss.isna() | sa.isna(), "unresolved", np.where(ss == sa, "same", "different"))
    # serial sensitivity: holders within edit distance 1 count as same
    ed1 = [isinstance(x, str) and isinstance(y, str) and Levenshtein.distance(x, y) <= 1 for x, y in zip(ss, sa)]
    L["outcome_ed1"] = np.where((L.outcome == "different") & np.array(ed1), "same", L.outcome)
    L["pre"] = L.sdr_date < L.ntsb_date
    L["gap_bin"] = gap_bin((L.ntsb_date - L.sdr_date).dt.days.to_numpy(), a1["year_gap_bins_years"])
    L["decade"] = np.where(L.ntsb_date.dt.year < 2010, "2008-2009",
                           np.where(L.ntsb_date.dt.year < 2020, "2010-2019", "2020-2026"))
    # L1 / L2
    L["L1"] = L.outcome == "same"
    sdr_make_ok = np.array([make_agree(a, b) for a, b in zip(L.AircraftMake, L.s_h_mfr)])
    ntsb_make_ok = np.array([make_agree(a, b) for a, b in zip(L.acft_make, L.s_h_mfr)])
    serial3 = L.sdr_serial.notna() & L.ntsb_serial.notna() & (L.sdr_serial == ss) & (L.ntsb_serial == ss)
    l2_unres = L.L1 & L.sdr_serial.isna()
    L["L2"] = np.where(~L.L1, "rejected_L1", np.where(l2_unres, "unresolved",
                       np.where(serial3 & sdr_make_ok & ntsb_make_ok, "accepted", "rejected")))
    L["make_sdr_ntsb_agree"] = [make_agree(a, b) for a, b in zip(L.AircraftMake, L.acft_make)]
    L["serial_evaluable"] = L.sdr_serial.notna() & L.ntsb_serial.notna()
    L["serial_disagree"] = L.serial_evaluable & (L.sdr_serial != L.ntsb_serial)
    L.to_csv(INTERIM / "l0_links.csv.gz", index=False, date_format="%Y-%m-%d")

    # ---- M1
    res = {"l0_links": int(len(L)), "accident_aircraft_pool": int(len(ntsb)),
           "accident_aircraft_with_l0": int(L[["ev_id", "Aircraft_Key"]].drop_duplicates().shape[0])}
    res["all"] = m1_counts(L)
    res["pre_accident"] = m1_counts(L[L.pre])
    res["post_accident"] = m1_counts(L[~L.pre])
    res["all_ed1"] = m1_counts(L, "outcome_ed1")
    res["pre_accident_ed1"] = m1_counts(L[L.pre], "outcome_ed1")
    from linkers import band
    res["band_all"] = band(res["all"]["m1"], cfg["m1"]["bands"])
    res["band_pre_accident"] = band(res["pre_accident"]["m1"], cfg["m1"]["bands"])
    ac = L.groupby(["ev_id", "Aircraft_Key"]).outcome.agg(
        resolved=lambda s: (s != "unresolved").any(), wrong=lambda s: (s == "different").any())
    acr = ac[ac.resolved]
    res["aircraft_level"] = {"aircraft_with_resolved_l0": int(len(acr)), "with_wrong_link": int(acr.wrong.sum()),
                             "share": float(acr.wrong.mean()) if len(acr) else None}
    acp = L[L.pre].groupby(["ev_id", "Aircraft_Key"]).outcome.agg(
        resolved=lambda s: (s != "unresolved").any(), wrong=lambda s: (s == "different").any())
    acp = acp[acp.resolved]
    res["aircraft_level_pre"] = {"aircraft_with_resolved_l0": int(len(acp)), "with_wrong_link": int(acp.wrong.sum()),
                                 "share": float(acp.wrong.mean()) if len(acp) else None}
    # Wilson intervals on M1 (links are clustered by aircraft; interval is descriptive only)
    for k in ("all", "pre_accident"):
        d = res[k]
        lo, hi = wilson_tuple(d["different"], d["same"] + d["different"])
        d["m1_wilson_lo"], d["m1_wilson_hi"] = lo, hi
    lo, hi = wilson_tuple(res["aircraft_level"]["with_wrong_link"], res["aircraft_level"]["aircraft_with_resolved_l0"])
    res["aircraft_level"]["wilson_lo"], res["aircraft_level"]["wilson_hi"] = lo, hi
    (RESULTS / "m1_summary.json").write_text(json.dumps(res, indent=2) + "\n")

    rows = []
    for by in ("gap_bin", "SDRType", "decade", "part_group"):
        for sub, name in ((L, "all"), (L[L.pre], "pre_accident")):
            for v, g in sub.groupby(by):
                rows.append({"by": by, "value": v, "subset": name, **m1_counts(g)})
    pd.DataFrame(rows).to_csv(RESULTS / "m1_strata.csv", index=False, float_format="%.5f")

    # ---- cheap-rule ladder (pre-accident links), truth proxy = SDR vs NTSB serial disagreement
    P = L[L.pre]
    rungs = {"L0": P.index == P.index, "L0+make": P.make_sdr_ntsb_agree.to_numpy(),
             "L1": P.L1.to_numpy(), "L2": (P.L2 == "accepted").to_numpy()}
    lad = []
    for name, keep in rungs.items():
        k = P[keep]
        ev = k[k.serial_evaluable]
        lad.append({"rung": name, "links_kept": int(len(k)), "share_of_L0_kept": len(k) / len(P),
                    "serial_evaluable": int(len(ev)), "proxy_wrong": int(ev.serial_disagree.sum()),
                    "proxy_wrong_rate": float(ev.serial_disagree.mean()) if len(ev) else None,
                    "registry_different": int((k.outcome == "different").sum()),
                    "registry_unresolved": int((k.outcome == "unresolved").sum())})
    pd.DataFrame(lad).to_csv(RESULTS / "ladder.csv", index=False, float_format="%.5f")
    l2c = P.L2.value_counts().to_dict()
    (RESULTS / "l2_counts_pre.json").write_text(json.dumps({k: int(v) for k, v in l2c.items()}, indent=2) + "\n")

    # ---- chance-agreement null for serials
    rng = np.random.default_rng(seed)
    sd = sdr[sdr.sdr_serial.notna()].assign(mk=lambda d: d.AircraftMake.map(norm_make))
    nt = ntsb[ntsb.ntsb_serial.notna()].assign(mk=lambda d: d.acft_make.map(norm_make))
    common_mk = sorted(set(sd.mk.dropna()) & set(nt.mk.dropna()))
    sd = sd[sd.mk.isin(common_mk)]
    w = nt[nt.mk.isin(common_mk)]
    n_pairs = 100000
    pick = sd.iloc[rng.integers(0, len(sd), n_pairs)]
    grp = {m: g.ntsb_serial.to_numpy() for m, g in w.groupby("mk")}
    other = np.array([grp[m][rng.integers(0, len(grp[m]))] for m in pick.mk])
    agree = float((pick.sdr_serial.to_numpy() == other).mean())
    ev = L[L.pre & L.serial_evaluable]
    null = {"pairs": n_pairs, "same_make_random_serial_agreement": agree,
            "l0_pre_serial_agreement": float((~ev.serial_disagree).mean()),
            "l1_pre_serial_agreement": float((~ev[ev.L1].serial_disagree).mean()),
            "l0_pre_ed1_agreement": float(np.mean([Levenshtein.distance(a, b) <= 1
                                                   for a, b in zip(ev.sdr_serial, ev.ntsb_serial)]))}
    (RESULTS / "chance_null.json").write_text(json.dumps(null, indent=2) + "\n")

    # ---- SDR -> airframe assignment (used by M5 and M3)
    hsd = holders(t, sdr[["n_norm", "sdr_date"]].rename(columns={"sdr_date": "date"}))
    A = sdr.merge(hsd.rename(columns={"date": "sdr_date"}), on=["n_norm", "sdr_date"], how="left")
    hser = A.h_serial.where((A.n_hold == 1) & (A.h_unknown != True), None)  # noqa: E712
    A["assign_L1"] = hser.notna()
    A["assign_L2"] = A.assign_L1 & A.sdr_serial.notna() & (A.sdr_serial == hser) & np.array(
        [make_agree(a, b) for a, b in zip(A.AircraftMake, A.h_mfr)])
    A = A[A.assign_L1][["sdr_row", "h_airframe", "sdr_date", "sub_date", "SDRType", "JASCCode",
                        "OperatorDesignator", "assign_L2"]]
    A.to_csv(INTERIM / "sdr_assigned.csv.gz", index=False, date_format="%Y-%m-%d")
    (RESULTS / "sdr_assignment.json").write_text(json.dumps({
        "sdr_rows_with_valid_n_and_date": int(len(sdr)), "assigned_L1": int(len(A)),
        "assigned_L2": int(A.assign_L2.sum())}, indent=2) + "\n")

    # ---- M5 coverage: accident aircraft with any prior SDR (L1 and L2 links), by part group and SDR type
    rows = []
    for link_rule, mask in (("L1", P.L1), ("L2", P.L2 == "accepted")):
        k = P[mask]
        for pop, pp in (("all_accident_aircraft", ntsb), ("aircraft_finding", ntsb[ntsb.has_aircraft_finding])):
            keyset = pp[["ev_id", "Aircraft_Key", "part_group"]]
            for grp_name, g in [("all", keyset)] + list(keyset.groupby("part_group")):
                for st in ("any", "A", "G"):
                    kk = k if st == "any" else k[k.SDRType == st]
                    got = set(zip(kk.ev_id, kk.Aircraft_Key))
                    got12 = set(zip(kk[(kk.ntsb_date - kk.sdr_date).dt.days <= 365].ev_id,
                                    kk[(kk.ntsb_date - kk.sdr_date).dt.days <= 365].Aircraft_Key))
                    keys = list(zip(g.ev_id, g.Aircraft_Key))
                    n = len(keys)
                    c = sum(x in got for x in keys)
                    c12 = sum(x in got12 for x in keys)
                    rows.append({"link_rule": link_rule, "population": pop, "part_group": grp_name, "sdr_type": st,
                                 "aircraft": n, "with_prior_sdr": c, "share": c / n if n else None,
                                 "with_prior_sdr_12m": c12, "share_12m": c12 / n if n else None})
    pd.DataFrame(rows).to_csv(RESULTS / "m5_coverage.csv", index=False, float_format="%.5f")

    # ---- hand-check packet (blind)
    hc = a1["hand_check"]  # noqa: F841 (rule text)
    acc = P[P.L2 == "accepted"]
    rej = P[P.L2.isin(["rejected", "rejected_L1", "unresolved"])]
    s200 = acc.sample(n=min(200, len(acc)), random_state=seed).assign(stratum="L2_accepted")
    s100 = rej.sample(n=min(100, len(rej)), random_state=seed + 1).assign(stratum="L2_rejected_or_unresolved")
    S = pd.concat([s200, s100]).sample(frac=1, random_state=seed + 2).reset_index(drop=True)
    S["packet_id"] = [f"H{i:03d}" for i in range(1, len(S) + 1)]
    pkt = S[["packet_id", "n_norm", "sdr_date", "OperatorControlNumber", "OperatorDesignator", "SDRType",
             "AircraftMake", "AircraftModel", "AircraftTotalTime", "ntsb_no", "ntsb_date", "acft_make",
             "acft_model", "acft_year", "afm_hrs", "oper_name", "far_part"]].copy()
    pkt["verdict_same_airframe_Y_N_U"] = ""
    pkt["evidence_note"] = ""
    hdir = RESULTS / "handcheck"
    hdir.mkdir(exist_ok=True)
    pkt.to_csv(hdir / "packet_300.csv", index=False, date_format="%Y-%m-%d")
    S[["packet_id", "stratum", "L2", "outcome", "sdr_row", "ev_id", "Aircraft_Key"]].to_csv(
        hdir / "key_300.csv", index=False)
    re50 = S.sample(n=50, random_state=seed + 3).packet_id.sort_values()
    re50.to_frame().assign(verdict_same_airframe_Y_N_U="", evidence_note="").to_csv(
        hdir / "rejudge_50_ids.csv", index=False)
    print(json.dumps({k: res[k] for k in ("l0_links", "all", "pre_accident", "aircraft_level", "band_all")},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
