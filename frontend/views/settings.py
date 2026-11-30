"""Page 12 — Admin Settings & User Account Profile.

- Regular users see **Account & Profile**: display name update, password change, and theme.
- Administrators see the full **Settings** suite: LLM providers, RAG tuning, profile & security,
  appearance, system diagnostics, and workspace data management.
"""
from __future__ import annotations

import streamlit as st

from frontend.components.header import top_bar
from frontend.components.layout import panel
from frontend.components.states import alert, kv_table, page_header, section
from frontend.services import auth_service, settings_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import ms, timestamp
from frontend.utils.session import ensure_session

_PROVIDER_BADGE = {
    "groq": ("G", "rose"),
    "gemini": ("✦", "indigo"),
    "openai": ("◎", "green"),
    "sarvam": ("S", "amber"),
    "openrouter": ("OR", "violet"),
    "together": ("T", "cyan"),
    "cerebras": ("C", "indigo"),
    "mistral": ("M", "amber"),
    "custom": ("⚙", "cyan"),
}


def _provider_cards(providers: list[dict]) -> None:
    """Reference-matched LLM provider card grid with active highlight ring."""
    for start in range(0, len(providers), 4):
        row = st.columns(4, gap="small")
        for column, item in zip(row, providers[start:start + 4], strict=False):
            with column:
                configured = item.get("configured")
                kind = "ok" if configured else "muted"
                label = "● Configured" if configured else "Not configured"
                active = bool(item.get("is_active") or item.get("is_effective"))
                active_cls = " nx-provider-card--active" if active else ""
                active_chip = '<span class="nx-badge nx-badge--info">Active</span>' if active else ""
                glyph, tone = _PROVIDER_BADGE.get(item.get("provider", ""), ("AI", "indigo"))
                st.markdown(
                    f"""<div class="nx-provider-card{active_cls}">
                          <div class="nx-provider-glyph nx-kpi-icon--{tone}">{glyph}</div>
                          <div style="font-weight:740;color:var(--nx-text);font-size:.9rem">
                            {item['label']}</div>
                          <div class="nx-hint" style="margin:.18rem 0 .5rem 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">
                            {item.get('model') or item.get('default_model') or 'custom model'}</div>
                          <div style="display:flex;justify-content:center;gap:.3rem;flex-wrap:wrap">
                            <span class="nx-badge nx-badge--{kind}">{label}</span>
                            {active_chip}
                          </div>
                        </div>""",
                    unsafe_allow_html=True,
                )
        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)


def _llm_tab(client, providers: list[dict], active: dict) -> None:
    with panel("LLM Providers", key="setproviders",
               subtitle="Select and configure your workspace LLM provider (keys encrypted at rest)",
               icon_name="sparkles"):
        _provider_cards(providers)

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    left, right = st.columns([1.35, 1.0], gap="medium")

    with left:
        with panel("Configure Provider", key="setform",
                   subtitle="Update model, base URL, or encrypted API key", icon_name="settings"):
            labels = {f"{item['label']} ({item['provider']})": item for item in providers}
            choice_label = st.selectbox("Provider", list(labels), key="settings_provider")
            choice = labels[choice_label]

            if choice.get("notes"):
                st.caption(choice["notes"])

            prov_key = choice["provider"]
            model_options = choice.get("models") or []
            col_a, col_b = st.columns(2)
            with col_a:
                if model_options:
                    model = st.selectbox("Model", model_options,
                                         index=model_options.index(choice["model"])
                                         if choice["model"] in model_options else 0,
                                         key=f"settings_model_{prov_key}")
                else:
                    model = st.text_input("Model id", value=choice.get("model", ""),
                                          key=f"settings_model_free_{prov_key}")
            with col_b:
                base_url = st.text_input(
                    "Base URL", value=choice.get("base_url", ""), key=f"settings_base_url_{prov_key}",
                    help="Required for a custom endpoint. Leave as-is for hosted providers.",
                )

            api_key = st.text_input(
                "API key", type="password", key=f"settings_api_key_{prov_key}",
                placeholder="Leave blank to keep the stored key",
                help=f"Stored encrypted at rest. You can also set {choice.get('env_var', 'LLM_API_KEY')} in .env.",
            )
            st.caption("Keys are never returned to the UI. Only a masked suffix is shown.")

            col_test, col_save = st.columns(2, gap="small")
            with col_test:
                if st.button("Test connection", width="stretch", key="test_provider"):
                    with st.spinner("Calling provider with a minimal health check…"):
                        try:
                            result = settings_service.test_provider(
                                client, choice["provider"], api_key or None, model or None,
                                base_url or None)
                        except Exception as error:
                            show_error(error, context="Test failed")
                            result = None
                    if result:
                        if result.get("ok"):
                            alert(f"Connection OK in {ms(result.get('latency_ms'))} — "
                                  f"sample: “{result.get('sample', '')}”", "ok")
                        else:
                            alert(f"Failed: {result.get('message')}", "err")
            with col_save:
                if st.button("Save & Activate", type="primary", width="stretch", key="save_provider"):
                    try:
                        settings_service.save_provider(client, choice["provider"], api_key or None,
                                                       model or None, base_url or None)
                        st.success("Saved and activated for the workspace.")
                        st.rerun()
                    except Exception as error:
                        show_error(error, context="Save failed")

    with right:
        with panel("Active Provider Status", key="setactive",
                   subtitle="Live runtime configuration", icon_name="check-circle"):
            kv_table([
                ("Provider", active.get("label", active.get("provider", "—"))),
                ("Model", active.get("model") or "not set"),
                ("Key", "configured" if active.get("configured") else "missing"),
                ("Key source", active.get("key_source", "—")),
                ("Masked key", active.get("masked_key") or "—"),
                ("Streaming", "supported" if active.get("supports_streaming") else "no"),
                ("Tool calling", "supported" if active.get("supports_tools") else "no"),
            ])
            if not active.get("configured"):
                alert(active.get("message", "No key configured."), "warn")

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    with panel("All Providers Overview", key="settable", subtitle="Masked status across all 9 adapters",
               icon_name="layers"):
        st.dataframe(
            [{"Provider": item["provider"], "Configured": "yes" if item["configured"] else "no",
              "Key source": item["key_source"], "Active": "yes" if item["is_active"] else "no",
              "Model": item["model"], "Last test": timestamp(item.get("last_tested_at"))
              if item.get("last_tested_at") else "never"}
             for item in providers],
            width="stretch", hide_index=True,
        )


def _rag_tab(client) -> None:
    try:
        config = settings_service.rag(client)
    except Exception as error:
        show_error(error, context="RAG settings")
        return

    left, right = st.columns([1.3, 1.0], gap="medium")
    with left:
        with panel("Retrieval & Chunking Configuration", key="setrag",
                   subtitle="Tune chunking, hybrid retrieval top-K and relevance floor",
                   icon_name="layers"):
            col_a, col_b = st.columns(2)
            with col_a:
                chunk_size = st.number_input("Chunk size (words)", 50, 1200, int(config["chunk_size"]),
                                             step=10, key="rag_chunk_size")
                overlap = st.number_input("Chunk overlap (words)", 0, 400, int(config["chunk_overlap"]),
                                          step=5, key="rag_overlap")
                top_k = st.number_input("Retrieval top-K", 1, 50, int(config["retrieval_top_k"]),
                                        key="rag_top_k")
            with col_b:
                final_k = st.number_input("Final top-K (sent to the model)", 1, 20,
                                          int(config["final_top_k"]), key="rag_final_k")
                min_score = st.slider("Relevance floor", 0.0, 1.0, float(config["min_score"]), 0.01,
                                      key="rag_min_score")
                reranker = st.checkbox("Enable reranker", value=bool(config["enable_reranker"]),
                                       key="rag_reranker")

            if st.button("Apply RAG Settings", type="primary", key="apply_rag", width="stretch"):
                try:
                    result = settings_service.update_rag(
                        client, chunk_size=int(chunk_size), chunk_overlap=int(overlap),
                        retrieval_top_k=int(top_k), final_top_k=int(final_k),
                        min_score=float(min_score), enable_reranker=bool(reranker))
                    st.success("Applied for this process. Mirror in .env to persist across restarts.")
                    if result.get("needs_reindex"):
                        alert("Chunking changed: re-index your documents so the index matches.", "warn")
                except Exception as error:
                    show_error(error, context="Apply failed")

    with right:
        embedding = config.get("embedding", {})
        index = config.get("index", {})
        with panel("Embedding & Vector Index", key="setemb", subtitle="Live backend state",
                   icon_name="database"):
            kv_table([
                ("Embedding provider", embedding.get("provider", "—")),
                ("Embedding model", embedding.get("model", "—")),
                ("Dimension", str(embedding.get("dimension", "—"))),
                ("Cache hit rate", f"{embedding.get('cache', {}).get('hit_rate', 0):.0%}"),
                ("Vector backend", index.get("vector_backend", "—")),
                ("Indexed chunks", f"{index.get('chunks', 0):,}"),
            ])
            if embedding.get("note"):
                alert(embedding["note"], "info")


def _profile_name_panel(client, account: dict, *, key_prefix: str = "prof") -> None:
    """Allow any signed-in user (or admin) to update their display name."""
    with panel(
        "Display Name & Account Info",
        key=f"setname_{key_prefix}",
        subtitle="Manage your workspace display name",
        icon_name="users",
    ):
        kv_table([
            ("Email", account.get("email", "—")),
            ("Display name", account.get("full_name") or "—"),
            ("Role", account.get("role", "user")),
        ])
        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)

        current_name = account.get("full_name") or ""
        name_key = f"{key_prefix}_full_name"
        if st.session_state.get(f"_{key_prefix}_loaded_email") != account.get("email"):
            st.session_state[f"_{key_prefix}_loaded_email"] = account.get("email")
            st.session_state[name_key] = current_name

        with st.form(f"{key_prefix}_name_form"):
            new_name = st.text_input(
                "Full Name",
                key=name_key,
                placeholder="Enter your display name",
            )
            saved = st.form_submit_button("Save Name", type="primary", width="stretch")

        if saved:
            cleaned = (new_name or "").strip()
            if not cleaned:
                alert("Display name cannot be empty.", "warn")
            elif st.session_state.get("token") == "local":
                updated_user = dict(account)
                updated_user["full_name"] = cleaned
                st.session_state["user"] = updated_user
                st.success("Display name updated for this local session.")
                st.rerun()
            else:
                with st.spinner("Updating display name…"):
                    try:
                        updated_user = auth_service.update_profile(client, cleaned)
                        st.session_state["user"] = updated_user
                        st.success("Display name updated.")
                        st.rerun()
                    except Exception as error:
                        show_error(error, context="Could not update name")


def _change_password_panel(client, account: dict, *, key_prefix: str = "pw") -> None:
    """Allow any signed-in user (or admin) to securely update their password."""
    with panel(
        "Update Password",
        key=f"setpw_{key_prefix}",
        subtitle="Use at least 8 characters with both letters and numbers",
        icon_name="shield",
    ):
        if st.session_state.get("token") == "local":
            alert("Password updates require authentication to be enabled (AUTH_ENABLED=true).", "info")
            return

        if st.session_state.pop(f"_{key_prefix}_clear_fields", False):
            for field_name in ("current", "new", "confirm"):
                st.session_state[f"{key_prefix}_{field_name}"] = ""

        show_pw = st.checkbox("Show passwords while typing", value=False, key=f"{key_prefix}_show")
        pw_type = "default" if show_pw else "password"

        with st.form(f"{key_prefix}_password_form"):
            current_pw = st.text_input(
                "Current password",
                type=pw_type,
                key=f"{key_prefix}_current",
                placeholder="Enter your current password",
            )
            new_pw = st.text_input(
                "New password",
                type=pw_type,
                key=f"{key_prefix}_new",
                placeholder="At least 8 characters with letters and numbers",
            )
            confirm_pw = st.text_input(
                "Confirm new password",
                type=pw_type,
                key=f"{key_prefix}_confirm",
                placeholder="Re-enter your new password",
            )
            submitted = st.form_submit_button("Update Password", type="primary", width="stretch")

        if submitted:
            if not current_pw:
                alert("Enter your current password.", "warn")
            elif len(new_pw) < 8 or new_pw.isdigit() or new_pw.isalpha():
                alert("New password must be at least 8 characters with both letters and numbers.", "warn")
            elif new_pw != confirm_pw:
                alert("New passwords do not match. Please re-enter to confirm.", "warn")
            elif new_pw == current_pw:
                alert("New password must be different from your current password.", "warn")
            else:
                with st.spinner("Updating password…"):
                    try:
                        auth_service.change_password(client, current_pw, new_pw)
                    except Exception as error:
                        show_error(error, context="Password update failed")
                        return
                st.session_state[f"_{key_prefix}_clear_fields"] = True
                st.session_state[f"_{key_prefix}_updated_ok"] = True
                st.rerun()

        if st.session_state.pop(f"_{key_prefix}_updated_ok", False):
            alert("Password updated successfully. Use your new password next time you sign in.", "ok")


def _security_tab(client, account: dict) -> None:
    left, right = st.columns(2, gap="medium")
    with left:
        _profile_name_panel(client, account, key_prefix="admin_prof")
    with right:
        _change_password_panel(client, account, key_prefix="admin_pw")

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    with panel("Session & API Automation", key="setsec", subtitle="Current JWT session & machine access",
               icon_name="shield"):
        kv_table([
            ("Signed in as", account.get("email", "—")),
            ("Role", account.get("role", "—")),
            ("Token type", "JWT bearer (HS256)"),
            ("Session", "active"),
        ])
        alert("Access tokens expire after the configured window. Sign in again when prompted; "
              "refresh tokens are exchanged at /api/v1/auth/refresh.", "info")
        section("API key automation")
        st.caption("Automation can use the X-API-Key header when APP_API_KEY is set on the backend. "
                   "The key itself is never displayed here.")


def _appearance_tab(client) -> None:
    with panel("Appearance & Theme", key="setapp", subtitle="Saved against your account profile",
               icon_name="sun"):
        theme = st.session_state.get("theme", "light")
        choice = st.radio("Workspace Theme", ["light", "dark"],
                          index=0 if theme == "light" else 1, horizontal=True,
                          key="appearance_choice")
        if choice != theme:
            st.session_state.theme = choice
            try:
                settings_service.set_appearance(client, choice)
            except Exception:
                pass
            st.rerun()
        st.caption("Dark navy sidebar stays anchored in both themes; the workspace canvas switches immediately.")


def _system_tab(client) -> None:
    try:
        system = settings_service.system(client)
    except Exception as error:
        show_error(error, context="System status")
        return

    col1, col2 = st.columns(2, gap="medium")
    with col1:
        with panel("Backend & Database", key="setsys1", icon_name="database"):
            database = system.get("database", {})
            kv_table([
                ("Backend status", system["backend"].get("status", "—")),
                ("Environment", system["backend"].get("environment", "—")),
                ("Version", system["backend"].get("version", "—")),
                ("Database reachable", "yes" if database.get("ok") else "no"),
                ("Dialect", database.get("dialect", "—")),
                ("URL", database.get("url", "—")),
                ("Pool", database.get("pool", "—")),
            ])
    with col2:
        with panel("Index & Storage", key="setsys2", icon_name="layers"):
            embedding = system.get("embedding", {})
            index = system.get("vector_index", {})
            storage = system.get("storage", {})
            kv_table([
                ("Embedding", embedding.get("provider", "—")),
                ("Model", embedding.get("model", "—")),
                ("Dimension", str(embedding.get("dimension", "—"))),
                ("Index backend", index.get("vector_backend", "—")),
                ("Indexed chunks", f"{index.get('chunks', 0):,}"),
                ("Index stale", "yes" if index.get("stale") else "no"),
                ("Uploads dir", storage.get("upload_dir", "—")),
                ("Max upload", f"{storage.get('max_upload_mb', '—')} MB"),
            ])


def _data_management_tab(client, account: dict) -> None:
    """Admin-only selective wipe for uploaded files, vector index, and history."""
    with panel(
        "Clear Data & History",
        key="setclear",
        subtitle="Permanently wipe selected workspace files and history while keeping accounts & API keys",
        icon_name="alert",
    ):
        if (account.get("role") or "").lower() != "admin":
            alert(
                "Administrator access required. Only workspace admins can clear stored files "
                "and history.",
                "warn",
            )
            return

        if st.session_state.pop("_nx_reset_clear_confirm", False):
            st.session_state["clear_data_confirm"] = ""

        last_result = st.session_state.pop("_last_clear_result", None)
        if last_result:
            alert(last_result.get("message", "Workspace data cleared."), "ok")
            rows = [(k, str(v)) for k, v in (last_result.get("cleared") or {}).items()]
            rows.append(("Stored files removed", str(last_result.get("files_removed", 0))))
            kv_table(rows)
            st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)

        alert(
            "Warning: this action permanently deletes the selected database records and files "
            "from storage/. Your login account and saved LLM provider API keys are NOT deleted.",
            "err",
        )

        col_a, col_b = st.columns(2, gap="medium")
        with col_a:
            clear_docs = st.checkbox(
                "Uploaded PDFs, chunks, vector index & embedding cache",
                value=True,
                key="clear_opt_docs",
            )
            clear_chats = st.checkbox(
                "AI Assistant conversations & messages",
                value=True,
                key="clear_opt_chats",
            )
            clear_workflows = st.checkbox(
                "Workflows, drafts, approvals, checkpoints & tasks",
                value=True,
                key="clear_opt_workflows",
            )
            clear_agents = st.checkbox(
                "AI Agent executions & tool execution logs",
                value=True,
                key="clear_opt_agents",
            )
        with col_b:
            clear_evals = st.checkbox(
                "Evaluation runs & score history",
                value=True,
                key="clear_opt_evals",
            )
            clear_obs = st.checkbox(
                "Observability metrics (LLM usage & traces.jsonl)",
                value=True,
                key="clear_opt_obs",
            )
            clear_act = st.checkbox(
                "Activity History (audit trail)",
                value=True,
                key="clear_opt_activity",
            )

        st.divider()
        confirm_text = st.text_input(
            "Type CLEAR to confirm permanent deletion",
            placeholder="CLEAR",
            key="clear_data_confirm",
        )

        any_selected = any((
            clear_docs, clear_chats, clear_workflows, clear_agents,
            clear_evals, clear_obs, clear_act,
        ))
        confirmed = confirm_text.strip().upper() == "CLEAR"

        if st.button(
            "Clear Selected Data & History",
            type="primary",
            key="do_clear_data",
            disabled=not (any_selected and confirmed),
            width="stretch",
        ):
            with st.spinner("Clearing selected data, vector index and storage files…"):
                try:
                    result = settings_service.clear_data(
                        client,
                        confirm=confirm_text.strip().upper(),
                        clear_documents=clear_docs,
                        clear_chats=clear_chats,
                        clear_workflows=clear_workflows,
                        clear_agents=clear_agents,
                        clear_evaluations=clear_evals,
                        clear_observability=clear_obs,
                        clear_activity=clear_act,
                    )
                except Exception as error:
                    show_error(error, context="Clear data failed")
                    return

            if clear_chats:
                st.session_state["conversation_id"] = None
                st.session_state["chat_messages"] = []
            if clear_agents:
                st.session_state.pop("last_execution", None)
            if clear_workflows:
                st.session_state.pop("workflow_id", None)
                st.session_state["_nx_pending"] = 0
                st.session_state.pop("_nx_inline_approvals", None)
                st.session_state.pop("_nx_force_chat_approval", None)
            if clear_docs:
                st.session_state.pop("_kb_selected_id", None)
                st.session_state["selected_documents"] = []

            st.session_state["_last_clear_result"] = result
            st.session_state["_nx_reset_clear_confirm"] = True
            st.rerun()


def _render_user_account(client, account: dict) -> None:
    """Clean account settings for regular users: name, password, and theme only."""
    page_header(
        "Account & Profile",
        "Update your display name, change your password, and customize your workspace theme.",
        icon_name="users",
    )
    tabs = st.tabs(["Profile & Name", "Change Password", "Appearance"])
    with tabs[0]:
        _profile_name_panel(client, account, key_prefix="user_prof")
    with tabs[1]:
        _change_password_panel(client, account, key_prefix="user_pw")
    with tabs[2]:
        _appearance_tab(client)


def render() -> None:
    ensure_session()
    client, account = api(), user()
    top_bar(client, account)
    is_admin = (account.get("role") or "").lower() == "admin"

    if not is_admin:
        _render_user_account(client, account)
        return

    page_header(
        "Settings",
        "Admin console: LLM providers, RAG retrieval tuning, profile & security, appearance, system diagnostics, and data management.",
        icon_name="settings",
    )

    try:
        payload = settings_service.providers(client)
    except Exception as error:
        show_error(error, context="Providers")
        return

    tabs = st.tabs([
        "LLM configuration",
        "RAG",
        "Profile & Security",
        "Appearance",
        "System",
        "Data & History",
    ])
    with tabs[0]:
        _llm_tab(client, payload.get("providers", []), payload.get("active", {}))
    with tabs[1]:
        _rag_tab(client)
    with tabs[2]:
        _security_tab(client, account)
    with tabs[3]:
        _appearance_tab(client)
    with tabs[4]:
        _system_tab(client)
    with tabs[5]:
        _data_management_tab(client, account)


render()
