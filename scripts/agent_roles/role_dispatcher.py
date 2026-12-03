from enum import Enum
from typing import Any, Dict

class Role(Enum):
    ENGINEERING = "engineering"
    AUDITOR = "auditor"
    EVIDENCE_REVIEW = "evidence_review"

class Action(Enum):
    PROPOSE = "propose"
    AUDIT = "audit"
    REVIEW = "review"
    NOTIFY = "notify"

# Trusted authorization source
_PERMITS = {
    Role.ENGINEERING: {Action.PROPOSE, Action.NOTIFY},
    Role.AUDITOR: {Action.AUDIT, Action.NOTIFY},
    Role.EVIDENCE_REVIEW: {Action.REVIEW, Action.NOTIFY},
}

def permits(role_str: str, action_str: str) -> bool:
    """
    Validates if a given role and action are authorized.
    Fails closed on any unknown input.
    """
    # 1. Validate Role
    try:
        role = Role(role_str)
    except ValueError:
        raise ValueError(f"Unknown role: {role_str}")

    # 2. Validate Action
    try:
        action = Action(action_str)
    except ValueError:
        raise ValueError(f"Unknown action: {action_str}")

    # 3. Check Authorization
    return action in _PERMITS.get(role, set())
