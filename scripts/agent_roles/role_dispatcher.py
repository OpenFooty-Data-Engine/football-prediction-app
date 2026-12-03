"""Thin input-normalizing adapter for the trusted cloud-agent role policy."""

from scripts.cloud_agent.role_contract import (
    Action,
    Role,
    permits as _trusted_permits,
)


def permits(role: Role | str, action: Action | str) -> bool:
    """Normalize inputs, then delegate authorization exclusively to the trusted policy."""
    try:
        normalized_role = role if isinstance(role, Role) else Role(role)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Unknown role: {role}") from exc

    try:
        normalized_action = action if isinstance(action, Action) else Action(action)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Unknown action: {action}") from exc

    return _trusted_permits(normalized_role, normalized_action)
