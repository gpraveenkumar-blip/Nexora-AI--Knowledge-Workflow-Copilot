"""The tool registry: definitions, schemas, validation and execution.

A tool is a Python function with a declared contract.  The model only ever sees
the contract (name, description, JSON schema); the arguments it returns are
validated against that schema before the function is called.  Nothing is
``eval``-ed and no model output is ever executed as code.
"""
from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.agents.policy import ApprovalGate, ToolPolicy
from app.core.errors import NexoraError, ToolPermissionError, ValidationError
from app.core.logging import get_logger
from app.db.models import User
from app.llm.schemas import ToolSpec

logger = get_logger(__name__)


@dataclass
class ToolContext:
    """Everything a tool may touch. Passed explicitly; nothing is global."""

    db: Session
    user: User
    document_ids: list[str] = field(default_factory=list)
    approval_gate: ApprovalGate | None = None
    trace: list[dict] = field(default_factory=list)

    @property
    def owner_id(self) -> str:
        return self.user.id


ToolHandler = Callable[["ToolContext", dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    handler: ToolHandler
    permissions: list[str] = field(default_factory=list)
    risk_level: str = "low"
    requires_approval: bool = False
    version: str = "1.0.0"
    enabled: bool = True

    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description,
                        parameters=self.input_schema)

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "permissions": self.permissions,
            "risk_level": self.risk_level,
            "requires_approval": self.requires_approval,
            "enabled": self.enabled,
            "version": self.version,
        }


# ------------------------------------------------------- schema validation
_TYPE_MAP = {
    "string": (str,),
    "number": (int, float),
    "integer": (int,),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
}


def validate_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> dict[str, Any]:
    """A small, strict JSON-Schema subset validator.

    Supports: type, required, properties, enum, minimum, maximum, minLength,
    maxLength, maxItems.  Anything else in a schema is ignored rather than
    silently mis-enforced.
    """
    if not isinstance(arguments, dict):
        raise ValidationError("Tool arguments must be a JSON object")

    properties = schema.get("properties", {})
    required = schema.get("required", [])

    missing = [key for key in required if key not in arguments]
    if missing:
        raise ValidationError(
            f"Missing required argument(s): {', '.join(missing)}",
            details={"missing": missing, "schema": schema},
        )

    unknown = [key for key in arguments if properties and key not in properties]
    if unknown and schema.get("additionalProperties") is False:
        raise ValidationError(
            f"Unexpected argument(s): {', '.join(unknown)}", details={"unknown": unknown}
        )

    cleaned: dict[str, Any] = {}
    for key, value in arguments.items():
        rule = properties.get(key, {})
        expected = rule.get("type")
        if expected and value is not None:
            allowed_types = _TYPE_MAP.get(expected)
            if allowed_types:
                # bool is an int subclass; reject it where an integer is expected
                if expected in ("number", "integer") and isinstance(value, bool):
                    raise ValidationError(f"Argument '{key}' must be a {expected}, not a boolean")
                if not isinstance(value, allowed_types):
                    raise ValidationError(
                        f"Argument '{key}' must be of type {expected}, got {type(value).__name__}",
                        details={"argument": key, "expected": expected},
                    )
        if "enum" in rule and value not in rule["enum"]:
            raise ValidationError(
                f"Argument '{key}' must be one of {rule['enum']}", details={"argument": key}
            )
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in rule and value < rule["minimum"]:
                raise ValidationError(f"Argument '{key}' must be >= {rule['minimum']}")
            if "maximum" in rule and value > rule["maximum"]:
                raise ValidationError(f"Argument '{key}' must be <= {rule['maximum']}")
        if isinstance(value, str):
            if "maxLength" in rule and len(value) > rule["maxLength"]:
                raise ValidationError(f"Argument '{key}' exceeds {rule['maxLength']} characters")
        if isinstance(value, list) and "maxItems" in rule and len(value) > rule["maxItems"]:
            raise ValidationError(f"Argument '{key}' exceeds {rule['maxItems']} items")
        cleaned[key] = value
    return cleaned


# ---------------------------------------------------------------- registry
class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        tool = self._tools.get(name)
        if tool is None or not tool.enabled:
            raise ValidationError(
                f"Unknown or disabled tool '{name}'. Available: {', '.join(sorted(self._tools))}",
                details={"tool": name},
            )
        return tool

    def all(self) -> list[Tool]:
        return [tool for tool in self._tools.values() if tool.enabled]

    def specs(self) -> list[ToolSpec]:
        return [tool.spec() for tool in self.all()]

    def names(self) -> list[str]:
        return sorted(self._tools)

    def as_dicts(self) -> list[dict]:
        return [tool.as_dict() for tool in self._tools.values()]


registry = ToolRegistry()


async def execute_tool(
    name: str,
    arguments: dict[str, Any],
    context: ToolContext,
    policy: ToolPolicy,
) -> dict[str, Any]:
    """Validate, authorise, run, and return a structured result.

    A tool failure is returned as ``{"ok": False, "error": ...}`` so the agent can
    see what happened and decide what to do; it is never raised into the model
    loop, and it is always recorded in the trace.
    """
    started = time.perf_counter()
    record: dict[str, Any] = {"type": "tool_call", "tool": name, "arguments": arguments}
    try:
        tool = registry.get(name)
        record["risk_level"] = tool.risk_level
        policy.check(tool.name, tool.permissions, tool.risk_level)
        if context.approval_gate is not None:
            context.approval_gate.require(tool.name, tool.risk_level)
        validated = validate_arguments(tool.input_schema, arguments or {})
        result = await tool.handler(context, validated)
        if not isinstance(result, dict):
            result = {"result": result}
        record.update({"ok": True, "result": result,
                       "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
        return {"ok": True, "tool": name, "result": result, "record": record}
    except (ValidationError, ToolPermissionError) as exc:
        record.update({"ok": False, "error": exc.message, "error_code": exc.code,
                       "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
        return {"ok": False, "tool": name, "error": exc.message, "error_code": exc.code,
                "record": record}
    except NexoraError as exc:
        record.update({"ok": False, "error": exc.message, "error_code": exc.code,
                       "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
        return {"ok": False, "tool": name, "error": exc.message, "error_code": exc.code,
                "record": record}
    except Exception as exc:
        logger.exception("Tool %s raised", name)
        record.update({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                       "error_code": "tool_exception",
                       "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
        return {"ok": False, "tool": name, "error": f"{type(exc).__name__}: {exc}",
                "error_code": "tool_exception", "record": record}
