"""Arithmetic, evaluated by walking a Python AST.

``eval`` is never called on model output.  Only numbers, the six arithmetic
operators and a short whitelist of maths functions are permitted, the expression
length is capped, and exponents are bounded so ``9**9**9`` cannot hang the
worker.
"""
from __future__ import annotations

import ast
import math
from typing import Any

from app.agents.registry import Tool, ToolContext

_BINARY = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
    ast.Pow: lambda a, b: a ** b,
}
_UNARY = {ast.UAdd: lambda a: +a, ast.USub: lambda a: -a}
_FUNCTIONS = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "floor": math.floor,
    "ceil": math.ceil,
}
_CONSTANTS = {"pi": math.pi, "e": math.e}
MAX_LENGTH = 200
MAX_EXPONENT = 64


def safe_evaluate(expression: str) -> float:
    """Evaluate a numeric expression or raise ``ValueError`` with a clear reason."""
    if not isinstance(expression, str) or not expression.strip():
        raise ValueError("The expression is empty")
    if len(expression) > MAX_LENGTH:
        raise ValueError(f"The expression is longer than {MAX_LENGTH} characters")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"'{expression}' is not a valid arithmetic expression") from exc

    def walk(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ValueError("Only numeric literals are allowed")
            return node.value
        if isinstance(node, ast.BinOp):
            operation = _BINARY.get(type(node.op))
            if operation is None:
                raise ValueError("Unsupported operator")
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
                raise ValueError(f"Exponent above {MAX_EXPONENT} is not allowed")
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ValueError("Division by zero")
            return operation(left, right)
        if isinstance(node, ast.UnaryOp):
            operation = _UNARY.get(type(node.op))
            if operation is None:
                raise ValueError("Unsupported unary operator")
            return operation(walk(node.operand))
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS:
                raise ValueError(
                    f"Only these functions are allowed: {', '.join(sorted(_FUNCTIONS))}"
                )
            if node.keywords:
                raise ValueError("Keyword arguments are not allowed")
            return _FUNCTIONS[node.func.id](*[walk(arg) for arg in node.args])
        if isinstance(node, ast.Name):
            if node.id in _CONSTANTS:
                return _CONSTANTS[node.id]
            raise ValueError(f"Unknown name '{node.id}'")
        raise ValueError(f"Unsupported expression element: {type(node).__name__}")

    result = walk(tree)
    if isinstance(result, bool) or not isinstance(result, (int, float)):
        raise ValueError("The expression did not evaluate to a number")
    if isinstance(result, float) and (math.isnan(result) or math.isinf(result)):
        raise ValueError("The result is not a finite number")
    return result


async def _handler(context: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    expression = arguments["expression"]
    value = safe_evaluate(expression)
    return {"expression": expression, "result": value}


CALCULATOR = Tool(
    name="calculator",
    description=(
        "Evaluate an arithmetic expression exactly. Use it for any calculation instead of "
        "doing mental arithmetic. Supports + - * / // % **, parentheses, and "
        "abs, round, min, max, sqrt, log, exp, floor, ceil, pi, e."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "expression": {
                "type": "string",
                "description": "A numeric expression, e.g. (1500*12)/100",
                "maxLength": 200,
            }
        },
        "required": ["expression"],
        "additionalProperties": False,
    },
    output_schema={
        "type": "object",
        "properties": {"expression": {"type": "string"}, "result": {"type": "number"}},
    },
    handler=_handler,
    permissions=["compute:arithmetic"],
    risk_level="low",
)
