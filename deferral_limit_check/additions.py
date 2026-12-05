from fractions import Fraction
from typing import Any, Dict, List, Tuple

from .model import Finding, half_up, money


def match_for(tiers: List[Tuple[Fraction, Fraction]], deferral: int, comp: int) -> int:
    """Employer match in cents: each tier matches the deferrals that fall in its band of compensation."""
    total = Fraction(0)
    low = Fraction(0)
    for rate, upto in tiers:
        band = min(Fraction(deferral), upto * comp) - low * comp
        total += rate * max(Fraction(0), band)
        low = upto
    return half_up(total)


def check_additions(name: str, emp: Dict[str, Any], catch: int) -> List[Finding]:
    lim = emp["limits"]
    plan = emp["plan"]
    pays = emp["pays"]
    out: List[Finding] = []
    ytd = deferrals = 0
    expected_per_pay = 0
    for pay in pays:
        eligible = min(pay.gross, max(0, lim["401a17"] - ytd))
        want = match_for(plan["tiers"], pay.pretax + pay.roth, eligible)
        expected_per_pay += want
        if plan["basis"] == "per_pay" and pay.match != want:
            out.append(Finding(name, "annual-additions", "error", "paycheck %s books match %s but the formula on pay up to the 401(a)(17) limit gives %s" % (
                pay.day.isoformat(), money(pay.match), money(want))))
        ytd += pay.gross
        deferrals += pay.pretax + pay.roth
    paid = sum(p.match for p in pays)
    annual = match_for(plan["tiers"], deferrals, min(ytd, lim["401a17"]))
    due = annual if plan["basis"] == "annual_true_up" else expected_per_pay
    shortfall = max(0, due - paid)
    additions = deferrals - catch + paid + sum(p.after_tax for p in pays)
    limit = min(lim["415c"], ytd)
    out.insert(0, Finding(name, "annual-additions", "info", "additions %s (deferrals without catch-up %s, match %s, after-tax %s) against the limit %s (415(c) %s, compensation %s); match shortfall %s" % (
        money(additions), money(deferrals - catch), money(paid), money(additions - (deferrals - catch) - paid), money(limit),
        money(lim["415c"]), money(ytd), money(shortfall))))
    if additions > limit:
        out.append(Finding(name, "annual-additions", "error", "annual additions %s are over the limit of %s by %s" % (
            money(additions), money(limit), money(additions - limit))))
    stated = emp["stated"]
    for key, value in (("annual_additions", additions), ("match_shortfall", shortfall)):
        if stated.get(key) is not None and stated[key] != value:
            out.append(Finding(name, "annual-additions", "error", "stated %s %s but expected %s" % (key, money(stated[key]), money(value))))
    return out
