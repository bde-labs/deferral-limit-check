import json
import sys
from typing import List

from .checks import audit
from .load import load_employee
from .model import Finding, InputError, count

USAGE = "expected [--json] FILE..."


def main(argv: List[str]) -> int:
    as_json = False
    files: List[str] = []
    try:
        for arg in argv:
            if arg == "--json" and not as_json:
                as_json = True
            elif arg == "" or arg.startswith("--"):
                raise InputError(USAGE)
            else:
                files.append(arg)
        if not files:
            raise InputError(USAGE)
        findings: List[Finding] = []
        for path in files:
            findings.extend(audit(path, load_employee(path)))
    except InputError as err:
        print("error: %s" % err, file=sys.stderr)
        return 2
    errors, warnings = count(findings, "error"), count(findings, "warning")
    if as_json:
        print(json.dumps({"files": len(files), "errors": errors, "warnings": warnings,
                          "findings": [f.as_dict() for f in findings]}, indent=2, sort_keys=True))
    else:
        for f in findings:
            print(f.line())
        print("files: %d, errors: %d, warnings: %d" % (len(files), errors, warnings))
    return 1 if errors else 0


def main_cli() -> int:
    return main(sys.argv[1:])
