"""NEXORA AI — Streamlit entry point.

Run with:  streamlit run frontend/app.py

The app is a thin client over the FastAPI backend: it holds a JWT, calls the API
for everything, and renders the backend's own numbers. Navigation cleanly
separates the User Workspace from the Admin & Observability Console.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from frontend.components import art  # noqa: E402
from frontend.components.sidebar import (  # noqa: E402
    brand_block,
    developer_mode_block,
    system_block,
    user_block,
)
from frontend.components.states import alert  # noqa: E402
from frontend.components.styles import inject_styles  # noqa: E402
from frontend.config import APP_NAME, APP_TAGLINE  # noqa: E402
from frontend.services import auth_service, settings_service, workflow_service  # noqa: E402
from frontend.services.api_client import ApiClient  # noqa: E402
from frontend.utils.error_handler import show_error  # noqa: E402
from frontend.utils.navigation import record_visit, resolve_page_path  # noqa: E402
from frontend.utils.session import init_state, is_authenticated, sign_in  # noqa: E402

st.set_page_config(
    page_title=APP_NAME,
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def _build_pages(is_admin: bool) -> tuple[dict, dict[str, st.Page]]:
    p_overview = st.Page(
        "pages/overview.py", title="Dashboard", icon=":material/grid_view:",
        url_path="dashboard", default=True,
    )
    p_assistant = st.Page(
        "pages/assistant.py", title="AI Assistant", icon=":material/forum:",
        url_path="assistant",
    )
    p_kb = st.Page(
        "pages/knowledge_base.py", title="Knowledge Base", icon=":material/library_books:",
        url_path="knowledge-base",
    )
    p_agents = st.Page(
        "pages/agents.py", title="AI Agents", icon=":material/smart_toy:",
        url_path="agents",
    )
    p_workflows = st.Page(
        "pages/workflows.py", title="Workflows", icon=":material/account_tree:",
        url_path="workflows",
    )
    p_approvals = st.Page(
        "pages/approvals.py", title="Approvals", icon=":material/verified_user:",
        url_path="approvals",
    )
    p_settings = st.Page(
        "pages/settings.py",
        title="Settings" if is_admin else "Account & Profile",
        icon=":material/settings:" if is_admin else ":material/manage_accounts:",
        url_path="settings",
    )
    p_help = st.Page(
        "pages/help_page.py", title="Help & Documentation", icon=":material/help:",
        url_path="help",
    )

    page_map: dict[str, st.Page] = {
        "pages/overview.py": p_overview,
        "pages/assistant.py": p_assistant,
        "pages/knowledge_base.py": p_kb,
        "pages/agents.py": p_agents,
        "pages/workflows.py": p_workflows,
        "pages/approvals.py": p_approvals,
        "pages/settings.py": p_settings,
        "pages/help_page.py": p_help,
    }

    pages: dict = {
        "User Workspace": [
            p_overview,
            p_assistant,
            p_kb,
            p_agents,
            p_workflows,
            p_approvals,
        ],
    }

    if is_admin:
        p_observability = st.Page(
            "pages/observability.py", title="Pipeline Trace & Observability",
            icon=":material/monitoring:", url_path="observability",
        )
        p_search = st.Page(
            "pages/search_explorer.py", title="Search Explorer", icon=":material/search:",
            url_path="search",
        )
        p_tools = st.Page(
            "pages/tool_registry.py", title="Tool Registry", icon=":material/handyman:",
            url_path="tools",
        )
        p_evals = st.Page(
            "pages/evaluations.py", title="Evaluations", icon=":material/rule:",
            url_path="evals",
        )
        p_activity = st.Page(
            "pages/activity.py", title="Activity History", icon=":material/history:",
            url_path="activity",
        )
        page_map.update({
            "pages/observability.py": p_observability,
            "pages/search_explorer.py": p_search,
            "pages/tool_registry.py": p_tools,
            "pages/evaluations.py": p_evals,
            "pages/activity.py": p_activity,
        })
        pages["Admin & Observability"] = [
            p_observability,
            p_search,
            p_tools,
            p_evals,
            p_activity,
            p_settings,
        ]
        pages["Support"] = [
            p_help,
        ]
    else:
        pages["Account"] = [
            p_settings,
            p_help,
        ]
    return pages, page_map


def _is_valid_email(value: str) -> bool:
    cleaned = (value or "").strip()
    return "@" in cleaned and "." in cleaned.split("@", 1)[-1] and len(cleaned) >= 5


def _sync_theme_after_login(token: str) -> None:
    """Apply the theme saved for this account.

    ``settings_service`` exposes ``appearance()``; calling a non-existent
    ``get_appearance()`` raised AttributeError, which the bare except swallowed,
    so a saved dark theme silently reverted to light on every sign-in.
    """
    try:
        authed = ApiClient(token=token)
        saved = settings_service.appearance(authed).get("theme")
        if saved in ("light", "dark"):
            st.session_state["theme"] = saved
    except Exception:
        pass


def _portal_authenticate(client: ApiClient, email: str, password: str, *, require_admin: bool) -> dict:
    """Authenticate through the dedicated role portal, with fallback to /auth/login."""
    cleaned_email = (email or "").strip().lower()
    try:
        payload = (
            auth_service.admin_login(client, cleaned_email, password)
            if require_admin
            else auth_service.user_login(client, cleaned_email, password)
        )
    except Exception as error:
        if getattr(error, "status_code", None) != 404:
            raise
        payload = auth_service.login(client, cleaned_email, password)

    role = (payload.get("user") or {}).get("role", "user")
    if require_admin and role != "admin":
        raise PermissionError(
            "Administrator privileges are required for Admin Login. Please use the User Login tab."
        )
    if not require_admin and role == "admin":
        raise PermissionError(
            "This is an Administrator account. Please sign in using the Admin Login tab."
        )
    return payload


def login_screen() -> None:
    """Cosmic dark-navy split sign-in screen with separate User Login & Admin Login portals."""
    client = ApiClient()
    try:
        config = auth_service.config(client)
    except Exception as error:
        show_error(error, context="Backend unavailable")
        st.stop()

    st.markdown(art.auth_backdrop(), unsafe_allow_html=True)
    st.markdown(art.inject_auth_css(), unsafe_allow_html=True)

    _, stage_col, form_col, _ = st.columns([0.18, 1.02, 1.12, 0.18], gap="large")

    with stage_col:
        st.markdown(
            f"""<div class="nx-auth-stage">
                  <div style="max-width:340px;margin:0 auto">{art.auth_globe_art()}</div>
                  <div class="nx-auth-stage-title">{APP_NAME}</div>
                  <div class="nx-auth-stage-sub">Smarter. Faster. Together.<br/>
                    Grounded RAG, tool-using AI agents, and human-approved workflows.</div>
                </div>""",
            unsafe_allow_html=True,
        )

    with form_col:
        with st.container(key="nxauthcard"):
            st.markdown(
                f"""<div class="nx-auth-card">
                      <div class="nx-auth-head">
                        <div class="nx-auth-logo">{art.LOGO_MARK}</div>
                        <div class="nx-auth-title">Welcome to {APP_NAME}</div>
                        <div class="nx-auth-sub">{APP_TAGLINE}</div>
                      </div>
                    </div>""",
                unsafe_allow_html=True,
            )

            if not config.get("auth_enabled", True):
                alert(
                    "Authentication is disabled on this backend (AUTH_ENABLED=false). "
                    "Choose whether to enter the User Workspace or the Admin Console.",
                    "warn",
                )
                u_col, a_col = st.columns(2, gap="small")
                with u_col:
                    if st.button("👤 Continue as User", key="local_user_btn", type="secondary", width="stretch"):
                        st.session_state.token = "local"
                        st.session_state.user = {
                            "email": "user@nexora.local",
                            "role": "user",
                            "full_name": "Workspace User",
                        }
                        st.rerun()
                with a_col:
                    with st.container(key="nxadminlogin"):
                        if st.button("🛡️ Continue as Admin", key="local_admin_btn", type="primary", width="stretch"):
                            st.session_state.token = "local"
                            st.session_state.user = {
                                "email": "admin@nexora.local",
                                "role": "admin",
                                "full_name": "Local Administrator",
                            }
                            st.rerun()
                return

            tab_user, tab_admin, tab_register = st.tabs([
                "👤 User Login",
                "🛡️ Admin Login",
                "✨ Create Account",
            ])

            with tab_user:
                st.markdown(
                    """<div class="nx-portal-banner nx-portal-banner--user">
                         <div>
                           <strong>User Workspace Portal</strong>
                           Sign in for AI Assistant, Knowledge Base, AI Agents, Workflows, and Approvals.
                         </div>
                       </div>""",
                    unsafe_allow_html=True,
                )
                show_user_pw = st.checkbox("Show password while typing", value=False, key="user_show_pw")
                with st.form("user_login_form"):
                    user_email = st.text_input(
                        "User Email",
                        key="user_login_email",
                        placeholder="you@company.com",
                    )
                    user_password = st.text_input(
                        "Password",
                        type="default" if show_user_pw else "password",
                        key="user_login_password",
                        placeholder="Enter your password",
                    )
                    user_submitted = st.form_submit_button(
                        "Sign in as User →",
                        type="primary",
                        width="stretch",
                    )
                if user_submitted:
                    if not _is_valid_email(user_email):
                        alert("Please enter a valid email address.", "warn")
                    elif not user_password:
                        alert("Please enter your password.", "warn")
                    else:
                        with st.spinner("Signing in…"):
                            try:
                                payload = _portal_authenticate(
                                    client, user_email, user_password, require_admin=False
                                )
                                sign_in(payload)
                                _sync_theme_after_login(payload.get("access_token", ""))
                                st.rerun()
                            except PermissionError as err:
                                alert(str(err), "warn")
                            except Exception as error:
                                show_error(error, context="User sign-in failed")

            with tab_admin:
                with st.container(key="nxadminlogin"):
                    st.markdown(
                        """<div class="nx-portal-banner nx-portal-banner--admin">
                             <div>
                               <strong>Administrator Console Portal</strong>
                               Restricted to admins. Unlocks LLM APIs, RAG Settings, Pipeline Trace &amp; Observability.
                             </div>
                           </div>""",
                        unsafe_allow_html=True,
                    )
                    show_admin_pw = st.checkbox("Show password while typing", value=False, key="admin_show_pw")
                    with st.form("admin_login_form"):
                        admin_email = st.text_input(
                            "Admin Email",
                            key="admin_login_email",
                            placeholder="admin@nexora.com",
                        )
                        admin_password = st.text_input(
                            "Admin Password",
                            type="default" if show_admin_pw else "password",
                            key="admin_login_password",
                            placeholder="Enter administrator password",
                        )
                        admin_submitted = st.form_submit_button(
                            "Sign in as Admin →",
                            type="primary",
                            width="stretch",
                        )
                    if admin_submitted:
                        if not _is_valid_email(admin_email):
                            alert("Please enter a valid administrator email address.", "warn")
                        elif not admin_password:
                            alert("Please enter your administrator password.", "warn")
                        else:
                            with st.spinner("Verifying administrator credentials…"):
                                try:
                                    payload = _portal_authenticate(
                                        client, admin_email, admin_password, require_admin=True
                                    )
                                    sign_in(payload)
                                    _sync_theme_after_login(payload.get("access_token", ""))
                                    st.rerun()
                                except PermissionError as err:
                                    alert(str(err), "err")
                                except Exception as error:
                                    show_error(error, context="Admin sign-in failed")

            with tab_register:
                if not config.get("allow_registration", True):
                    alert("Registration is closed on this deployment. Ask an administrator.", "info")
                else:
                    show_reg_pw = st.checkbox("Show passwords while typing", value=False, key="reg_show_pw")
                    with st.form("register_form"):
                        name = st.text_input("Full name", placeholder="Dr. Priya Sharma")
                        new_email = st.text_input(
                            "Work email",
                            key="reg_email",
                            placeholder="you@company.com",
                        )
                        new_password = st.text_input(
                            "Password",
                            type="default" if show_reg_pw else "password",
                            key="reg_password",
                            placeholder="At least 8 chars with letter & number",
                            help="At least 8 characters, with a letter and a number.",
                        )
                        confirm_password = st.text_input(
                            "Confirm password",
                            type="default" if show_reg_pw else "password",
                            key="reg_password_confirm",
                            placeholder="Re-enter your password to confirm",
                        )
                        created = st.form_submit_button(
                            "Create Account →",
                            type="primary",
                            width="stretch",
                        )
                    if created:
                        if not _is_valid_email(new_email):
                            alert("Please enter a valid email address.", "warn")
                        elif len(new_password) < 8 or new_password.isdigit() or new_password.isalpha():
                            alert("Password must be at least 8 characters with both letters and numbers.", "warn")
                        elif new_password != confirm_password:
                            alert("Passwords do not match. Please re-enter to confirm.", "warn")
                        else:
                            with st.spinner("Creating account…"):
                                try:
                                    payload = auth_service.register(
                                        client, new_email.strip().lower(), new_password, name.strip()
                                    )
                                    sign_in(payload)
                                    st.rerun()
                                except Exception as error:
                                    show_error(error, context="Registration failed")

            st.markdown(
                '<div class="nx-auth-foot">Standard accounts use <strong>User Login</strong> · '
                "Workspace administrators use <strong>Admin Login</strong>.</div>",
                unsafe_allow_html=True,
            )


def _pending_approvals(client: ApiClient) -> int:
    """Live count for the sidebar badge. Zero when the call fails."""
    try:
        return len(workflow_service.pending(client).get("workflows", []))
    except Exception:
        return 0


def main() -> None:
    init_state()
    theme = st.session_state.get("theme", "light")

    if not is_authenticated():
        inject_styles(theme)
        login_screen()
        return

    client = ApiClient(token=st.session_state.get("token", ""))
    pending = _pending_approvals(client)
    st.session_state["_nx_pending"] = pending
    inject_styles(theme, approval_badge=pending)

    current_user = st.session_state.get("user") or {}
    is_admin = current_user.get("role") == "admin"
    if not is_admin:
        st.session_state["developer_mode"] = False

    pages_dict, page_map = _build_pages(is_admin)
    st.session_state["_nx_pages"] = page_map

    with st.sidebar:
        brand_block()
        nav = st.navigation(pages_dict, position="sidebar")
        st.markdown('<div style="height:0.25rem"></div>', unsafe_allow_html=True)
        if is_admin:
            developer_mode_block()
            system_block(client)
        user_block(current_user)

    record_visit(resolve_page_path(nav))
    nav.run()


main()
