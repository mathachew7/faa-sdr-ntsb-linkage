"""Shared helpers: paths, normalizers, Wilson interval."""
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = ROOT / "code"
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
RESULTS = ROOT / "results"

_MISSING = {"", "UNK", "UNKNOWN", "NA", "N/A", "NONE", "NULL", "0"}


def load_config():
    return json.loads((CODE / "config.json").read_text())


def norm_nnumber(x):
    """Return a normalized US N-number without the leading N, or None."""
    if x is None:
        return None
    s = re.sub(r"[\s\-]", "", str(x).upper())
    if s.startswith("N"):
        s = s[1:]
    if not re.fullmatch(r"[1-9][0-9A-Z]{0,4}", s):
        return None
    if "I" in s or "O" in s:
        return None
    return s


def norm_serial(x):
    if x is None:
        return None
    s = re.sub(r"[^0-9A-Z]", "", str(x).upper())
    if s in _MISSING:
        return None
    s = s.lstrip("0")
    return s or None


def norm_make(x):
    if x is None:
        return None
    s = re.sub(r"[^0-9A-Z ]", " ", str(x).upper()).split()
    return s[0] if s else None


def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)
