"""M3 matched case-control with negative-control window, negative-control case group, strata, MDOR.

Rules: config.json m3 and amendment_1 (m3_*). Writes results/m3_*.csv|json.
Months are converted to days as round(30.4375 * months).
"""
import json

import numpy as np
import pandas as pd
from scipy.stats import chi2, norm

import tenure
from common import INTERIM, RESULTS, load_config
from link import holders, load_ntsb, part_group


def days(months):
    return int(round(30.4375 * months))


def mh_or(a, c, m):
    """a: case exposed (0/1), c: exposed controls, m: number of controls, per matched set."""
    N = 1 + m
    num = (a * (m - c) / N).sum()
    den = ((1 - a) * c / N).sum()
    return num / den if den > 0 else np.inf


def mh_p(a, c, m):
    N = 1 + m
    M1 = a + c
    E = M1 / N
    V = M1 * (N - M1) * m / (N ** 2 * (N - 1))
    v = V.sum()
    if v <= 0:
        return 1.0
    return float(chi2.sf((a - E).sum() ** 2 / v, 1))


def boot_ci(a, c, m, reps, seed, ci=0.95):
    rng = np.random.default_rng(seed)
    n = len(a)
    out = np.empty(reps)
    for r in range(reps):
        i = rng.integers(0, n, n)
        out[r] = mh_or(a[i], c[i], m[i])
    out = out[np.isfinite(out)]
    lo, hi = np.quantile(out, [(1 - ci) / 2, 1 - (1 - ci) / 2])
    return float(lo), float(hi)


def mdor(p0, n1, n0, alpha=0.05, power=0.80):
    za = norm.ppf(1 - alpha / 2)
    lo, hi = 1.0, 1000.0
    for _ in range(200):
        orr = (lo + hi) / 2
        p1 = orr * p0 / (1 - p0 + orr * p0)
        se = np.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0)
        pw = norm.cdf(abs(p1 - p0) / se - za) if se > 0 else 0
        if pw < power:
            lo = orr
        else:
            hi = orr
    return hi


def build_case_set(pool, t):
    """pool: NTSB aircraft rows with ntsb_date. Returns cases with resolved airframe attributes."""
    h = holders(t, pool[["n_norm", "ntsb_date"]].rename(columns={"ntsb_date": "date"}))
    c = pool.merge(h.rename(columns={"date": "ntsb_date"}), on=["n_norm", "ntsb_date"], how="left")
    ok = (c.n_hold == 1) & (c.h_unknown != True) & (c.h_serial == c.ntsb_serial) & c.h_airframe.notna()  # noqa: E712
    return c, ok


def main():
    cfg = load_config()
    m3 = cfg["m3"]
    seed = cfg["seed"]
    k = m3["controls_per_case"]
    t = tenure.load()
    t = t[t.eff_start.notna() & t.airframe_id.notna() & ~t.unknown].copy()
    allntsb, pool = load_ntsb()
    pool["part_group"] = pool.far_part.map(part_group)
    fi = pd.read_csv(INTERIM / "ntsb_findings.csv.gz", dtype=str, keep_default_na=False)
    has_f = set(zip(fi.ev_id, fi.Aircraft_Key))
    has_01 = set(zip(fi[fi.category_no == "01"].ev_id, fi[fi.category_no == "01"].Aircraft_Key))
    key = list(zip(pool.ev_id, pool.Aircraft_Key))
    pool["group"] = np.where(pool.has_aircraft_finding, "case",
                             np.where([x in has_f and x not in has_01 for x in key], "neg_control_case", "other"))
    pool = pool[pool.group != "other"]
    c, ok = build_case_set(pool, t)
    counts = {g: {"eligible": int((c.group == g).sum()), "airframe_resolved": int(((c.group == g) & ok).sum())}
              for g in ("case", "neg_control_case")}
    c = c[ok].copy()

    # NTSB-linked airframes (any ev_type, all years), for control exclusion
    alln = allntsb.copy()
    alln["ntsb_date"] = pd.to_datetime(alln.ev_date, format=cfg["amendment_1"]["ntsb_ev_date_format"],
                                       errors="coerce")
    alln = alln[alln.n_norm.notna() & alln.ntsb_date.notna()]
    hh = holders(t, alln[["n_norm", "ntsb_date"]].rename(columns={"ntsb_date": "date"}))
    hh = hh[(hh.n_hold == 1) & hh.h_airframe.notna()]
    ntsb_af = hh.groupby("h_airframe").date.apply(lambda s: np.sort(s.to_numpy())).to_dict()

    # candidate controls grouped by (mmc, cert)
    t["cert1"] = t.cert_class.fillna("").str[:1]
    groups = {g: d for g, d in t[t.year_mfr.notna()].groupby(["mmc", "cert1"])}
    rng = np.random.default_rng(seed)
    win = days(12)
    sets = []
    nomatch = {"case": 0, "neg_control_case": 0}
    c = c.sort_values(["group", "ev_id", "Aircraft_Key"]).reset_index(drop=True)
    for r in c.itertuples():
        d = groups.get((r.h_mmc, str(r.h_cert or "")[:1]))
        if d is None or pd.isna(r.h_year):
            nomatch[r.group] += 1
            continue
        idx = np.datetime64(r.ntsb_date, "ns")
        s = d.eff_start.to_numpy(dtype="datetime64[ns]")
        e = d.eff_end.to_numpy(dtype="datetime64[ns]")
        cov = (s <= idx) & (d.open_end.to_numpy() | (~np.isnat(e) & (idx < e)))
        cov &= np.abs(d.year_mfr.to_numpy() - r.h_year) <= 5
        cov &= d.airframe_id.to_numpy() != r.h_airframe
        cand = pd.unique(d.airframe_id.to_numpy()[cov])
        lo, hi = idx - np.timedelta64(win, "D"), idx + np.timedelta64(win, "D")
        cand = [a for a in cand if not (a in ntsb_af and ((ntsb_af[a] >= lo) & (ntsb_af[a] <= hi)).any())]
        if not cand:
            nomatch[r.group] += 1
            continue
        cand = sorted(cand)
        pick = rng.choice(len(cand), size=min(k, len(cand)), replace=False)
        sets.append({"set_id": len(sets), "group": r.group, "ev_id": r.ev_id, "Aircraft_Key": r.Aircraft_Key,
                     "index_date": r.ntsb_date, "part_group": r.part_group, "case_airframe": r.h_airframe,
                     "controls": [cand[i] for i in sorted(pick)]})
    S = pd.DataFrame(sets)

    # exposure
    A = pd.read_csv(INTERIM / "sdr_assigned.csv.gz", dtype=str, keep_default_na=False)
    A["sdr_date"] = pd.to_datetime(A.sdr_date)
    A["sub_date"] = pd.to_datetime(A.sub_date.replace("", None), errors="coerce")
    A["assign_L2"] = A.assign_L2 == "True"
    opc = A.OperatorDesignator[A.OperatorDesignator != ""].value_counts()
    top_ops = set(opc.index[: max(1, int(np.ceil(0.01 * len(opc))))])

    def index_by_airframe(df):
        return {a: (g.sdr_date.to_numpy(dtype="datetime64[ns]"), g.sub_date.to_numpy(dtype="datetime64[ns]"))
                for a, g in df.groupby("h_airframe")}

    sources = {"L2": index_by_airframe(A[A.assign_L2]), "L1": index_by_airframe(A),
               "L2_drop_top1pct_operators": index_by_airframe(A[A.assign_L2 & ~A.OperatorDesignator.isin(top_ops)]),
               "L2_typeA": index_by_airframe(A[A.assign_L2 & (A.SDRType == "A")]),
               "L2_typeG": index_by_airframe(A[A.assign_L2 & (A.SDRType == "G")])}

    def exposed(src, af, idx, start_d, end_d, by_sub=False):
        x = src.get(af)
        if x is None:
            return 0
        dd, sd = x
        lo, hi = idx - np.timedelta64(start_d, "D"), idx - np.timedelta64(end_d, "D")
        m = (dd >= lo) & (dd < hi)
        if by_sub:
            m &= ~np.isnat(sd) & (sd < idx)
        return int(m.any())

    def run(Ssub, src, start_d, end_d, by_sub=False, seed_off=0):
        a = np.array([exposed(src, s.case_airframe, np.datetime64(s.index_date, "ns"), start_d, end_d, by_sub)
                      for s in Ssub.itertuples()])
        c_ = np.array([sum(exposed(src, x, np.datetime64(s.index_date, "ns"), start_d, end_d, by_sub)
                           for x in s.controls) for s in Ssub.itertuples()])
        m_ = np.array([len(s.controls) for s in Ssub.itertuples()])
        orr = mh_or(a, c_, m_)
        lo, hi = boot_ci(a, c_, m_, m3["bootstrap_reps"], seed + seed_off)
        p0 = c_.sum() / m_.sum()
        return {"sets": int(len(a)), "controls": int(m_.sum()), "case_exposed": int(a.sum()),
                "case_exposure_share": float(a.mean()), "controls_exposed": int(c_.sum()),
                "control_exposure_share": float(p0), "or_mh": float(orr), "ci_lo": lo, "ci_hi": hi,
                "p_mh": mh_p(a, c_, m_), "mdor_80": float(mdor(p0, len(a), m_.sum())) if 0 < p0 < 1 else None}

    rows = []
    cases = S[S.group == "case"]
    negc = S[S.group == "neg_control_case"]
    W12, NC = (days(12), 0), (days(48), days(36))
    specs = [
        ("primary", cases, "L2", W12, False),
        ("neg_control_window", cases, "L2", NC, False),
        ("neg_control_case_group", negc, "L2", W12, False),
        ("neg_control_case_group_nc_window", negc, "L2", NC, False),
        ("sens_submission_date", cases, "L2", W12, True),
        ("sens_L1_exposure", cases, "L1", W12, False),
        ("sens_drop_top1pct_operators", cases, "L2_drop_top1pct_operators", W12, False),
        ("secondary_24m", cases, "L2", (days(24), 0), False),
        ("secondary_36m", cases, "L2", (days(36), 0), False),
        ("exposure_typeA_only", cases, "L2_typeA", W12, False),
        ("exposure_typeG_only", cases, "L2_typeG", W12, False),
    ]
    for pg in ("commercial", "part91", "other"):
        specs.append((f"stratum_{pg}", cases[cases.part_group == pg], "L2", W12, False))
        specs.append((f"stratum_{pg}_nc_window", cases[cases.part_group == pg], "L2", NC, False))
    for i, (name, ss, src, (sd, ed), bysub) in enumerate(specs):
        if len(ss) == 0:
            continue
        rows.append({"analysis": name, "exposure_source": src, "window_days_before": f"[{sd},{ed})",
                     **run(ss, sources[src], sd, ed, bysub, seed_off=i)})
    R = pd.DataFrame(rows)
    # Holm over the two secondary windows
    sec = R.analysis.isin(["secondary_24m", "secondary_36m"])
    ps = R.loc[sec, "p_mh"].sort_values()
    holm = {}
    for j, (ix, p) in enumerate(ps.items()):
        holm[ix] = min(1.0, max([p * (len(ps) - jj) for jj, (_, pp) in enumerate(list(ps.items())[: j + 1])]))
    R["p_holm_secondary"] = pd.Series(holm)
    R.to_csv(RESULTS / "m3_results.csv", index=False, float_format="%.5f")

    # post-accident reports (within 30 days, counted separately, C7)
    src = sources["L2"]
    post = 0
    for s in cases.itertuples():
        x = src.get(s.case_airframe)
        if x is not None:
            idx = np.datetime64(s.index_date, "ns")
            post += int(((x[0] >= idx) & (x[0] < idx + np.timedelta64(30, "D"))).any())
    p = R.set_index("analysis")
    prim, ncw = p.loc["primary"], p.loc["neg_control_window"]
    ex = lambda r: not (r.ci_lo <= 1 <= r.ci_hi)  # noqa: E731
    if not ex(prim):
        reading = "null"
    elif ex(ncw) and np.sign(np.log(prim.or_mh)) == np.sign(np.log(ncw.or_mh)):
        reading = "likely_confounded"
    elif not ex(ncw):
        reading = "association_supported"
    else:
        reading = "unclassified (negative-control window excludes 1 in the opposite direction)"
    summ = {"case_counts": counts, "no_control_found": nomatch, "matched_sets": {g: int((S.group == g).sum())
                                                                                  for g in ("case", "neg_control_case")},
            "top1pct_operator_designators_dropped": len(top_ops),
            "cases_with_l2_sdr_within_30d_after": post, "frozen_reading": reading}
    (RESULTS / "m3_summary.json").write_text(json.dumps(summ, indent=2) + "\n")
    S.assign(controls=S.controls.map(lambda x: ";".join(x))).to_csv(INTERIM / "m3_matched_sets.csv.gz", index=False)
    print(json.dumps(summ, indent=1))
    print(R[["analysis", "sets", "case_exposure_share", "control_exposure_share", "or_mh", "ci_lo", "ci_hi",
             "p_mh", "mdor_80"]].to_string())


if __name__ == "__main__":
    main()
