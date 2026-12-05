from datetime import date
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple

from .model import InputError, is_int, load_limits, parse_date, parse_decimal, read_json

TOP = ("year", "birth_date", "prior_year_box3_wages_this_employer", "plan", "paychecks", "hsa", "stated")
PAY = ("date", "gross_comp", "pretax", "roth", "after_tax", "employer_match")
STATED_INTS = ("catch_up_total", "annual_additions", "match_shortfall", "hsa_limit", "hsa_excess", "hsa_testing_income")
STATED_BOOLS = ("roth_catch_up_required", "correction_required")
MAX_AMOUNT = 10 ** 12


class Pay:
    def __init__(self, day: date, gross: int, pretax: int, roth: int, after_tax: int, match: int) -> None:
        self.day = day
        self.gross = gross
        self.pretax = pretax
        self.roth = roth
        self.after_tax = after_tax
        self.match = match


def cents(value: Any, what: str) -> int:
    if not is_int(value) or value < 0 or value > MAX_AMOUNT:
        raise InputError("%s must be an integer number of cents from 0 to %d" % (what, MAX_AMOUNT))
    return value


def exact(value: Any, what: str, keys: Tuple[str, ...]) -> Dict[str, Any]:
    if not isinstance(value, dict) or sorted(value.keys()) != sorted(keys):
        raise InputError("%s must be an object with exactly the keys %s" % (what, ", ".join(keys)))
    return value


def load_employee(path: str) -> Dict[str, Any]:
    raw = read_json(path)
    try:
        return build(raw)
    except InputError as err:
        raise InputError("%s: %s" % (path, err))


def build(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise InputError("top level must be an object")
    for key in raw:
        if key not in TOP:
            raise InputError("unknown key %s" % key)
    limits = load_limits()
    if not is_int(raw.get("year")) or str(raw["year"]) not in limits:
        raise InputError("year must be one of %s" % ", ".join(sorted(limits)))
    year = raw["year"]
    for key in ("birth_date", "plan", "paychecks"):
        if key not in raw:
            raise InputError("missing key %s" % key)
    birth = parse_date(raw["birth_date"], "birth_date")
    if birth.year >= year or birth.year < year - 120:
        raise InputError("birth_date must be before the year and at most 120 years earlier")
    wages = raw.get("prior_year_box3_wages_this_employer")
    emp: Dict[str, Any] = {"year": year, "birth": birth, "limits": limits[str(year)]}
    emp["wages"] = None if wages is None else cents(wages, "prior_year_box3_wages_this_employer")
    emp["plan"] = plan_of(raw["plan"])
    emp["pays"] = pays_of(raw["paychecks"], year)
    emp["hsa"] = hsa_of(raw.get("hsa"), year)
    emp["stated"] = stated_of(raw.get("stated"))
    return emp


def plan_of(value: Any) -> Dict[str, Any]:
    plan = exact(value, "plan", ("match", "match_basis", "deemed_roth_catch_up"))
    if plan["match_basis"] not in ("per_pay", "annual_true_up"):
        raise InputError("plan.match_basis must be per_pay or annual_true_up")
    if not isinstance(plan["deemed_roth_catch_up"], bool):
        raise InputError("plan.deemed_roth_catch_up must be true or false")
    tiers: List[Tuple[Fraction, Fraction]] = []
    if not isinstance(plan["match"], list) or len(plan["match"]) > 10:
        raise InputError("plan.match must be a list of at most 10 tiers")
    for tier in plan["match"]:
        tier = exact(tier, "a match tier", ("rate", "up_to_pct"))
        rate = parse_decimal(tier["rate"], "match rate")
        upto = parse_decimal(tier["up_to_pct"], "match up_to_pct")
        if upto > 1 or (tiers and upto <= tiers[-1][1]) or upto == 0:
            raise InputError("match up_to_pct values must increase and stay within 0 to 1")
        tiers.append((rate, upto))
    return {"tiers": tiers, "basis": plan["match_basis"], "deemed": plan["deemed_roth_catch_up"]}


def pays_of(value: Any, year: int) -> List[Pay]:
    if not isinstance(value, list) or not 1 <= len(value) <= 400:
        raise InputError("paychecks must be a list of 1 to 400 entries")
    pays: List[Pay] = []
    for item in value:
        item = exact(item, "a paycheck", PAY)
        day = parse_date(item["date"], "paycheck date")
        if day.year != year or (pays and day < pays[-1].day):
            raise InputError("paycheck dates must be in the year and in order")
        pays.append(Pay(day, cents(item["gross_comp"], "gross_comp"), cents(item["pretax"], "pretax"),
                        cents(item["roth"], "roth"), cents(item["after_tax"], "after_tax"),
                        cents(item["employer_match"], "employer_match")))
    return pays


def hsa_of(value: Any, year: int) -> Optional[Dict[str, Any]]:
    if value is None:
        return None
    hsa = exact(value, "hsa", ("months", "spouse_family_share", "last_month_rule", "testing_period_lost_month", "contributions"))
    coverage: Dict[int, Optional[str]] = {m: None for m in range(1, 13)}
    seen: List[int] = []
    if not isinstance(hsa["months"], list):
        raise InputError("hsa.months must be a list")
    for item in hsa["months"]:
        item = exact(item, "an hsa month", ("month", "coverage"))
        if not is_int(item["month"]) or not 1 <= item["month"] <= 12 or item["month"] in seen:
            raise InputError("hsa month must be a distinct integer from 1 to 12")
        if item["coverage"] not in ("self", "family", None):
            raise InputError("hsa coverage must be self, family or null")
        seen.append(item["month"])
        coverage[item["month"]] = item["coverage"]
    share = hsa["spouse_family_share"]
    share_value = None if share is None else parse_decimal(share, "spouse_family_share")
    if share_value is not None and not 0 < share_value <= 1:
        raise InputError("spouse_family_share must be above 0 and at most 1")
    if not isinstance(hsa["last_month_rule"], bool):
        raise InputError("hsa.last_month_rule must be true or false")
    if hsa["last_month_rule"] and coverage[12] is None:
        raise InputError("the last-month rule needs coverage in month 12")
    lost = hsa["testing_period_lost_month"]
    if lost is not None:
        if not isinstance(lost, str) or len(lost) != 7:
            raise InputError("testing_period_lost_month must be YYYY-MM")
        lost_date = parse_date(lost + "-01", "testing_period_lost_month")
        if not hsa["last_month_rule"]:
            raise InputError("testing_period_lost_month needs last_month_rule")
        if not date(year, 12, 1) <= lost_date <= date(year + 1, 12, 1):
            raise InputError("testing_period_lost_month must be within %d-12 through %d-12" % (year, year + 1))
    return {"coverage": coverage, "share": share_value, "last_month": hsa["last_month_rule"], "lost": lost,
            "contributions": cents(hsa["contributions"], "hsa.contributions")}


def stated_of(value: Any) -> Dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise InputError("stated must be an object")
    for key, item in value.items():
        if key not in STATED_INTS + STATED_BOOLS:
            raise InputError("unknown key stated.%s" % key)
        if item is None:
            continue
        if key in STATED_INTS:
            cents(item, "stated." + key)
        elif not isinstance(item, bool):
            raise InputError("stated.%s must be true or false" % key)
    return value
