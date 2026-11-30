"""Voice assistant, theme sync and widget-skin regressions.

These cover the defects that made the UI unreadable or the voice bar useless:

* every ``service.function()`` the frontend calls must exist (a typo'd
  ``get_appearance`` silently kept dark mode from ever being applied);
* the widget skin must target the DOM Streamlit actually renders (1.67 dropped
  ``data-baseweb``, so the old selectors styled nothing and inputs stayed white);
* a primary button may never get a pale background with a white label;
* the voice component returns a transcript exactly once and de-duplicates the
  value Streamlit re-delivers on every rerun.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
COMPONENTS_CSS = (FRONTEND / "styles" / "components.css").read_text(encoding="utf-8")


# --------------------------------------------------------------- service wiring
def _service_functions(name: str) -> set[str]:
    tree = ast.parse((FRONTEND / "services" / f"{name}.py").read_text(encoding="utf-8"))
    names = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    names |= {
        target.id
        for node in tree.body if isinstance(node, ast.Assign)
        for target in node.targets if isinstance(target, ast.Name)
    }
    return names


def test_every_frontend_service_call_resolves():
    """A call to a non-existent service function fails at runtime, silently."""
    services = {path.stem for path in (FRONTEND / "services").glob("*.py")}
    available = {name: _service_functions(name) for name in services}

    missing: list[str] = []
    for path in FRONTEND.rglob("*.py"):
        if path.name == "__init__.py" or path.parent.name == "services":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        aliases = {
            alias.asname or alias.name: alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module and "services" in node.module
            for alias in node.names
        }
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if not isinstance(node.func.value, ast.Name):
                continue
            module = aliases.get(node.func.value.id)
            if module in available and node.func.attr not in available[module]:
                missing.append(f"{path.relative_to(ROOT)}:{node.lineno} {module}.{node.func.attr}()")
    assert not missing, "frontend calls service functions that do not exist: " + "; ".join(missing)


def test_theme_sync_uses_the_real_service_function():
    source = (FRONTEND / "app.py").read_text(encoding="utf-8")
    assert "settings_service.appearance(" in source
    assert "settings_service.get_appearance(" not in source


# ------------------------------------------------------------------ widget skin
def test_widget_skin_targets_the_streamlit_167_dom():
    for selector in (
        'data-testid="stTextInputRootElement"',
        'data-testid="stTextInputField"',
        'data-testid="stChatInputTextArea"',
        'data-testid="stChatInputSubmitButton"',
        'data-testid="stTab"',
        'data-testid="stBaseButton-primary"',
        'data-testid="stSelectbox"',
    ):
        assert selector in COMPONENTS_CSS, f"the skin does not style {selector}"


def test_widget_skin_has_no_dead_baseweb_selectors():
    # BaseWeb attributes are gone from Streamlit 1.67: styling them does nothing,
    # which is how white text ended up on a white input.
    assert "[data-baseweb" not in COMPONENTS_CSS


def test_primary_buttons_never_get_a_pale_hover_fill():
    """The white-blank button: a soft gradient hover under a white label."""
    hover_blocks = [
        block for block in COMPONENTS_CSS.split("}")
        if ":hover" in block and "stBaseButton-primary" in block
    ]
    assert hover_blocks, "primary buttons must define their own hover state"
    for block in hover_blocks:
        assert "grad-soft" not in block


def test_auth_alerts_are_solid_not_translucent():
    """The classic card uses a solid light alert with dark red text."""
    from frontend.components import art

    css = art.AUTH_CSS
    assert 'div[class*="st-key-nxauthcard"] [data-testid="stAlert"]' in css
    assert "background: #fef2f2" in css
    assert "color: #991b1b" in css
    assert "rgba(" not in css.split('[data-testid="stAlert"]')[1].split("}")[0]


# ------------------------------------------------------------- voice component
def test_voice_component_is_served_from_a_real_folder():
    folder = FRONTEND / "components" / "voice_component"
    index = folder / "index.html"
    assert index.exists(), "the voice component needs index.html"
    html = index.read_text(encoding="utf-8")
    for needle in (
        "streamlit:componentReady",
        "streamlit:setComponentValue",
        "streamlit:render",
        "SpeechRecognition",
        "speechSynthesis",
        "__nxVoiceEmit",
    ):
        assert needle in html, f"voice component is missing {needle}"


def test_voice_panel_returns_a_transcript_once(monkeypatch):
    from frontend.components import voice_ui

    payload = {"type": "ask", "text": "How many leave days?", "ts": 111, "lang": "en-IN"}
    monkeypatch.setattr(voice_ui, "_voice_component", lambda **kwargs: payload)
    monkeypatch.setattr(voice_ui.st, "session_state", {})

    assert voice_ui.voice_panel(key="t1") == "How many leave days?"
    # Streamlit re-delivers the same value on the next rerun: it must not re-ask.
    assert voice_ui.voice_panel(key="t1") is None
    # A newer utterance is a new question.
    monkeypatch.setattr(
        voice_ui, "_voice_component",
        lambda **kwargs: {"type": "ask", "text": "And sick leave?", "ts": 222},
    )
    assert voice_ui.voice_panel(key="t1") == "And sick leave?"


def test_voice_panel_persists_its_toggles(monkeypatch):
    from frontend.components import voice_ui

    state: dict = {}
    monkeypatch.setattr(voice_ui.st, "session_state", state)
    monkeypatch.setattr(
        voice_ui, "_voice_component",
        lambda **kwargs: {"type": "autospeak", "value": True, "ts": 5},
    )
    assert voice_ui.voice_panel(key="t2") is None
    assert state["_nx_voice_autospeak_t2"] is True

    monkeypatch.setattr(
        voice_ui, "_voice_component",
        lambda **kwargs: {"type": "lang", "value": "hi-IN", "ts": 6},
    )
    voice_ui.voice_panel(key="t2")
    assert state["_nx_voice_lang_t2"] == "hi-IN"


def test_voice_panel_survives_a_missing_value(monkeypatch):
    from frontend.components import voice_ui

    monkeypatch.setattr(voice_ui, "_voice_component", lambda **kwargs: None)
    monkeypatch.setattr(voice_ui.st, "session_state", {})
    assert voice_ui.voice_panel(key="t3") is None


@pytest.mark.parametrize("page", ["assistant.py", "agents.py"])
def test_pages_use_the_bidirectional_voice_bar(page: str):
    source = (FRONTEND / "views" / page).read_text(encoding="utf-8")
    assert "render_voice_assistant" in source
    assert "render_inline_voice_dock" not in source


# ------------------------------------------------------------ database startup
def test_wait_for_database_is_a_noop_for_sqlite():
    from app.db import database

    assert database.IS_SQLITE
    database.wait_for_database(timeout=0)   # must not raise or sleep


def test_wait_for_database_reports_the_host_instead_of_a_driver_traceback(monkeypatch):
    """An unreachable host must produce one readable RuntimeError, not a crash loop.

    A stub engine keeps the check independent of whether psycopg2 is installed —
    the behaviour under test is our retry loop and message, not the driver.
    """

    import pytest

    from app.db import database

    class _Unreachable:
        class url:  # noqa: N801 - mimics engine.url
            host = "nowhere.invalid"
            port = 5432

        def connect(self):
            raise RuntimeError('could not translate host name "nowhere.invalid"')

    monkeypatch.setattr(database, "IS_SQLITE", False)
    monkeypatch.setattr(database, "engine", _Unreachable())
    with pytest.raises(RuntimeError) as exc:
        database.wait_for_database(timeout=0.1, interval=0.05)
    message = str(exc.value)
    assert "nowhere.invalid" in message and "5432" in message
