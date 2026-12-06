import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import load_config, norm_make, norm_nnumber, norm_serial, wilson  # noqa: E402
from linkers import band, classify, l0_pairs, l1_accept, l2_accept, m1_rate  # noqa: E402

T = pd.Timestamp


def test_nnumber():
    assert norm_nnumber("N123AB") == "123AB"
    assert norm_nnumber(" n-12 3 ") == "123"
    assert norm_nnumber("123AB") == "123AB"
    assert norm_nnumber("N0123") is None      # cannot start with 0
    assert norm_nnumber("N12IO") is None      # I and O not allowed
    assert norm_nnumber("N123456") is None    # too long
    assert norm_nnumber("") is None and norm_nnumber(None) is None


def test_serial_and_make():
    assert norm_serial("00-1234 a") == "1234A"
    assert norm_serial("UNKNOWN") is None and norm_serial("000") is None
    assert norm_make("Cessna Aircraft Co.") == "CESSNA"
    assert norm_make("  ") is None


def test_wilson_threshold():
    cfg = load_config()["m2"]
    lo197, _ = wilson(197, 200)
    lo196, _ = wilson(196, 200)
    assert lo197 >= 0.95 > lo196          # 197 passes, 196 fails
    assert cfg["pass_min_correct"] == 197


@pytest.fixture
def intervals():
    # N-number 100 used by airframe A until 2015-01-01, then by B; 200 has two overlapping holders.
    return pd.DataFrame([
        dict(airframe_id="A", n_norm="100", serial_norm="111", make_norm="CESSNA", start=T("2000-01-01"), end=T("2015-01-01")),
        dict(airframe_id="B", n_norm="100", serial_norm="222", make_norm="PIPER", start=T("2015-06-01"), end=pd.NaT),
        dict(airframe_id="C", n_norm="200", serial_norm="333", make_norm="BEECH", start=T("2000-01-01"), end=pd.NaT),
        dict(airframe_id="D", n_norm="200", serial_norm="444", make_norm="BEECH", start=T("2010-01-01"), end=pd.NaT),
    ])


def test_classify(intervals):
    assert classify(intervals, "100", T("2010-01-01"), T("2012-01-01"))[0] == "same"
    assert classify(intervals, "100", T("2010-01-01"), T("2020-01-01"))[0] == "different"
    assert classify(intervals, "100", T("2015-03-01"), T("2020-01-01"))[0] == "unresolved"  # gap
    assert classify(intervals, "200", T("2012-01-01"), T("2012-01-01"))[0] == "unresolved"  # overlap
    assert classify(intervals, "999", T("2012-01-01"), T("2012-01-01"))[0] == "unresolved"


def test_l1_l2(intervals):
    assert l1_accept(intervals, "100", T("2016-01-01"), T("2020-01-01"))
    assert l2_accept(intervals, "100", T("2016-01-01"), T("2020-01-01"), "222", "PIPER", "222", "PIPER")
    assert not l2_accept(intervals, "100", T("2016-01-01"), T("2020-01-01"), "222", "PIPER", "999", "PIPER")
    assert l2_accept(intervals, "100", T("2016-01-01"), T("2020-01-01"), "222", "PIPER", None, None,
                     use_ntsb_serial=False)
    assert not l2_accept(intervals, "100", T("2010-01-01"), T("2020-01-01"), "111", "CESSNA", "222", "PIPER")


def test_l0_pairs():
    sdr = pd.DataFrame({"n_norm": ["100", "100", None], "k": [1, 2, 3]})
    ntsb = pd.DataFrame({"n_norm": ["100", "200"], "k": [9, 8]})
    assert len(l0_pairs(sdr, ntsb)) == 2


def test_m1_and_bands():
    r = m1_rate(["same"] * 97 + ["different"] * 3 + ["unresolved"] * 10)
    assert r["m1"] == pytest.approx(0.03)
    assert r["m1_best"] == pytest.approx(3 / 110) and r["m1_worst"] == pytest.approx(13 / 110)
    b = load_config()["m1"]["bands"]
    assert band(0.004, b) == "negligible" and band(0.005, b) == "small"
    assert band(0.0199, b) == "small" and band(0.02, b) == "material"
