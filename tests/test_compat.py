"""Python 3.10 compatibility.

The build originally used ``enum.StrEnum``, which only exists in 3.11+. On a 3.10
interpreter that is an ImportError at startup, so the shim in
``app.core.compat`` is what the application now imports.

These tests run the *fallback* implementation on any interpreter — including
3.11/3.12 — so the 3.10 code path is exercised by CI rather than being taken on
trust. They also assert the behaviour that would silently corrupt data if it
were wrong: what ends up in a database column.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.core.compat import StrEnum, legacy_str_enum
from app.workflows.state import ApprovalDecision, WorkflowStatus

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _define(enum_class):
    """Build a small enum with the given base so both implementations are compared."""

    class Sample(enum_class):
        PENDING = "pending"
        DONE = "done"

    return Sample


@pytest.mark.parametrize("enum_class", [StrEnum, legacy_str_enum()])
def test_string_behaviour_is_identical(enum_class):
    sample = _define(enum_class)

    assert str(sample.PENDING) == "pending"
    assert f"{sample.PENDING}" == "pending"
    assert str.__str__(sample.PENDING) == "pending"
    assert f"{sample.PENDING:>10}" == "   pending"
    assert sample.PENDING == "pending"
    assert sample.PENDING.value == "pending"
    assert sample.PENDING in ("pending", "done")


@pytest.mark.parametrize("enum_class", [StrEnum, legacy_str_enum()])
def test_members_are_hashable_and_lookup_by_value(enum_class):
    sample = _define(enum_class)
    assert {sample.PENDING: 1}[sample.PENDING] == 1
    assert sample("pending") is sample.PENDING
    assert isinstance(sample.PENDING, str)


@pytest.mark.parametrize("enum_class", [StrEnum, legacy_str_enum()])
def test_database_binding_stores_the_value_not_the_member_name(enum_class):
    """The failure mode this guards against: a column containing 'Sample.DONE'."""
    import sqlite3

    sample = _define(enum_class)
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE t (status TEXT)")
    connection.execute("INSERT INTO t VALUES (?)", (sample.DONE,))
    stored = connection.execute("SELECT status FROM t").fetchone()[0]
    connection.close()

    assert stored == "done"


def test_workflow_status_uses_the_compatible_enum():
    assert str(WorkflowStatus.AWAITING_APPROVAL) == "awaiting_approval"
    assert WorkflowStatus.APPROVED == "approved"
    assert [status.value for status in WorkflowStatus] == [
        "draft", "awaiting_approval", "approved", "rejected",
        "changes_requested", "executing", "completed", "failed",
    ]


def test_approval_decision_values():
    assert str(ApprovalDecision.PENDING) == "pending"
    assert ApprovalDecision.CHANGES_REQUESTED.value == "changes_requested"


def test_every_module_that_touches_enum_imports_cleanly():
    """Importing the app must never depend on a 3.11-only stdlib name."""
    import importlib

    for module in (
        "app.core.compat",
        "app.workflows.state",
        "app.workflows.orchestrator",
        "app.api.routes.workflows",
        "app.main",
    ):
        importlib.import_module(module)


def test_compat_does_not_import_str_enum_at_module_scope():
    """``from enum import StrEnum`` must live inside the guarded import only.

    A module-level import is exactly what broke startup on 3.10, so this checks
    the AST rather than trusting the layout of the file.
    """
    import ast
    import inspect

    from app.core import compat

    tree = ast.parse(inspect.getsource(compat))
    for node in tree.body:  # top level only
        if isinstance(node, ast.ImportFrom) and node.module == "enum":
            imported = {alias.name for alias in node.names}
            assert "StrEnum" not in imported, (
                "StrEnum must be imported inside the try block, not at module scope"
            )


def test_app_starts_on_the_legacy_enum_path():
    """Force the 3.10 implementation and boot the whole application with it.

    Deleting ``enum.StrEnum`` is not a valid simulation: Python 3.12's own
    ``http.client`` imports it, so the standard library breaks first. Instead the
    compat module is pinned to the legacy class *before* the app is imported —
    which is what a 3.10 interpreter resolves to — and the API is exercised end
    to end, including what lands in the database.

    Runs in a subprocess so the pin cannot leak into other tests.
    """
    import subprocess
    import sys
    import textwrap

    script = textwrap.dedent(
        """
        import app.core.compat as compat

        # Pin the 3.10 implementation before anything imports it.
        compat.StrEnum = compat.legacy_str_enum()

        import app.workflows.state as state
        assert state.WorkflowStatus.__mro__[1].__name__ == "_StrEnum", \\
            state.WorkflowStatus.__mro__
        assert str(state.WorkflowStatus.AWAITING_APPROVAL) == "awaiting_approval"

        import app.main  # the import that raised ImportError before the fix
        from fastapi.testclient import TestClient

        user_id = None
        with TestClient(app.main.create_app()) as client:
            health = client.get("/api/v1/health")
            assert health.status_code == 200, health.text

            registered = client.post(
                "/api/v1/auth/register",
                json={"email": "legacy@example.com", "password": "Passw0rd123"},
            )
            assert registered.status_code in (200, 201), registered.text
            user_id = registered.json()["user"]["id"]

        # A workflow written through the legacy enum must store a plain string.
        from sqlalchemy import text

        from app.db.database import SessionLocal
        from app.db.models import Workflow

        session = SessionLocal()
        session.add(Workflow(user_id=user_id, title="legacy check",
                             status=state.WorkflowStatus.AWAITING_APPROVAL))
        session.commit()
        stored = session.execute(text("SELECT status FROM workflows LIMIT 1")).scalar_one()
        session.close()
        assert stored == "awaiting_approval", stored

        print("OK")
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True, timeout=180, cwd=str(PROJECT_ROOT),
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert "OK" in result.stdout
