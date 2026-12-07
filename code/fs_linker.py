"""Round 4 W6: Fellegi-Sunter linker with EM (config_r4.json w6). Evaluated against check verdicts."""
import json
import numpy as np
import pandas as pd
from common import INTERIM, RESULTS, wilson

cfg = json.load(open("config_r4.json"))["w6_fellegi_sunter"]
L = pd.read_csv(INTERIM / "l0_links.csv.gz", dtype=str, keep_default_na=False)


def ed1(a, b):
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    s, t = (a, b) if len(a) < len(b) else (b, a)
    return any(t[:i] + t[i + 1:] == s for i in range(len(t)))


def lvl(ok, val):  # 1 agree, 0 disagree, -1 missing
    return np.where(~ok, -1, val.astype(int))


ss, ns = L.sdr_serial, L.ntsb_serial
have = (ss != "") & (ns != "")
X = pd.DataFrame({
    "serial_exact": lvl(have, (ss == ns).to_numpy()),
    "serial_ed1": lvl(have, np.array([ed1(a, b) for a, b in zip(ss, ns)])),
    "make_agree": lvl((L.make_sdr_ntsb_agree != "").to_numpy(), (L.make_sdr_ntsb_agree == "True").to_numpy()),
    "registry_same": lvl((L.outcome != "unresolved").to_numpy(), (L.outcome == "same").to_numpy()),
    "registry_different": lvl((L.outcome != "unresolved").to_numpy(), (L.outcome == "different").to_numpy()),
    "built_before_sdr": lvl(((L.acft_year != "") & (L.sdr_date != "")).to_numpy(),
                            (pd.to_numeric(L.acft_year, errors="coerce") <= pd.to_datetime(L.sdr_date).dt.year).to_numpy()),
})
F = X.to_numpy()
m = np.full(F.shape[1], 0.9); u = np.full(F.shape[1], 0.1); p = 0.5
for _ in range(200):
    lm = np.where(F == 1, np.log(m), np.where(F == 0, np.log(1 - m), 0)).sum(1) + np.log(p)
    lu = np.where(F == 1, np.log(u), np.where(F == 0, np.log(1 - u), 0)).sum(1) + np.log(1 - p)
    g = 1 / (1 + np.exp(lu - lm))
    obs = F >= 0
    m = np.clip(((F == 1) * g[:, None]).sum(0) / (obs * g[:, None]).sum(0), 1e-4, 1 - 1e-4)
    u = np.clip(((F == 1) * (1 - g)[:, None]).sum(0) / (obs * (1 - g)[:, None]).sum(0), 1e-4, 1 - 1e-4)
    p = g.mean()
L["fs_post"] = g
L["fs_match"] = g >= 0.5

# labels
lab = []
k3 = pd.read_csv(RESULTS / "handcheck/key_300.csv", dtype=str)
v3 = pd.read_csv(RESULTS / "handcheck/check_pass_a.csv", dtype=str)
lab.append(k3.merge(v3, on="packet_id")[["packet_id", "sdr_row", "ev_id", "Aircraft_Key", "verdict"]])
k4p, v4p = RESULTS / "round4/key_150.csv", RESULTS / "round4/check_r4.csv"
if v4p.exists():
    lab.append(pd.read_csv(k4p, dtype=str).merge(pd.read_csv(v4p, dtype=str), on="packet_id")[
        ["packet_id", "sdr_row", "ev_id", "Aircraft_Key", "verdict"]])
Y = pd.concat(lab).merge(L, on=["sdr_row", "ev_id", "Aircraft_Key"], how="left")
Y = Y[Y.verdict.isin(["Y", "N"])]
truth = (Y.verdict == "Y").to_numpy()


def score(pred):
    tp = int((pred & truth).sum()); fp = int((pred & ~truth).sum()); fn = int((~pred & truth).sum())
    pr = tp / (tp + fp) if tp + fp else float("nan"); rc = tp / (tp + fn)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": int((~pred & ~truth).sum()), "precision": pr, "recall": rc,
            "f1": 2 * pr * rc / (pr + rc) if pr + rc else 0.0}


assert list(X.columns) == cfg["fields"], "fields differ from config_r4.json"
out = {"m": dict(zip(X.columns, m.round(4))), "u": dict(zip(X.columns, u.round(4))), "p_match": float(p),
       "labelled_links": int(len(Y)), "packets": [d.packet_id.str[0].iloc[0] for d in lab],
       "fs_posterior_0.5": score(Y.fs_match.to_numpy()),
       "L1": score((Y.L1 == "True").to_numpy()), "L2": score((Y.L2 == "accepted").to_numpy()),
       "L0_all": score(np.ones(len(Y), dtype=bool)),
       "L0_registry_same": score((Y.outcome == "same").to_numpy()),
       "fs_share_of_L0_accepted": float(L.fs_match.mean()), "L2_share_of_L0": float((L.L2 == "accepted").mean()),
       "fs_share_of_L0_accepted_count": int(L.fs_match.sum()), "L0_links": int(len(L))}
best = max(((t, score(Y.fs_post.to_numpy() >= t)) for t in np.linspace(0.05, 0.95, 19)), key=lambda x: x[1]["f1"])
out["fs_best_threshold_optimistic"] = {"threshold": float(best[0]), **best[1]}
(RESULTS / "round4_fs.json").write_text(json.dumps(out, indent=1, default=float) + "\n")
print(json.dumps(out, indent=1, default=float))
