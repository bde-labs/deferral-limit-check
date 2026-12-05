from typing import Any, Dict, List, Tuple

from .model import Finding, money

DE_MINIMIS = 25000


def catch_up_limit(age: int, lim: Dict[str, int]) -> int:
    """Catch-up by age at December 31: none under 50, the larger tier at 60 to 63, else the age-50 amount."""
    if age < 50:
        return 0
    return lim["catch_up_60_63"] if 60 <= age <= 63 else lim["catch_up_50"]


def split_deferrals(emp: Dict[str, Any]) -> Dict[str, Any]:
    """Walk the paychecks: deferrals up to 402(g) are base, the next dollars up to the catch-up limit are catch-up,
    the rest is excess. Within a paycheck the catch-up dollars are taken from Roth first.
    Elective deferrals that push annual additions over the applicable 415(c) limit also qualify as catch-up
    up to the remaining catch-up limit."""
    lim = emp["limits"]
    age = emp["year"] - emp["birth"].year
    room_cu = catch_up_limit(age, lim)
    total = catch = pre_catch = total_roth = 0
    ytd = paid = after_tax = 0
    excess_rows: List[Tuple[Any, int, int]] = []
    for pay in emp["pays"]:
        deferral = pay.pretax + pay.roth
        over = max(0, deferral - max(0, lim["402g"] - total))
        part = min(over, room_cu - catch)
        catch += part
        pre_catch += part - min(pay.roth, part)
        total += deferral
        total_roth += pay.roth
        ytd += pay.gross
        paid += pay.match
        after_tax += pay.after_tax
        if over > part:
            excess_rows.append((pay.day, total, over - part))
    if room_cu > catch and total <= ytd:
        limit_415c = min(lim["415c"], ytd)
        over_415c = max(0, (total - catch) + paid + after_tax - limit_415c)
        extra_catch = min(over_415c, room_cu - catch, total - catch)
        if extra_catch > 0:
            remaining_roth = total_roth - (catch - pre_catch)
            extra_pre = extra_catch - min(remaining_roth, extra_catch)
            catch += extra_catch
            pre_catch += extra_pre
    return {"age": age, "cu_limit": room_cu, "total": total, "catch": catch, "pre_catch": pre_catch, "excess": excess_rows}


def check_cap(name: str, emp: Dict[str, Any], split: Dict[str, Any]) -> List[Finding]:
    lim = emp["limits"]
    cap = lim["402g"] + split["cu_limit"]
    out = [Finding(name, "deferral-cap", "info", "deferrals %s of %s (402(g) %s plus catch-up %s at age %d on December 31); catch-up used %s" % (
        money(split["total"]), money(cap), money(lim["402g"]), money(split["cu_limit"]), split["age"], money(split["catch"])))]
    for day, total, _ in split["excess"]:
        out.append(Finding(name, "deferral-cap", "error", "paycheck %s takes deferrals to %s, over the limit of %s by %s" % (
            day.isoformat(), money(total), money(cap), money(total - cap))))
    stated = emp["stated"].get("catch_up_total")
    if stated is not None and stated != split["catch"]:
        out.append(Finding(name, "deferral-cap", "error", "stated catch_up_total %s but expected %s" % (money(stated), money(split["catch"]))))
    return out


def check_roth(name: str, emp: Dict[str, Any], split: Dict[str, Any]) -> List[Finding]:
    lim = emp["limits"]
    wages = emp["wages"]
    required = wages is not None and wages > lim["roth_catch_up_wage_threshold_prior_year"]
    deemed = emp["plan"]["deemed"]
    pre = split["pre_catch"]
    correction = required and not deemed and pre > DE_MINIMIS
    basis = "good-faith standard" if emp["year"] == 2026 else "final regulations"
    out = [Finding(name, "roth-catch-up", "info", "Roth catch-up %s (prior-year wages %s against threshold %s); %d is under the %s" % (
        "required" if required else "not required", "none" if wages is None else money(wages),
        money(lim["roth_catch_up_wage_threshold_prior_year"]), emp["year"], basis))]
    if required and not deemed and pre > 0:
        if correction:
            out.append(Finding(name, "roth-catch-up", "error", "pre-tax catch-up of %s must be Roth; it is over the 250.00 de minimis amount" % money(pre)))
        else:
            out.append(Finding(name, "roth-catch-up", "warning", "pre-tax catch-up of %s must be Roth; at 250.00 or less no correction is required" % money(pre)))
    stated = emp["stated"]
    for key, value in (("roth_catch_up_required", required), ("correction_required", correction)):
        if stated.get(key) is not None and stated[key] != value:
            out.append(Finding(name, "roth-catch-up", "error", "stated %s %s but expected %s" % (
                key, "true" if stated[key] else "false", "true" if value else "false")))
    return out
