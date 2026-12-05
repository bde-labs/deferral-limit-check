from typing import Any, Dict, List

from .additions import check_additions
from .deferral import check_cap, check_roth, split_deferrals
from .hsa import check_hsa
from .model import Finding


def audit(name: str, emp: Dict[str, Any]) -> List[Finding]:
    split = split_deferrals(emp)
    out: List[Finding] = []
    out.extend(check_cap(name, emp, split))
    out.extend(check_roth(name, emp, split))
    out.extend(check_additions(name, emp, split["catch"]))
    out.extend(check_hsa(name, emp))
    return out
