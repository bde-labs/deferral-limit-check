from fractions import Fraction
from typing import Any, Dict, List, Optional

from .model import Finding, half_up, money


def hsa_amounts(emp: Dict[str, Any]) -> Dict[str, Any]:
    """Month-by-month limit (1/12 of the self or family limit for each covered month, plus the age-55 amount
    for covered months) and the last-month-rule limit (December's coverage for the whole year)."""
    lim = emp["limits"]
    hsa = emp["hsa"]
    share = hsa["share"] if hsa["share"] is not None else Fraction(1)
    older = emp["year"] - emp["birth"].year >= 55

    def base(coverage: Optional[str]) -> Fraction:
        if coverage == "self":
            return Fraction(lim["hsa_self"])
        return Fraction(lim["hsa_family"]) * share if coverage == "family" else Fraction(0)

    covered = [hsa["coverage"][m] for m in range(1, 13)]
    months = sum(1 for c in covered if c is not None)
    by_month = sum((base(c) / 12 for c in covered), Fraction(0))
    if older:
        by_month += Fraction(lim["hsa_55"]) * months / 12
    december = hsa["coverage"][12]
    last = base(december) + (lim["hsa_55"] if older else 0) if december is not None else Fraction(0)
    chosen = max(by_month, last) if hsa["last_month"] else by_month
    limit = half_up(chosen)
    by_month_cents = half_up(by_month)
    testing = max(0, min(hsa["contributions"], limit) - by_month_cents) if hsa["lost"] is not None else 0
    return {"limit": limit, "excess": max(0, hsa["contributions"] - limit), "testing": testing,
            "months": months, "by_month": by_month_cents, "last": half_up(last) if december is not None else None}


def check_hsa(name: str, emp: Dict[str, Any]) -> List[Finding]:
    hsa = emp["hsa"]
    if hsa is None:
        return []
    amounts = hsa_amounts(emp)
    out = [Finding(name, "hsa-limit", "info", "limit %s from %d covered months (month by month %s, last-month rule %s%s); contributions %s, excess %s" % (
        money(amounts["limit"]), amounts["months"], money(amounts["by_month"]),
        "none" if amounts["last"] is None else money(amounts["last"]),
        ", rule used" if hsa["last_month"] else "", money(hsa["contributions"]), money(amounts["excess"])))]
    if amounts["excess"] > 0:
        out.append(Finding(name, "hsa-limit", "warning", "contributions are over the limit by %s" % money(amounts["excess"])))
    if hsa["lost"] is not None:
        out.append(Finding(name, "hsa-limit", "info", "eligibility lost in %s inside the testing period: %s is includible income" % (
            hsa["lost"], money(amounts["testing"]))))
    stated = emp["stated"]
    for key, field in (("hsa_limit", "limit"), ("hsa_excess", "excess"), ("hsa_testing_income", "testing")):
        if stated.get(key) is not None and stated[key] != amounts[field]:
            out.append(Finding(name, "hsa-limit", "error", "stated %s %s but expected %s" % (key, money(stated[key]), money(amounts[field]))))
    return out
