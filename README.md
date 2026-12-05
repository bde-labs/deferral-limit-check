# deferral-limit-check

Recheck made-up 2026 and 2027 paycheck files against published retirement and HSA limits.

[![Checks](https://github.com/bde-labs/deferral-limit-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/deferral-limit-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own files
uvx --from git+https://github.com/bde-labs/deferral-limit-check deferral-limit-check path/to/employee.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/deferral-limit-check
deferral-limit-check path/to/employee.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/deferral-limit-check.git && cd deferral-limit-check
python3 -B -m deferral_limit_check samples/ok_2026.json
```

The bundled sample exits 0:

```
samples/ok_2026.json: deferral-cap info: deferrals 32400.00 of 32500.00 (402(g) 24500.00 plus catch-up 8000.00 at age 52 on December 31); catch-up used 7900.00
samples/ok_2026.json: roth-catch-up info: Roth catch-up not required (prior-year wages 140000.00 against threshold 150000.00); 2026 is under the good-faith standard
samples/ok_2026.json: annual-additions info: additions 30260.00 (deferrals without catch-up 24500.00, match 5760.00, after-tax 0.00) against the limit 72000.00 (415(c) 72000.00, compensation 144000.00); match shortfall 0.00
samples/ok_2026.json: hsa-limit info: limit 4400.00 from 12 covered months (month by month 4400.00, last-month rule 4400.00); contributions 4400.00, excess 0.00
files: 1, errors: 0, warnings: 0
```

A teaching and regression aid on made-up data. It rechecks arithmetic against published IRS limits for 2026 and 2027. It is not tax or legal advice, and plan documents control match and true-up terms. It only reads files: no network, no real people, employers, plans or pay data.

`deferral-limit-check` reads one made-up employee's year of paychecks (a JSON file) and the totals a payroll or benefits system says are right, and rechecks them against the limits in `limits.json`: IRS Notice 2025-67 and Notice 2026-66 (402(g), catch-up, 415(c), 401(a)(17), the Roth catch-up wage threshold), IR-2026-136, and Rev. Proc. 2025-19 and 2026-24 (HSA). The rules restated here are 26 USC 402(g), 414(v) (including (v)(7)(A) and the final regulations, 90 FR 44527), 415(c), 401(a)(17) and 223(b). Nothing is copied from the IRS tables beyond the numbers.

## Use

```
python3 -B -m deferral_limit_check [--json] FILE...
```

A file has `year` (2026 or 2027), `birth_date`, `prior_year_box3_wages_this_employer` (cents or null), `plan` (`match` tiers of `rate` and `up_to_pct`, `match_basis` `per_pay` or `annual_true_up`, `deemed_roth_catch_up`), `paychecks` (`date`, `gross_comp`, `pretax`, `roth`, `after_tax`, `employer_match`, in date order), optional `hsa` and optional `stated` (the values to check; null means not stated). Money is whole cents. Exit 1 if any finding is an `error`, else 0, and 2 for invalid input (bad JSON, a year not in `limits.json`, an unknown key, a negative or non-integer amount, dates out of order).

## Checks

- `deferral-cap`: pre-tax plus Roth deferrals are added up paycheck by paycheck. The first dollars up to 402(g) are base deferrals. The next dollars are catch-up, up to the age-50 amount, or the larger age 60 to 63 amount, using the age on December 31 (under 50 gets none, and 64 or older goes back to the age-50 amount). Elective deferrals that push annual additions over the applicable 415(c) limit also count as catch-up up to the remaining catch-up limit. Anything above the deferral cap is an `error` on the paycheck that causes it.
- `roth-catch-up`: required when last year's Box 3 wages from this employer strictly exceed the threshold in the year's row. Pre-tax catch-up (catch-up dollars come from Roth first within a paycheck, and from remaining Roth deferrals for 415(c)-triggered catch-up) is an `error` over 250.00 and a `warning` at 250.00 or less (no correction), unless the plan deems catch-ups Roth. 2026 is under the good-faith standard and 2027 under the final regulations.
- `annual-additions`: deferrals without catch-up, employer match and after-tax money must not exceed the lower of the 415(c) limit and total compensation. Match is recomputed on pay up to 401(a)(17) year to date; for `annual_true_up` plans the shortfall is the annual formula match minus the match paid, never below zero.
- `hsa-limit`: one twelfth of the self-only or family limit for each month with coverage on the first of the month, plus the 1,000 catch-up for covered months at age 55 on December 31. The last-month rule uses the greater of December's full-year coverage and the month-by-month amount; `testing_period_lost_month` gives the includible amount (actual non-excess contributions minus the month-by-month limit, floored at zero). `spouse_family_share` splits the family limit, not the catch-up.

## Limits

Not modeled: 457(b) special catch-up and coordination, 403(b) 15-year catch-up, successor-employer wage rules, SIMPLE plans, IRA limits, FICA, W-2 generation, excess-deferral earnings and nondiscrimination testing.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/deferral-limit-check/issues) or start a [discussion](https://github.com/bde-labs/deferral-limit-check/discussions). Run `bash check` from the repository root to verify all tests offline.
