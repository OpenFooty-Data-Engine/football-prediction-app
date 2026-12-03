from enum import Enum, auto
from typing import Dict, List, Any, Optional

class Role(Enum):
    ENGINEERING = auto()
    AUDITOR = auto()
    EVIDENCE_REVIEW = auto()
    OWNER = auto()

class Action(Enum):
    PROPOSE_PATCH = auto()
    PUBLISH_PR = auto()
    APPROVE_PR = auto()
    MERGE_PR = auto()
    READ_ONLY_INSPECT = auto()

class RoleContract:
    """Defines the immutable capability matrix for agent roles."""
    def __init__(self):
        # Contract: Auditor is read-only. Engineering can propose/publish.
        # Evidence-review is a pause-state role, cannot mutate code.
        self._permits = {
            Role.ENGINEERING: {
                Action.PROPOSE_PATCH, 
                Action.PUBLISH_PR, 
                Action.READ_ONLY_INSPECT
            },
            Role.AUDITOR: {
                Action.READ_ONLY_INSPECT
            },
            Role.EVIDENCE_REVIEW: {
                Action.READ_ONLY_INSPECT
            },
            Role.OWNER: {
                Action.PROPOSE_PATCH, 
                Action.PUBLISH_PR, 
                Action.APPROVE_PR, 
                Action.MERGE_PR, 
                Action.READ_ONLY_INSPECT
            }
        }

    def permits(self, role: Role, action: Action) -> bool:
        return action in self._permits.get(role, set())

class RoleDispatcher:
    """Dispatches tasks to roles while enforcing the RoleContract."""
    def __init__(self, contract: RoleContract):
        self.contract = contract

    def dispatch_action(self, actor_role: Role, action: Action, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validates if the actor has permission to perform the action.
        Fails closed if permission is not explicitly granted.
        """
        if not self.contract.permits(actor_role, action):
            return {
                "status": "REJECTED",
                "reason": f"Role {actor_role.name} does not have permission for {action.name}",
                "actor": actor_role.name,
                "action": action.name
            }

        # In a real implementation, this would trigger the specific role's workflow/queue.
        # For this dispatcher, we simulate a successful handoff.
        return {
            "status": "ACCEPTED",
            "actor": actor_role.name,
            "action": action.name,
            "context_id": context.get("id", "unknown")
        }
