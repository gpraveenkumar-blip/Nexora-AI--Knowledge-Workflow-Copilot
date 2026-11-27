"""Visual assets, as inline SVG.

Everything is vector, defined here in code: no binary assets to ship, no external
CDN, no broken image links. Each helper returns a string that a component drops
into ``st.markdown(..., unsafe_allow_html=True)``.

* :func:`logo` — the NEXORA AI folded-ribbon gradient N mark and wordmark
* :func:`icon` — a 24×24 stroke icon set, coloured by ``currentColor``
* :func:`hero_art` — futuristic AI humanoid with holographic neural & analytics displays
* :func:`assistant_avatar` — friendly glowing AI assistant mascot
* :func:`empty_art` — isometric cloud & shield knowledge illustration
* :func:`not_found_art` — searching AI bot illustration
* :func:`auth_globe_art` — cosmic neural network globe for the sign-in screen
* :func:`auth_backdrop` / :func:`inject_auth_css` — dark cosmic sign-in shell
"""
from __future__ import annotations

# ---------------------------------------------------------------- logo mark
LOGO_MARK = """<svg viewBox="0 0 36 36" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<defs>
<linearGradient id="nxLogoA" x1="4" y1="30" x2="22" y2="6" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#22d3ee"/>
<stop offset="0.55" stop-color="#3b82f6"/>
<stop offset="1" stop-color="#6366f1"/>
</linearGradient>
<linearGradient id="nxLogoB" x1="10" y1="6" x2="32" y2="30" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#6366f1"/>
<stop offset="0.5" stop-color="#7c3aed"/>
<stop offset="1" stop-color="#a855f7"/>
</linearGradient>
<linearGradient id="nxLogoC" x1="22" y1="30" x2="32" y2="6" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#4f46e5"/>
<stop offset="1" stop-color="#22d3ee"/>
</linearGradient>
</defs>
<path d="M7.5 29.5L11.2 7.5C11.4 6.2 12.8 5.6 13.9 6.3L16.5 8.1L12.6 29.5C12.4 30.6 11.4 31.3 10.3 31.1L8.4 30.8C7.8 30.7 7.4 30.1 7.5 29.5Z"
fill="url(#nxLogoA)"/>
<path d="M12.2 6.6C13.1 5.9 14.4 6.1 15.1 7.1L25.4 26.8C26.1 28.1 25.3 29.8 23.8 30.1L21.9 30.5C21.1 30.7 20.2 30.2 19.8 29.4L11.4 10.6C10.9 9.2 11.2 7.4 12.2 6.6Z"
fill="url(#nxLogoB)"/>
<path d="M23.4 29.6L27.1 7.6C27.3 6.4 28.4 5.7 29.6 5.9L31.4 6.3C32.1 6.4 32.5 7.1 32.4 7.8L28.5 29.6C28.3 30.7 27.3 31.4 26.1 31.2L24.3 30.9C23.7 30.8 23.3 30.2 23.4 29.6Z"
fill="url(#nxLogoC)"/>
</svg>"""


def logo(size: int = 38, *, wordmark: bool = False, tagline: str = "") -> str:
    """The mark on its own, or the mark plus the NEXORA AI wordmark."""
    mark = LOGO_MARK.strip().replace(
        "<svg ", f'<svg width="{int(size * 0.72)}" height="{int(size * 0.72)}" ', 1
    )
    if not wordmark:
        return mark
    tag = f'<span class="nx-brand-tag">{tagline}</span>' if tagline else ""
    return (
        f'<div class="nx-brand">'
        f'<div class="nx-brand-mark">{mark}</div>'
        f'<div class="nx-brand-text">'
        f'<span class="nx-brand-name">NEXORA <em>AI</em></span>'
        f"{tag}"
        f"</div></div>"
    )


# ------------------------------------------------------------------- icons
# 24×24 stroke paths, drawn on a 1.8px grid so they stay crisp at 14–22px.
_ICONS: dict[str, str] = {
    "dashboard": '<rect x="3" y="3" width="7.5" height="8.5" rx="2.2"/><rect x="13.5" y="3" width="7.5" height="5.5" rx="2.2"/><rect x="13.5" y="11.5" width="7.5" height="9.5" rx="2.2"/><rect x="3" y="14.5" width="7.5" height="6.5" rx="2.2"/>',
    "chat": '<path d="M20.5 12.4c0 4-3.8 7.2-8.5 7.2a9.9 9.9 0 0 1-2.6-.34L4.5 21l1.2-3.6A6.9 6.9 0 0 1 3.5 12.4c0-4 3.8-7.2 8.5-7.2s8.5 3.2 8.5 7.2Z"/><circle cx="8.8" cy="12.3" r=".9" fill="currentColor" stroke="none"/><circle cx="12" cy="12.3" r=".9" fill="currentColor" stroke="none"/><circle cx="15.2" cy="12.3" r=".9" fill="currentColor" stroke="none"/>',
    "book": '<path d="M4 5.2A2.2 2.2 0 0 1 6.2 3H19a1 1 0 0 1 1 1v14.5"/><path d="M4 5.2v13.6A2.2 2.2 0 0 0 6.2 21H20"/><path d="M8 7.5h8"/><path d="M8 11h5.5"/>',
    "search": '<circle cx="10.8" cy="10.8" r="6.3"/><path d="M15.5 15.5 20 20"/>',
    "bot": '<rect x="4.2" y="7.4" width="15.6" height="11.4" rx="3.6"/><path d="M12 3.2v4.2"/><circle cx="12" cy="2.6" r="1.3"/><circle cx="9" cy="12.6" r="1.15" fill="currentColor" stroke="none"/><circle cx="15" cy="12.6" r="1.15" fill="currentColor" stroke="none"/><path d="M9.6 16.2h4.8"/><path d="M1.9 11.6v3.4M22.1 11.6v3.4"/>',
    "workflow": '<rect x="3" y="3.4" width="6" height="5.4" rx="1.8"/><rect x="15" y="3.4" width="6" height="5.4" rx="1.8"/><rect x="9" y="15.4" width="6" height="5.4" rx="1.8"/><path d="M6 8.8v3.1a2 2 0 0 0 2 2h1"/><path d="M18 8.8v3.1a2 2 0 0 1-2 2h-1"/>',
    "check": '<path d="M20.2 6.4 9.6 17 4.2 11.6"/>',
    "shield": '<path d="M12 3 4.8 5.8v6.1c0 4.3 3 7.6 7.2 9.1 4.2-1.5 7.2-4.8 7.2-9.1V5.8L12 3Z"/><path d="M9.2 11.9l2 2 3.6-3.8"/>',
    "chart": '<path d="M4 20V4"/><path d="M4 20h16"/><path d="M7.6 16.2V11"/><path d="M12 16.2V7.4"/><path d="M16.4 16.2v-3.4"/><path d="M20 16.2V9"/>',
    "eye": '<path d="M2.6 12S5.9 5.8 12 5.8 21.4 12 21.4 12 18.1 18.2 12 18.2 2.6 12 2.6 12Z"/><circle cx="12" cy="12" r="3.1"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 14.6a1.7 1.7 0 0 0 .34 1.88l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.88-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.55 1.7 1.7 0 0 0-1.88.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.88 1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.55-1.1 1.7 1.7 0 0 0-.34-1.88l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.88.34H9a1.7 1.7 0 0 0 1.03-1.56V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.88-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.88V9a1.7 1.7 0 0 0 1.56 1.03H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1.57Z"/>',
    "bell": '<path d="M18 8.6a6 6 0 1 0-12 0c0 5-2.2 6.4-2.2 6.4h16.4S18 13.6 18 8.6Z"/><path d="M13.7 19a2 2 0 0 1-3.4 0"/>',
    "sparkles": '<path d="M12 3.2l1.7 4.6 4.6 1.7-4.6 1.7L12 15.8l-1.7-4.6L5.7 9.5l4.6-1.7L12 3.2Z"/><path d="M18.6 15.4l.8 2.1 2.1.8-2.1.8-.8 2.1-.8-2.1-2.1-.8 2.1-.8.8-2.1Z"/>',
    "arrow-right": '<path d="M4.5 12h15"/><path d="M13.5 6l6 6-6 6"/>',
    "arrow-up-right": '<path d="M7 17 17 7"/><path d="M8.5 7H17v8.5"/>',
    "trend-up": '<path d="M3.5 16.5 9 11l3.5 3.5L20.5 6.5"/><path d="M15.5 6.5h5v5"/>',
    "trend-down": '<path d="M3.5 7.5 9 13l3.5-3.5 8-8"/><path d="M15.5 17.5h5v-5"/>',
    "upload": '<path d="M12 16.5V4.8"/><path d="M7.4 9.2 12 4.6l4.6 4.6"/><path d="M4.5 15.5v2.4a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-2.4"/>',
    "plus": '<path d="M12 5.2v13.6"/><path d="M5.2 12h13.6"/>',
    "wrench": '<path d="M15.6 3.6a5.2 5.2 0 0 0-4.9 7l-6.4 6.4a2.2 2.2 0 0 0 3.1 3.1l6.4-6.4a5.2 5.2 0 0 0 6.6-6.8l-3 3-2.6-2.6 3-3a5.2 5.2 0 0 0-2.2-.7Z"/>',
    "history": '<path d="M3.6 12a8.4 8.4 0 1 0 2.6-6.1"/><path d="M3.4 4.4v4.4h4.4"/><path d="M12 7.8V12l3 1.8"/>',
    "activity": '<path d="M2.8 12h4l2.4-6.4L13 18.4l2.4-6.4h5.8"/>',
    "check-circle": '<circle cx="12" cy="12" r="8.6"/><path d="M8.4 12.2l2.6 2.6 4.6-4.9"/>',
    "alert": '<path d="M12 4.2 21 19.4H3L12 4.2Z"/><path d="M12 9.6v4"/><circle cx="12" cy="16.4" r=".9" fill="currentColor" stroke="none"/>',
    "x-circle": '<circle cx="12" cy="12" r="8.6"/><path d="M9.2 9.2l5.6 5.6M14.8 9.2l-5.6 5.6"/>',
    "info": '<circle cx="12" cy="12" r="8.6"/><path d="M12 11v5.4"/><circle cx="12" cy="8" r=".9" fill="currentColor" stroke="none"/>',
    "sun": '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.6v2.2M12 19.2v2.2M4.4 4.4l1.6 1.6M18 18l1.6 1.6M2.6 12h2.2M19.2 12h2.2M4.4 19.6 6 18M18 6l1.6-1.6"/>',
    "moon": '<path d="M20.4 14.6A8.6 8.6 0 1 1 9.4 3.6a6.8 6.8 0 0 0 11 11Z"/>',
    "lock": '<rect x="4.6" y="10.4" width="14.8" height="10" rx="2.6"/><path d="M8.2 10.4V7.8a3.8 3.8 0 0 1 7.6 0v2.6"/>',
    "file": '<path d="M13.4 3.4H7.6a2 2 0 0 0-2 2v13.2a2 2 0 0 0 2 2h8.8a2 2 0 0 0 2-2V8.4l-5-5Z"/><path d="M13.2 3.6v5h5"/><path d="M8.8 13h6.4M8.8 16.4h4.2"/>',
    "layers": '<path d="M12 3.4 3.6 7.8 12 12.2l8.4-4.4L12 3.4Z"/><path d="M3.6 12.4 12 16.8l8.4-4.4"/><path d="M3.6 16.8 12 21.2l8.4-4.4"/>',
    "database": '<ellipse cx="12" cy="6.4" rx="7.6" ry="3"/><path d="M4.4 6.4v11.2c0 1.66 3.4 3 7.6 3s7.6-1.34 7.6-3V6.4"/><path d="M4.4 12c0 1.66 3.4 3 7.6 3s7.6-1.34 7.6-3"/>',
    "clock": '<circle cx="12" cy="12" r="8.6"/><path d="M12 7.4V12l3.2 1.9"/>',
    "logout": '<path d="M15 4.6h2.6a2 2 0 0 1 2 2v10.8a2 2 0 0 1-2 2H15"/><path d="M10.4 8.2 6.6 12l3.8 3.8"/><path d="M6.8 12h9"/>',
    "grid": '<rect x="3.4" y="3.4" width="7" height="7" rx="2"/><rect x="13.6" y="3.4" width="7" height="7" rx="2"/><rect x="3.4" y="13.6" width="7" height="7" rx="2"/><rect x="13.6" y="13.6" width="7" height="7" rx="2"/>',
    "play": '<path d="M8.4 5.6 18 12l-9.6 6.4V5.6Z"/>',
    "refresh": '<path d="M20.2 11.4a8.2 8.2 0 0 0-14-5.2L3.6 8.6"/><path d="M3.6 4.6v4.2h4.2"/><path d="M3.8 12.6a8.2 8.2 0 0 0 14 5.2l2.6-2.4"/><path d="M20.4 19.4v-4.2h-4.2"/>',
    "users": '<circle cx="9.4" cy="8.6" r="3.6"/><path d="M3 20.2a6.6 6.6 0 0 1 12.8 0"/><path d="M16.4 5.4a3.6 3.6 0 0 1 0 6.9"/><path d="M18 14.4a6.6 6.6 0 0 1 3.2 5.4"/>',
    "gauge": '<path d="M4 17.6a8.6 8.6 0 1 1 16 0"/><path d="M12 17.4 15.6 10"/><circle cx="12" cy="17.6" r="1.4" fill="currentColor" stroke="none"/>',
    "zap": '<path d="M13.2 2.8 4.8 13.4h6.4L10 21.2l9.2-11h-6.6l.6-7.4Z"/>',
    "brain": '<path d="M9.5 4.2a3.3 3.3 0 0 0-3.2 2.5 3.1 3.1 0 0 0-2 5.1 3.2 3.2 0 0 0 1.2 5.4 3.1 3.1 0 0 0 4 2.4V4.2Z"/><path d="M14.5 4.2a3.3 3.3 0 0 1 3.2 2.5 3.1 3.1 0 0 1 2 5.1 3.2 3.2 0 0 1-1.2 5.4 3.1 3.1 0 0 1-4 2.4V4.2Z"/>',
}


def icon(name: str, size: int = 18, width: float = 1.8, *, css: str = "") -> str:
    """An inline SVG icon. Unknown names fall back to a dot rather than breaking."""
    path = _ICONS.get(name)
    if path is None:
        path = '<circle cx="12" cy="12" r="3" fill="currentColor" stroke="none"/>'
    style = f' style="{css}"' if css else ""
    return (
        f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" '
        f'stroke="currentColor" stroke-width="{width}" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true"{style}>{path}</svg>'
    )


# -------------------------------------------------------------- hero artwork
# Futuristic AI humanoid with glowing neural headset + floating holographic
# brain & analytics screens — closely matching the reference hero right panel.
HERO_ART = """<svg viewBox="0 0 580 300" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<defs>
<linearGradient id="nxHeroBg" x1="40" y1="20" x2="560" y2="290" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#3b82f6" stop-opacity=".18"/>
<stop offset="0.5" stop-color="#4f46e5" stop-opacity=".42"/>
<stop offset="1" stop-color="#0b1533" stop-opacity=".86"/>
</linearGradient>
<linearGradient id="nxCyberSkin" x1="350" y1="36" x2="490" y2="280" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#e0f2fe"/>
<stop offset="0.45" stop-color="#a5c8ff"/>
<stop offset="1" stop-color="#4f67d6"/>
</linearGradient>
<linearGradient id="nxArmor" x1="340" y1="180" x2="530" y2="295" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#dbeafe"/>
<stop offset="0.5" stop-color="#6366f1"/>
<stop offset="1" stop-color="#1e1b4b"/>
</linearGradient>
<linearGradient id="nxHolo" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#ffffff" stop-opacity=".34"/>
<stop offset="1" stop-color="#38bdf8" stop-opacity=".08"/>
</linearGradient>
<linearGradient id="nxBeam" x1="0" y1="0" x2="1" y2="0">
<stop offset="0" stop-color="#22d3ee"/>
<stop offset="0.55" stop-color="#818cf8"/>
<stop offset="1" stop-color="#c084fc"/>
</linearGradient>
<radialGradient id="nxAuraCyan" cx="0.5" cy="0.5" r="0.5">
<stop offset="0" stop-color="#22d3ee" stop-opacity=".68"/>
<stop offset="1" stop-color="#22d3ee" stop-opacity="0"/>
</radialGradient>
<radialGradient id="nxAuraViolet" cx="0.5" cy="0.5" r="0.5">
<stop offset="0" stop-color="#7c3aed" stop-opacity=".55"/>
<stop offset="1" stop-color="#7c3aed" stop-opacity="0"/>
</radialGradient>
<filter id="nxSoftGlow" x="-30%" y="-30%" width="160%" height="160%">
<feGaussianBlur stdDeviation="10"/>
</filter>
</defs>
<rect x="20" y="6" width="552" height="288" rx="22" fill="url(#nxHeroBg)"/>
<circle cx="430" cy="115" r="128" fill="url(#nxAuraCyan)"/>
<circle cx="215" cy="185" r="110" fill="url(#nxAuraViolet)"/>
<g stroke="#67e8f9" stroke-opacity=".28" stroke-width="1.2">
<path d="M40 244H150L180 214H280"/>
<path d="M72 266H205L232 238H335"/>
<path d="M165 44H255L278 68H352"/>
</g>
<g fill="#67e8f9">
<circle cx="150" cy="244" r="2.8"/><circle cx="280" cy="214" r="3"/>
<circle cx="255" cy="44" r="2.5"/><circle cx="352" cy="68" r="2.8"/>
</g>
<g>
<rect x="42" y="102" width="114" height="90" rx="14" fill="url(#nxHolo)" stroke="#a5f3fc" stroke-opacity=".5" stroke-width="1.2"/>
<rect x="56" y="116" width="46" height="5" rx="2.5" fill="#e0f2fe" opacity=".82"/>
<rect x="56" y="160" width="12" height="18" rx="4" fill="#22d3ee" opacity=".9"/>
<rect x="74" y="148" width="12" height="30" rx="4" fill="#60a5fa" opacity=".92"/>
<rect x="92" y="136" width="12" height="42" rx="4" fill="#a78bfa" opacity=".95"/>
<rect x="110" y="152" width="12" height="26" rx="4" fill="#67e8f9" opacity=".78"/>
<rect x="128" y="130" width="12" height="48" rx="4" fill="#ffffff" opacity=".82"/>
<circle cx="140" cy="118" r="3.5" fill="#22d3ee"/>
</g>
<g>
<rect x="172" y="64" width="154" height="128" rx="16" fill="url(#nxHolo)" stroke="#e0f2fe" stroke-opacity=".6" stroke-width="1.3"/>
<rect x="188" y="79" width="54" height="5" rx="2.5" fill="#ffffff" opacity=".8"/>
<circle cx="308" cy="81" r="4" fill="#22d3ee"/>
<circle cx="294" cy="81" r="4" fill="#a78bfa"/>
<circle cx="249" cy="134" r="34" fill="#22d3ee" opacity=".16" filter="url(#nxSoftGlow)"/>
<path d="M249 102c-15 0-27 11-27 25 0 9 5 17 13 21v7c0 4 3 7 7 7h14c4 0 7-3 7-7v-7c8-4 13-12 13-21 0-14-12-25-27-25Z"
fill="#0f1b4c" fill-opacity=".42" stroke="url(#nxBeam)" stroke-width="2"/>
<g stroke="#a5f3fc" stroke-width="1.25" stroke-opacity=".85">
<path d="M249 104v56M233 118l16 10 16-10M228 134l21 8 21-8M236 148l13-6 13 6"/>
</g>
<g fill="#e0f2fe">
<circle cx="249" cy="108" r="2.8"/><circle cx="233" cy="118" r="2.5"/><circle cx="265" cy="118" r="2.5"/>
<circle cx="249" cy="128" r="3.2"/><circle cx="228" cy="134" r="2.4"/><circle cx="270" cy="134" r="2.4"/>
<circle cx="249" cy="142" r="2.8"/>
</g>
</g>
<g>
<rect x="130" y="210" width="152" height="58" rx="14" fill="url(#nxHolo)" stroke="#a5b4fc" stroke-opacity=".48" stroke-width="1.1"/>
<path d="M146 250c12-4 18-18 30-16s18 11 30 7 20-20 34-18 16 10 26 4"
stroke="url(#nxBeam)" stroke-width="2.6" stroke-linecap="round"/>
<circle cx="266" cy="227" r="4" fill="#22d3ee"/>
<rect x="146" y="222" width="44" height="4.5" rx="2.2" fill="#ffffff" opacity=".75"/>
</g>
<g>
<path d="M352 294c8-46 34-74 80-82 48-8 94 12 118 82H352Z" fill="url(#nxArmor)" stroke="#93c5fd" stroke-opacity=".55" stroke-width="1.5"/>
<path d="M396 220c18 12 52 14 74 0" stroke="#67e8f9" stroke-width="2.2" stroke-linecap="round" opacity=".85"/>
<path d="M402 246c16 8 44 8 62 0" stroke="#a5b4fc" stroke-width="1.5" stroke-linecap="round" opacity=".65"/>
<path d="M412 178h42v44c-14 8-28 8-42 0v-44Z" fill="#7c98e8" stroke="#bae6fd" stroke-opacity=".5"/>
<path d="M424 188v28M438 188v28" stroke="#67e8f9" stroke-width="1.4" opacity=".7"/>
<path d="M428 42c44 0 74 30 74 74 0 38-20 72-56 78-28 4-54-12-62-42-3-10-9-16-8-22 1-5 7-8 9-15-5-6-3-16 1-23 7-30 16-50 42-50Z"
fill="url(#nxCyberSkin)" stroke="#ffffff" stroke-opacity=".75" stroke-width="1.5"/>
<path d="M388 118c6-3 14-3 20 0" stroke="#1e3a8a" stroke-width="2.2" stroke-linecap="round"/>
<ellipse cx="398" cy="126" rx="6.5" ry="3.4" fill="#0f172a"/>
<circle cx="397" cy="126" r="2.2" fill="#22d3ee"/>
<path d="M391 154c7 4 16 4 23 1" stroke="#3b52a5" stroke-width="2" stroke-linecap="round"/>
<path d="M412 45c44-8 84 18 92 66" stroke="#1e1b4b" stroke-width="11" stroke-linecap="round"/>
<path d="M412 45c44-8 84 18 92 66" stroke="url(#nxBeam)" stroke-width="3.2" stroke-linecap="round"/>
<ellipse cx="472" cy="126" rx="22" ry="28" fill="#131c42" stroke="#67e8f9" stroke-width="2.4"/>
<ellipse cx="472" cy="126" rx="13" ry="17" fill="#1e295e" stroke="#a78bfa" stroke-width="1.6"/>
<circle cx="472" cy="126" r="6" fill="#22d3ee"/>
<circle cx="472" cy="126" r="11" fill="#22d3ee" opacity=".25"/>
</g>
<g fill="#ffffff" opacity=".8">
<circle cx="144" cy="70" r="2.4"/><circle cx="348" cy="36" r="2.2"/>
<circle cx="534" cy="74" r="2.6"/><circle cx="332" cy="242" r="2.2"/>
</g>
</svg>"""


def hero_art() -> str:
    return HERO_ART


# --------------------------------------------------------- assistant mascot
ASSISTANT_AVATAR = """<svg viewBox="0 0 96 96" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<defs>
<linearGradient id="nxBotBody" x1="16" y1="14" x2="80" y2="84" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#e0e7ff"/><stop offset="0.55" stop-color="#c7d2fe"/><stop offset="1" stop-color="#a5f3fc"/>
</linearGradient>
<linearGradient id="nxBotVisor" x1="24" y1="36" x2="72" y2="62" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#0f173c"/><stop offset="1" stop-color="#1e2968"/>
</linearGradient>
<linearGradient id="nxBotAccent" x1="20" y1="20" x2="76" y2="76" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#4f46e5"/><stop offset="0.5" stop-color="#7c3aed"/><stop offset="1" stop-color="#22d3ee"/>
</linearGradient>
</defs>
<circle cx="48" cy="52" r="38" fill="#6366f1" opacity=".1"/>
<path d="M48 16v9" stroke="url(#nxBotAccent)" stroke-width="3.2" stroke-linecap="round"/>
<circle cx="48" cy="13" r="4.2" fill="#22d3ee"/>
<rect x="13" y="42" width="7" height="18" rx="3.5" fill="url(#nxBotAccent)"/>
<rect x="76" y="42" width="7" height="18" rx="3.5" fill="url(#nxBotAccent)"/>
<rect x="20" y="25" width="56" height="46" rx="18" fill="url(#nxBotBody)" stroke="url(#nxBotAccent)" stroke-width="2.4"/>
<rect x="27" y="34" width="42" height="26" rx="11" fill="url(#nxBotVisor)"/>
<circle cx="39" cy="46" r="4.2" fill="#22d3ee"/>
<circle cx="57" cy="46" r="4.2" fill="#22d3ee"/>
<circle cx="37.6" cy="44.6" r="1.3" fill="#ffffff"/>
<circle cx="55.6" cy="44.6" r="1.3" fill="#ffffff"/>
<path d="M42 54.5c3 2.6 9 2.6 12 0" stroke="#67e8f9" stroke-width="2.2" stroke-linecap="round"/>
<path d="M35 76c4-3 22-3 26 0" stroke="url(#nxBotAccent)" stroke-width="3" stroke-linecap="round" opacity=".55"/>
</svg>"""


def assistant_avatar() -> str:
    return ASSISTANT_AVATAR


# --------------------------------------------------------- empty-state art
EMPTY_ART = """<svg viewBox="0 0 160 120" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<defs>
<linearGradient id="nxEmptyA" x1="28" y1="28" x2="132" y2="100" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#4f46e5"/><stop offset="0.55" stop-color="#7c3aed"/><stop offset="1" stop-color="#22d3ee"/>
</linearGradient>
<linearGradient id="nxEmptyB" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#eef0ff"/><stop offset="1" stop-color="#e3f9fe"/>
</linearGradient>
<radialGradient id="nxEmptyGlow" cx="0.5" cy="0.5" r="0.5">
<stop offset="0" stop-color="#a5b4fc" stop-opacity=".65"/><stop offset="1" stop-color="#a5b4fc" stop-opacity="0"/>
</radialGradient>
</defs>
<circle cx="80" cy="62" r="46" fill="url(#nxEmptyGlow)"/>
<path d="M46 84c-9 0-16-6.6-16-14.8 0-8 6.3-14.4 14.2-14.7C47 43.6 57.5 35 70 35c12.9 0 23.6 9.2 25.4 21.2 7.6.6 13.6 6.6 13.6 14.2 0 7.9-6.6 14.2-14.8 14.2H46Z"
fill="url(#nxEmptyB)" stroke="url(#nxEmptyA)" stroke-width="2" stroke-linejoin="round"/>
<rect x="56" y="49" width="36" height="29" rx="6" fill="#fff" stroke="url(#nxEmptyA)" stroke-width="2"/>
<path d="M63 58h22M63 65h16M63 72h10" stroke="#c7d2fe" stroke-width="2.2" stroke-linecap="round"/>
<path d="M104 62l12 4.5v8.5c0 6.5-4.5 11.4-12 14-7.5-2.6-12-7.5-12-14v-8.5L104 62Z"
fill="url(#nxEmptyA)"/>
<path d="M99.5 74.5l3 3 6-6.2" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M116 34l2.2 5.4 5.4 2.2-5.4 2.2-2.2 5.4-2.2-5.4-5.4-2.2 5.4-2.2 2.2-5.4Z" fill="url(#nxEmptyA)" opacity=".9"/>
<circle cx="38" cy="44" r="3" fill="#a5b4fc"/>
</svg>"""


def empty_art() -> str:
    return EMPTY_ART


# ------------------------------------------------------ not-found / search art
NOT_FOUND_ART = """<svg viewBox="0 0 160 120" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<defs>
<linearGradient id="nxNfGrad" x1="25" y1="20" x2="135" y2="105" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#4f46e5"/><stop offset="0.55" stop-color="#7c3aed"/><stop offset="1" stop-color="#22d3ee"/>
</linearGradient>
</defs>
<ellipse cx="82" cy="102" rx="46" ry="8" fill="#6366f1" opacity=".12"/>
<rect x="60" y="34" width="46" height="36" rx="14" fill="#eef2ff" stroke="url(#nxNfGrad)" stroke-width="2.2"/>
<rect x="68" y="42" width="30" height="18" rx="7" fill="#0f173c"/>
<circle cx="77" cy="51" r="3" fill="#22d3ee"/><circle cx="89" cy="51" r="3" fill="#22d3ee"/>
<path d="M83 24v10" stroke="url(#nxNfGrad)" stroke-width="2.4" stroke-linecap="round"/>
<circle cx="83" cy="21" r="3.5" fill="#22d3ee"/>
<rect x="68" y="72" width="30" height="22" rx="9" fill="#eef2ff" stroke="url(#nxNfGrad)" stroke-width="2"/>
<circle cx="44" cy="58" r="14" fill="#ffffff" stroke="url(#nxNfGrad)" stroke-width="2.6"/>
<path d="M54 68l10 10" stroke="url(#nxNfGrad)" stroke-width="3.2" stroke-linecap="round"/>
<text x="116" y="42" fill="#818cf8" font-size="16" font-weight="800">?</text>
<text x="32" y="36" fill="#22d3ee" font-size="13" font-weight="800">?</text>
</svg>"""


def not_found_art() -> str:
    return NOT_FOUND_ART


# ------------------------------------------------------ auth cosmic globe art
AUTH_GLOBE_ART = """<svg viewBox="0 0 420 420" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<defs>
<radialGradient id="nxGlobeBg" cx="0.42" cy="0.38" r="0.58">
<stop offset="0" stop-color="#38bdf8" stop-opacity=".85"/>
<stop offset="0.45" stop-color="#4f46e5" stop-opacity=".75"/>
<stop offset="0.85" stop-color="#1e1b4b" stop-opacity=".95"/>
<stop offset="1" stop-color="#090d24" stop-opacity="0"/>
</radialGradient>
<linearGradient id="nxOrbit" x1="40" y1="60" x2="380" y2="360" gradientUnits="userSpaceOnUse">
<stop offset="0" stop-color="#22d3ee"/><stop offset="0.5" stop-color="#818cf8"/><stop offset="1" stop-color="#c084fc"/>
</linearGradient>
<radialGradient id="nxHalo" cx="0.5" cy="0.5" r="0.5">
<stop offset="0" stop-color="#6366f1" stop-opacity=".42"/><stop offset="1" stop-color="#6366f1" stop-opacity="0"/>
</radialGradient>
</defs>
<circle cx="210" cy="210" r="196" fill="url(#nxHalo)"/>
<circle cx="210" cy="210" r="134" fill="url(#nxGlobeBg)" stroke="url(#nxOrbit)" stroke-width="1.8"/>
<g stroke="#a5f3fc" stroke-opacity=".35" stroke-width="1.1">
<ellipse cx="210" cy="210" rx="134" ry="44"/>
<ellipse cx="210" cy="210" rx="134" ry="92"/>
<ellipse cx="210" cy="210" rx="46" ry="134"/>
<ellipse cx="210" cy="210" rx="94" ry="134"/>
<ellipse cx="210" cy="210" rx="168" ry="56" transform="rotate(-24 210 210)" stroke-dasharray="4 7" stroke-opacity=".55"/>
<ellipse cx="210" cy="210" rx="176" ry="62" transform="rotate(20 210 210)" stroke-opacity=".32"/>
</g>
<g stroke="#67e8f9" stroke-width="1.4" stroke-opacity=".75">
<path d="M136 168l56-30 62 24 40 48-54 58-76-18-28-82Z"/>
<path d="M192 138l22 72 80 0M164 250l50-40 26 58"/>
</g>
<g fill="#e0f2fe">
<circle cx="136" cy="168" r="4.5"/><circle cx="192" cy="138" r="5"/>
<circle cx="254" cy="162" r="4.2"/><circle cx="294" cy="210" r="5.2"/>
<circle cx="240" cy="268" r="4.5"/><circle cx="164" cy="250" r="4"/>
<circle cx="214" cy="210" r="6" fill="#22d3ee"/>
</g>
<circle cx="214" cy="210" r="14" fill="#22d3ee" opacity=".24"/>
<circle cx="62" cy="144" r="4" fill="#67e8f9"/>
<circle cx="366" cy="272" r="4.5" fill="#c084fc"/>
<circle cx="332" cy="84" r="3" fill="#ffffff" opacity=".8"/>
</svg>"""


def auth_globe_art() -> str:
    return AUTH_GLOBE_ART


# ------------------------------------------------------------ auth backdrop
def auth_backdrop() -> str:
    """Cosmic dark-navy backdrop for the sign-in screen, matching the reference."""
    return """<div class="nx-auth-bg" aria-hidden="true">
<div class="nx-auth-orb nx-auth-orb--1"></div>
<div class="nx-auth-orb nx-auth-orb--2"></div>
<div class="nx-auth-grid"></div>
</div>"""


AUTH_CSS = """
.stApp, [data-testid="stAppViewContainer"] {
  background: #060b1f !important;
  color: #eef2ff !important;
}

/* Completely hide all sidebars and sidebar toggle controls before login */
[data-testid="stSidebar"],
[data-testid="stSidebar"][aria-expanded="false"],
[data-testid="stSidebar"][aria-expanded="true"],
section[data-testid="stSidebar"],
[data-testid="stSidebarNav"],
[data-testid="stSidebarCollapseButton"],
[data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapsedControl"] {
  display: none !important;
  visibility: hidden !important;
  width: 0 !important;
  min-width: 0 !important;
  max-width: 0 !important;
  margin: 0 !important;
  padding: 0 !important;
  border: none !important;
  opacity: 0 !important;
  pointer-events: none !important;
}
@media (min-width: 960px) {
  [data-testid="stSidebar"],
  [data-testid="stSidebar"][aria-expanded="false"],
  [data-testid="stSidebar"][aria-expanded="true"],
  section[data-testid="stSidebar"] {
    display: none !important;
    visibility: hidden !important;
    width: 0 !important;
    min-width: 0 !important;
    max-width: 0 !important;
  }
}
[data-testid="stAppViewContainer"] [data-testid="stMain"],
[data-testid="stMain"] {
  margin-left: 0 !important;
  width: 100% !important;
}

.nx-auth-bg {
  position: fixed; inset: 0; overflow: hidden; z-index: 0; pointer-events: none;
  background: radial-gradient(120% 100% at 22% 18%, #121c4a 0%, #070d26 52%, #050919 100%);
}
.nx-auth-orb { position: absolute; border-radius: 50%; filter: blur(85px); }
.nx-auth-orb--1 {
  width: 560px; height: 560px; left: -120px; top: -100px; opacity: .48;
  background: radial-gradient(circle, #4f46e5 0%, transparent 70%);
}
.nx-auth-orb--2 {
  width: 640px; height: 640px; right: -180px; bottom: -180px; opacity: .34;
  background: radial-gradient(circle, #22d3ee 0%, transparent 70%);
}
.nx-auth-grid {
  position: absolute; inset: 0;
  background-image: radial-gradient(rgba(129, 140, 248, .22) 1px, transparent 1px);
  background-size: 26px 26px;
  mask-image: radial-gradient(85% 65% at 50% 45%, #000 0%, transparent 78%);
  -webkit-mask-image: radial-gradient(85% 65% at 50% 45%, #000 0%, transparent 78%);
}
.nx-auth-stage {
  position: relative; z-index: 2; padding: 1rem 0.5rem; text-align: center;
}
.nx-auth-stage-title {
  font-size: 1.85rem; font-weight: 850; color: #ffffff; letter-spacing: -.035em;
  margin-top: 0.35rem;
}
.nx-auth-stage-sub {
  font-size: 0.92rem; color: rgba(210, 222, 255, 0.8); margin-top: 0.35rem;
  max-width: 38ch; margin-left: auto; margin-right: auto; line-height: 1.55;
}
div[class*="st-key-nxauthcard"] {
  position: relative; z-index: 2;
  background: rgba(15, 22, 50, 0.92);
  border: 1px solid rgba(165, 180, 252, 0.3);
  border-radius: 22px;
  padding: 1.75rem 1.85rem 1.55rem 1.85rem;
  backdrop-filter: blur(18px);
  box-shadow: 0 32px 84px -32px rgba(0, 0, 0, .85), inset 0 1px 0 rgba(255, 255, 255, .12);
}
div[class*="st-key-nxauthcard"] label,
div[class*="st-key-nxauthcard"] [data-testid="stWidgetLabel"] p,
div[class*="st-key-nxauthcard"] [data-testid="stCheckbox"] label span,
div[class*="st-key-nxauthcard"] [data-testid="stCheckbox"] label p {
  color: #e2e8f0 !important;
  font-weight: 600 !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stForm"] {
  background: rgba(8, 13, 34, 0.58) !important;
  border: 1px solid rgba(165, 180, 252, 0.24) !important;
  border-radius: 14px !important;
  padding: 1.05rem 1.1rem 1.15rem 1.1rem !important;
}

/* Login inputs: single crisp border, bright white text, cyan caret, autofill override.
   Streamlit 1.67 no longer emits BaseWeb attributes; the bordered box is
   [data-testid="stTextInputRootElement"] and the field is [stTextInputField].
   Both are styled here so the dark card can never show white-on-white. */
div[class*="st-key-nxauthcard"] [data-testid="stTextInputRootElement"] {
  background: #0a122e !important;
  border: 1.5px solid rgba(165, 180, 252, 0.44) !important;
  border-radius: 10px !important;
  min-height: 44px !important;
  box-shadow: none !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stTextInputRootElement"]:focus-within {
  border-color: #38bdf8 !important;
  box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.24) !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stTextInputField"],
div[class*="st-key-nxauthcard"] .stTextInput input {
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
  color: #ffffff !important;
  -webkit-text-fill-color: #ffffff !important;
  caret-color: #38bdf8 !important;
  font-size: 0.94rem !important;
  font-weight: 500 !important;
  padding: 0.55rem 0.85rem !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stTextInputField"]::placeholder,
div[class*="st-key-nxauthcard"] .stTextInput input::placeholder {
  color: rgba(186, 200, 232, 0.58) !important;
  -webkit-text-fill-color: rgba(186, 200, 232, 0.58) !important;
  opacity: 1 !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stTextInputField"]:-webkit-autofill,
div[class*="st-key-nxauthcard"] [data-testid="stTextInputField"]:-webkit-autofill:hover,
div[class*="st-key-nxauthcard"] [data-testid="stTextInputField"]:-webkit-autofill:focus {
  -webkit-box-shadow: 0 0 0 1000px #0a122e inset !important;
  -webkit-text-fill-color: #ffffff !important;
  caret-color: #38bdf8 !important;
  transition: background-color 5000s ease-in-out 0s;
}
div[class*="st-key-nxauthcard"] [data-testid="stTextInput"] button {
  color: #e2e8f0 !important;
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
  min-height: auto !important;
  padding: 0.25rem 0.5rem !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stTextInput"] button svg {
  fill: #e2e8f0 !important;
  color: #e2e8f0 !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stTextInput"] button:hover svg {
  fill: #38bdf8 !important;
  color: #38bdf8 !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stAlert"] {
  background: #4a1122 !important;
  border: 1px solid rgba(251, 113, 133, 0.6) !important;
  color: #ffe4e6 !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stAlert"] > div,
div[class*="st-key-nxauthcard"] [data-testid^="stAlertContent"],
div[class*="st-key-nxauthcard"] [data-testid="stAlertContainer"] {
  background: transparent !important;
  border-color: transparent !important;
  color: #ffe4e6 !important;
}
div[class*="st-key-nxauthcard"] [data-testid="InputInstructions"],
div[class*="st-key-nxauthcard"] [data-testid="InputInstructions"] * {
  color: rgba(203, 213, 245, 0.82) !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stAlert"] p,
div[class*="st-key-nxauthcard"] [data-testid="stAlert"] span {
  color: #ffe4e6 !important;
}
/* Alerts on the dark card: solid fills, so a translucent tint can never land on
   a light base and leave pale text on a pale box (the unreadable "sign-in
   failed" message users reported). */
div[class*="st-key-nxauthcard"] .nx-alert,
div[class*="st-key-nxauthcard"] .nx-alert p,
div[class*="st-key-nxauthcard"] .nx-alert span {
  font-size: 0.83rem;
  line-height: 1.5;
}
div[class*="st-key-nxauthcard"] .nx-alert--warn {
  background: #452c07 !important;
  border: 1px solid rgba(251, 191, 36, 0.55) !important;
  color: #fde68a !important;
}
div[class*="st-key-nxauthcard"] .nx-alert--err {
  background: #4a1122 !important;
  border: 1px solid rgba(251, 113, 133, 0.6) !important;
  color: #ffe4e6 !important;
}
div[class*="st-key-nxauthcard"] .nx-alert--info {
  background: #0c2b45 !important;
  border: 1px solid rgba(103, 232, 249, 0.45) !important;
  color: #e0f2fe !important;
}
div[class*="st-key-nxauthcard"] .nx-alert--ok {
  background: #06301f !important;
  border: 1px solid rgba(52, 211, 153, 0.45) !important;
  color: #d1fae5 !important;
}
div[class*="st-key-nxauthcard"] .nx-alert svg { color: currentColor !important; }

/* Crisp segmented login tabs */
div[class*="st-key-nxauthcard"] .stTabs [role="tablist"] {
  gap: 0.4rem;
  background: rgba(8, 13, 34, 0.78);
  border: 1px solid rgba(165, 180, 252, 0.24);
  border-radius: 12px;
  padding: 0.28rem;
  margin-bottom: 0.35rem;
}
div[class*="st-key-nxauthcard"] .stTabs [data-testid="stTab"] {
  flex: 1 1 0;
  justify-content: center;
  border-radius: 9px !important;
  padding: 0.56rem 0.75rem !important;
  border-bottom: none !important;
  color: #cbd5e1 !important;
  font-weight: 650 !important;
  font-size: 0.86rem !important;
  background: transparent !important;
  transition: all 0.16s ease;
}
div[class*="st-key-nxauthcard"] .stTabs [data-testid="stTab"] p {
  color: #cbd5e1 !important;
  font-weight: 650 !important;
}
div[class*="st-key-nxauthcard"] .stTabs [data-testid="stTab"]:hover {
  background: rgba(99, 102, 241, 0.2) !important;
  color: #ffffff !important;
}
div[class*="st-key-nxauthcard"] .stTabs [aria-selected="true"] {
  background: linear-gradient(135deg, #4f46e5 0%, #6366f1 60%, #0ea5e9 100%) !important;
  color: #ffffff !important;
  box-shadow: 0 8px 20px -8px rgba(79, 70, 229, 0.9);
}
div[class*="st-key-nxauthcard"] .stTabs [aria-selected="true"] p {
  color: #ffffff !important;
  font-weight: 700 !important;
}
div[class*="st-key-nxauthcard"] .stTabs .react-aria-SelectionIndicator {
  display: none !important;
}

/* Crystal-clear primary submit and action buttons on login screen */
div[class*="st-key-nxauthcard"] .stButton > button[kind="primary"],
div[class*="st-key-nxauthcard"] .stFormSubmitButton > button,
div[class*="st-key-nxauthcard"] [data-testid="stFormSubmitButton"] button,
div[class*="st-key-nxauthcard"] [data-testid="stBaseButton-primary"],
div[class*="st-key-nxauthcard"] [data-testid="stBaseButton-primaryFormSubmit"] {
  background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 55%, #06b6d4 100%) !important;
  border: 1px solid rgba(199, 210, 254, 0.38) !important;
  border-radius: 12px !important;
  min-height: 46px !important;
  padding: 0.62rem 1.2rem !important;
  color: #ffffff !important;
  font-size: 0.95rem !important;
  font-weight: 700 !important;
  letter-spacing: 0.01em !important;
  box-shadow: 0 12px 28px -8px rgba(99, 102, 241, 0.85) !important;
  transition: transform 0.15s ease, filter 0.15s ease, box-shadow 0.15s ease !important;
}
div[class*="st-key-nxauthcard"] .stButton > button[kind="primary"] p,
div[class*="st-key-nxauthcard"] .stFormSubmitButton > button p,
div[class*="st-key-nxauthcard"] [data-testid="stFormSubmitButton"] button p,
div[class*="st-key-nxauthcard"] [data-testid="stBaseButton-primary"] p,
div[class*="st-key-nxauthcard"] [data-testid="stBaseButton-primaryFormSubmit"] p {
  color: #ffffff !important;
  font-weight: 700 !important;
  font-size: 0.95rem !important;
}
div[class*="st-key-nxauthcard"] .stButton > button[kind="primary"]:hover,
div[class*="st-key-nxauthcard"] .stFormSubmitButton > button:hover,
div[class*="st-key-nxauthcard"] [data-testid="stFormSubmitButton"] button:hover,
div[class*="st-key-nxauthcard"] [data-testid="stBaseButton-primary"]:hover,
div[class*="st-key-nxauthcard"] [data-testid="stBaseButton-primaryFormSubmit"]:hover {
  filter: brightness(1.08) !important;
  transform: translateY(-1px) !important;
  box-shadow: 0 16px 34px -8px rgba(6, 182, 212, 0.78) !important;
}

/* Distinct emerald-teal high-contrast button inside the Admin Login portal */
div[class*="st-key-nxadminlogin"] [data-testid="stFormSubmitButton"] button,
div[class*="st-key-nxadminlogin"] .stFormSubmitButton > button,
div[class*="st-key-nxadminlogin"] [data-testid="stBaseButton-primaryFormSubmit"],
div[class*="st-key-nxadminlogin"] [data-testid="stBaseButton-primary"] {
  background: linear-gradient(135deg, #059669 0%, #0d9488 52%, #0284c7 100%) !important;
  border: 1px solid rgba(110, 231, 183, 0.48) !important;
  box-shadow: 0 12px 28px -8px rgba(13, 148, 136, 0.85) !important;
}
div[class*="st-key-nxadminlogin"] [data-testid="stFormSubmitButton"] button:hover,
div[class*="st-key-nxadminlogin"] .stFormSubmitButton > button:hover,
div[class*="st-key-nxadminlogin"] [data-testid="stBaseButton-primaryFormSubmit"]:hover,
div[class*="st-key-nxadminlogin"] [data-testid="stBaseButton-primary"]:hover {
  box-shadow: 0 16px 34px -8px rgba(16, 185, 129, 0.85) !important;
}

/* Clear secondary buttons on login screen */
div[class*="st-key-nxauthcard"] [data-testid="stBaseButton-secondary"] {
  background: rgba(30, 41, 82, 0.94) !important;
  border: 1.5px solid rgba(165, 180, 252, 0.45) !important;
  border-radius: 12px !important;
  min-height: 46px !important;
  color: #ffffff !important;
  font-weight: 700 !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stBaseButton-secondary"] p {
  color: #ffffff !important;
  font-weight: 700 !important;
  font-size: 0.92rem !important;
}
div[class*="st-key-nxauthcard"] [data-testid="stBaseButton-secondary"]:hover {
  background: rgba(55, 65, 120, 0.96) !important;
  border-color: #67e8f9 !important;
}

/* Portal role banners inside User Login vs Admin Login */
.nx-portal-banner {
  display: flex;
  align-items: flex-start;
  gap: 0.65rem;
  padding: 0.72rem 0.9rem;
  border-radius: 12px;
  margin-bottom: 0.75rem;
  font-size: 0.8rem;
  line-height: 1.45;
}
.nx-portal-banner--user {
  background: rgba(79, 70, 229, 0.18);
  border: 1px solid rgba(129, 140, 248, 0.38);
  color: #e0e7ff;
}
.nx-portal-banner--admin {
  background: rgba(16, 185, 129, 0.16);
  border: 1px solid rgba(52, 211, 153, 0.42);
  color: #d1fae5;
}
.nx-portal-banner strong {
  display: block;
  font-size: 0.85rem;
  color: #ffffff;
  margin-bottom: 0.12rem;
}

.nx-auth-card { position: relative; z-index: 2; }
.nx-auth-head { text-align: center; margin-bottom: 1rem; }
.nx-auth-logo {
  width: 54px; height: 54px; margin: 0 auto 0.7rem auto; border-radius: 16px;
  display: grid; place-items: center;
  background: linear-gradient(145deg, rgba(79, 70, 229, 0.35), rgba(34, 211, 238, 0.18));
  border: 1px solid rgba(165, 180, 252, 0.3);
  box-shadow: 0 14px 32px -12px rgba(99, 102, 241, .9);
}
.nx-auth-logo svg { width: 34px; height: 34px; }
.nx-auth-title { font-size: 1.45rem; font-weight: 820; color: #ffffff; letter-spacing: -.03em; }
.nx-auth-sub { font-size: .84rem; color: rgba(203, 213, 245, 0.8); margin-top: .28rem; }
.nx-auth-foot { text-align: center; font-size: .75rem; color: rgba(203, 213, 245, 0.72); margin-top: 0.9rem; }
"""


def inject_auth_css() -> str:
    return f"<style>{AUTH_CSS}</style>"
