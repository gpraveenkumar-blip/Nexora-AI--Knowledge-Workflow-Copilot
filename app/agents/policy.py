"""Tool permission policy.

Every tool declares what it touches and how risky it is.  The policy decides, per
request, whether the current user may run it.  A tool that is not in the registry
cannot be called at all — the strongest denial available is absence.

Risk levels
-----------
``low``     read-only or pure computation (calculator, clock, document search).
``medium``  writes inside NEXORA (creating a task or a workflow draft). Reversible.
``high``    would touch the outside world (email, payments, third-party APIs).
            Nothing at this level is implemented; if one is added it must be
            gated behind human approval before it can execute.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.core.errors import ToolPermissionError

RISK_ORDER = {"low": 0, "medium": 1, "high": 2}

PERMISSIONS = {
    "read:documents": "Search and read the caller's own documents",
    "read:knowledge_base": "Search the caller's knowledge base",
    "compute:arithmetic": "Evaluate arithmetic locally",
    "read:clock": "Read the server clock",
    "write:tasks": "Create task records inside NEXORA",
    "write:workflows": "Create workflow drafts inside NEXORA",
    "llm:generate": "Spend provider tokens on the caller's behalf",
    "external:write": "Perform an action outside NEXORA (never auto-executed)",
}


@dataclass
class ToolPolicy:
    """Who may run what, and how far the agent may go unattended."""

    user_role: str = "user"
    allowed_permissions: set[str] = field(default_factory=set)
    max_risk: str = "medium"
    allow_llm_tools: bool = True

    @classmethod
    def for_user(cls, role: str, allow_llm_tools: bool = True) -> ToolPolicy:
        base = {"read:documents", "read:knowledge_base", "compute:arithmetic", "read:clock"}
        if role == "admin":
            return cls(user_role=role,
                       allowed_permissions=base | {"write:tasks", "write:workflows", "llm:generate"},
                       max_risk="medium", allow_llm_tools=allow_llm_tools)
        return cls(user_role=role,
                   allowed_permissions=base | {"write:tasks", "write:workflows", "llm:generate"},
                   max_risk="medium", allow_llm_tools=allow_llm_tools)

    def check(self, tool_name: str, permissions: list[str], risk_level: str) -> None:
        """Raise :class:`ToolPermissionError` with the exact reason."""
        if RISK_ORDER.get(risk_level, 2) > RISK_ORDER.get(self.max_risk, 0):
            raise ToolPermissionError(
                f"Tool '{tool_name}' is classified {risk_level} risk, above the limit "
                f"({self.max_risk}) for role '{self.user_role}'. It requires human approval.",
                details={"tool": tool_name, "risk_level": risk_level},
            )
        missing = [permission for permission in permissions if permission not in self.allowed_permissions]
        if missing:
            raise ToolPermissionError(
                f"Role '{self.user_role}' lacks permission(s) {', '.join(missing)} for tool '{tool_name}'.",
                details={"tool": tool_name, "missing": missing},
            )
        if not self.allow_llm_tools and "llm:generate" in permissions:
            raise ToolPermissionError(
                f"Tool '{tool_name}' needs LLM generation, which is disabled for this request.",
                details={"tool": tool_name},
            )

    def as_dict(self) -> dict:
        return {
            "user_role": self.user_role,
            "allowed_permissions": sorted(self.allowed_permissions),
            "max_risk": self.max_risk,
            "allow_llm_tools": self.allow_llm_tools,
        }


class ApprovalGate:
    """Side effects at ``high`` risk must pass through here before executing."""

    def __init__(self, approved: bool = False) -> None:
        self.approved = approved

    def require(self, tool_name: str, risk_level: str) -> None:
        if risk_level == "high" and not self.approved:
            raise ToolPermissionError(
                f"Tool '{tool_name}' performs an external action and needs an approved "
                "workflow before it can run. Create a workflow and approve the draft first.",
                details={"tool": tool_name, "risk_level": risk_level},
            )
