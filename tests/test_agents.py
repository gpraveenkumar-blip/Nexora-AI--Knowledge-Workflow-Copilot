"""Tool registry, policy enforcement and the agent loop.

The LLM is faked; everything else — schema validation, permission checks, tool
execution, iteration limits and tracing — is the real code.
"""
from __future__ import annotations

import pytest

from app.agents.graph import AgentRuntime, engine_name, make_initial_state, run_graph
from app.agents.policy import ApprovalGate, ToolPolicy
from app.agents.registry import ToolContext, execute_tool, registry, validate_arguments
from app.agents.tools import register_builtin_tools
from app.agents.tools.calculator import safe_evaluate
from app.core.errors import ToolPermissionError, ValidationError
from app.llm.schemas import LLMResponse, ToolCall, Usage


@pytest.fixture(autouse=True)
def _tools():
    register_builtin_tools()


# -------------------------------------------------------------- calculator
@pytest.mark.parametrize("expression,expected", [
    ("2+2", 4), ("(1500*12)/100", 180.0), ("2**10", 1024),
    ("sqrt(81)", 9.0), ("max(3, 9, 4)", 9), ("-5 + 3", -2),
])
def test_calculator_evaluates_arithmetic(expression, expected):
    assert safe_evaluate(expression) == expected


@pytest.mark.parametrize("expression", [
    "__import__('os').system('rm -rf /')",
    "open('/etc/passwd').read()",
    "eval('2+2')",
    "lambda: 1",
    "x = 5",
    "2**999",
    "1/0",
])
def test_calculator_refuses_anything_that_is_not_arithmetic(expression):
    with pytest.raises(ValueError):
        safe_evaluate(expression)


def test_calculator_rejects_overlong_input():
    with pytest.raises(ValueError):
        safe_evaluate("1+" * 200 + "1")


# ---------------------------------------------------------- schema validation
def test_schema_validation_accepts_valid_arguments():
    schema = {"type": "object", "properties": {"x": {"type": "integer", "minimum": 1}},
              "required": ["x"]}
    assert validate_arguments(schema, {"x": 3}) == {"x": 3}


def test_schema_validation_rejects_missing_required():
    schema = {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"]}
    with pytest.raises(ValidationError) as excinfo:
        validate_arguments(schema, {})
    assert "Missing required argument" in excinfo.value.message


def test_schema_validation_rejects_wrong_type_and_booleans_as_ints():
    schema = {"type": "object", "properties": {"x": {"type": "integer"}}}
    with pytest.raises(ValidationError):
        validate_arguments(schema, {"x": "three"})
    with pytest.raises(ValidationError):
        validate_arguments(schema, {"x": True})


def test_schema_validation_rejects_out_of_range_and_bad_enum():
    schema = {"type": "object", "properties": {"n": {"type": "integer", "maximum": 5},
                                              "p": {"type": "string", "enum": ["low", "high"]}}}
    with pytest.raises(ValidationError):
        validate_arguments(schema, {"n": 9})
    with pytest.raises(ValidationError):
        validate_arguments(schema, {"p": "medium"})


def test_schema_validation_rejects_unknown_arguments_when_forbidden():
    schema = {"type": "object", "properties": {"a": {"type": "string"}},
              "additionalProperties": False}
    with pytest.raises(ValidationError):
        validate_arguments(schema, {"a": "x", "b": "y"})


# ------------------------------------------------------------------- policy
def test_registry_contains_the_required_tools():
    required = {"calculator", "current_date_time", "search_documents",
                "search_knowledge_base", "summarize_documents", "create_task",
                "create_workflow"}
    assert required <= set(registry.names())


def test_every_tool_declares_a_complete_contract():
    for tool in registry.all():
        payload = tool.as_dict()
        assert payload["description"], f"{tool.name} needs a description"
        assert payload["input_schema"].get("type") == "object"
        assert payload["output_schema"]
        assert payload["risk_level"] in {"low", "medium", "high"}
        assert payload["permissions"], f"{tool.name} must declare permissions"


def test_policy_blocks_high_risk_tools_for_a_user():
    policy = ToolPolicy.for_user("user")
    with pytest.raises(ToolPermissionError) as excinfo:
        policy.check("send_email", ["external:write"], "high")
    assert "above the limit" in excinfo.value.message


def test_policy_blocks_missing_permissions():
    policy = ToolPolicy.for_user("user")
    with pytest.raises(ToolPermissionError):
        policy.check("dangerous", ["external:write"], "low")


def test_approval_gate_blocks_high_risk_execution():
    gate = ApprovalGate(approved=False)
    with pytest.raises(ToolPermissionError):
        gate.require("send_email", "high")
    ApprovalGate(approved=True).require("send_email", "high")  # does not raise


# ------------------------------------------------------------ tool execution
async def test_tool_executes_and_reports_success(db, user):
    context = ToolContext(db=db, user=user)
    outcome = await execute_tool("calculator", {"expression": "12*12"}, context,
                                ToolPolicy.for_user(user.role))
    assert outcome["ok"] is True
    assert outcome["result"]["result"] == 144
    assert outcome["record"]["latency_ms"] >= 0


async def test_tool_failure_is_returned_not_raised(db, user):
    context = ToolContext(db=db, user=user)
    outcome = await execute_tool("calculator", {"expression": "1/0"}, context,
                                ToolPolicy.for_user(user.role))
    assert outcome["ok"] is False
    assert "Division by zero" in outcome["error"]


async def test_unknown_tool_is_rejected(db, user):
    context = ToolContext(db=db, user=user)
    outcome = await execute_tool("delete_everything", {}, context,
                                 ToolPolicy.for_user(user.role))
    assert outcome["ok"] is False
    assert outcome["error_code"] == "validation_error"


async def test_create_task_writes_a_real_row(db, user):
    from app.db.models import Task

    context = ToolContext(db=db, user=user)
    outcome = await execute_tool(
        "create_task",
        {"title": "Review the vendor SLA", "priority": "high", "owner": "ops"},
        context, ToolPolicy.for_user(user.role),
    )
    assert outcome["ok"] is True
    task = db.get(Task, outcome["result"]["task_id"])
    assert task is not None and task.title == "Review the vendor SLA"
    assert task.status == "open"


async def test_create_workflow_leaves_it_awaiting_approval(db, user):
    from app.db.models import Workflow

    context = ToolContext(db=db, user=user)
    outcome = await execute_tool(
        "create_workflow",
        {"title": "Q3 review", "summary": "Review the vendor terms",
         "actions": [{"type": "task", "title": "Read the SLA"}]},
        context, ToolPolicy.for_user(user.role),
    )
    assert outcome["ok"] is True
    workflow = db.get(Workflow, outcome["result"]["workflow_id"])
    assert workflow.status == "awaiting_approval"
    assert "Nothing has been executed" in outcome["result"]["message"]


# --------------------------------------------------------------- agent loop
class ScriptedProvider:
    """Returns a prepared sequence of responses, one per model call."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self.responses = responses
        self.calls = 0

    async def chat(self, request):
        self.calls += 1
        return self.responses[min(self.calls - 1, len(self.responses) - 1)]

    async def aclose(self) -> None:
        return None


def response(text: str, tool_calls=None) -> LLMResponse:
    return LLMResponse(text=text, provider="groq", model="fake", tool_calls=tool_calls or [],
                       usage=Usage(input_tokens=10, output_tokens=5))


async def test_agent_calls_a_tool_then_answers(db, user):
    provider = ScriptedProvider([
        response("", [ToolCall(id="1", name="calculator", arguments={"expression": "6*7"})]),
        response("The answer is 42."),
    ])
    runtime = AgentRuntime(
        db=db, user=user, provider=provider, config=type("C", (), {"model": "fake"})(),
        policy=ToolPolicy.for_user(user.role),
        tool_context=ToolContext(db=db, user=user), max_iterations=4,
    )
    state = await run_graph(runtime, make_initial_state("What is 6*7?", 4))

    assert state["final_answer"] == "The answer is 42."
    assert state["tools_used"] == ["calculator"]
    assert provider.calls == 2
    tool_records = [step for step in state["trace"] if step["type"] == "tool_call"]
    assert tool_records and tool_records[0]["ok"] is True


async def test_agent_stops_at_the_iteration_limit(db, user):
    call = ToolCall(id="1", name="current_date_time", arguments={})
    provider = ScriptedProvider([response("", [call])] * 6)
    runtime = AgentRuntime(
        db=db, user=user, provider=provider, config=type("C", (), {"model": "fake"})(),
        policy=ToolPolicy.for_user(user.role),
        tool_context=ToolContext(db=db, user=user), max_iterations=3,
    )
    state = await run_graph(runtime, make_initial_state("loop forever", 3))
    assert state["iterations"] <= 3
    assert provider.calls <= 3


async def test_agent_records_a_model_error_instead_of_crashing(db, user):
    class Broken:
        async def chat(self, request):
            raise RuntimeError("provider exploded")

        async def aclose(self):
            return None

    runtime = AgentRuntime(
        db=db, user=user, provider=Broken(), config=type("C", (), {"model": "fake"})(),
        policy=ToolPolicy.for_user(user.role), tool_context=ToolContext(db=db, user=user),
        max_iterations=2,
    )
    state = await run_graph(runtime, make_initial_state("anything", 2))
    assert "provider exploded" in state["error"]


def test_agent_engine_is_reported():
    assert engine_name() in {"langgraph", "builtin-async-loop"}


async def test_run_agent_persists_an_execution(db, user, monkeypatch):
    from app.agents import runner
    from app.db.models import AgentExecution
    from app.services import llm_gateway

    provider = ScriptedProvider([
        response("", [ToolCall(id="1", name="calculator", arguments={"expression": "2+2"})]),
        response("It is 4."),
    ])
    monkeypatch.setattr(llm_gateway, "create_provider", lambda *a, **k: provider)

    execution = await runner.run_agent(db, user, task="What is 2+2?", agent="analyst")
    assert execution.status == "completed"
    assert execution.answer == "It is 4."
    assert "calculator" in execution.tools_used

    stored = db.get(AgentExecution, execution.id)
    assert stored is not None and stored.trace


async def test_run_agent_without_a_provider_is_a_configuration_error(db, user, monkeypatch):
    from app.agents import runner
    from app.core.config import settings
    from app.core.errors import LLMNotConfiguredError

    monkeypatch.setattr(settings, "llm_api_key", "")
    with pytest.raises(LLMNotConfiguredError):
        await runner.run_agent(db, user, task="anything at all")
