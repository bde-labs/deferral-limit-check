import json
import os
from datetime import date
from fractions import Fraction
from typing import Any, Dict, List

MAX_BYTES = 1000000
LIMIT_KEYS = ("402g", "catch_up_50", "catch_up_60_63", "415c", "401a17", "roth_catch_up_wage_threshold_prior_year",
              "hsa_self", "hsa_family", "hsa_55")
DIGITS = "0123456789"


class InputError(Exception):
    """Bad input: the command line prints one stderr line and exits 2."""


class Finding:
    def __init__(self, file: str, check: str, severity: str, message: str) -> None:
        self.file = file
        self.check = check
        self.severity = severity
        self.message = message

    def line(self) -> str:
        return "%s: %s %s: %s" % (self.file, self.check, self.severity, self.message)

    def as_dict(self) -> Dict[str, str]:
        return {"file": self.file, "check": self.check, "severity": self.severity, "message": self.message}


def is_int(value: Any) -> bool:
    return type(value) is int


def money(cents: int) -> str:
    return "%d.%02d" % (cents // 100, cents % 100)


def half_up(value: Fraction) -> int:
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def parse_decimal(text: Any, what: str) -> Fraction:
    ok = isinstance(text, str) and 1 <= len(text) <= 12 and text.count(".") <= 1 and text != "."
    if not ok or any(ch not in DIGITS + "." for ch in text):
        raise InputError("%s must be a decimal string such as 0.04" % what)
    return Fraction(text)


def parse_date(text: Any, what: str) -> date:
    ok = isinstance(text, str) and len(text) == 10 and text[4] == "-" and text[7] == "-"
    if not ok or any(ch not in DIGITS for ch in text[:4] + text[5:7] + text[8:]):
        raise InputError("%s must be a date as YYYY-MM-DD" % what)
    try:
        return date(int(text[:4]), int(text[5:7]), int(text[8:]))
    except ValueError:
        raise InputError("%s is not a real date" % what)


def read_json(path: str) -> Any:
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
    except OSError:
        raise InputError("%s: cannot read file" % path)
    if len(raw) > MAX_BYTES:
        raise InputError("%s: larger than %d bytes" % (path, MAX_BYTES))
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("%s: not valid UTF-8" % path)
    try:
        return json.loads(text)
    except ValueError:
        raise InputError("%s: invalid JSON" % path)


def load_limits() -> Dict[str, Dict[str, int]]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "limits.json")
    data = read_json(path)
    if not isinstance(data, dict) or not data:
        raise InputError("limits.json: expected an object of years")
    for year, row in data.items():
        for key in LIMIT_KEYS:
            if not isinstance(row, dict) or not is_int(row.get(key)) or row[key] < 0:
                raise InputError("limits.json: bad value for %s in %s" % (key, year))
    return data


def count(findings: List[Finding], severity: str) -> int:
    return sum(1 for f in findings if f.severity == severity)
