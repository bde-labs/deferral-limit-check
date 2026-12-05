import contextlib
import copy
import io
import os
import unittest
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple

from deferral_limit_check import cli
from deferral_limit_check.additions import match_for
from deferral_limit_check.checks import audit
from deferral_limit_check.deferral import catch_up_limit, split_deferrals
from deferral_limit_check.hsa import hsa_amounts
from deferral_limit_check.load import build
from deferral_limit_check.model import InputError, load_limits

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(os.path.dirname(HERE), "samples")
TIER4 = [{"rate": "1.00", "up_to_pct": "0.04"}]


def pay(day: str, gross: int = 1000000, pretax: int = 0, roth: int = 0, after_tax: int = 0, match: int = 0) -> Dict[str, Any]:
    return {"date": day, "gross_comp": gross, "pretax": pretax, "roth": roth, "after_tax": after_tax, "employer_match": match}


def raw(pays: List[Dict[str, Any]], year: int = 2026, birth: str = "1974-05-17", wages: Optional[int] = None,
        basis: str = "per_pay", deemed: bool = False, hsa: Optional[Dict[str, Any]] = None,
        tiers: Optional[List[Dict[str, str]]] = None, **stated: Any) -> Dict[str, Any]:
    return {"year": year, "birth_date": birth, "prior_year_box3_wages_this_employer": wages,
            "plan": {"match": tiers or [], "match_basis": basis, "deemed_roth_catch_up": deemed},
            "paychecks": pays, "hsa": hsa, "stated": stated or None}


def monthly(count: int, **fields: int) -> List[Dict[str, Any]]:
    return [pay("2026-%02d-28" % (i + 1), **fields) for i in range(count)]


def hsa_of(coverage: Dict[int, str], contributions: int = 0, share: Optional[str] = None, rule: bool = False,
           lost: Optional[str] = None) -> Dict[str, Any]:
    return {"months": [{"month": m, "coverage": c} for m, c in sorted(coverage.items())], "spouse_family_share": share,
            "last_month_rule": rule, "testing_period_lost_month": lost, "contributions": contributions}


def lines(doc: Dict[str, Any]) -> List[str]:
    return [f.line() for f in audit("t", build(doc))]


def severities(doc: Dict[str, Any], check: str) -> List[str]:
    return [f.severity for f in audit("t", build(doc)) if f.check == check]


def run_cli(args: List[str]) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(args)
    return code, out.getvalue(), err.getvalue()


def sample(name: str) -> str:
    return os.path.join(SAMPLES, name)


class DeferralLimitCheckTests(unittest.TestCase):
    def test_limits_table_2026_and_2027_values(self) -> None:
        table = load_limits()
        self.assertEqual([table["2026"][k] for k in ("402g", "catch_up_50", "catch_up_60_63", "415c", "401a17")],
                         [2450000, 800000, 1125000, 7200000, 36000000])
        self.assertEqual([table["2027"][k] for k in ("402g", "catch_up_50", "catch_up_60_63", "415c", "401a17")],
                         [2550000, 850000, 1175000, 7500000, 37500000])
        self.assertEqual([table["2026"]["roth_catch_up_wage_threshold_prior_year"], table["2027"]["roth_catch_up_wage_threshold_prior_year"]],
                         [15000000, 15500000])
        self.assertEqual([table["2026"]["hsa_self"], table["2026"]["hsa_family"], table["2027"]["hsa_self"], table["2027"]["hsa_family"]],
                         [440000, 875000, 450000, 900000])

    def test_age_49_at_dec_31_no_catch_up(self) -> None:
        doc = raw([pay("2026-12-28", gross=20000000, pretax=2460000)], birth="1977-12-31")
        split = split_deferrals(build(doc))
        self.assertEqual((split["age"], split["cu_limit"], split["catch"]), (49, 0, 0))
        self.assertEqual([row[2] for row in split["excess"]], [10000])
        self.assertIn("error", severities(doc, "deferral-cap"))

    def test_age_50_on_dec_31_gets_catch_up(self) -> None:
        doc = raw([pay("2026-12-28", gross=20000000, pretax=3250000)], birth="1976-12-31", catch_up_total=800000)
        split = split_deferrals(build(doc))
        self.assertEqual((split["age"], split["cu_limit"], split["catch"], split["excess"]), (50, 800000, 800000, []))
        self.assertNotIn("error", severities(doc, "deferral-cap"))

    def test_age_60_to_63_super_catch_up_2026_35750_2027_37250(self) -> None:
        lim26, lim27 = load_limits()["2026"], load_limits()["2027"]
        for age in (60, 61, 62, 63):
            self.assertEqual(catch_up_limit(age, lim26), 1125000)
            self.assertEqual(catch_up_limit(age, lim27), 1175000)
        self.assertEqual(lim26["402g"] + catch_up_limit(61, lim26), 3575000)
        self.assertEqual(lim27["402g"] + catch_up_limit(61, lim27), 3725000)
        self.assertEqual(catch_up_limit(59, lim26), 800000)

    def test_age_64_reverts_to_50_plus_limit(self) -> None:
        lim = load_limits()["2026"]
        self.assertEqual(catch_up_limit(64, lim), 800000)
        self.assertEqual(catch_up_limit(70, lim), 800000)
        split = split_deferrals(build(raw([pay("2026-12-28", gross=20000000, pretax=3575000)], birth="1962-01-01")))
        self.assertEqual((split["age"], split["cu_limit"], [row[2] for row in split["excess"]]), (64, 800000, [325000]))

    def test_roth_threshold_keyed_to_wage_year(self) -> None:
        big = [pay("2026-12-28", gross=20000000, pretax=3000000)]
        over = raw(big, wages=15000001, deemed=True, roth_catch_up_required=True)
        self.assertNotIn("error", severities(over, "roth-catch-up"))
        self.assertIn("error", severities(raw(big, wages=15000001, deemed=True, roth_catch_up_required=False), "roth-catch-up"))
        edge = raw([pay("2027-12-28", gross=20000000, pretax=3000000)], year=2027, wages=15500000, deemed=True, roth_catch_up_required=False)
        self.assertNotIn("error", [f.severity for f in audit("t", build(edge)) if f.check == "roth-catch-up" and "stated" in f.message])
        self.assertIn("not required", " ".join(lines(edge)))
        none = raw(big, wages=None, deemed=True, roth_catch_up_required=False)
        self.assertNotIn("error", severities(none, "roth-catch-up"))

    def test_roth_catch_up_250_de_minimis(self) -> None:
        at = raw([pay("2026-12-28", gross=20000000, pretax=2475000)], wages=20000000, correction_required=False)
        self.assertEqual(severities(at, "roth-catch-up"), ["info", "warning"])
        over = raw([pay("2026-12-28", gross=20000000, pretax=2475001)], wages=20000000)
        self.assertEqual(severities(over, "roth-catch-up"), ["info", "error"])
        deemed = raw([pay("2026-12-28", gross=20000000, pretax=2475001)], wages=20000000, deemed=True)
        self.assertEqual(severities(deemed, "roth-catch-up"), ["info"])
        roth = raw([pay("2026-12-28", gross=20000000, pretax=2450000, roth=800000)], wages=20000000)
        self.assertEqual(severities(roth, "roth-catch-up"), ["info"])

    def test_catch_up_excluded_from_415c(self) -> None:
        pays = [pay("2026-12-28", gross=20000000, pretax=3250000)]
        self.assertNotIn("error", severities(raw(pays, annual_additions=2450000), "annual-additions"))
        self.assertIn("error", severities(raw(pays, annual_additions=3250000), "annual-additions"))

    def test_after_tax_pushes_over_415c(self) -> None:
        under = raw([pay("2026-12-28", gross=20000000, pretax=2450000, after_tax=4750000)], birth="1977-05-17")
        self.assertEqual(severities(under, "annual-additions"), ["info"])
        over = raw([pay("2026-12-28", gross=20000000, pretax=2450000, after_tax=4750001)], birth="1977-05-17")
        self.assertEqual(severities(over, "annual-additions"), ["info", "error"])
        over_age52 = raw([pay("2026-12-28", gross=20000000, pretax=2450000, after_tax=5550001)])
        self.assertEqual(severities(over_age52, "annual-additions"), ["info", "error"])

    def test_catch_up_triggered_by_415c_limit(self) -> None:
        # Age 52, $200k comp, $20k elective deferrals (< 402(g)) + $55k formula match => $3k 415(c) catch-up.
        match_275 = [{"rate": "2.75", "up_to_pct": "0.10"}]
        pays = [pay("2026-12-28", gross=20000000, pretax=2000000, match=5500000)]
        doc = raw(pays, tiers=match_275, wages=20000000, catch_up_total=300000, annual_additions=7200000, correction_required=True)
        split = split_deferrals(build(doc))
        self.assertEqual((split["catch"], split["pre_catch"], split["excess"]), (300000, 300000, []))
        self.assertEqual(severities(doc, "annual-additions"), ["info"])
        self.assertEqual(severities(doc, "roth-catch-up"), ["info", "error"])

        # Same scenario with Roth deferrals satisfies the Roth catch-up requirement.
        roth_doc = raw([pay("2026-12-28", gross=20000000, roth=2000000, match=5500000)],
                       tiers=match_275, wages=20000000, catch_up_total=300000, annual_additions=7200000, correction_required=False)
        self.assertEqual(severities(roth_doc, "annual-additions"), ["info"])
        self.assertEqual(severities(roth_doc, "roth-catch-up"), ["info"])

        # Under-50 employee cannot use 415(c)-triggered catch-up.
        young_doc = raw(pays, tiers=match_275, birth="1977-05-17")
        self.assertEqual(split_deferrals(build(young_doc))["catch"], 0)
        self.assertEqual(severities(young_doc, "annual-additions"), ["info", "error"])

        # Employer match alone cannot be recharacterized beyond available elective deferrals.
        small_def = raw([pay("2026-12-28", gross=20000000, pretax=200000, match=7300000)], basis="annual_true_up")
        self.assertEqual(split_deferrals(build(small_def))["catch"], 200000)
        self.assertEqual(severities(small_def, "annual-additions"), ["info", "error"])

        # Combines 402(g) catch-up ($1,500) and 415(c) catch-up ($2,500) within $8,000 catch-up room.
        both = raw([pay("2026-12-28", gross=20000000, pretax=2600000, match=5000000)],
                   basis="annual_true_up", catch_up_total=400000, annual_additions=7200000)
        self.assertEqual(split_deferrals(build(both))["catch"], 400000)
        self.assertEqual(severities(both, "annual-additions"), ["info"])

        # Compensation-capped 415(c) limit ($50k < $72k) triggers $5k catch-up.
        comp_cap = raw([pay("2026-12-28", gross=5000000, pretax=2000000, match=3500000)],
                       basis="annual_true_up", catch_up_total=500000, annual_additions=5000000)
        self.assertEqual(split_deferrals(build(comp_cap))["catch"], 500000)
        self.assertEqual(severities(comp_cap, "annual-additions"), ["info"])

    def test_415c_capped_at_compensation(self) -> None:
        self.assertEqual(severities(raw([pay("2026-12-28", gross=1000000, after_tax=1000000)]), "annual-additions"), ["info"])
        self.assertEqual(severities(raw([pay("2026-12-28", gross=1000000, after_tax=1000001)]), "annual-additions"), ["info", "error"])

    def test_match_stops_at_401a17_ytd(self) -> None:
        tiers = [(Fraction(1), Fraction(4, 100))]
        self.assertEqual(match_for(tiers, 1000000, 15000000), 600000)
        self.assertEqual(match_for(tiers, 1000000, 6000000), 240000)
        self.assertEqual(match_for(tiers, 1000000, 0), 0)
        pays = [pay("2026-%02d-28" % m, gross=15000000, pretax=1000000, match=600000) for m in (1, 2, 3)]
        found = [f.message for f in audit("t", build(raw(pays, tiers=TIER4))) if f.severity == "error"]
        self.assertEqual(len(found), 1)
        self.assertIn("2026-03-28", found[0])
        self.assertIn("2400.00", found[0])

    def test_true_up_shortfall(self) -> None:
        pays = monthly(12, gross=1000000, pretax=100000)
        true_up = dict(basis="annual_true_up", tiers=TIER4)
        self.assertNotIn("error", severities(raw(pays, match_shortfall=480000, **true_up), "annual-additions"))
        self.assertIn("error", severities(raw(pays, match_shortfall=0, **true_up), "annual-additions"))
        paid = monthly(12, gross=1000000, pretax=100000, match=40000)
        self.assertNotIn("error", severities(raw(paid, match_shortfall=0, **true_up), "annual-additions"))
        self.assertIn("error", severities(raw(pays, tiers=TIER4), "annual-additions"))

    def test_hsa_7_months_self_2026_256667_cents(self) -> None:
        emp = build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of({m: "self" for m in range(1, 8)}, 300000)))
        amounts = hsa_amounts(emp)
        self.assertEqual((amounts["limit"], amounts["excess"], amounts["months"]), (256667, 43333, 7))

    def test_hsa_last_month_rule_and_testing_income(self) -> None:
        cover = {m: "family" for m in range(7, 13)}
        full = hsa_amounts(build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 875000, rule=True, lost="2027-03"))))
        self.assertEqual((full["limit"], full["by_month"], full["testing"], full["excess"]), (875000, 437500, 437500, 0))
        zero = hsa_amounts(build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 0, rule=True, lost="2027-03"))))
        self.assertEqual((zero["limit"], zero["by_month"], zero["testing"], zero["excess"]), (875000, 437500, 0, 0))
        partial = hsa_amounts(build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 600000, rule=True, lost="2027-03"))))
        self.assertEqual((partial["limit"], partial["testing"], partial["excess"]), (875000, 162500, 0))
        over = hsa_amounts(build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 950000, rule=True, lost="2027-03"))))
        self.assertEqual((over["limit"], over["testing"], over["excess"]), (875000, 437500, 75000))
        plain = hsa_amounts(build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover))))
        self.assertEqual((plain["limit"], plain["testing"]), (437500, 0))
        bad = raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 875000, rule=True, lost="2027-03"), hsa_testing_income=0)
        self.assertIn("error", severities(bad, "hsa-limit"))
        good_zero = raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 0, rule=True, lost="2027-03"), hsa_testing_income=0)
        self.assertNotIn("error", severities(good_zero, "hsa-limit"))

    def test_hsa_last_month_rule_preserves_higher_monthly_allowance(self) -> None:
        cover = {m: "family" for m in range(1, 12)}
        cover[12] = "self"
        amounts = hsa_amounts(build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 800000, rule=True))))
        self.assertEqual((amounts["limit"], amounts["by_month"], amounts["last"], amounts["excess"]), (838750, 838750, 440000, 0))
        lost = hsa_amounts(build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 800000, rule=True, lost="2027-03"))))
        self.assertEqual((lost["limit"], lost["testing"], lost["excess"]), (838750, 0, 0))

    def test_hsa_55_catch_up_and_spouse_split(self) -> None:
        full = hsa_amounts(build(raw(monthly(1), birth="1971-01-01", hsa=hsa_of({m: "family" for m in range(1, 13)}, 0, share="0.5"))))
        self.assertEqual(full["limit"], 537500)
        half = hsa_amounts(build(raw(monthly(1), birth="1971-01-01", hsa=hsa_of({m: "family" for m in range(1, 7)}, 0, share="0.5"))))
        self.assertEqual(half["limit"], 268750)
        young = hsa_amounts(build(raw(monthly(1), birth="1972-01-01", hsa=hsa_of({m: "self" for m in range(1, 13)}))))
        self.assertEqual(young["limit"], 440000)

    def test_bad_year_exit_2(self) -> None:
        with self.assertRaises(InputError):
            build(raw(monthly(1), year=2028))
        code, out, err = run_cli([sample("bad_year.json")])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: " + sample("bad_year.json") + ": year must be one of 2026, 2027" + chr(10))

    def test_invalid_inputs_exit_2(self) -> None:
        good = raw(monthly(2, gross=1000000))
        cases = [copy.deepcopy(good) for _ in range(5)]
        cases[0]["paychecks"][1]["date"] = "2026-01-01"
        cases[1]["paychecks"][0]["pretax"] = -1
        cases[2]["extra"] = 1
        cases[3]["paychecks"][0]["pretax"] = 1.5
        cases[4]["birth_date"] = "2026-02-30"
        for case in cases:
            with self.assertRaises(InputError):
                build(case)
        for args in ([], ["--bogus", "x"], ["--json", "--json", "x"], [""]):
            code, out, err = run_cli(args)
            self.assertEqual((code, out, err), (2, "", "error: expected [--json] FILE..." + chr(10)))

    def test_cli_clean_sample_exit_0(self) -> None:
        code, out, err = run_cli([sample("ok_2026.json"), sample("ok_2027.json")])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 2, errors: 0, warnings: 0" + chr(10)))
        self.assertTrue(all(ord(ch) < 127 for ch in out))

    def test_cli_bad_sample_exit_1(self) -> None:
        code, out, err = run_cli([sample("bad.json")])
        self.assertEqual((code, err), (1, ""))
        self.assertIn("deferral-cap error: stated catch_up_total 12000.00 but expected 11250.00", out)
        code, out, _ = run_cli(["--json", sample("bad.json")])
        self.assertEqual(code, 1)
        self.assertIn('"errors": 7', out)

    def test_hsa_testing_period_lost_month_bounds(self) -> None:
        cover = {12: "self"}
        for valid in ("2026-12", "2027-01", "2027-12"):
            amounts = hsa_amounts(build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 440000, rule=True, lost=valid))))
            self.assertEqual(amounts["testing"], 403333)
        for outside in ("2026-11", "2028-01", "2030-03"):
            with self.assertRaises(InputError):
                build(raw(monthly(1), birth="1990-01-01", hsa=hsa_of(cover, 440000, rule=True, lost=outside)))
        pays_2027 = [pay("2027-01-28", gross=1000000)]
        for valid in ("2027-12", "2028-12"):
            amounts = hsa_amounts(build(raw(pays_2027, year=2027, birth="1990-01-01", hsa=hsa_of(cover, 450000, rule=True, lost=valid))))
            self.assertEqual(amounts["testing"], 412500)
        for outside in ("2027-11", "2029-01"):
            with self.assertRaises(InputError):
                build(raw(pays_2027, year=2027, birth="1990-01-01", hsa=hsa_of(cover, 450000, rule=True, lost=outside)))

    def test_deferral_cap_multiple_excess_paychecks_report_cumulative_excess(self) -> None:
        pays = [
            pay("2026-11-28", gross=4000000, pretax=3300000),
            pay("2026-12-28", gross=4000000, pretax=100000),
        ]
        doc = raw(pays, year=2026, birth="1974-05-17")
        errors = [f.message for f in audit("t", build(doc)) if f.check == "deferral-cap" and f.severity == "error"]
        self.assertEqual(
            errors,
            [
                "paycheck 2026-11-28 takes deferrals to 33000.00, over the limit of 32500.00 by 500.00",
                "paycheck 2026-12-28 takes deferrals to 34000.00, over the limit of 32500.00 by 1500.00",
            ],
        )


if __name__ == "__main__":
    unittest.main()
