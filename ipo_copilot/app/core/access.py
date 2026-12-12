"""Role-based access by confidentiality, and action permissions."""
from __future__ import annotations
from app.core.models import Confidentiality as C, Role as R

CLEARANCE = {R.ANALYST: {C.PUBLIC}, R.REVIEWER: {C.PUBLIC, C.INTERNAL}, R.APPROVER: {C.PUBLIC, C.INTERNAL, C.CONFIDENTIAL}}
PERMS = {
    "comment": {R.ANALYST, R.REVIEWER, R.APPROVER},
    "accept": {R.REVIEWER, R.APPROVER}, "correct": {R.REVIEWER, R.APPROVER},
    "resolve_conflict": {R.REVIEWER, R.APPROVER}, "set_observations": {R.REVIEWER, R.APPROVER}, "enter_scenario": {R.REVIEWER, R.APPROVER},
    "approve": {R.APPROVER}, "acknowledge_citation": {R.REVIEWER, R.APPROVER}, "export_audit": {R.REVIEWER, R.APPROVER},
}
MASK = "***MASKED***"


class Forbidden(PermissionError):
    pass


def require(role: R, action: str) -> None:
    if role not in PERMS[action]:
        raise Forbidden(f"role {role.value} may not {action}")


def can_view(role: R, conf: C) -> bool:
    return conf in CLEARANCE[role]


def mask(value, conf: C, role: R):
    return value if can_view(role, conf) else MASK
