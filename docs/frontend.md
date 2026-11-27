# Frontend

Streamlit, styled into a product: dark navy sidebar, light workspace, indigo→violet→cyan
accents. No default Streamlit chrome is visible — the header, sidebar, buttons, inputs, tabs,
tables, uploader and chat input are all re-skinned.

```
frontend/
├── app.py                entry: auth screen, navigation, sidebar composition
├── config.py             API URL, app metadata, style paths
├── design/
│   └── preview.html      static style guide (same CSS, opens in any browser)
├── styles/
│   ├── theme.css         tokens, sidebar, top bar, hero, KPI, panels, feed, chat, timeline
│   └── components.css    Streamlit widget skin (buttons, inputs, tabs, tables, uploader…)
├── components/
│   ├── art.py            inline SVG: logo, 40-icon set, hero illustration, empty state, auth backdrop
│   ├── styles.py         injects the CSS, sets the theme, renders the nav badge
│   ├── layout.py         hero, KPI cards, panel, activity feed, quick actions
│   ├── sidebar.py        brand, live system card, user card
│   ├── header.py         top bar: global search, provider status, notifications, theme, CTA
│   ├── states.py         page header, empty states, alerts, key/value tables
│   ├── charts.py         plotly charts in the product palette
│   ├── chat_message.py   a chat turn with its real metrics
│   ├── citations.py      citation cards and expandable passages
│   ├── document_table.py dataframes and compact status lists
│   ├── status_badges.py  one status → one colour, everywhere
│   └── metric_cards.py   compatibility shim → layout.kpi_row
├── services/             transport + one module per domain
├── pages/                13 pages
└── utils/                formatters, session, error handling, per-run context
```

## Design system

**Tokens.** Every colour, radius and shadow is a CSS custom property in `theme.css`. Components
never hardcode one — `tests/test_design_system.py` fails the build if a page introduces a literal
background colour or its own `<style>` block.

| Group | Tokens |
|---|---|
| Surfaces | `--nx-bg #f4f6fc`, `--nx-surface #fff`, `--nx-surface-2/3`, `--nx-border` |
| Ink | `--nx-text #0b1533`, `--nx-text-soft`, `--nx-muted` |
| Brand | indigo `#4f46e5`, violet `#7c3aed`, blue `#3b82f6`, cyan `#22d3ee`, green, amber, rose |
| Gradients | `--nx-grad` (brand), `--nx-grad-hero`, `--nx-grad-sidebar`, `--nx-grad-btn` |
| Shape | `--nx-radius 18px` cards, `12px` controls, `999px` pills |
| Depth | `--nx-shadow`, `--nx-shadow-lg`, `--nx-glow` |

**Dark mode** is the same components with a second token block (`[data-theme="dark"]`), toggled from
the top bar and persisted per user through `POST /settings/appearance`.

**Keyed containers.** Streamlit stamps `st-key-<key>` on the wrapper of `st.container(key=...)`,
which lets a whole block — background, padding, *and the widgets inside it* — be styled as one card:

```python
with st.container(key="nxhero"):   # → .st-key-nxhero in CSS
```

`hero()` and `panel()` use this, so the gradient hero contains real Streamlit buttons rather than
look-alike links.

**Navigation.** `st.navigation(position="sidebar")` is kept (real routing, real accessibility) and
restyled: dark navy, gradient active pill with a glowing left accent, material icons per page, and
a live red badge on **Approvals** whose number comes from `GET /workflows/pending`. The badge is
injected as CSS `content` from `styles.inject_styles(approval_badge=n)`, so the count is data, not
decoration.

## Components

| Component | What it renders |
|---|---|
| `layout.hero(...)` | gradient hero: eyebrow, gradient headline, copy, two real buttons, AI illustration |
| `layout.kpi_card / kpi_row` | KPI cards with pastel icon tiles, value, label, trend or factual note |
| `layout.panel(...)` | titled card (context manager) with optional "View all →" action; body holds any widget |
| `layout.activity_feed(events)` | icon-led audit list, colour by event family |
| `layout.quick_actions([...])` | outlined action rows that navigate |
| `layout.stat_line([...])` | inline label→value summary under a panel title |
| `states.page_header(title, sub, icon_name=)` | icon tile + heading + purpose line |
| `states.empty(title, body)` | illustration + explanation, never a blank area |
| `states.alert(msg, kind)` | info / warn / err / ok with matching icon |
| `art.icon(name, size)` | 40 stroke icons, `currentColor`, no font dependency |
| `art.logo(...)` | gradient "N" mark, optionally with the wordmark |
| `art.hero_art()` | AI core + holographic panels illustration |
| `charts.*` | line, dual-line, bars, grouped bars, gauges, score bars, sparkline |
| `voice_ui.render_voice_assistant(...)` | mic + language + speak-answers + hands-free bar; returns a spoken question |

All artwork is inline SVG generated in Python: nothing to install, no CDN, no broken image links,
and it scales with the theme because it uses CSS variables and `currentColor`.

## Voice assistant

`frontend/components/voice_component/` is a real Streamlit component (declared with
`components.declare_component(..., path=...)`), not an iframe that only paints. The browser's
`SpeechRecognition` posts the final transcript back through the component protocol
(`streamlit:setComponentValue`), Python asks the question immediately, and the answer is passed back
to `speechSynthesis` so it is read aloud when "Speak answers" is on.

* **No second click.** Recognition ends → the question is already sent.
* **Hands-free.** Re-arms the microphone after each spoken answer.
* **Deduplicated.** Streamlit re-delivers the last component value on every rerun, so the wrapper
  returns a transcript only when its timestamp is new — otherwise the same question would be asked
  again on each rerun.
* **Fallback.** No Web Speech API (Firefox): the `Audio clip` recorder posts audio to
  `POST /voice/transcribe` (OpenAI/Groq Whisper). No key: the endpoint says so instead of failing
  silently.
* **Permissions.** The browser asks once for microphone access; if it is blocked the component says
  so rather than appearing to do nothing.

`window.__nxVoiceEmit(text)` inside the component drives the same path a real transcript takes,
which is how the automated check exercises the whole loop without a microphone.

## Data honesty

Every number on every page comes from an endpoint. Two conventions make that visible:

* **Trends are computed, or omitted.** The dashboard's percentage changes come from the API's own
  daily series (last 7 days vs the 7 before). Where no comparison exists, the card shows a factual
  note ("30-day window", "needs review") instead of an invented percentage.
* **Empty means empty.** A fresh workspace shows illustrations and instructions, not sample charts.
  `/health`'s `notes` surface degraded components (hashing embedder, missing provider key) directly
  in the sidebar and on the dashboard.

## Global search

The top-bar search is wired: typing sets a hand-off key, switches to the Search Explorer and runs
retrieval automatically. The query is passed through a private key (`_nx_pending_search`) and
consumed *before* the target widget is created — writing another page's widget key directly is
forbidden by Streamlit once that widget exists in the run.

## Testing

* `tests/test_frontend.py` — runs all 13 pages headlessly (`AppTest`) with the HTTP client routed
  into a real FastAPI `TestClient`. A renamed field or a broken page fails a test.
* `tests/test_design_system.py` — 107 tests: every token exists, both themes defined, the required
  CSS rules are present (sidebar gradient, active nav pill, hero/panel/quick-action containers,
  KPI, feed, badges, hidden Streamlit header), every icon renders, components emit the classes the
  CSS targets, all 13 pages use the shared shell, and no page hardcodes a colour or injects CSS.

## Viewing the design without the backend

`frontend/design/preview.html` is a static style guide that links the *same* two stylesheets and
renders the logo, sidebar, hero, KPI row, panels, badges, alerts, empty state and palette. Open it
directly in a browser to review the visual language on its own.

```bash
# macOS/Linux
open frontend/design/preview.html
# Windows
start frontend\design\preview.html
```
