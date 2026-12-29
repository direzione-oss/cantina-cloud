# -*- coding: utf-8 -*-
"""
cantina_app.py — CantinaPro SaaS Platform
Piattaforma multi-tenant per la gestione di cantine vino.
Ruoli: superadmin | admin (cliente) | portale pubblico
"""
import streamlit as st
import os, random, base64, datetime, hashlib, re, smtplib, uuid
import urllib.parse, urllib.request
import html as _html  # html.escape() per prevenire XSS in unsafe_allow_html
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from io import BytesIO
from fpdf import FPDF
from PIL import Image

import supabase_client as db
from modules import ai_scanner, excel_io, stripe_billing, analytics, portal

# ─────────────────────────────────────────────────────────────────────────────
# CONFIG & STILE
# ─────────────────────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="CantinaPro — Gestionale",
    page_icon="🍷",
    layout="wide",
    initial_sidebar_state="auto"
)

VIEW_MODES = {
    "auto": "🔄 Auto",
    "mobile": "📱 Cellulare",
    "ipad": "📟 iPad",
    "desktop": "🖥️ Desktop",
}
_VIEW_SELECTOR_KEYS = ("view_sel_sidebar", "view_sel_topbar", "view_sel_novita")


def rileva_dispositivo_auto() -> str:
    """Rileva automaticamente il tipo di dispositivo dallo User-Agent HTTP."""
    try:
        headers = st.context.headers
        ua = str(headers.get("User-Agent", "") or headers.get("user-agent", "")).lower()
    except Exception:
        ua = ""
    if any(k in ua for k in ("ipad", "tablet", "playbook", "silk")) or (
        "android" in ua and "mobile" not in ua
    ):
        return "ipad"
    if any(k in ua for k in ("iphone", "ipod", "android", "mobile", "windows phone", "blackberry")):
        return "mobile"
    return "desktop"


def init_view_mode():
    """Inizializza la preferenza di visualizzazione leggendo eventuale ?view=... nell'URL."""
    if "view_mode_pref" not in st.session_state:
        qp_view = str(st.query_params.get("view", "")).strip().lower()
        st.session_state.view_mode_pref = qp_view if qp_view in VIEW_MODES else "auto"


def get_active_view_mode() -> str:
    """Restituisce la modalità attiva ('mobile', 'ipad' o 'desktop')."""
    pref = st.session_state.get("view_mode_pref", "auto")
    if pref == "auto":
        return rileva_dispositivo_auto()
    return pref


def _on_view_selector_change(changed_key: str):
    """Sincronizza tutti i selettori di visualizzazione e aggiorna ?view= nell'URL."""
    scelta = st.session_state.get(changed_key)
    if scelta in VIEW_MODES:
        st.session_state.view_mode_pref = scelta
        for k in _VIEW_SELECTOR_KEYS:
            st.session_state[k] = scelta
        if scelta == "auto":
            st.query_params.pop("view", None)
        else:
            st.query_params["view"] = scelta
    else:
        st.session_state[changed_key] = st.session_state.get("view_mode_pref", "auto")


def render_view_selector(key: str, compact: bool = False):
    """Mostra il selettore manuale della visualizzazione (Auto / Cellulare / iPad / Desktop)."""
    current = st.session_state.get("view_mode_pref", "auto")
    if st.session_state.get(key) != current:
        st.session_state[key] = current
    options = list(VIEW_MODES.keys())
    label = "👁️ Visualizzazione"
    if hasattr(st, "segmented_control"):
        st.segmented_control(
            label,
            options=options,
            format_func=lambda k: VIEW_MODES[k],
            key=key,
            on_change=_on_view_selector_change,
            args=(key,),
            label_visibility="collapsed" if compact else "visible",
        )
    else:
        st.radio(
            label,
            options=options,
            format_func=lambda k: VIEW_MODES[k],
            horizontal=True,
            key=key,
            on_change=_on_view_selector_change,
            args=(key,),
            label_visibility="collapsed" if compact else "visible",
        )


init_view_mode()
ACTIVE_VIEW = get_active_view_mode()

PRIMARY    = "#8B1A1A"   # bordeaux
ACCENT     = "#C9A84C"   # oro
BG_DARK    = "#0D0D0D"
CARD_BG    = "#1A1A1A"
SIDEBAR_BG = "#111111"
TEXT_MAIN  = "#F0EDE8"
TEXT_MUTED = "#888888"

_BTN_MIN_H = "44px" if ACTIVE_VIEW == "mobile" else ("42px" if ACTIVE_VIEW == "ipad" else "38px")
_IMG_MAX_H = "260px" if ACTIVE_VIEW == "mobile" else ("300px" if ACTIVE_VIEW == "ipad" else "none")
_STICKY_POS = "static" if ACTIVE_VIEW == "mobile" else "sticky"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

/* ── SFONDO GLOBALE ── */
html, body {{
    background-color: {BG_DARK} !important;
    font-family: 'Inter', sans-serif !important;
    color: {TEXT_MAIN} !important;
}}
.stApp, [data-testid="stAppViewContainer"],
[data-testid="stMain"], [data-testid="block-container"],
header[data-testid="stHeader"] {{
    background-color: {BG_DARK} !important;
    position: sticky !important;
    top: 0 !important;
    z-index: 99 !important;
}}
header[data-testid="stHeader"] * {{
    color: {TEXT_MAIN} !important;
}}
/* ── BARRA SUPERIORE FISSA (I Miei Vini / Mignon) ── */
[data-testid="stVerticalBlockBorderWrapper"]:has(.cantina-sticky-bar) {{
    position: {_STICKY_POS} !important;
    top: 2.85rem !important;
    z-index: 90 !important;
    background-color: {BG_DARK} !important;
    border: 1px solid #2A2A2A !important;
    border-radius: 12px !important;
    box-shadow: 0 8px 22px rgba(0, 0, 0, 0.78) !important;
    margin-bottom: 10px !important;
}}

/* ── TESTO GLOBALE — solo tag semantici, NO div generico ── */
p, h1, h2, h3, h4, h5, h6, li, span, label, b, strong,
.stMarkdown p, .stMarkdown span, .stMarkdown b, .stMarkdown strong,
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] span,
[data-testid="stMarkdownContainer"] b,
[data-testid="stMarkdownContainer"] strong {{ color: {TEXT_MAIN} !important; }}

/* ── DIALOG / MODAL: sfondo scuro — selettori multipli per Streamlit ── */
div[role="dialog"],
[data-baseweb="dialog"],
[data-baseweb="modal"],
[data-baseweb="block"][role="dialog"],
[data-testid="stModal"],
[data-testid="stDialog"],
[data-testid="stDialog"] > div,
[data-testid="stDialog"] > div > div {{
    background-color: #1A1A1A !important;
    border: 1px solid #2A2A2A !important;
    border-radius: 16px !important;
    box-shadow: 0 8px 32px rgba(0,0,0,0.8) !important;
}}
/* Overlay */
[data-baseweb="modal-backdrop"],
[data-baseweb="overlay"] {{
    background: rgba(0,0,0,0.75) !important;
    backdrop-filter: blur(4px) !important;
}}
/* Testo nel dialog */
[data-testid="stDialog"] p,
[data-testid="stDialog"] span,
[data-testid="stDialog"] h1,
[data-testid="stDialog"] h2,
[data-testid="stDialog"] h3,
[data-testid="stDialog"] h4,
[data-testid="stDialog"] div,
[data-testid="stDialog"] label,
div[role="dialog"] p,
div[role="dialog"] span,
div[role="dialog"] label {{
    color: {TEXT_MAIN} !important;
}}
/* Titolo dialog */
[data-testid="stDialogTitle"] p, [data-testid="stDialogTitle"] * {{
    color: {ACCENT} !important; font-weight: 700 !important;
}}
/* Input dentro dialog */
div[role="dialog"] input, div[role="dialog"] textarea {{
    background: #252525 !important; color: {TEXT_MAIN} !important;
    border-color: #3A3A3A !important;
}}


/* ── LABEL FORM ── */
[data-testid="stTextInput"] label,
[data-testid="stTextArea"] label,
[data-testid="stNumberInput"] label,
[data-testid="stSelectbox"] label,
[data-testid="stFileUploader"] label,
[data-testid="stCheckbox"] label,
[data-testid="stForm"] label,
.stTextInput label, .stTextArea label, .stSelectbox label, .stNumberInput label {{
    color: {TEXT_MAIN} !important; font-weight: 500 !important; opacity: 1 !important;
}}
[data-testid="stCheckbox"] label span {{ color: {TEXT_MAIN} !important; }}

/* ── INPUT FIELDS ── */
div[data-baseweb="input"], div[data-baseweb="textarea"] {{
    background-color: #252525 !important; border-radius: 8px !important;
}}
div[data-baseweb="input"] input,
div[data-baseweb="textarea"] textarea {{
    background-color: #252525 !important; border: 1px solid #3A3A3A !important;
    color: {TEXT_MAIN} !important; border-radius: 8px !important;
    font-family: 'Inter', sans-serif !important;
}}
div[data-baseweb="input"] input::placeholder,
div[data-baseweb="textarea"] textarea::placeholder {{ color: #666 !important; }}
div[data-baseweb="input"] input:focus {{ border-color: {ACCENT} !important; }}
[data-testid="stNumberInput"] input {{
    background-color: #252525 !important; color: {TEXT_MAIN} !important;
    border: 1px solid #3A3A3A !important;
}}

/* ── SELECTBOX ── */
div[data-baseweb="select"] > div, div[data-baseweb="select"] {{
    background-color: #252525 !important; border-color: #3A3A3A !important;
    color: {TEXT_MAIN} !important; border-radius: 8px !important;
}}
div[data-baseweb="select"] span, div[data-baseweb="select"] div {{
    color: {TEXT_MAIN} !important; background-color: transparent !important;
}}
[data-baseweb="menu"] li, ul[data-testid="stSelectboxVirtualDropdown"] li {{
    background-color: #1A1A1A !important; color: {TEXT_MAIN} !important;
}}
[data-baseweb="menu"] li:hover {{ background-color: {PRIMARY}44 !important; }}

/* ── SIDEBAR ── */
[data-testid="stSidebar"] {{ background-color: {SIDEBAR_BG} !important; border-right: 1px solid #222 !important; }}
[data-testid="stSidebar"] * {{ color: {TEXT_MAIN} !important; }}
[data-testid="stSidebar"] input {{ background-color: #252525 !important; color: {TEXT_MAIN} !important; }}

/* ── PULSANTI: approccio inverso — tutti scuri, poi primary bordeaux ── */
/* Step 1: forza TUTTI i button a scuro di default */
.stButton button,
[data-testid^="baseButton"],
[data-testid^="stBaseButton"] {{
    background: #252525 !important;
    border: 1px solid #444 !important;
    color: {TEXT_MAIN} !important;
    border-radius: 8px !important;
    font-family: 'Inter', sans-serif !important;
    font-weight: 500 !important;
    box-shadow: none !important;
    transition: all 0.2s ease !important;
}}
.stButton button:hover,
[data-testid^="baseButton"]:hover,
[data-testid^="stBaseButton"]:hover {{
    background: #1E1E1E !important;
    border-color: {ACCENT} !important;
    color: {ACCENT} !important;
    transform: none !important;
}}
/* Step 2: primary button — stile bordeaux */
[data-testid="baseButton-primary"],
[data-testid="stBaseButton-primary"],
[data-testid="stFormSubmitButton"] button[kind="primary"],
button[kind="primary"] {{
    background: linear-gradient(135deg, {PRIMARY}, #6B1414) !important;
    border: none !important;
    color: white !important;
    font-weight: 600 !important;
    box-shadow: 0 2px 8px rgba(139,26,26,0.3) !important;
}}
[data-testid="baseButton-primary"]:hover,
[data-testid="stBaseButton-primary"]:hover,
[data-testid="stFormSubmitButton"] button[kind="primary"]:hover,
button[kind="primary"]:hover {{
    background: linear-gradient(135deg, #a32020, {PRIMARY}) !important;
    border: none !important;
    color: white !important;
    transform: translateY(-1px) !important;
    box-shadow: 0 4px 16px rgba(139,26,26,0.5) !important;
}}

/* ── METRICHE ── */
[data-testid="stMetric"] {{
    background: {CARD_BG}; border-radius: 12px; padding: 16px;
    border: 1px solid #2A2A2A; border-top: 3px solid {PRIMARY};
}}
[data-testid="stMetricValue"],
[data-testid="stMetricValue"] * {{ color: {ACCENT} !important; font-weight: 700 !important; }}
[data-testid="stMetricLabel"],
[data-testid="stMetricLabel"] p,
[data-testid="stMetricLabel"] div,
[data-testid="stMetricLabel"] span,
[data-testid="stMetricLabel"] label {{
    color: #CCCCCC !important; font-size: 0.85em !important; opacity: 1 !important;
}}

/* ── TABS ── */
[data-testid="stTabs"] button {{
    background: transparent !important; color: #AAAAAA !important;
    border-bottom: 2px solid transparent !important;
    box-shadow: none !important; border-radius: 0 !important;
    padding: 8px 16px !important; font-weight: 500 !important;
}}
[data-testid="stTabs"] button[aria-selected="true"] {{
    color: {ACCENT} !important; border-bottom-color: {ACCENT} !important;
}}

/* ── EXPANDER ── */
details summary,
[data-testid="stExpander"] summary,
[data-testid="stExpander"] details summary {{
    background-color: #201A1C !important;
    color: {TEXT_MAIN} !important;
    font-weight: 600 !important;
    border-radius: 10px !important;
}}
[data-testid="stExpander"] summary:hover {{
    background-color: #2B2024 !important;
}}
[data-testid="stExpander"] {{
    border: 1px solid #2F2A2C !important;
    background: {CARD_BG} !important;
    border-radius: 10px !important;
    overflow: hidden !important;
}}
[data-testid="stExpander"] summary p,
[data-testid="stExpander"] summary span,
[data-testid="stExpander"] summary svg {{ color: {TEXT_MAIN} !important; fill: {TEXT_MAIN} !important; }}
[data-testid="stExpanderDetails"] {{
    background-color: {CARD_BG} !important;
    color: {TEXT_MAIN} !important;
}}

/* ── CAPTION ── */
[data-testid="stCaptionContainer"] p, .stCaption p {{ color: #888 !important; font-size: 0.8em !important; }}

/* ── FILE UPLOADER ── */
[data-testid="stFileUploader"] {{
    background: #1E1E1E !important; border: 1px dashed #3A3A3A !important; border-radius: 8px !important;
}}
[data-testid="stFileUploader"] p, [data-testid="stFileUploader"] span {{ color: #AAAAAA !important; }}

/* ── ALERT BOXES (success / info / warning / error) ── */
[data-testid="stAlert"],
[data-testid="stAlert"] > div,
[data-testid="stAlertContainer"] {{
    background-color: #1C1C22 !important;
    border: 1px solid #33333D !important;
    border-radius: 10px !important;
    color: {TEXT_MAIN} !important;
}}
[data-testid="stAlert"] p,
[data-testid="stAlert"] div,
[data-testid="stAlert"] span,
[data-testid="stAlert"] strong,
[data-testid="stAlert"] b {{ color: {TEXT_MAIN} !important; }}
[data-testid="stException"], [data-testid="stException"] * {{ color: #F0EDE8 !important; }}

/* ── TOOLTIP scuri ── */
[data-testid="stTooltipContent"],
[data-baseweb="tooltip"] div,
div[role="tooltip"],
.stTooltipContent,
[data-placement] div[role="tooltip"] {{
    background-color: #252525 !important;
    color: {TEXT_MAIN} !important;
    border: 1px solid #3A3A3A !important;
    border-radius: 8px !important;
    font-size: 1em !important;
    padding: 8px 12px !important;
    line-height: 1.5 !important;
    box-shadow: 0 4px 12px rgba(0,0,0,0.6) !important;
}}
/* Freccia del tooltip */
[data-baseweb="tooltip"] [data-placement] {{
    background-color: #252525 !important;
}}


/* ── CARD VINO ── */
.wine-card {{
    background: {CARD_BG}; border-radius: 14px; border: 1px solid #252525;
    margin-bottom: 16px; overflow: hidden; transition: all 0.2s ease;
    box-shadow: 0 4px 16px rgba(0,0,0,0.4);
}}
.wine-card:hover {{ border-color: {PRIMARY}; box-shadow: 0 6px 24px rgba(139,26,26,0.25); }}
.wine-card-header {{
    background: linear-gradient(90deg, {PRIMARY}22, transparent);
    padding: 10px 14px; border-bottom: 1px solid #2A2A2A;
    font-weight: 600; font-size: 0.95em; color: {TEXT_MAIN};
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}
.wine-badge {{
    display: inline-block; padding: 2px 8px; border-radius: 20px;
    font-size: 0.72em; font-weight: 600; background: {PRIMARY}33;
    color: {ACCENT}; border: 1px solid {PRIMARY}44; margin-left: 6px;
}}

/* ── STAT BOX ── */
.stat-box {{
    flex: 1; min-width: 140px; background: {CARD_BG};
    border-radius: 10px; padding: 14px 16px;
    border: 1px solid #222; border-left: 4px solid {PRIMARY};
}}
.stat-box .val {{ font-size: 1.6em; font-weight: 700; color: {ACCENT}; }}
.stat-box .lbl {{ font-size: 0.78em; color: #AAAAAA; margin-top: 2px; }}

/* ── BADGE ── */
.badge-attivo {{ background: #14532d33; color: #4ade80; padding: 2px 10px; border-radius: 20px; font-size: 0.75em; }}
.badge-disattivo {{ background: #7f1d1d33; color: #f87171; padding: 2px 10px; border-radius: 20px; font-size: 0.75em; }}
.badge-piano {{ background: {ACCENT}22; color: {ACCENT}; padding: 2px 10px; border-radius: 20px; font-size: 0.75em; }}

/* ── MISC ── */
hr {{ border-color: #2A2A2A !important; margin: 20px 0 !important; }}
* {{ scrollbar-width: auto; scrollbar-color: {PRIMARY} #181818; }}
::-webkit-scrollbar {{ width: 12px; height: 12px; }}
::-webkit-scrollbar-track {{ background: #181818; border-radius: 6px; }}
::-webkit-scrollbar-thumb {{ background: {PRIMARY}; border-radius: 6px; border: 2px solid #181818; }}
::-webkit-scrollbar-thumb:hover {{ background: {ACCENT}; }}

/* ── PORTALE ── */
.portale-hero {{
    background: linear-gradient(135deg, {PRIMARY}, #3d0000);
    padding: 60px 40px; text-align: center; border-radius: 0 0 30px 30px; margin-bottom: 40px;
}}
.portale-wine-card {{
    background: white; border-radius: 12px; overflow: hidden;
    box-shadow: 0 4px 20px rgba(0,0,0,0.1); transition: transform 0.2s; height: 100%;
}}
.portale-wine-card:hover {{ transform: translateY(-4px); }}

/* ── RESPONSIVE MOBILE & IPAD ── */
.stButton button, [data-testid^="baseButton"], [data-testid^="stBaseButton"] {{
    min-height: {_BTN_MIN_H};
}}
div[data-testid="stImage"] img {{
    max-height: {_IMG_MAX_H};
    object-fit: contain;
    margin: 0 auto;
}}
/* Mantiene affiancati i pulsanti azione compatti anche su smartphone/tablet */
div:has(> .compact-row-marker) + div[data-testid="stHorizontalBlock"] {{
    flex-wrap: nowrap !important;
    gap: 5px !important;
}}
div:has(> .compact-row-marker) + div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {{
    min-width: 0 !important;
    flex: 1 1 0 !important;
    width: auto !important;
}}
div:has(> .compact-row-marker) + div[data-testid="stHorizontalBlock"] button {{
    padding-left: 4px !important;
    padding-right: 4px !important;
}}
/* Scorrimento fluido per i tab su schermi touch */
div[data-testid="stTabs"] [role="tablist"] {{
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: thin;
    flex-wrap: nowrap;
}}
div[data-testid="stTabs"] [role="tab"] {{
    white-space: nowrap;
    flex-shrink: 0;
}}
@media (max-width: 1024px) {{
    .block-container {{
        padding-left: 1rem !important;
        padding-right: 1rem !important;
    }}
    .stButton button, [data-testid^="baseButton"], [data-testid^="stBaseButton"] {{
        min-height: 42px;
    }}
}}
@media (max-width: 640px) {{
    .block-container {{
        padding-left: 0.65rem !important;
        padding-right: 0.65rem !important;
    }}
    [data-testid="stVerticalBlockBorderWrapper"]:has(.cantina-sticky-bar) {{
        position: static !important;
    }}
    .stButton button, [data-testid^="baseButton"], [data-testid^="stBaseButton"] {{
        min-height: 44px;
    }}
    div[data-testid="stImage"] img {{
        max-height: 260px;
        object-fit: contain;
    }}
    .stat-box {{
        min-width: 120px;
        padding: 10px 12px;
    }}
    .stat-box .val {{
        font-size: 1.3em;
    }}
    .portale-hero {{
        padding: 36px 18px;
    }}
}}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────────────────────────
# COSTANTI
# ─────────────────────────────────────────────────────────────────────────────

CATEGORIE_BASE = ["⚠️ DA CATALOGARE","Rossi","Bianchi","Spumanti","Champagne","Frizzanti","Liquori","Birre","Provati","Altro"]
TIPI_VINO      = ["Fermo","Mosso","Frizzante","Metodo Classico","Charmat","Passito"]
SCALA_ZUCCHERI = ["N.S.","Pas Dosé","Extra Brut","Brut","Extra Dry","Dry","Demi Sec","Dolce"]

PIANI = {"trial": "🌟 Trial", "base": "🥈 Base", "pro": "🥇 Pro", "enterprise": "💎 Enterprise"}

def _get_secret(key: str, default: str = "") -> str:
    val = os.environ.get(key)
    if val:
        return val
    try:
        return st.secrets.get(key, default) or default
    except Exception:
        return default

SUPERADMIN_EMAIL = _get_secret("SUPERADMIN_EMAIL", "direzione@serrastudio.it")
APP_BASE_URL     = _get_secret("APP_BASE_URL", "https://cantina.187.126.30.207.sslip.io")

# ─────────────────────────────────────────────────────────────────────────────
# SESSION STATE
# ─────────────────────────────────────────────────────────────────────────────

def init_state():
    defaults = {
        "logged_in": False,
        "user": None,
        "ruolo": None,
        "page": "novita",
        "tenant_view": None,
        "id_modifica": None,
        "sezione_cantina": "VINI",
        "luogo_sel": "TUTTE LE SEDI",
        "cat_sel": "TUTTI",
        "login_attempts": 0,
        "login_blocked_until": None,
        "inv_pagina": 0,
        "inv_tipo_key": "",  # chiave per reset pagina al cambio filtri
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

init_state()

# ─────────────────────────────────────────────────────────────────────────────
# UTILITY (definite subito: servono nei handler pubblici senza login)
# ─────────────────────────────────────────────────────────────────────────────

def to_float(x):
    try: return float(str(x).replace(",", "."))
    except (ValueError, TypeError): return 0.0

def to_int(x):
    try: return int(str(x).split()[0])
    except (ValueError, TypeError, IndexError): return 0

def calcola_totali(data):
    bottiglie = sum(to_int(v.get("qta",0)) for v in data if v.get("tipo_cat") != "Provati")
    valore = sum(to_int(v.get("qta",0)) * to_float(v.get("prezzo",0)) for v in data if v.get("tipo_cat") != "Provati")
    return bottiglie, valore

def _clear_data_caches():
    db.get_vini.clear()
    db.get_mignon.clear()
    db.get_vini_portale.clear()

def _is_titolare() -> bool:
    if st.session_state.get("ruolo") == "superadmin":
        return True
    u = st.session_state.get("user") or {}
    return u.get("ruolo_interno", "titolare") == "titolare"

def _current_actor_email() -> str:
    u = st.session_state.get("user") or {}
    return u.get("utente_email") or u.get("email") or ""

# ─────────────────────────────────────────────────────────────────────────────
# PAGINE PUBBLICHE (accessibili senza login via query params)
# ─────────────────────────────────────────────────────────────────────────────

params = st.query_params
portale_slug = params.get("portale", "")
lista_slug   = params.get("lista", "")
lista_luogo  = params.get("luogo", "")
reset_token_param = params.get("reset", "")
billing_status = params.get("billing", "")
billing_session_id = params.get("session_id", "")

# ─────────────────────────────────────────────────────────────────────────────
# RITORNO DA STRIPE CHECKOUT (?billing=success&session_id=...)
# ─────────────────────────────────────────────────────────────────────────────

if billing_status == "success" and billing_session_id:
    res_b, err_b = stripe_billing.verify_checkout_session(billing_session_id)
    if res_b and res_b.get("tenant_id"):
        db.update_tenant(res_b["tenant_id"], {
            "piano": res_b["piano"],
            "portale_attivo": True,
            "stripe_customer_id": res_b.get("stripe_customer_id", ""),
            "stripe_subscription_id": res_b.get("stripe_subscription_id", ""),
        })
        if st.session_state.get("user") and st.session_state.user.get("id") == res_b["tenant_id"]:
            st.session_state.user = db.get_tenant(res_b["tenant_id"])
            st.session_state.user["ruolo_interno"] = "titolare"
        st.success(f"🎉 Abbonamento attivato con successo! Piano attivo: **{res_b['piano'].upper()}**.")
        st.query_params.clear()
    elif err_b:
        st.error(f"⚠️ Verifica pagamento: {err_b}")
elif billing_status == "cancel":
    st.info("Pagamento annullato. Puoi attivare un piano in qualsiasi momento dalla sezione Abbonamento.")
    st.query_params.clear()

# ─────────────────────────────────────────────────────────────────────────────
# RESET PASSWORD (route pubblica: ?reset=TOKEN)
# ─────────────────────────────────────────────────────────────────────────────

if reset_token_param:
    tenant_reset = db.verify_reset_token(reset_token_param)
    _, col_r, _ = st.columns([1, 1.2, 1])
    with col_r:
        st.markdown(f"""
        <div style="text-align:center;padding:40px 0 20px;">
            <div style="font-size:3em;margin-bottom:8px;">🔑</div>
            <div style="font-size:1.8em;font-weight:700;color:{TEXT_MAIN};">Reimposta Password</div>
            <div style="color:{TEXT_MUTED};font-size:0.9em;margin-top:4px;">CantinaPro</div>
        </div>
        """, unsafe_allow_html=True)
        if not tenant_reset:
            st.error("⛔ Il link di reset non è valido o è scaduto (validità 30 minuti).")
            st.markdown(f"[← Torna al login]({APP_BASE_URL})")
        else:
            st.markdown(f"<div style='text-align:center;color:{TEXT_MUTED};margin-bottom:20px;'>Stai reimpostando la password per <b>{tenant_reset['email']}</b></div>", unsafe_allow_html=True)
            with st.form("reset_pwd_form"):
                np1 = st.text_input("🔒 Nuova password", type="password", placeholder="Min. 8 caratteri")
                np2 = st.text_input("🔒 Conferma nuova password", type="password", placeholder="Ripeti la password")
                ok  = st.form_submit_button("✅ Salva nuova password", use_container_width=True, type="primary")
            if ok:
                if len(np1) < 8:
                    st.error("La password deve avere almeno 8 caratteri.")
                elif np1 != np2:
                    st.error("Le password non coincidono.")
                else:
                    if db.update_password_by_token(reset_token_param, np1):
                        st.success("✅ Password aggiornata! Ora puoi accedere con la nuova password.")
                        st.page_link(APP_BASE_URL, label="🔑 Vai al login", help="Torna alla pagina di login")
                    else:
                        st.error("Errore durante il reset. Riprova o richiedi un nuovo link.")
    st.stop()

# ─────────────────────────────────────────────────────────────────────────────
# LISTA OSPITI PER LUOGO (Carta dei Vini Interattiva QR 2.0)
# ─────────────────────────────────────────────────────────────────────────────

if lista_slug:
    tenant = db.get_tenant_by_slug_lista(lista_slug)
    if not tenant:
        st.error("Lista non trovata.")
        st.stop()
    tutti_vini = db.get_vini(tenant["id"])
    portal.render_lista_qr(tenant, tutti_vini, lista_luogo, CATEGORIE_BASE, APP_BASE_URL)
    st.stop()


if portale_slug:
    tenant = db.get_tenant_by_slug(portale_slug)
    if not tenant:
        st.error("Portale non trovato o non attivo.")
        st.stop()
    vini = db.get_vini_portale(tenant["id"])
    portal.render_portale_vendita(tenant, vini)
    st.stop()

# ─────────────────────────────────────────────────────────────────────────────
# LOGIN
# ─────────────────────────────────────────────────────────────────────────────

def _invia_email_notifica(nome: str, email: str, piano: str):
    """Invia email di notifica a direzione@serrastudio.it per ogni nuova registrazione."""
    try:
        smtp_host = _get_secret("SMTP_HOST", "")
        smtp_port = int(_get_secret("SMTP_PORT", "587"))
        smtp_user = _get_secret("SMTP_USER", "")
        smtp_pass = _get_secret("SMTP_PASS", "")
        if not smtp_host or not smtp_user:
            return  # SMTP non configurato, skip silenzioso

        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"🍷 Nuova registrazione CantinaPro: {nome}"
        msg["From"]    = smtp_user
        msg["To"]      = "direzione@serrastudio.it"

        oggi = datetime.date.today()
        scadenza = oggi + datetime.timedelta(days=14)
        corpo = f"""\
<html><body style="font-family:Arial,sans-serif;color:#333;">
<h2 style="color:#8B1A1A;">🍷 Nuova registrazione CantinaPro</h2>
<table style="border-collapse:collapse;width:100%;">
  <tr><td style="padding:8px;font-weight:bold;">Nome cantina</td><td style="padding:8px;">{_html.escape(nome)}</td></tr>
  <tr style="background:#f9f9f9;"><td style="padding:8px;font-weight:bold;">Email</td><td style="padding:8px;">{_html.escape(email)}</td></tr>
  <tr><td style="padding:8px;font-weight:bold;">Piano</td><td style="padding:8px;">{_html.escape(piano)}</td></tr>
  <tr style="background:#f9f9f9;"><td style="padding:8px;font-weight:bold;">Data registrazione</td><td style="padding:8px;">{oggi.strftime('%d/%m/%Y')}</td></tr>
  <tr><td style="padding:8px;font-weight:bold;">Scadenza trial</td><td style="padding:8px;color:#8B1A1A;"><b>{scadenza.strftime('%d/%m/%Y')}</b></td></tr>
</table>
<p style="margin-top:20px;color:#666;font-size:0.9em;">Accedi al pannello superadmin per gestire questo cliente.</p>
</body></html>"""
        msg.attach(MIMEText(corpo, "html"))

        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, "direzione@serrastudio.it", msg.as_string())
    except Exception as _smtp_err:
        import sys
        print(f"[SMTP NOTIFY ERR] {_smtp_err}", file=sys.stderr)


def _invia_email_reset(email_dest: str, token: str):
    """Invia email con link di reset password all'utente."""
    try:
        smtp_host = _get_secret("SMTP_HOST", "")
        smtp_port = int(_get_secret("SMTP_PORT", "587"))
        smtp_user = _get_secret("SMTP_USER", "")
        smtp_pass = _get_secret("SMTP_PASS", "")
        if not smtp_host or not smtp_user:
            return
        reset_url = f"{APP_BASE_URL}?reset={token}"
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "🔑 Reimposta la tua password CantinaPro"
        msg["From"]    = smtp_user
        msg["To"]      = email_dest
        corpo = f"""\
<html><body style="font-family:Arial,sans-serif;color:#333;">
<h2 style="color:#8B1A1A;">🍷 CantinaPro — Reimposta password</h2>
<p>Hai richiesto il reset della password per il tuo account.</p>
<p style="margin:24px 0;">
  <a href="{reset_url}" style="background:#8B1A1A;color:white;text-decoration:none;
     padding:12px 28px;border-radius:8px;font-weight:bold;display:inline-block;">
    🔑 Reimposta la password
  </a>
</p>
<p style="color:#888;font-size:0.85em;">Il link è valido per 30 minuti.<br>
Se non hai richiesto il reset, ignora questa email.</p>
<p style="color:#888;font-size:0.8em;">Oppure copia questo indirizzo nel browser:<br>
<code style="color:#8B1A1A;">{reset_url}</code></p>
</body></html>"""
        msg.attach(MIMEText(corpo, "html"))
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, email_dest, msg.as_string())
    except Exception as _smtp_err:
        import sys
        print(f"[SMTP RESET ERR] {_smtp_err}", file=sys.stderr)

def _banner_trial(user: dict):
    """Mostra banner se l'account è in periodo di trial (usa trial_expires_at con fallback note_admin)."""
    if user.get("piano") != "trial":
        return
    try:
        scad_str = (user.get("trial_expires_at") or "").strip()[:10]
        if not scad_str:
            note = user.get("note_admin", "")
            scad_str = next((p.split(":",1)[1].strip()[:10] for p in note.split("|") if p.startswith("TRIAL_UNTIL")), "")
        if not scad_str:
            return
        scad = datetime.date.fromisoformat(scad_str)
        rimasti = (scad - datetime.date.today()).days
        if rimasti < 0:
            st.error("⚠️ Il tuo periodo di prova è scaduto. Attiva un piano nella sezione **💳 Abbonamento** per continuare.")
            if st.session_state.get("page") != "abbonamento":
                st.session_state.page = "abbonamento"
        elif rimasti <= 3:
            st.warning(f"⏳ Il tuo periodo di prova scade tra **{rimasti} giorn{'o' if rimasti==1 else 'i'}**. Passa a Base o Pro in **💳 Abbonamento**!")
        else:
            st.info(f"🌟 Stai usando CantinaPro in **prova gratuita** — scade il {scad.strftime('%d/%m/%Y')} ({rimasti} giorni rimasti).")
    except Exception:
        pass


# Formato tupla: (icona, titolo, descrizione, tag, data_ora)
NOVITA_PROGRAMMA = [
    ("📱", "Ottimizzazione Mobile/iPad, Selettore Vista & Fotocamera", "Nuova visualizzazione adattiva per Cellulare (1 colonna), iPad (2 colonne) e Desktop (3 colonne) con rilevamento automatico, selettore manuale salvato nell'URL (?view=...) e scatto foto diretto dalla fotocamera per etichette fronte/retro e caricamento rapido.", "NUOVO", "29/12/2026 · 23:45"),
    ("🔍", "Ricerca Libera Universale & Novità Interattive", "Nuova barra di ricerca libera sempre visibile in Dashboard e in I Miei Vini (cerca per nome, cantina, categoria, tipo, vitigno, annata, sede, canzone o #ID anche combinando più parole), più spunte sulle novità lette con tasto Accendi tutte.", "NUOVO", "29/12/2026 · 23:16"),
    ("🎵", "Retro Etichetta AI & Canzone YouTube", "Ora puoi caricare anche la foto del retro etichetta (con estrazione automatica dei dati da fronte + retro tramite IA) e abbinare a ogni bottiglia una canzone consigliata per la degustazione con link diretto YouTube.", "NUOVO", "29/12/2026 · 22:50"),
    ("🍷", "ID Etichetta Cliccabile in Finestra di Beva & Liste", "In Finestra di Beva — Da Stappare, Sotto-Scorta e nelle liste rapide il riferimento #ID è ora cliccabile per aprire subito la Scheda Tecnica della bottiglia.", "NUOVO", "27/12/2026 · 08:27"),
    ("🏷️", "Etichette PDF: ID Fisso & Foto Centrate", "Numerazione etichette fissa e immutabile basata sull'ID univoco del database (non cambia mai eliminando bottiglie) e foto ridimensionate e centrate nel box senza sbordi.", "NUOVO", "26/12/2026 · 18:54"),
    ("🌙", "Tema Dark Nativo & Contrasto Ottimizzato", "Tema scuro nativo su tutta l'app con contrasto potenziato su expander, avvisi, grafici e testi in grassetto per la massima leggibilità.", "NUOVO", "26/12/2026 · 18:26"),
    ("⚡", "Arricchimento IA in Blocco & Liste Rapide", "Filtra i vini senza note storiche o dati mancanti e completali con l'IA fino a 10 bottiglie alla volta in un clic; nuove liste PDF/WhatsApp Da stappare e Spesa.", "NUOVO", "26/12/2026 · 18:21"),
    ("💬", "Sommelier IA della tua Cantina", "Chat interattiva che analizza i tuoi vini reali, segnala quelli in scadenza, suggerisce abbinamenti e genera liste PDF/WhatsApp.", "NUOVO", "26/12/2026 · 18:04"),
    ("🏛️", "Storia Online & Prezzo di Mercato IA", "In modifica bottiglia e Scatta & Carica l'IA recupera online la storia della cantina e il prezzo indicativo di mercato, con filtro dedicato per Note storiche.", "NUOVO", "26/12/2026 · 17:50"),
    ("🌐", "Carta QR Ospiti Completa", "Gli ospiti ora vedono anche storia del vino e della cantina, note di degustazione, provenienza, tipologia, dosaggio, maturazione e assaggio.", "AGGIORNATO", "26/12/2026 · 17:43"),
    ("🔄", "Rotazione Foto, Barra Fissa & Filtri", "Ruota qualsiasi foto 90° SX/DX in 1 tap, barra superiore fissa in I Miei Vini, scrollbar ad alto contrasto e nuovi filtri per dati mancanti.", "AGGIORNATO", "26/12/2026 · 17:39"),
    ("📸", "Scatta & Carica a Raffica (AI)", "Carica 10–30 foto di bottiglie dal cellulare in un colpo solo: auto-rotazione EXIF e lettura parallela AI Vision di tutte le etichette.", "AGGIORNATO", "26/12/2026 · 17:04"),
    ("📥", "Import / Export Excel & PDF", "Esporta listini professionali in PDF o Excel, liste spesa/da stappare e importa massivamente la tua cantina.", "AGGIORNATO", "26/12/2026 · 16:49"),
    ("🔒", "Infrastruttura 100% VPS Privata", "Database e archivio fotografico ospitati interamente su server dedicato, veloce e indipendente.", "SICUREZZA", "08/11/2026 · 09:38"),
]


def _novita_id(titolo: str, data_ora: str) -> str:
    return f"{data_ora}|{titolo}"


def _render_novita_card_html(icon: str, titolo: str, desc: str, tag: str, data_ora: str, letta: bool = False) -> str:
    if letta:
        return (
            f'<div style="background:#141414;border:1px solid #222222;border-left:3px solid #3A3A3A;'
            f'border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:6px;'
            f'opacity:0.42;filter:grayscale(65%);transition:all 0.2s ease;">'
            f'<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">'
            f'<div style="font-weight:600;font-size:0.95em;color:#888888;text-decoration:line-through;">{icon} {titolo}</div>'
            f'<span style="font-size:0.68em;font-weight:700;letter-spacing:0.5px;padding:2px 8px;'
            f'border-radius:999px;background:#262626;color:#888888;white-space:nowrap;">✓ LETTA</span>'
            f'</div>'
            f'<div style="font-size:0.74em;color:#6E6A63;font-weight:500;">🕒 {data_ora}</div>'
            f'<div style="font-size:0.83em;color:#7D7972;line-height:1.45;">{desc}</div>'
            f'</div>'
        )
    tag_bg = f"{PRIMARY}44" if tag == "NUOVO" else (f"{ACCENT}26" if tag == "AGGIORNATO" else "#14532d44")
    tag_col = "#f8b4b4" if tag == "NUOVO" else (ACCENT if tag == "AGGIORNATO" else "#4ade80")
    return (
        f'<div style="background:{CARD_BG};border:1px solid #2A2A2A;border-left:3px solid {PRIMARY};'
        f'border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:6px;'
        f'box-shadow:0 2px 10px rgba(0,0,0,0.35);transition:all 0.2s ease;">'
        f'<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">'
        f'<div style="font-weight:600;font-size:0.95em;color:{TEXT_MAIN};">{icon} {titolo}</div>'
        f'<span style="font-size:0.68em;font-weight:700;letter-spacing:0.5px;padding:2px 8px;'
        f'border-radius:999px;background:{tag_bg};color:{tag_col};white-space:nowrap;">{tag}</span>'
        f'</div>'
        f'<div style="font-size:0.74em;color:{ACCENT};opacity:0.9;font-weight:500;">🕒 {data_ora}</div>'
        f'<div style="font-size:0.83em;color:#BDB8B0;line-height:1.45;">{desc}</div>'
        f'</div>'
    )


def page_novita():
    u_cur = st.session_state.get("user") or {}
    tid_nov = u_cur.get("id") or ""
    nome_u = _html.escape(str(u_cur.get("utente_nome") or u_cur.get("nome") or ""))
    saluto = f"Bentornato, {nome_u}" if nome_u else "Bentornato in CantinaPro"
    ultimo_agg = NOVITA_PROGRAMMA[0][4] if NOVITA_PROGRAMMA else ""

    lette_set = set(db.get_novita_lette(tid_nov)) if tid_nov else set(st.session_state.get("novita_lette_local", []))
    tutti_ids = [_novita_id(tit, dt) for _, tit, _, _, dt in NOVITA_PROGRAMMA]
    n_tot = len(NOVITA_PROGRAMMA)
    n_lette = sum(1 for nid in tutti_ids if nid in lette_set)
    n_accese = n_tot - n_lette

    hero_html = (
        f'<div style="background:linear-gradient(135deg, {PRIMARY}33, #1A1A1A);border:1px solid {PRIMARY}55;'
        f'border-radius:16px;padding:22px 26px;margin-bottom:14px;">'
        f'<div style="font-size:0.78em;font-weight:700;letter-spacing:1.2px;color:{ACCENT};text-transform:uppercase;">'
        f'✨ Aggiornamento CantinaPro · Versione 2.7 · Ultimo rilascio: {ultimo_agg}</div>'
        f'<h2 style="margin:6px 0 6px;color:{TEXT_MAIN};">{saluto} — Ultime Novità Implementate</h2>'
        f'<div style="color:#CCCCCC;font-size:0.92em;">'
        f'Spunta le novità già lette per spegnerle e tenere in evidenza solo ciò che non hai ancora visto.'
        f'</div></div>'
    )
    st.markdown(hero_html, unsafe_allow_html=True)

    # Barra di controllo stato novità + tasto Accendi tutte
    tb1, tb2, tb3 = st.columns([2.2, 1.1, 1.1])
    with tb1:
        stato_txt = (
            f"💡 **{n_accese}** {'novità da leggere' if n_accese == 1 else 'novità da leggere'} · ✓ **{n_lette}** lette su {n_tot}"
            if n_accese > 0
            else f"✅ **Tutte le {n_tot} novità sono state lette!**"
        )
        st.markdown(f"<div style='padding-top:8px;font-size:0.92em;color:{TEXT_MAIN};'>{stato_txt}</div>", unsafe_allow_html=True)
    with tb2:
        if st.button("💡 Accendi tutte", use_container_width=True, key="novita_accendi_tutte", disabled=(n_lette == 0)):
            if tid_nov:
                db.set_novita_lette(tid_nov, [])
            st.session_state["novita_lette_local"] = []
            for idx_n in range(n_tot):
                st.session_state[f"nov_chk_{idx_n}"] = False
            st.rerun()
    with tb3:
        if st.button("✓ Segna tutte lette", use_container_width=True, key="novita_spegni_tutte", disabled=(n_accese == 0)):
            if tid_nov:
                db.set_novita_lette(tid_nov, tutti_ids)
            st.session_state["novita_lette_local"] = list(tutti_ids)
            for idx_n in range(n_tot):
                st.session_state[f"nov_chk_{idx_n}"] = True
            st.rerun()

    # Griglia adattiva (1 col mobile, 2 col iPad/desktop) con spunta "Letta" su ogni novità
    nov_cols_n = 1 if ACTIVE_VIEW == "mobile" else 2
    cols_n = st.columns(nov_cols_n)
    changed = False
    new_lette = set(lette_set)
    for idx_n, (icon, titolo, desc, tag, data_ora) in enumerate(NOVITA_PROGRAMMA):
        nid = _novita_id(titolo, data_ora)
        is_letta = nid in lette_set
        with cols_n[idx_n % nov_cols_n]:
            st.markdown(_render_novita_card_html(icon, titolo, desc, tag, data_ora, letta=is_letta), unsafe_allow_html=True)
            chk_val = st.checkbox(
                "✓ Letta (spenta)" if is_letta else "Segna come letta",
                value=is_letta,
                key=f"nov_chk_{idx_n}",
            )
            if chk_val != is_letta:
                if chk_val:
                    new_lette.add(nid)
                else:
                    new_lette.discard(nid)
                changed = True
            st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)

    if changed:
        if tid_nov:
            db.set_novita_lette(tid_nov, list(new_lette))
        st.session_state["novita_lette_local"] = list(new_lette)
        st.rerun()

    st.markdown("<div style='height:18px;'></div>", unsafe_allow_html=True)
    is_sa_root = (st.session_state.get("ruolo") == "superadmin" and not st.session_state.get("tenant_view"))
    b1, b2, _ = st.columns([1, 1, 2])
    with b1:
        if st.button("📊 Vai alla Dashboard", type="primary", use_container_width=True, key="novita_go_dash"):
            st.session_state.page = "dashboard"
            st.rerun()
    with b2:
        if is_sa_root:
            if st.button("🍷 Accedi alla tua Cantina", use_container_width=True, key="novita_go_cantina"):
                st.session_state.tenant_view = st.session_state.user
                st.session_state.page = "dashboard"
                st.rerun()
        else:
            if st.button("🍷 Vai ai Miei Vini", use_container_width=True, key="novita_go_vini"):
                st.session_state.page = "vini"
                st.rerun()


def show_login():
    _, col, _ = st.columns([1, 1.2, 1])
    with col:
        st.markdown(f"""
        <div style="text-align:center;padding:40px 0 20px;">
            <div style="font-size:3em;margin-bottom:8px;">🍷</div>
            <div style="font-size:1.8em;font-weight:700;color:{TEXT_MAIN};">CantinaPro</div>
            <div style="color:{TEXT_MUTED};font-size:0.9em;margin-top:4px;">Gestionale Cantine · Prova 14 giorni gratis</div>
        </div>
        """, unsafe_allow_html=True)

        tab_login, tab_reg = st.tabs(["  🔑 Accedi  ", "  ✨ Crea la tua cantina  "])

        # ── TAB LOGIN ──────────────────────────────────────────────────────────
        with tab_login:
            with st.form("login_form"):
                st.markdown(f"<div style='font-weight:600;font-size:1.05em;color:{TEXT_MAIN};margin-bottom:12px;'>Accedi al tuo account</div>", unsafe_allow_html=True)
                email_l = st.text_input("Email", placeholder="nome@email.com", key="login_email")
                pwd_l   = st.text_input("Password", type="password", placeholder="••••••••", key="login_pwd")
                sub_l   = st.form_submit_button("🔓 ACCEDI", use_container_width=True, type="primary")
            if sub_l:
                if not email_l or not pwd_l:
                    st.error("Inserisci email e password.")
                else:
                    user = db.verify_login(email_l.strip().lower(), pwd_l)
                    if user == "__blocked__":
                        st.error("🔒 Troppi tentativi falliti. Accesso bloccato per 5 minuti. Usa 'Hai dimenticato la password?' per sbloccarti.")
                    elif user:
                        st.session_state.logged_in = True
                        st.session_state.user      = user
                        st.session_state.ruolo     = user.get("ruolo", "admin")
                        st.session_state.page      = "novita"
                        st.rerun()
                    else:
                        st.error("❌ Credenziali non valide.")

            # ── DIMENTICATO LA PASSWORD ────────────────────────────────────
            with st.expander("🔑 Hai dimenticato la password?"):
                with st.form("forgot_form"):
                    email_forgot = st.text_input("La tua email", placeholder="nome@email.com", key="forgot_email")
                    sub_forgot   = st.form_submit_button("📧 Invia link di reset", use_container_width=True)
                if sub_forgot:
                    if not email_forgot.strip():
                        st.error("Inserisci la tua email.")
                    else:
                        token_r = db.generate_reset_token(email_forgot.strip().lower())
                        # Sempre mostrare lo stesso messaggio (security: non rivela se email esiste)
                        if token_r:
                            _invia_email_reset(email_forgot.strip().lower(), token_r)
                        st.success("📬 Se l'email è registrata, riceverai un link entro pochi minuti. Controlla anche lo spam.")

        # ── TAB REGISTRAZIONE ──────────────────────────────────────────────────
        with tab_reg:
            st.markdown(f"""
            <div style='margin:8px 0 12px;'>
            <div style='font-weight:600;font-size:1em;margin-bottom:4px;color:{ACCENT};'>✨ Inizia gratis — 14 giorni di prova</div>
            <div style='font-size:0.82em;color:{TEXT_MUTED};'>Nessuna carta di credito richiesta. Accesso immediato.</div>
            </div>
            """, unsafe_allow_html=True)

            with st.form("reg_form"):
                nome_c = st.text_input("🍷 Nome della tua cantina", placeholder="Es. Cantina Rossi", key="reg_nome")
                email_r = st.text_input("📧 Email", placeholder="nome@email.com", key="reg_email")
                pwd_r   = st.text_input("🔒 Password", type="password", placeholder="Min. 8 caratteri", key="reg_pwd")
                pwd_r2  = st.text_input("🔒 Conferma password", type="password", placeholder="Ripeti password", key="reg_pwd2")
                terms   = st.checkbox("Accetto i termini di servizio e la privacy policy")
                sub_r   = st.form_submit_button("🚀 Crea la mia cantina", use_container_width=True, type="primary")

            if sub_r:
                # Validazioni
                err = []
                if not nome_c.strip():  err.append("Inserisci il nome della cantina.")
                if not re.match(r'^[^@]+@[^@]+\.[^@]+$', email_r.strip()): err.append("Email non valida.")
                if len(pwd_r) < 8:      err.append("La password deve avere almeno 8 caratteri.")
                if pwd_r != pwd_r2:     err.append("Le password non coincidono.")
                if not terms:           err.append("Devi accettare i termini di servizio.")

                if err:
                    for e in err: st.error(e)
                elif db.email_exists(email_r.strip().lower()):
                    st.error("⚠️ Questa email è già registrata. Accedi con le tue credenziali.")
                else:
                    # Crea slug univoco
                    slug_base = re.sub(r'[^a-z0-9]', '-', nome_c.strip().lower())[:30]
                    slug = f"{slug_base}-{uuid.uuid4().hex[:6]}"
                    scadenza = (datetime.date.today() + datetime.timedelta(days=14)).isoformat()

                    nuovo_tenant = db.create_tenant({
                        "nome": nome_c.strip(),
                        "email": email_r.strip().lower(),
                        "password": pwd_r,
                        "ruolo": "admin",
                        "piano": "trial",
                        "attivo": True,
                        "portale_slug": slug,
                        "portale_attivo": False,
                        "trial_expires_at": scadenza,
                        "note_admin": f"TRIAL_UNTIL:{scadenza}|Registrazione autonoma",
                    })

                    if nuovo_tenant:
                        _invia_email_notifica(nome_c.strip(), email_r.strip(), "Trial 14 giorni")
                        st.success("✅ Cantina creata! Accedi ora con le tue credenziali.")
                        st.balloons()
                    else:
                        st.error("❌ Errore durante la registrazione. Riprova o contatta il supporto.")

        st.markdown(f"<div style='text-align:center;margin-top:20px;color:{TEXT_MUTED};font-size:0.78em;'>CantinaPro Platform · &copy; 2026 SerraStudio</div>", unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────────────────────────
# UTILITY (proseguo — to_float/to_int/calcola_totali già definite sopra)
# ─────────────────────────────────────────────────────────────────────────────

def calcola_formato(inp):
    mappa = {0.1875:"Piccolo",0.375:"Demi",0.75:"Standard",1.5:"Magnum",3.0:"Jeroboam",
             4.5:"Rehoboam",6.0:"Mathusalem",9.0:"Salmanazar",12.0:"Balthazar",15.0:"Nabuchodonosor"}
    try:
        val = float(str(inp).lower().replace("litri","").replace("l","").replace(",",".").strip())
        vis = int(val) if float(val).is_integer() else val
        nome = mappa.get(val, "")
        return f"{vis} L ({nome})" if nome else f"{vis} L"
    except: return inp or "0.75 L (Standard)"

def salva_img_cloud(uploaded_file, folder: str) -> str:
    try:
        from PIL import ImageOps
        img = Image.open(uploaded_file)
        try:
            img = ImageOps.exif_transpose(img)
        except Exception:
            pass
        if img.mode != "RGB":
            img = img.convert("RGB")
        img.thumbnail((900, 900))
        buf = BytesIO()
        img.save(buf, "JPEG", quality=78, optimize=True)
        fname = f"img_{uuid.uuid4().hex[:12]}.jpg"
        return db.upload_image(buf.getvalue(), fname, folder)
    except Exception as e:
        st.error(f"Errore upload immagine: {e}")
        return ""


def ruota_foto_vino(v: dict, gradi: int, tipo: str | None = None, field: str = "foto_url") -> bool:
    """Ruota la foto (fronte o retro) di un vino/mignon (gradi: +90=SX, -90=DX), salva un nuovo file (cache-busting) e aggiorna il DB."""
    if field not in ("foto_url", "foto_retro_url"):
        field = "foto_url"
    foto_url = str(v.get(field) or "").strip()
    if not foto_url:
        return False
    try:
        from PIL import ImageOps
        local_path = db.resolve_image_path(foto_url)
        if local_path:
            img = Image.open(local_path)
        elif foto_url.startswith(("http://", "https://")):
            req = urllib.request.Request(foto_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                img = Image.open(BytesIO(resp.read()))
        else:
            st.error("Impossibile trovare il file immagine da ruotare.")
            return False

        try:
            img = ImageOps.exif_transpose(img)
        except Exception:
            pass
        if img.mode != "RGB":
            img = img.convert("RGB")
        img = img.rotate(gradi, expand=True)
        img.thumbnail((900, 900))
        buf = BytesIO()
        img.save(buf, "JPEG", quality=82, optimize=True)

        # Determina cartella/tabella (vini vs mignon)
        if tipo is None:
            tipo = "mignon" if (v.get("tipo_cat") == "Mignon" or "/mignon/" in foto_url) else "vini"
        folder = "mignon" if tipo == "mignon" else "vini"
        new_fname = f"img_{uuid.uuid4().hex[:12]}.jpg"
        new_url = db.upload_image(buf.getvalue(), new_fname, folder)

        tid = v.get("tenant_id") or (st.session_state.get("tenant_view") or st.session_state.get("user") or {}).get("id")
        if tipo == "mignon":
            db.update_mignon(v["id"], tid, {field: new_url})
        else:
            db.update_vino(v["id"], tid, {field: new_url})

        # Rimuove la vecchia foto locale per non lasciare file orfani
        if local_path and os.path.isfile(local_path):
            try:
                os.remove(local_path)
            except Exception:
                pass

        v[field] = new_url
        _clear_data_caches()
        return True
    except Exception as e:
        st.error(f"Errore rotazione immagine: {e}")
        return False

def pp(t):
    """Sanitizza testo per FPDF (latin-1): rimuove/sostituisce caratteri non supportati."""
    return (str(t)
            .replace("€", "E")
            .replace("—", "-")   # em dash
            .replace("–", "-")   # en dash
            .replace("…", "...")
            .replace("‘", "'")
            .replace("’", "'")
            .replace("“", '"')
            .replace("”", '"')
            .encode("latin-1", "replace")
            .decode("latin-1"))

# ─────────────────────────────────────────────────────────────────────────────
# PDF  (funzioni cached per evitare rigenerazione ad ogni rerun)
# ─────────────────────────────────────────────────────────────────────────────



def genera_pdf_lista(lista, titolo):
    from collections import OrderedDict
    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_margins(10, 10, 10)
    pdf.add_page()
    # Titolo
    pdf.set_font("Arial", "B", 16)
    pdf.set_text_color(139, 26, 26)
    pdf.cell(0, 10, pp(titolo), ln=True, align="C")
    pdf.set_text_color(100, 100, 100)
    pdf.set_font("Arial", "", 8)
    pdf.cell(0, 5, f"Stampato il {datetime.date.today().strftime('%d/%m/%Y')}  -  {len(lista)} etichette", ln=True, align="C")
    pdf.ln(3)
    hdrs = ["ID", "Nome Vino", "Azienda", "Sede", "Annata", "Formato", "Qta", "Prezzo"]
    wws  = [18, 65, 47, 35, 18, 28, 13, 28]
    W    = sum(wws)
    def stampa_header():
        pdf.set_font("Arial", "B", 8)
        pdf.set_fill_color(139, 26, 26)
        pdf.set_text_color(255, 255, 255)
        for i, h in enumerate(hdrs):
            pdf.cell(wws[i], 8, h, 1, 0, "C", True)
        pdf.set_text_color(0, 0, 0)
        pdf.ln()
    # Raggruppa per categoria
    cat_map = OrderedDict()
    for v in lista:
        cat = v.get("tipo_cat", "Altro") or "Altro"
        cat_map.setdefault(cat, []).append(v)
    ord_cat = [c for c in CATEGORIE_BASE if c in cat_map] + \
              [c for c in cat_map if c not in CATEGORIE_BASE]
    for cat in ord_cat:
        vini_cat = sorted(cat_map[cat], key=lambda x: x.get("nome", ""))
        # Intestazione categoria
        pdf.set_font("Arial", "B", 10)
        pdf.set_fill_color(245, 236, 236)
        pdf.set_text_color(139, 26, 26)
        pdf.cell(W, 8, f"  {pp(cat)}  ({len(vini_cat)})", 1, 1, "L", True)
        pdf.set_text_color(0, 0, 0)
        stampa_header()
        pdf.set_font("Arial", "", 8)
        for i, v in enumerate(vini_cat):
            vid = str(v.get('id', ''))[:8]
            row = [
                vid,
                pp(v.get("nome", "")),
                pp(v.get("azienda", "")),
                pp(v.get("luogo", "")),
                pp(v.get("annata", "")),
                pp(v.get("formato", "")),
                str(to_int(v.get("qta", 0))),
                f"E {to_float(v.get('prezzo', 0)):.2f}",
            ]
            fill = i % 2 == 0
            pdf.set_fill_color(252, 248, 248) if fill else pdf.set_fill_color(255, 255, 255)
            for idx, txt in enumerate(row):
                pdf.cell(wws[idx], 6, txt, 1, 0, "L", fill)
            pdf.ln()
        pdf.ln(3)
    return bytes(pdf.output())


def genera_pdf_catalogo(lista, nome_cantina="Cantina"):
    """PDF catalogo completo: A4 verticale, schede dettagliate per categoria."""
    from collections import OrderedDict
    import datetime as _dt

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_margins(14, 14, 14)
    pdf.set_auto_page_break(True, margin=14)

    # Raggruppa e ordina
    cat_map = OrderedDict()
    for v in lista:
        cat = v.get("tipo_cat", "Altro") or "Altro"
        cat_map.setdefault(cat, []).append(v)
    ord_cat = [c for c in CATEGORIE_BASE if c in cat_map] + \
              [c for c in cat_map if c not in CATEGORIE_BASE]

    totale = sum(to_int(v.get("qta", 0)) for v in lista)
    valore = sum(to_float(v.get("prezzo", 0)) * to_int(v.get("qta", 0)) for v in lista)
    PAGE_W = 182  # 210 - 14*2

    def _hdr_pagina():
        """Header di ogni pagina."""
        pdf.set_font("Arial", "B", 7)
        pdf.set_text_color(180, 180, 180)
        pdf.cell(0, 5, f"CATALOGO VINI  {pp(nome_cantina).upper()}  |  {_dt.date.today().strftime('%d/%m/%Y')}",
                 ln=True, align="C")
        pdf.set_draw_color(200, 200, 200)
        pdf.line(14, pdf.get_y(), 196, pdf.get_y())
        pdf.ln(2)
        pdf.set_text_color(0, 0, 0)

    # ── PAGINA DI COPERTINA ─────────────────────────────────────────────────
    pdf.add_page()
    pdf.ln(20)
    pdf.set_font("Arial", "B", 28)
    pdf.set_text_color(139, 26, 26)
    pdf.cell(0, 12, "CATALOGO VINI", ln=True, align="C")
    pdf.set_font("Arial", "B", 18)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(0, 10, pp(nome_cantina), ln=True, align="C")
    pdf.ln(6)

    pdf.set_draw_color(139, 26, 26)
    pdf.set_line_width(0.5)
    pdf.line(40, pdf.get_y(), 170, pdf.get_y())
    pdf.ln(8)

    # Riepilogo numerico
    pdf.set_font("Arial", "", 11)
    pdf.set_text_color(60, 60, 60)
    pdf.cell(0, 8, f"Etichette: {len(lista)}   |   Bottiglie: {totale}   |   Valore: E {valore:,.2f}", ln=True, align="C")
    pdf.set_font("Arial", "", 9)
    pdf.cell(0, 6, f"Generato il {_dt.date.today().strftime('%d %B %Y')}", ln=True, align="C")
    pdf.ln(12)

    # Indice categorie
    pdf.set_font("Arial", "B", 12)
    pdf.set_text_color(139, 26, 26)
    pdf.cell(0, 8, "CATEGORIE", ln=True, align="C")
    pdf.ln(2)
    for cat in ord_cat:
        n = len(cat_map[cat])
        q = sum(to_int(v.get("qta", 0)) for v in cat_map[cat])
        pdf.set_font("Arial", "", 10)
        pdf.set_text_color(40, 40, 40)
        pdf.cell(90, 7, f"  {pp(cat)}", 0, 0, "L")
        pdf.cell(92, 7, f"{n} etichette  /  {q} bottiglie", 0, 1, "R")
        pdf.set_draw_color(220, 220, 220)
        pdf.line(14, pdf.get_y(), 196, pdf.get_y())

    # ── PAGINE PER CATEGORIA ────────────────────────────────────────────────
    COL_W  = [8, 62, 38, 18, 12, 26, 14, 4]   # N | Nome | Azienda | Annata | Gradi | Luogo/Pos | Prezzo | Qta + filler
    # Layout colonne dettaglio (larghezza totale = PAGE_W)
    C = [8, 56, 36, 18, 12, 24, 20, 8]        # N | Nome | Azienda | Annata | Gradi | Sede | Prezzo | Qta

    for cat in ord_cat:
        vini_cat = sorted(cat_map[cat], key=lambda x: x.get("nome", ""))

        pdf.add_page()
        _hdr_pagina()

        # Intestazione categoria
        pdf.set_fill_color(139, 26, 26)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Arial", "B", 12)
        ql = sum(to_int(v.get("qta", 0)) for v in vini_cat)
        pdf.cell(PAGE_W, 9,
                 f"  {pp(cat).upper()}  -  {len(vini_cat)} etichette  /  {ql} bottiglie",
                 1, 1, "L", True)
        pdf.ln(2)

        # Header tabella
        hdrs2 = ["ID", "Nome Vino", "Azienda/Produttore", "Annata", "Gradi", "Sede / Pos.", "Prezzo", "Qta"]
        pdf.set_fill_color(240, 235, 235)
        pdf.set_text_color(100, 30, 30)
        pdf.set_font("Arial", "B", 7)
        for i, h in enumerate(hdrs2):
            pdf.cell(C[i], 6, h, 1, 0, "C", True)
        pdf.ln()

        pdf.set_font("Arial", "", 8)
        pdf.set_text_color(0, 0, 0)

        for idx, v in enumerate(vini_cat):
            fill = idx % 2 == 0
            pdf.set_fill_color(252, 248, 248) if fill else pdf.set_fill_color(255, 255, 255)

            nome = pp(v.get("nome", ""))[:35]
            az   = pp(v.get("azienda", ""))[:28]
            sede = pp(v.get("luogo", ""))
            coll = pp(v.get("collocazione", ""))
            sede_txt = f"{sede} / {coll}" if coll else sede
            sede_txt = sede_txt[:22]

            vid = str(v.get('id', ''))[:8]
            row = [
                vid,
                nome,
                az,
                pp(v.get("annata", "")),
                pp(v.get("gradi", "")),
                sede_txt,
                f"E {to_float(v.get('prezzo', 0)):.2f}",
                str(to_int(v.get("qta", 0))),
            ]
            for i, txt in enumerate(row):
                pdf.cell(C[i], 6, txt, 1, 0, "C" if i in (0, 3, 4, 7) else "L", fill)
            pdf.ln()

            # Riga dettagli extra (vitigno, tipo, zucchero, formato, note)
            vitigno = pp(v.get("vitigno", ""))
            tipo    = pp(v.get("tipo_vino", ""))
            zuc     = pp(v.get("zucchero", ""))
            fmt     = pp(v.get("formato", ""))
            note    = pp(v.get("note", ""))[:60]
            dettagli = []
            if vitigno: dettagli.append(f"Vitigno: {vitigno}")
            if tipo:    dettagli.append(f"Tipo: {tipo}")
            if zuc:     dettagli.append(f"Zucchero: {zuc}")
            if fmt:     dettagli.append(f"Formato: {fmt}")
            if note:    dettagli.append(f"Note: {note}")
            if dettagli:
                pdf.set_font("Arial", "I", 6.5)
                pdf.set_text_color(100, 100, 100)
                pdf.set_fill_color(248, 245, 245) if fill else pdf.set_fill_color(255, 255, 255)
                pdf.cell(PAGE_W, 4.5, "    " + "   |   ".join(dettagli), 0, 1, "L", fill)
                pdf.set_font("Arial", "", 8)
                pdf.set_text_color(0, 0, 0)

        pdf.ln(4)

    return bytes(pdf.output())


def genera_pdf_etichette(lista, titolo="Etichette", num_offset=0):
    """Genera PDF con etichette stile originale: griglia 3×3 su A4 portrait.
    Ogni etichetta usa il numero fisso e immutabile v['id'] (AUTOINCREMENT DB),
    così non cambia mai una volta abbinato alla bottiglia."""
    import urllib.request, tempfile

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_margins(8, 8, 8)
    pdf.set_auto_page_break(False)

    # Layout: 3 colonne × 3 righe su A4 portrait (210×297)
    E_W = 62     # larghezza etichetta
    E_H = 90     # altezza etichetta
    GAP_X = 3
    GAP_Y = 3
    COLS = 3
    ROWS = 3
    PAGE_W = 210 - 16  # 194mm utili
    MARGIN_X = (PAGE_W - COLS * E_W - (COLS - 1) * GAP_X) / 2

    for idx, v in enumerate(lista):
        col = idx % COLS
        row = (idx // COLS) % ROWS
        if col == 0 and row == 0:
            pdf.add_page()

        x = 8 + MARGIN_X + col * (E_W + GAP_X)
        y = 8 + row * (E_H + GAP_Y)

        # Bordo etichetta
        pdf.set_draw_color(180, 180, 180)
        pdf.rect(x, y, E_W, E_H)

        # Cerchietto in alto al centro (segno per foro)
        cx = x + E_W / 2
        cy_circle = y + 4
        pdf.set_draw_color(180, 180, 180)
        pdf.ellipse(cx - 2.5, cy_circle - 2.5, 5, 5)

        # Numero fisso e immutabile dell'etichetta (= ID database AUTOINCREMENT)
        num = v.get("id") if v.get("id") is not None else (idx + 1 + num_offset)
        pdf.set_xy(x + 2, y + 7)
        pdf.set_font("Arial", "B", 22)
        pdf.set_text_color(0, 0, 0)
        pdf.cell(E_W - 4, 10, f"#{num}", 0, 0, "L")

        # Foto bottiglia centrata e contenuta nel box (nessuno sbordo anche per foto panoramiche)
        foto_url = v.get("foto_url", "")
        img_y = y + 18
        img_h = 38.0
        box_h = img_h
        box_w = E_W - 8.0  # 4mm margine SX e DX
        if foto_url:
            tmp_path = None
            try:
                local_path = db.resolve_image_path(foto_url)
                if local_path:
                    src_path = local_path
                elif foto_url.startswith(("http://", "https://")):
                    req = urllib.request.Request(foto_url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        img_data = resp.read()
                    tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
                    tmp.write(img_data)
                    tmp.close()
                    tmp_path = tmp.name
                    src_path = tmp_path
                else:
                    raise FileNotFoundError("Immagine locale non trovata")

                with Image.open(src_path) as _im:
                    iw, ih = _im.size
                if iw > 0 and ih > 0:
                    scale = min(box_w / iw, box_h / ih)
                    draw_w = iw * scale
                    draw_h = ih * scale
                else:
                    draw_w, draw_h = box_w, box_h
                draw_x = x + (E_W - draw_w) / 2.0
                draw_y = img_y + (box_h - draw_h) / 2.0
                pdf.image(src_path, x=draw_x, y=draw_y, w=draw_w, h=draw_h)
            except Exception:
                # Se fallisce, metti placeholder
                pdf.set_xy(x + 2, img_y + 10)
                pdf.set_font("Arial", "", 8)
                pdf.set_text_color(180, 180, 180)
                pdf.cell(E_W - 4, 5, "(no foto)", 0, 0, "C")
            finally:
                if tmp_path and os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except Exception:
                        pass
        else:
            pdf.set_xy(x + 2, img_y + 10)
            pdf.set_font("Arial", "", 8)
            pdf.set_text_color(180, 180, 180)
            pdf.cell(E_W - 4, 5, "(no foto)", 0, 0, "C")

        # Nome vino (sotto la foto)
        nome_y = img_y + img_h + 2
        pdf.set_xy(x + 2, nome_y)
        pdf.set_font("Arial", "B", 8)
        pdf.set_text_color(0, 0, 0)
        nome = pp(v.get("nome", ""))
        if len(nome) > 25:
            pdf.multi_cell(E_W - 4, 3.5, nome[:50], 0, "C")
        else:
            pdf.cell(E_W - 4, 4, nome[:25], 0, 0, "C")

        # Azienda (italico)
        pdf.set_xy(x + 2, nome_y + 5)
        pdf.set_font("Arial", "I", 7)
        pdf.set_text_color(60, 60, 60)
        pdf.cell(E_W - 4, 3.5, pp(v.get("azienda", ""))[:25], 0, 0, "C")

        # Annata
        annata = v.get("annata", "")
        if annata:
            pdf.set_xy(x + 2, nome_y + 9)
            pdf.set_font("Arial", "", 7)
            pdf.set_text_color(0, 0, 0)
            pdf.cell(E_W - 4, 3.5, f"Annata: {annata}", 0, 0, "C")

        # Sede (in basso, italico piccolo)
        pdf.set_xy(x + 2, y + E_H - 7)
        pdf.set_font("Arial", "I", 6)
        pdf.set_text_color(120, 120, 120)
        sede = v.get("luogo", "")
        if sede:
            pdf.cell(E_W - 4, 3, f"SEDE: {pp(sede)}", 0, 0, "C")

    return bytes(pdf.output())




# ─────────────────────────────────────────────────────────────────────────────
# SIDEBAR NAVIGATION
# ─────────────────────────────────────────────────────────────────────────────

def sidebar_superadmin():
    with st.sidebar:
        st.markdown(f"""
        <div style="padding:20px 16px 10px;">
            <div style="font-size:1.5em;">🍷 <span style="font-weight:700;color:{ACCENT};">CantinaPro</span></div>
            <div style="font-size:0.72em;color:{TEXT_MUTED};margin-top:2px;">SUPERADMIN PANEL</div>
        </div>
        <hr style="margin:0 0 12px;">
        """, unsafe_allow_html=True)

        nav = [
            ("novita",    "🏠", "Home · Novità"),
            ("dashboard", "📊", "Dashboard"),
            ("clienti",   "👥", "Clienti"),
            ("cantina_view","🍷","Accedi Cantina"),
            ("impostazioni","⚙️","Impostazioni"),
        ]
        for page_id, icon, label in nav:
            active = "active" if st.session_state.page == page_id else ""
            if st.button(f"{icon}  {label}", key=f"nav_{page_id}", use_container_width=True,
                         type="secondary" if not active else "primary"):
                st.session_state.page = page_id
                st.session_state.id_modifica = None
                st.rerun()

        st.markdown("<hr>", unsafe_allow_html=True)
        render_view_selector(key="view_sel_sidebar", compact=False)
        if st.session_state.get("view_mode_pref", "auto") == "auto":
            st.caption(f"Rilevato: {VIEW_MODES[ACTIVE_VIEW]}")
        st.markdown("<hr>", unsafe_allow_html=True)
        user = st.session_state.user
        st.markdown(f"""
        <div style="padding:10px 14px;">
            <div style="font-size:0.8em;color:{TEXT_MUTED};">Connesso come</div>
            <div style="font-weight:600;font-size:0.9em;">{user.get('nome','Superadmin')}</div>
            <div style="font-size:0.75em;color:{TEXT_MUTED};">{user.get('email','')}</div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("🚪 Logout", use_container_width=True, type="secondary"):
            for k in list(st.session_state.keys()): del st.session_state[k]
            st.rerun()

def sidebar_admin(tenant):
    with st.sidebar:
        logo = _html.escape(tenant.get("logo_url",""), quote=True)
        nome_t = _html.escape(str(tenant.get('nome','La Mia Cantina')))
        st.markdown(f"""
        <div style="padding:20px 16px 10px;text-align:center;">
            {'<img src="'+logo+'" style="height:50px;border-radius:50%;margin-bottom:6px;" />' if logo else '<div style="font-size:2em;">🍷</div>'}
            <div style="font-weight:700;font-size:1.1em;color:{ACCENT};">{nome_t}</div>
            <div style="font-size:0.7em;color:{TEXT_MUTED};">{PIANI.get(tenant.get('piano','base'),'Base')}</div>
        </div>
        <hr style="margin:4px 0 12px;">
        """, unsafe_allow_html=True)

        nav = [
            ("novita",        "🏠", "Home · Novità"),
            ("dashboard",     "📊", "Dashboard"),
            ("carica_rapido", "📸", "Scatta & Carica"),
            ("sommelier_ai",  "💬", "Sommelier IA"),
            ("vini",          "🍷", "I Miei Vini"),
            ("mignon",        "🥃", "Mignon"),
            ("movimenti",     "📜", "Movimenti"),
            ("portale",       "🌐", "Portale Vendita"),
            ("statistiche",   "📈", "Statistiche"),
        ]
        if _is_titolare():
            nav.append(("abbonamento", "💳", "Abbonamento"))
            nav.append(("impostazioni", "⚙️", "Impostazioni"))

        for page_id, icon, label in nav:
            active = st.session_state.page == page_id
            if st.button(f"{icon}  {label}", key=f"nav_{page_id}", use_container_width=True,
                         type="primary" if active else "secondary"):
                st.session_state.page = page_id
                st.session_state.id_modifica = None
                st.rerun()

        st.markdown("<hr>", unsafe_allow_html=True)
        render_view_selector(key="view_sel_sidebar", compact=False)
        if st.session_state.get("view_mode_pref", "auto") == "auto":
            st.caption(f"Rilevato: {VIEW_MODES[ACTIVE_VIEW]}")
        st.markdown("<hr>", unsafe_allow_html=True)
        u_cur = st.session_state.get("user") or {}
        u_lbl = _html.escape(str(u_cur.get("utente_nome") or tenant.get("nome", "")))
        r_lbl = "👑 Titolare" if _is_titolare() else "🍷 Sommelier / Staff"
        st.markdown(f"""
        <div style="padding:10px 14px;">
            <div style="font-size:0.75em;color:{TEXT_MUTED};">Connesso come</div>
            <div style="font-weight:600;font-size:0.85em;">{u_lbl}</div>
            <div style="font-size:0.72em;color:{ACCENT};margin-top:2px;">{r_lbl}</div>
        </div>
        """, unsafe_allow_html=True)

        if st.session_state.ruolo == "superadmin":
            if st.button("↩ Torna Superadmin", use_container_width=True, type="secondary"):
                st.session_state.tenant_view = None
                st.session_state.page = "clienti"
                st.rerun()
        else:
            if st.button("🚪 Logout", use_container_width=True, type="secondary"):
                for k in list(st.session_state.keys()): del st.session_state[k]
                st.rerun()

# ─────────────────────────────────────────────────────────────────────────────
# PAGINE SUPERADMIN
# ─────────────────────────────────────────────────────────────────────────────

def page_superadmin_dashboard():
    st.markdown(f"<h2 style='color:{ACCENT};'>📊 Dashboard Globale</h2>", unsafe_allow_html=True)
    stats = db.get_stats_globali()

    c1,c2,c3,c4 = st.columns(4)
    c1.metric("👥 Clienti Attivi",    stats["n_clienti"])
    c2.metric("🍷 Bottiglie Totali",  f"{stats['n_bottiglie']:,}")
    c3.metric("💶 Valore Stimato",    f"€ {stats['valore_totale']:,.0f}")
    c4.metric("📋 Record Vini",       stats["n_vini_records"])

    st.markdown("---")
    st.markdown(f"<h3 style='color:{TEXT_MAIN};'>Ultimi Clienti</h3>", unsafe_allow_html=True)
    tenants = db.get_all_tenants()[:5]
    for t in tenants:
        with st.container():
            c1,c2,c3 = st.columns([3,1,1])
            badge = f'<span class="badge-attivo">Attivo</span>' if t.get("attivo") else f'<span class="badge-disattivo">Disattivo</span>'
            piano = f'<span class="badge-piano">{PIANI.get(t.get("piano","base"),"Base")}</span>'
            c1.markdown(f"**{t['nome']}** {badge} {piano}", unsafe_allow_html=True)
            c1.caption(t.get("email",""))
            if c2.button("Accedi", key=f"acc_{t['id']}", type="secondary"):
                st.session_state.tenant_view = t
                st.session_state.page = "dashboard"
                st.rerun()
            st.markdown("<hr style='margin:8px 0;'>", unsafe_allow_html=True)

def page_superadmin_clienti():
    st.markdown(f"<h2 style='color:{ACCENT};'>👥 Gestione Clienti</h2>", unsafe_allow_html=True)

    tab1, tab2 = st.tabs(["📋 Lista Clienti", "➕ Nuovo Cliente"])

    with tab1:
        tenants = db.get_all_tenants()
        cerca = st.text_input("🔍 Cerca cliente...", "").lower()
        filtrati = [t for t in tenants if not cerca or cerca in t.get("nome","").lower() or cerca in t.get("email","").lower()]

        st.markdown(f"**{len(filtrati)} clienti**")
        st.markdown("---")

        for t in filtrati:
            with st.expander(f"{'🟢' if t.get('attivo') else '🔴'} {t['nome']} — {t.get('email','')}"):
                c1,c2,c3,c4 = st.columns([2,1,1,1])
                with c1:
                    st.markdown(f"**Email:** {t.get('email','')}")
                    st.markdown(f"**Piano:** {PIANI.get(t.get('piano','base'),'Base')}")
                    st.markdown(f"**Portale:** {'✅ Attivo — '+t.get('portale_slug','') if t.get('portale_attivo') else '❌ Disattivo'}")
                    if t.get("note_admin"): st.markdown(f"**Note:** {t['note_admin']}")
                    st.caption(f"Creato: {str(t.get('created_at',''))[:10]}")
                with c2:
                    if st.button("🔑 Accedi", key=f"acc_{t['id']}", use_container_width=True):
                        st.session_state.tenant_view = t
                        st.session_state.page = "dashboard"
                        st.rerun()
                with c3:
                    lbl = "🔴 Disattiva" if t.get("attivo") else "🟢 Attiva"
                    if st.button(lbl, key=f"tog_{t['id']}", use_container_width=True, type="secondary"):
                        db.toggle_tenant(t["id"], not t.get("attivo", True))
                        st.rerun()
                with c4:
                    st.markdown("")
                    st.caption(f"ID: {str(t['id'])[:8]}…")

    with tab2:
        with st.form("nuovo_cliente"):
            st.markdown("#### Dati Cliente")
            n_nome     = st.text_input("Nome / Ragione sociale *")
            n_email    = st.text_input("Email *")
            n_pass     = st.text_input("Password *", type="password")
            n_tel      = st.text_input("Telefono")
            n_piano    = st.selectbox("Piano", list(PIANI.keys()), format_func=lambda k: PIANI[k])
            n_slug     = st.text_input("Slug portale (es. cantina-rossi)", help="URL-friendly, senza spazi")
            n_portale  = st.checkbox("Portale vendita attivo")
            n_note     = st.text_area("Note interne")

            if st.form_submit_button("✅ CREA CLIENTE", type="primary"):
                if not n_nome or not n_email or not n_pass:
                    st.error("Nome, email e password sono obbligatori.")
                else:
                    payload = {
                        "nome": n_nome, "email": n_email.lower(), "password": n_pass,
                        "telefono": n_tel, "piano": n_piano,
                        "portale_slug": n_slug.strip().lower().replace(" ","-") or None,
                        "portale_attivo": n_portale, "note_admin": n_note, "attivo": True, "ruolo": "admin"
                    }
                    result = db.create_tenant(payload)
                    if result.get("id"):
                        st.success(f"✅ Cliente '{n_nome}' creato con successo!")
                        st.rerun()
                    else:
                        st.error("Errore nella creazione — email già in uso?")

def page_superadmin_settings():
    st.markdown(f"<h2 style='color:{ACCENT};'>⚙️ Impostazioni Superadmin</h2>", unsafe_allow_html=True)
    user = st.session_state.user
    st.info(f"**Account:** {user.get('nome')} · {user.get('email')} · Ruolo: superadmin")
    with st.form("upd_superadmin"):
        nn = st.text_input("Nome", user.get("nome",""))
        np = st.text_input("Nuova password", type="password", placeholder="lascia vuoto per non cambiare")
        if st.form_submit_button("Salva", type="primary"):
            data = {"nome": nn}
            if np: data["password"] = np
            db.update_tenant(user["id"], data)
            st.session_state.user["nome"] = nn
            st.success("Salvato!")

# ─────────────────────────────────────────────────────────────────────────────
# DIALOGO SCHEDA VINO
# ─────────────────────────────────────────────────────────────────────────────

@st.dialog("📖 Scheda Tecnica")
def dialog_scheda(v):
    def _render_foto_dlg():
        has_front = bool(v.get("foto_url"))
        has_back = bool(v.get("foto_retro_url"))
        if has_front and has_back:
            tf, tb = st.tabs(["📸 Fronte", "🔄 Retro"])
            with tf:
                st.image(v["foto_url"], use_container_width=True)
                st.markdown('<div class="compact-row-marker"></div>', unsafe_allow_html=True)
                rc1, rc2 = st.columns(2)
                if rc1.button("↺ SX 90°", key=f"dlg_rot_sx_{v.get('id')}", use_container_width=True):
                    if ruota_foto_vino(v, 90, field="foto_url"):
                        st.rerun()
                if rc2.button("↻ DX 90°", key=f"dlg_rot_dx_{v.get('id')}", use_container_width=True):
                    if ruota_foto_vino(v, -90, field="foto_url"):
                        st.rerun()
            with tb:
                st.image(v["foto_retro_url"], use_container_width=True)
                st.markdown('<div class="compact-row-marker"></div>', unsafe_allow_html=True)
                rb1, rb2 = st.columns(2)
                if rb1.button("↺ SX 90°", key=f"dlg_rot_bsx_{v.get('id')}", use_container_width=True):
                    if ruota_foto_vino(v, 90, field="foto_retro_url"):
                        st.rerun()
                if rb2.button("↻ DX 90°", key=f"dlg_rot_bdx_{v.get('id')}", use_container_width=True):
                    if ruota_foto_vino(v, -90, field="foto_retro_url"):
                        st.rerun()
        elif has_front:
            st.image(v["foto_url"], use_container_width=True)
            st.markdown('<div class="compact-row-marker"></div>', unsafe_allow_html=True)
            rc1, rc2 = st.columns(2)
            if rc1.button("↺ SX 90°", key=f"dlg_rot_sx_{v.get('id')}", use_container_width=True):
                if ruota_foto_vino(v, 90, field="foto_url"):
                    st.rerun()
            if rc2.button("↻ DX 90°", key=f"dlg_rot_dx_{v.get('id')}", use_container_width=True):
                if ruota_foto_vino(v, -90, field="foto_url"):
                    st.rerun()
        elif has_back:
            st.caption("🔄 Etichetta Retro")
            st.image(v["foto_retro_url"], use_container_width=True)
            st.markdown('<div class="compact-row-marker"></div>', unsafe_allow_html=True)
            rb1, rb2 = st.columns(2)
            if rb1.button("↺ SX 90°", key=f"dlg_rot_bsx_{v.get('id')}", use_container_width=True):
                if ruota_foto_vino(v, 90, field="foto_retro_url"):
                    st.rerun()
            if rb2.button("↻ DX 90°", key=f"dlg_rot_bdx_{v.get('id')}", use_container_width=True):
                if ruota_foto_vino(v, -90, field="foto_retro_url"):
                    st.rerun()
        else:
            st.markdown("<div style='text-align:center;padding:40px;color:#666;font-size:2em;'>📷</div>", unsafe_allow_html=True)

    def _render_dettagli_dlg():
        def r(icon, label, val):
            if not val or val in ("N.D.", "", "0", "0.0", "0,00"): val = "—"
            return (f'<div style="margin-bottom:10px;line-height:1.4;">'
                    f'<span style="color:#C9A84C;font-weight:700;font-size:0.8em;letter-spacing:0.5px;text-transform:uppercase;">{icon} {label}</span>'
                    f'<br><span style="color:#F0EDE8;font-size:1em;">{_html.escape(str(val))}</span></div>')

        precio = to_float(v.get("prezzo", 0))
        prezzo_vend = to_float(v.get("prezzo_vendita", 0))
        luogo = v.get("luogo", "—")
        colloc = f' · {v.get("collocazione")}' if v.get("collocazione") else ""
        prov = v.get("provenienza", "")
        mat_lbl, _ = analytics.stato_maturazione(v.get("beva_da"), v.get("beva_a"))

        vid_short = _html.escape(str(v.get('id',''))[:8])
        html = (
            f'<div style="font-size:0.78em;color:#C9A84C;font-family:monospace;font-weight:700;margin-bottom:6px;">🏷️ Etichetta #{vid_short}</div>'
            f'<h3 style="color:#C9A84C;margin-bottom:16px;font-size:1.3em;border-bottom:1px solid #2A2A2A;padding-bottom:10px;">{_html.escape(str(v.get("nome","")))}</h3>'
            + r("🏭", "Cantina", v.get("azienda", ""))
            + r("📅", "Annata", v.get("annata", ""))
            + r("📊", "Gradi", f'{v.get("gradi","")}%' if v.get("gradi") else "")
            + r("🍇", "Vitigno", v.get("vitigno", ""))
            + r("🍾", "Tipo", v.get("tipo_vino", ""))
            + r("🍬", "Zucchero", v.get("zucchero", ""))
            + r("📏", "Formato", v.get("formato", ""))
            + (r("💶", "Prezzo Acquisto", f"€ {precio:,.2f}") if _is_titolare() else "")
            + (r("🏷️", "Prezzo Carta / Vendita", f"€ {prezzo_vend:,.2f}") if prezzo_vend > 0 else "")
            + (r("⏳", "Maturazione", mat_lbl) if mat_lbl else "")
            + (r("🌡️", "Temp. Servizio", v.get("temperatura_servizio", "")) if v.get("temperatura_servizio") else "")
            + (r("🍽️", "Abbinamenti", v.get("abbinamenti", "")) if v.get("abbinamenti") else "")
            + r("📍", "Sede", f"{luogo}{colloc}")
            + (r("🎁", "Fonte", prov) if prov else "")
        )
        st.markdown(f'<div style="padding:4px 0;">{html}</div>', unsafe_allow_html=True)

    if ACTIVE_VIEW == "mobile":
        _render_foto_dlg()
        _render_dettagli_dlg()
    else:
        c1, c2 = st.columns([1, 1.5])
        with c1:
            _render_foto_dlg()
        with c2:
            _render_dettagli_dlg()

    canzone_v = str(v.get("canzone") or "").strip()
    yt_v = ai_scanner.build_youtube_url(canzone_v, str(v.get("youtube_url") or ""))
    if canzone_v or yt_v:
        st.divider()
        btn_yt = (
            f'<a href="{_html.escape(yt_v, quote=True)}" target="_blank" '
            f'style="display:inline-block;margin-top:8px;background:#CC0000;color:#FFFFFF !important;'
            f'padding:6px 14px;border-radius:8px;text-decoration:none;font-weight:700;font-size:0.85em;">'
            f'▶️ Ascolta su YouTube</a>'
        ) if yt_v else ""
        st.markdown(
            f'<div style="background:linear-gradient(135deg,#1D1418 0%,#181818 100%);'
            f'border:1px solid #C9A84C55;border-radius:10px;padding:12px 14px;">'
            f'<span style="color:#C9A84C;font-weight:700;font-size:0.8em;letter-spacing:0.5px;">🎵 COLONNA SONORA PER LA DEGUSTAZIONE</span><br>'
            f'<span style="color:#F0EDE8;font-size:1.02em;font-weight:600;">{_html.escape(canzone_v or "Brano consigliato")}</span><br>'
            f'{btn_yt}</div>',
            unsafe_allow_html=True,
        )

    if v.get("note") or v.get("giudizio") or v.get("storia"):
        st.divider()
        if v.get("storia"):
            st.markdown(f'<div style="margin-bottom:10px;"><span style="color:#C9A84C;font-weight:700;font-size:0.8em;">🏛️ STORIA DEL VINO E DELLA CANTINA</span><br><span style="color:#F0EDE8;">{_html.escape(str(v["storia"]))}</span></div>', unsafe_allow_html=True)
        if v.get("note"):
            st.markdown(f'<div><span style="color:#C9A84C;font-weight:700;font-size:0.8em;">📝 NOTE</span><br><span style="color:#F0EDE8;">{_html.escape(str(v["note"]))}</span></div>', unsafe_allow_html=True)
        if v.get("giudizio"):
            st.markdown(f'<div style="margin-top:10px;"><span style="color:#C9A84C;font-weight:700;font-size:0.8em;">🍷 GIUDIZIO</span><br><span style="color:#F0EDE8;">{_html.escape(str(v["giudizio"]))}</span></div>', unsafe_allow_html=True)


@st.dialog("🍷 Stappa e Giudica")
def dialog_stappa(v, tenant_id, tipo):
    st.markdown(f"### {v['nome']}")
    giudizio = st.text_area("Com'era questo vino?", placeholder="Profumo, sapore, persistenza...")
    st.markdown(f"**Quantità attuale:** {v['qta']} pz")
    if st.button("✅ Confermo lo stappo", type="primary"):
        if tipo == "vini":
            q_prima = to_int(v.get("qta", 1))
            if q_prima > 1:
                db.update_vino(v["id"], tenant_id, {"qta": q_prima - 1})
                copia = {k:val for k,val in v.items() if k not in ("id","created_at")}
                copia.update({"qta":0,"tipo_cat":"Provati","giudizio":giudizio,"cat_origine":v.get("tipo_cat","Rossi"),"tenant_id":tenant_id})
                db.insert_vino(tenant_id, copia)
            else:
                db.update_vino(v["id"], tenant_id, {"qta":0,"tipo_cat":"Provati","giudizio":giudizio,"cat_origine":v.get("tipo_cat","Rossi")})
            db.log_movimento(
                tenant_id, v.get("id"), v.get("nome", ""), "stappo", -1,
                max(0, q_prima - 1), to_float(v.get("prezzo", 0)),
                giudizio[:120] if giudizio else "Bottiglia stappata",
                _current_actor_email(),
            )
        _clear_data_caches()
        st.rerun()

@st.dialog("🗑️ Elimina vino")
def dialog_delete(v, tipo):
    st.markdown(f"Sei sicuro di voler eliminare **{v.get('nome','')}**?")
    if v.get("azienda"): st.caption(f"🏭 {v['azienda']}  ·  {v.get('annata','')}")
    st.warning("L'operazione è irreversibile. La foto verrà rimossa dallo storage cloud.")
    c1, c2 = st.columns(2)
    if c1.button("✖ Annulla", use_container_width=True, type="secondary"):
        st.rerun()
    if c2.button("🗑️ Elimina definitivamente", use_container_width=True, type="primary"):
        # Pulizia foto orfane (fronte e retro) dallo storage
        for _fk in ("foto_url", "foto_retro_url"):
            _furl = v.get(_fk, "")
            if _furl:
                try:
                    for marker in ("/cantina-images/", "/app/static/"):
                        if marker in _furl:
                            path = _furl.split(marker)[1].split("?")[0]
                            db.get_sb().storage.from_("cantina-images").remove([path])
                            break
                except Exception:
                    pass
        q_del = to_int(v.get("qta", 0))
        if tipo == "vini":
            db.delete_vino(v["id"], v.get("tenant_id", ""))
        else:
            db.delete_mignon(v["id"], v.get("tenant_id", ""))
        if q_del > 0:
            db.log_movimento(
                v.get("tenant_id", ""), v.get("id"), v.get("nome", ""), "elimina", -q_del, 0,
                to_float(v.get("prezzo", 0)), "Scheda eliminata", _current_actor_email()
            )
        _clear_data_caches()
        st.success(f"✅ '{v.get('nome','')}' eliminato.")
        st.rerun()

# ─────────────────────────────────────────────────────────────────────────────
# MODULO FORM VINO (aggiunta / modifica)
# ─────────────────────────────────────────────────────────────────────────────

def form_vino(tenant_id, tipo="vini", vino_esistente=None):
    """Ritorna True se il form è stato inviato con successo."""
    v = dict(vino_esistente or {})
    folder = tipo
    is_edit = v.get("id") is not None

    # Controllo limite etichette del piano (solo su nuovi inserimenti)
    tenant_cur = st.session_state.get("tenant_view") or st.session_state.get("user") or {}
    plan_limits = stripe_billing.get_plan_limits(tenant_cur.get("piano", "base"))
    if not is_edit and tipo == "vini":
        n_att = db.count_etichette_attive(tenant_id)
        if n_att >= plan_limits["max_etichette"]:
            st.warning(
                f"⚠️ Hai raggiunto il limite di **{plan_limits['max_etichette']} etichette** del piano {plan_limits['label']}. "
                f"Passa al piano **Pro** nella sezione **💳 Abbonamento** per etichette illimitate."
            )
            return False

    # AI Scan Etichetta (nuovi vini) oppure AI Completa Dati Mancanti (modifica vino)
    ai_state_key = f"ai_prefill_{tipo}_{v.get('id', 'new')}"
    ai_edit_key = f"ai_edit_fill_{tipo}_{v.get('id', 'new')}"
    ai_ver_key = f"ai_edit_ver_{tipo}_{v.get('id', 'new')}"
    can_ai_form = bool(plan_limits.get("ai_scan", False) or st.session_state.get("ruolo") == "superadmin")
    ai_filled_fields = set()

    if not is_edit and tipo == "vini":
        with st.container():
            if can_ai_form:
                st.markdown(f"<div style='font-size:0.88em;font-weight:600;color:{ACCENT};margin-bottom:4px;'>✨ Compilazione Rapida AI da Etichetta (Fronte e/o Retro)</div>", unsafe_allow_html=True)
                ai_src = st.radio(
                    "Origine etichetta",
                    ["📁 Galleria / File", "📷 Scatta con Fotocamera"],
                    horizontal=True,
                    key=f"ai_src_mode_{tipo}",
                    label_visibility="collapsed",
                )
                ai_c1, ai_c2, ai_c3 = st.columns([2, 2, 1.3])
                if ai_src == "📷 Scatta con Fotocamera":
                    ai_file = ai_c1.camera_input("📸 Scatta Etichetta Fronte", key=f"ai_cam_{tipo}")
                    ai_file_retro = ai_c2.camera_input("🔄 Scatta Etichetta Retro (opz.)", key=f"ai_cam_retro_{tipo}")
                else:
                    ai_file = ai_c1.file_uploader("📸 Etichetta Fronte", type=["jpg", "jpeg", "png"], key=f"ai_up_{tipo}")
                    ai_file_retro = ai_c2.file_uploader("🔄 Etichetta Retro (opzionale)", type=["jpg", "jpeg", "png"], key=f"ai_up_retro_{tipo}")
                if ai_c3.button("✨ Analizza con AI", key=f"ai_btn_{tipo}", use_container_width=True, disabled=(ai_file is None and ai_file_retro is None)):
                    with st.spinner("🔍 Lettura etichetta (fronte/retro) in corso..."):
                        f_bytes = ai_file.getvalue() if ai_file else None
                        b_bytes = ai_file_retro.getvalue() if ai_file_retro else None
                        dati_ai, err_ai = ai_scanner.analizza_etichetta(f_bytes, back_image_bytes=b_bytes)
                    if dati_ai:
                        st.session_state[ai_state_key] = dati_ai
                        if f_bytes:
                            st.session_state[f"{ai_state_key}_bytes"] = f_bytes
                        if b_bytes:
                            st.session_state[f"{ai_state_key}_back_bytes"] = b_bytes
                        st.success("✅ Etichetta letta! Controlla i campi precompilati qui sotto e clicca INSERISCI.")
                    else:
                        st.warning(err_ai)
            else:
                st.caption("✨ *AI Scan Etichetta disponibile dal piano **Pro** (sezione Abbonamento).*")

    if is_edit:
        # Anteprima foto fronte & retro + rotazione rapida (fuori dallo st.form per click immediato)
        if v.get("foto_url") or v.get("foto_retro_url"):
            fc_front, fc_back = st.columns(2)
            with fc_front:
                if v.get("foto_url"):
                    p_img, p_act = st.columns([1, 1.6])
                    with p_img:
                        st.image(v["foto_url"], width=105)
                    with p_act:
                        st.markdown(f"<div style='font-size:0.82em;color:{TEXT_MUTED};margin-bottom:6px;'>📸 Fronte attuale</div>", unsafe_allow_html=True)
                        rb1, rb2 = st.columns(2)
                        if rb1.button("↺ SX", key=f"edit_rot_sx_{tipo}_{v.get('id')}", use_container_width=True):
                            if ruota_foto_vino(v, 90, tipo=tipo, field="foto_url"):
                                st.rerun()
                        if rb2.button("↻ DX", key=f"edit_rot_dx_{tipo}_{v.get('id')}", use_container_width=True):
                            if ruota_foto_vino(v, -90, tipo=tipo, field="foto_url"):
                                st.rerun()
            with fc_back:
                if v.get("foto_retro_url"):
                    pb_img, pb_act = st.columns([1, 1.6])
                    with pb_img:
                        st.image(v["foto_retro_url"], width=105)
                    with pb_act:
                        st.markdown(f"<div style='font-size:0.82em;color:{TEXT_MUTED};margin-bottom:6px;'>🔄 Retro attuale</div>", unsafe_allow_html=True)
                        rbb1, rbb2 = st.columns(2)
                        if rbb1.button("↺ SX", key=f"edit_rot_bsx_{tipo}_{v.get('id')}", use_container_width=True):
                            if ruota_foto_vino(v, 90, tipo=tipo, field="foto_retro_url"):
                                st.rerun()
                        if rbb2.button("↻ DX", key=f"edit_rot_bdx_{tipo}_{v.get('id')}", use_container_width=True):
                            if ruota_foto_vino(v, -90, tipo=tipo, field="foto_retro_url"):
                                st.rerun()

        with st.container():
            if can_ai_form:
                retro_src = st.radio(
                    "Origine retro etichetta",
                    ["📁 Carica Retro da File", "📷 Scatta Retro con Fotocamera"],
                    horizontal=True,
                    key=f"ai_edit_retro_src_{tipo}_{v.get('id')}",
                    label_visibility="collapsed",
                )
                if retro_src == "📷 Scatta Retro con Fotocamera":
                    ai_retro_edit = st.camera_input(
                        "📷 Scatta Retro Etichetta per estrarre subito i dati con IA (verrà salvata premendo SALVA)",
                        key=f"ai_edit_retro_cam_{tipo}_{v.get('id')}",
                    )
                else:
                    ai_retro_edit = st.file_uploader(
                        "🔄 Carica foto Retro Etichetta per estrarre subito i dati con IA (verrà salvata premendo SALVA)",
                        type=["jpg", "jpeg", "png"],
                        key=f"ai_edit_retro_up_{tipo}_{v.get('id')}",
                    )
                if ai_retro_edit is not None:
                    st.session_state[f"{ai_edit_key}_back_bytes"] = ai_retro_edit.getvalue()
                ec1, ec2 = st.columns([2, 1])
                if ec1.button("✨ Cerca info con IA (Fronte + Retro) e compila dati mancanti", key=f"ai_enrich_btn_{tipo}_{v.get('id')}", use_container_width=True, type="secondary"):
                    img_b = None
                    local_p = db.resolve_image_path(str(v.get("foto_url") or ""))
                    if local_p and os.path.exists(local_p):
                        try:
                            with open(local_p, "rb") as _fp:
                                img_b = _fp.read()
                        except Exception:
                            img_b = None
                    back_b = st.session_state.get(f"{ai_edit_key}_back_bytes")
                    if not back_b:
                        local_bp = db.resolve_image_path(str(v.get("foto_retro_url") or ""))
                        if local_bp and os.path.exists(local_bp):
                            try:
                                with open(local_bp, "rb") as _fpb:
                                    back_b = _fpb.read()
                            except Exception:
                                back_b = None
                    with st.spinner("✨ Analisi etichette (fronte + retro) e ricerca informazioni in corso..."):
                        dati_ai, err_ai = ai_scanner.completa_dati_vino(v, image_bytes=img_b, back_image_bytes=back_b)
                    if dati_ai:
                        # Compila SOLO i campi mancanti o generici senza toccare i dati già inseriti
                        proposti = {}
                        def _is_missing_str(val):
                            return not str(val or "").strip()

                        for fk in ("azienda", "annata", "vitigno", "gradi", "provenienza", "temperatura_servizio", "abbinamenti", "note", "storia", "canzone", "youtube_url"):
                            if _is_missing_str(v.get(fk)) and dati_ai.get(fk):
                                proposti[fk] = dati_ai[fk]
                        if _is_missing_str(v.get("formato")) and dati_ai.get("formato"):
                            proposti["formato"] = dati_ai["formato"]
                        if (not v.get("tipo_cat") or v.get("tipo_cat") in ("⚠️ DA CATALOGARE", "Altro")) and dati_ai.get("tipo_cat"):
                            proposti["tipo_cat"] = dati_ai["tipo_cat"]
                        if _is_missing_str(v.get("tipo_vino")) and dati_ai.get("tipo_vino") in TIPI_VINO:
                            proposti["tipo_vino"] = dati_ai["tipo_vino"]
                        if (not v.get("zucchero") or v.get("zucchero") == "N.S.") and dati_ai.get("zucchero") in SCALA_ZUCCHERI and dati_ai.get("zucchero") != "N.S.":
                            proposti["zucchero"] = dati_ai["zucchero"]
                        if not int(v.get("beva_da") or 0) and dati_ai.get("beva_da"):
                            proposti["beva_da"] = dati_ai["beva_da"]
                        if not int(v.get("beva_a") or 0) and dati_ai.get("beva_a"):
                            proposti["beva_a"] = dati_ai["beva_a"]
                        p_ind = to_float(dati_ai.get("prezzo_indicativo") or 0)
                        if p_ind > 0:
                            st.session_state[f"{ai_edit_key}_mkt_price"] = p_ind
                            if _is_titolare() and to_float(v.get("prezzo", 0)) <= 0:
                                proposti["prezzo"] = p_ind

                        if proposti or p_ind > 0:
                            st.session_state[ai_edit_key] = proposti
                            st.session_state[ai_ver_key] = st.session_state.get(ai_ver_key, 0) + 1
                            st.rerun()
                        else:
                            st.info("ℹ️ Tutti i campi principali di questa bottiglia risultano già compilati.")
                    else:
                        st.warning(err_ai)

                if st.session_state.get(ai_edit_key) is not None or st.session_state.get(f"{ai_edit_key}_mkt_price"):
                    if ec2.button("↩ Annulla proposte IA", key=f"ai_enrich_clear_{tipo}_{v.get('id')}", use_container_width=True):
                        st.session_state.pop(ai_edit_key, None)
                        st.session_state.pop(f"{ai_edit_key}_mkt_price", None)
                        st.session_state[ai_ver_key] = st.session_state.get(ai_ver_key, 0) + 1
                        st.rerun()
            else:
                st.caption("✨ *Arricchimento automatico IA disponibile dal piano **Pro** (sezione Abbonamento).*")

    if not is_edit and st.session_state.get(ai_state_key):
        for k_ai, val_ai in st.session_state[ai_state_key].items():
            if val_ai not in (None, ""):
                v[k_ai] = val_ai

    if is_edit and (st.session_state.get(ai_edit_key) or st.session_state.get(f"{ai_edit_key}_mkt_price")):
        proposti_ai = st.session_state.get(ai_edit_key) or {}
        mkt_price_ai = to_float(st.session_state.get(f"{ai_edit_key}_mkt_price") or 0)
        ai_filled_fields = set(proposti_ai.keys())
        for k_ai, val_ai in proposti_ai.items():
            if val_ai not in (None, ""):
                v[k_ai] = val_ai

        # Box riepilogo visivamente distinto per verificare i dati proposti dall'IA prima di salvare
        _nomi_campi = {
            "azienda": "Cantina", "annata": "Annata", "vitigno": "Vitigno", "gradi": "Gradi %",
            "formato": "Formato", "tipo_cat": "Categoria", "tipo_vino": "Tipo vino",
            "zucchero": "Zuccheri", "provenienza": "Provenienza",
            "temperatura_servizio": "Temp. servizio", "abbinamenti": "Abbinamenti",
            "beva_da": "Beva DA", "beva_a": "Beva A", "note": "Note", "storia": "Storia vino / cantina",
            "canzone": "Canzone degustazione", "youtube_url": "Link YouTube",
            "prezzo": "Prezzo indicativo (€)",
        }
        righe_html = "".join(
            f"<div style='margin:3px 0;font-size:0.86em;'>"
            f"<span style='display:inline-block;background:#3B2A5A;color:#E9D8FD;border-radius:4px;padding:1px 6px;font-size:0.78em;font-weight:700;margin-right:6px;'>✨ IA</span>"
            f"<b style='color:#E9D8FD;'>{_nomi_campi.get(k, k)}:</b> "
            f"<span style='color:#F6E05E;font-style:italic;'>{_html.escape(f'€ {val:,.2f}' if k == 'prezzo' else str(val))}</span>"
            f"</div>"
            for k, val in proposti_ai.items()
        )
        if mkt_price_ai > 0 and "prezzo" not in proposti_ai:
            righe_html += (
                f"<div style='margin:5px 0 2px;font-size:0.86em;'>"
                f"<span style='display:inline-block;background:#2C4A3E;color:#9AE6B4;border-radius:4px;padding:1px 6px;font-size:0.78em;font-weight:700;margin-right:6px;'>💶 MERCATO</span>"
                f"<b style='color:#C6F6D5;'>Prezzo indicativo online:</b> "
                f"<span style='color:#F6E05E;font-style:italic;'>~ € {mkt_price_ai:,.2f}</span> "
                f"<span style='color:#A0AEC0;font-size:0.85em;'>(il tuo prezzo attuale non è stato modificato)</span>"
                f"</div>"
            )
        st.markdown(
            f"<div style='background:linear-gradient(135deg,#1F182E 0%,#1E1B24 100%);"
            f"border:1.5px dashed #B794F4;border-radius:10px;padding:12px 14px;margin:8px 0 12px;'>"
            f"<div style='font-size:0.9em;font-weight:700;color:#D6BCFA;margin-bottom:6px;'>"
            f"✨ Proposte IA ({len(proposti_ai)} campi mancanti compilati) — verifica, modifica se necessario e clicca SALVA"
            f"</div>{righe_html}</div>",
            unsafe_allow_html=True,
        )

    def _lbl(base_label: str, field_key: str) -> str:
        return f"{base_label}  ✨ [IA]" if field_key in ai_filled_fields else base_label

    # Dati esistenti per categorie e luoghi (tabella reale sedi)
    tutti_vini = db.get_vini(tenant_id) if tipo == "vini" else db.get_mignon(tenant_id)
    sedi_db = db.get_sedi(tenant_id)
    cats_in_db   = sorted(set(x.get("tipo_cat","") for x in tutti_vini if x.get("tipo_cat")))
    luoghi_full  = sorted(set(["Casa Principale","Casa al Mare","Casa in Montagna","Ufficio"] + sedi_db))
    cats_full    = list(dict.fromkeys(CATEGORIE_BASE + [c for c in cats_in_db if c not in CATEGORIE_BASE]))

    form_ver = st.session_state.get(ai_ver_key, 0) if is_edit else 0
    with st.form(f"form_vino_{v.get('id','new')}_{tipo}_{form_ver}"):
        co1,co2 = st.columns(2)
        with co1:
            nome   = st.text_input("🍷 Nome *", v.get("nome",""))
            azienda= st.text_input(_lbl("🏭 Cantina / Produttore", "azienda"), v.get("azienda",""))
            annata = st.text_input(_lbl("📅 Annata", "annata"), v.get("annata",""))
            vitigno= st.text_input(_lbl("🍇 Vitigno", "vitigno"), v.get("vitigno",""))
            gradi  = st.text_input(_lbl("% Gradi alcolici", "gradi"), v.get("gradi",""))
        with co2:
            if _is_titolare():
                prezzo = st.number_input(_lbl("💶 Prezzo Acquisto (€)", "prezzo"), value=to_float(v.get("prezzo",0)), step=0.5)
            else:
                prezzo = to_float(v.get("prezzo", 0))
            prezzo_vendita = st.number_input("🏷️ Prezzo Carta / Vendita (€)", value=to_float(v.get("prezzo_vendita",0)), step=0.5, help="Mostrato nella Carta Vini QR e nel Portale Vendita")
            qta    = st.number_input("📦 Quantità", value=to_int(v.get("qta",1)), min_value=0)
            soglia_minima = st.number_input("⚠️ Soglia minima (alert riordino)", value=to_int(v.get("soglia_minima",0)), min_value=0)
            fmt_in = st.text_input(_lbl("🍾 Formato (es: 0.75)", "formato"), str(v.get("formato","0.75")).split("(")[0].replace("L","").strip() or "0.75")
            prov   = st.text_input(_lbl("🎁 Fonte / Provenienza", "provenienza"), v.get("provenienza",""))

        if tipo == "vini":
            co3,co4 = st.columns(2)
            with co3:
                sel_cat  = st.selectbox(_lbl("Categoria", "tipo_cat"), cats_full,
                                        index=cats_full.index(v.get("tipo_cat","⚠️ DA CATALOGARE")) if v.get("tipo_cat") in cats_full else 0)
                new_cat  = st.text_input("…o nuova categoria", "")
                tipo_vino= st.selectbox(_lbl("Tipo vino", "tipo_vino"), TIPI_VINO,
                                        index=TIPI_VINO.index(v.get("tipo_vino","Fermo")) if v.get("tipo_vino") in TIPI_VINO else 0)
                zucchero = st.selectbox(_lbl("Zuccheri", "zucchero"), SCALA_ZUCCHERI,
                                        index=SCALA_ZUCCHERI.index(v.get("zucchero","N.S.")) if v.get("zucchero") in SCALA_ZUCCHERI else 0)
            with co4:
                sel_luogo   = st.selectbox("📍 Sede / Stanza", luoghi_full,
                                           index=luoghi_full.index(v.get("luogo","Casa Principale")) if v.get("luogo") in luoghi_full else 0)
                new_luogo   = st.text_input("…o nuova sede", "")
                collocazione= st.text_input("📦 Posizione (es. Scaffale B)", v.get("collocazione",""))
                temp_serv   = st.text_input(_lbl("🌡️ Temp. servizio (es. 16-18 °C)", "temperatura_servizio"), v.get("temperatura_servizio",""))

            co5, co6, co7 = st.columns([1, 1, 2])
            beva_da = co5.number_input(_lbl("⏳ Beva ottimale DA (anno)", "beva_da"), min_value=0, max_value=2100, value=int(v.get("beva_da") or 0), step=1, help="0 = non impostato")
            beva_a  = co6.number_input(_lbl("⏳ Beva ottimale A (anno)", "beva_a"), min_value=0, max_value=2100, value=int(v.get("beva_a") or 0), step=1, help="0 = non impostato")
            abbinamenti = co7.text_input(_lbl("🍽️ Abbinamenti consigliati", "abbinamenti"), v.get("abbinamenti",""), placeholder="Es. Carni rosse, formaggi stagionati")
        else:
            sel_cat="Mignon"; new_cat=""; tipo_vino="Fermo"; zucchero="N.S."
            sel_luogo="Casa Principale"; new_luogo=""; collocazione=""
            temp_serv=""; beva_da=0; beva_a=0; abbinamenti=""

        cm1, cm2 = st.columns(2)
        canzone_in = cm1.text_input(_lbl("🎵 Canzone per la degustazione", "canzone"), v.get("canzone", ""), placeholder="Es. Paolo Conte - Via con me")
        youtube_in = cm2.text_input(_lbl("▶️ Link YouTube (auto se vuoto)", "youtube_url"), v.get("youtube_url", ""), placeholder="https://www.youtube.com/...")

        note = st.text_area(_lbl("📝 Note", "note"), v.get("note",""), height=80)
        storia = st.text_area(_lbl("🏛️ Storia del vino / della cantina", "storia"), v.get("storia",""), height=95, placeholder="Storia della cantina, del territorio o curiosità sul vino visibili agli ospiti...")

        cf1, cf2 = st.columns(2)
        with cf1:
            foto = st.file_uploader("📸 Foto etichetta (Fronte)", type=["jpg","jpeg","png"])
            if v.get("foto_url"):
                st.image(v["foto_url"], width=120, caption="Fronte attuale")
        with cf2:
            foto_retro = st.file_uploader("🔄 Foto etichetta (Retro)", type=["jpg","jpeg","png"])
            if v.get("foto_retro_url"):
                st.image(v["foto_retro_url"], width=120, caption="Retro attuale")

        with st.expander("📷 Oppure scatta Fronte / Retro direttamente con la fotocamera", expanded=False):
            cam1, cam2 = st.columns(2)
            foto_cam = cam1.camera_input("📸 Scatta Fronte", key=f"form_cam_f_{tipo}_{v.get('id','new')}")
            foto_retro_cam = cam2.camera_input("🔄 Scatta Retro", key=f"form_cam_r_{tipo}_{v.get('id','new')}")

        submitted = st.form_submit_button("💾 SALVA" if is_edit else "➕ INSERISCI",
                                          type="primary", use_container_width=True)

        if submitted:
            if not nome.strip():
                st.error("Il nome è obbligatorio.")
                return False
            foto_url = v.get("foto_url","")
            foto_eff = foto_cam or foto
            if foto_eff:
                foto_url = salva_img_cloud(foto_eff, folder)
            elif not is_edit and st.session_state.get(f"{ai_state_key}_bytes"):
                foto_url = salva_img_cloud(BytesIO(st.session_state[f"{ai_state_key}_bytes"]), folder)

            foto_retro_url = v.get("foto_retro_url", "")
            foto_retro_eff = foto_retro_cam or foto_retro
            if foto_retro_eff:
                foto_retro_url = salva_img_cloud(foto_retro_eff, folder)
            elif is_edit and st.session_state.get(f"{ai_edit_key}_back_bytes"):
                foto_retro_url = salva_img_cloud(BytesIO(st.session_state[f"{ai_edit_key}_back_bytes"]), folder)
            elif not is_edit and st.session_state.get(f"{ai_state_key}_back_bytes"):
                foto_retro_url = salva_img_cloud(BytesIO(st.session_state[f"{ai_state_key}_back_bytes"]), folder)

            canzone_clean = canzone_in.strip()
            yt_clean = ai_scanner.build_youtube_url(canzone_clean, youtube_in.strip())

            final_cat   = new_cat.strip().title() if new_cat.strip() else sel_cat
            final_luogo = new_luogo.strip().title() if new_luogo.strip() else sel_luogo
            db.add_sede(tenant_id, final_luogo)
            payload = {
                "nome":nome.strip(), "azienda":azienda.strip(), "annata":annata.strip(), "vitigno":vitigno.strip(),
                "gradi":gradi.strip(), "prezzo":prezzo, "prezzo_vendita":prezzo_vendita,
                "qta":qta, "soglia_minima":soglia_minima,
                "formato":calcola_formato(fmt_in), "provenienza":prov.strip(),
                "luogo":final_luogo, "collocazione":collocazione.strip(),
                "note":note, "storia":storia.strip(), "foto_url":foto_url, "foto_retro_url":foto_retro_url,
                "canzone":canzone_clean, "youtube_url":yt_clean,
                "tipo_cat":final_cat,
                "giudizio":v.get("giudizio",""), "cat_origine":v.get("cat_origine",""),
                "beva_da": beva_da if beva_da >= 1900 else None,
                "beva_a": beva_a if beva_a >= 1900 else None,
                "temperatura_servizio": temp_serv.strip(),
                "abbinamenti": abbinamenti.strip(),
            }
            if tipo == "vini":
                payload.update({"tipo_vino":tipo_vino, "zucchero":zucchero})
            if is_edit:
                old_q = to_int(vino_esistente.get("qta", 0)) if vino_esistente else 0
                res = db.update_vino(v["id"], tenant_id, payload) if tipo=="vini" else db.update_mignon(v["id"], tenant_id, payload)
                delta = int(qta) - old_q
                if delta != 0:
                    db.log_movimento(
                        tenant_id, v["id"], nome.strip(),
                        "carico" if delta > 0 else "scarico", delta, int(qta),
                        prezzo, "Modifica scheda", _current_actor_email()
                    )
                st.session_state.pop(ai_edit_key, None)
                st.session_state.pop(f"{ai_edit_key}_mkt_price", None)
                st.session_state.pop(f"{ai_edit_key}_back_bytes", None)
                st.session_state.pop(ai_ver_key, None)
            else:
                res = db.insert_vino(tenant_id, payload) if tipo=="vini" else db.insert_mignon(tenant_id, payload)
                if int(qta) > 0:
                    db.log_movimento(
                        tenant_id, res.get("id"), nome.strip(), "nuovo", int(qta), int(qta),
                        prezzo, f"Nuovo inserimento ({final_luogo})", _current_actor_email()
                    )
                st.session_state.pop(ai_state_key, None)
                st.session_state.pop(f"{ai_state_key}_bytes", None)
                st.session_state.pop(f"{ai_state_key}_back_bytes", None)
            _clear_data_caches()
            return True
    return False

# ─────────────────────────────────────────────────────────────────────────────
# PAGINE ADMIN — CANTINA
# ─────────────────────────────────────────────────────────────────────────────

def _match_ricerca_libera(v: dict, query: str) -> bool:
    """Ricerca libera multi-parola su tutti i campi della bottiglia (nome, cantina, tipo, vitigno, annata, sede, canzone, #ID, ecc.)."""
    q = (query or "").strip().lower()
    if not q:
        return True
    tokens = [t for t in q.split() if t]
    if not tokens:
        return True
    vid = str(v.get("id") or "")
    haystack = " ".join(
        str(x or "") for x in (
            f"#{vid}", vid,
            v.get("nome"), v.get("azienda"), v.get("annata"),
            v.get("tipo_cat"), v.get("tipo_vino"), v.get("vitigno"),
            v.get("zucchero"), v.get("formato"), v.get("gradi"),
            v.get("provenienza"), v.get("luogo"), v.get("collocazione"),
            v.get("abbinamenti"), v.get("temperatura_servizio"),
            v.get("note"), v.get("storia"), v.get("giudizio"), v.get("canzone"),
        )
    ).lower()
    return all(tok in haystack for tok in tokens)


def page_admin_dashboard(tenant):
    tid = tenant["id"]
    st.markdown(f"<h2 style='color:{ACCENT};'>📊 La Mia Cantina</h2>", unsafe_allow_html=True)


    vini   = db.get_vini(tid)
    mignon = db.get_mignon(tid)
    tv, vv = calcola_totali(vini)
    tm, vm = calcola_totali(mignon)

    c1,c2,c3,c4 = st.columns(4)
    c1.metric("🍷 Bottiglie", f"{tv:,}")
    if _is_titolare():
        c2.metric("💶 Valore Cantina", f"€ {vv:,.0f}")
    else:
        c2.metric("🍾 Etichette Attive", len([v for v in vini if to_int(v.get("qta",0)) > 0 and v.get("tipo_cat") != "Provati"]))
    c3.metric("🥃 Mignon", f"{tm:,}")
    if _is_titolare():
        c4.metric("💶 Valore Mignon", f"€ {vm:,.0f}")
    else:
        c4.metric("📍 Sedi", len(db.get_sedi(tid)))

    # ── Ricerca libera rapida in Dashboard (vini + mignon) ────────────
    st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
    dash_q = st.text_input(
        "🔍 Ricerca libera in cantina",
        "",
        key="dash_free_search",
        placeholder="🔍 Cerca per nome, cantina, tipo (es. Rossi, Spumanti, Brut), vitigno, annata, sede, canzone o #ID...",
    ).strip()
    if dash_q:
        res_vini = [
            ("🍷", v) for v in vini
            if v.get("nome", "").strip() and not str(v.get("nome", "")).startswith("[Sede:")
            and _match_ricerca_libera(v, dash_q)
        ]
        res_mig = [
            ("🥃", m) for m in mignon
            if m.get("nome", "").strip() and _match_ricerca_libera(m, dash_q)
        ]
        risultati = res_vini + res_mig
        if not risultati:
            st.info(f"Nessuna bottiglia trovata per **{dash_q}**.")
        else:
            st.markdown(
                f"<div style='font-size:0.88em;color:{ACCENT};font-weight:600;margin:4px 0 8px;'>"
                f"🔎 {len(risultati)} {'risultato trovato' if len(risultati) == 1 else 'risultati trovati'} per “{_html.escape(dash_q)}”</div>",
                unsafe_allow_html=True,
            )
            with st.container(border=True):
                for idx_r, (ico, item) in enumerate(risultati[:30]):
                    rc1, rc2 = st.columns([0.9, 5.1])
                    vid_s = str(item.get("id", ""))[:8]
                    with rc1:
                        if st.button(f"#{vid_s}", key=f"dash_srch_open_{ico}_{item.get('id')}_{idx_r}", use_container_width=True, help="Apri Scheda Tecnica"):
                            dialog_scheda(item)
                    with rc2:
                        q_it = to_int(item.get("qta", 0))
                        cat_it = str(item.get("tipo_cat") or "").strip()
                        tip_it = str(item.get("tipo_vino") or "").strip()
                        meta_it = " · ".join(filter(None, [
                            item.get("azienda", ""),
                            item.get("annata", ""),
                            cat_it,
                            tip_it if tip_it and tip_it != cat_it else "",
                            item.get("vitigno", ""),
                            f"📍 {item.get('luogo')}" if item.get("luogo") else "",
                        ]))
                        q_badge = (
                            f"<span style='color:#4ade80;font-weight:700;'>Qta: {q_it}</span>"
                            if q_it > 0
                            else "<span style='color:#f87171;font-weight:700;'>Terminata / Provati</span>"
                        )
                        st.markdown(
                            f"<div style='padding-top:4px;line-height:1.35;'>"
                            f"{ico} <b>{_html.escape(str(item.get('nome', '')))}</b> &nbsp; {q_badge}<br>"
                            f"<span style='font-size:0.8em;color:{TEXT_MUTED};'>{_html.escape(meta_it)}</span>"
                            f"</div>",
                            unsafe_allow_html=True,
                        )
            if len(risultati) > 30:
                st.caption(f"Mostrati i primi 30 di {len(risultati)} risultati. Aggiungi una parola per restringere la ricerca.")

    # ── Alert Sotto-Scorta e Finestra di Maturazione ──────────────────
    analytics.render_dashboard_alerts(vini, ACCENT, on_open_scheda=dialog_scheda)

    st.markdown("---")

    # ── Sedi ──────────────────────────────────────────────────────────
    sedi = db.get_sedi(tid)


    if sedi:
        st.markdown("#### 🏠 Le Tue Sedi")
        cols = st.columns(min(len(sedi), 6))
        for i, sede in enumerate(sedi):
            vs = [v for v in vini if v.get("luogo")==sede
                  and v.get("tipo_cat")!="Provati"
                  and to_int(v.get("qta",0)) > 0]
            bt, val = calcola_totali(vs)
            val_html = f'<div style="font-size:0.78em;color:{ACCENT};margin-top:4px;">€ {val:,.0f}</div>' if _is_titolare() else ''
            with cols[i % 6]:
                st.markdown(f"""
                <div class="stat-box">
                    <div class="val">{bt}</div>
                    <div class="lbl">📍 {_html.escape(str(sede))}</div>
                    {val_html}
                </div>
                """, unsafe_allow_html=True)

    # ── Bottiglie Terminate ──────────────────────────────────────────
    terminate = [v for v in vini if to_int(v.get("qta",0)) == 0
                 and v.get("nome","").strip()
                 and not v.get("nome","").startswith("[Sede:")]
    if terminate:
        with st.expander(f"🍾 Bottiglie Terminate ({len(terminate)})", expanded=False):
            for v in sorted(terminate, key=lambda x: x.get("nome","")):
                vid = _html.escape(str(v.get("id",""))[:8])
                sede_orig = _html.escape(str(v.get("luogo", "—")))
                is_stappata = v.get("tipo_cat") == "Provati"
                badge = (
                    f' <span style="background:#7A1F2B;color:#fff;font-size:0.74em;'
                    f'padding:2px 6px;border-radius:6px;margin-left:6px;">🍷 Stappata</span>'
                    if is_stappata else ""
                )
                giud = (v.get("giudizio") or "").strip()
                giud_html = (
                    f'<div style="color:#C9A84C;font-size:0.82em;margin-top:2px;font-style:italic;">'
                    f'“{_html.escape(giud[:120])}”</div>'
                    if giud else ""
                )
                st.markdown(f"""<div style="padding:6px 10px;border-bottom:1px solid #1e1e1e;
                    font-size:0.88em;display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                    <div><code style="color:#888;">{vid}</code> &nbsp;
                    <b>{_html.escape(str(v.get('nome','')))}</b>
                    <span style="color:{TEXT_MUTED};"> · {_html.escape(str(v.get('azienda','')))}</span>{badge}
                    {giud_html}</div>
                    <span style="color:{TEXT_MUTED};font-size:0.85em;white-space:nowrap;">ex: {sede_orig}</span>
                </div>""", unsafe_allow_html=True)


    st.markdown("---")

    # ── PDF & Excel Downloads ──
    giacenza = [v for v in vini if to_int(v.get("qta",0))>0 and v.get("tipo_cat")!="Provati"]
    nome_f   = tenant.get("nome","cantina").lower().replace(" ","_")

    pc1, pc2, pc3, pc4 = st.columns(4)
    with pc1:
        if giacenza:
            try:
                _b = genera_pdf_lista(giacenza, f"Giacenza - {tenant['nome']}")
                st.download_button("📄 Lista PDF", data=_b,
                                   file_name="cantina.pdf", mime="application/pdf",
                                   use_container_width=True, key="dl_lista")
            except Exception as _e:
                st.warning(f"⚠️ PDF non disponibile: {_e}")
    with pc2:
        if sedi:
            sede_sel = st.selectbox("Sede", sedi, key="sede_divisa_sel",
                                    label_visibility="collapsed")
            vini_sede = [v for v in vini if v.get("luogo")==sede_sel
                         and v.get("tipo_cat")!="Provati"
                         and to_int(v.get("qta",0))>0]
            if vini_sede:
                try:
                    _b2 = genera_pdf_lista(vini_sede, f"Lista - {sede_sel} ({tenant['nome']})")
                    st.download_button(f"📄 Divisa {sede_sel}", data=_b2,
                                       file_name=f"divisa_{sede_sel.lower().replace(' ','_')}.pdf",
                                       mime="application/pdf",
                                       use_container_width=True, key="dl_divisa")
                except Exception as _e:
                    st.warning(f"⚠️ PDF non disponibile: {_e}")
    with pc3:
        if giacenza:
            try:
                _b3 = genera_pdf_catalogo(giacenza, tenant.get("nome","Cantina"))
                st.download_button("📖 Catalogo PDF", data=_b3,
                                   file_name=f"catalogo_{nome_f}.pdf",
                                   mime="application/pdf",
                                   use_container_width=True, type="primary",
                                   key="dl_cat")
            except Exception as _e:
                st.warning(f"⚠️ PDF non disponibile: {_e}")
    with pc4:
        try:
            _xlsx = excel_io.export_cantina_excel(
                vini, mignon, db.get_movimenti(tid, limit=500),
                include_costi=_is_titolare(),
            )
            st.download_button("📊 Export Excel", data=_xlsx,
                               file_name=f"cantina_{nome_f}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               use_container_width=True, key="dl_excel")
        except Exception as _e:
            st.warning(f"⚠️ Excel non disponibile: {_e}")
    st.markdown("---")

    # ── STAMPA ETICHETTE CON INTERVALLO PER NUMERO FISSO (#ID) ────────
    if giacenza:
        giacenza_ord = sorted(giacenza, key=lambda x: to_int(x.get("id", 0)))
        ids_disp = [to_int(v.get("id", 0)) for v in giacenza_ord if v.get("id") is not None]
        min_id = min(ids_disp) if ids_disp else 1
        max_id = max(ids_disp) if ids_disp else 1

        st.markdown(f"""<div style='font-size:1em;font-weight:600;color:{ACCENT};margin-bottom:8px;'>
            🏷️ Stampa Etichette (Numerazione Fissa #ID)
            <div style='font-size:0.75em;font-weight:400;color:#888;margin-top:4px;'>
            Ogni bottiglia ha un numero etichetta fisso e immutabile (#ID): non cambia mai nemmeno eliminando o bevendo altri vini.
            </div></div>""", unsafe_allow_html=True)

        et1, et2, et3 = st.columns([1, 1, 1])
        with et1:
            id_da = st.number_input("Da Etichetta #", min_value=min_id, max_value=max_id,
                                     value=min_id, step=1, key="et_da")
        with et2:
            id_a = st.number_input("A Etichetta #", min_value=min_id, max_value=max_id,
                                    value=max_id, step=1, key="et_a")
        selezione = [v for v in giacenza_ord if id_da <= to_int(v.get("id", 0)) <= id_a] if id_da <= id_a else []
        with et3:
            st.markdown(f"<div style='padding-top:28px;font-size:0.85em;color:{TEXT_MUTED};'>"
                        f"Totale: <b style='color:{ACCENT};'>{len(selezione)}</b> etichette"
                        f"</div>", unsafe_allow_html=True)

        if selezione:
            try:
                _b_et = genera_pdf_etichette(selezione,
                            f"Etichette {tenant.get('nome','Cantina')} (#{id_da}-#{id_a})")
                st.download_button(f"🏷️ Stampa {len(selezione)} etichette (#{id_da}–#{id_a})",
                                   data=_b_et,
                                   file_name=f"etichette_{id_da}_{id_a}.pdf",
                                   mime="application/pdf",
                                   use_container_width=True, key="dl_etichette")
            except Exception as e:
                st.error(f"Errore PDF etichette: {e}")

    st.markdown("---")

    # ── QR CODE PER SEDE ─────────────────────────────────────────────
    slug = tenant.get("portale_slug", "")
    if sedi and slug:
        st.markdown(f"""<div style='font-size:1em;font-weight:600;color:{ACCENT};margin-bottom:12px;'>
            Lista Ospiti — QR Code per Sede
            <div style='font-size:0.75em;font-weight:400;color:#888;margin-top:4px;'>
            Stampa il QR e consegnalo agli ospiti: scannerizzano e vedono la lista vini.
            </div></div>""", unsafe_allow_html=True)

        import qrcode, urllib.parse
        qr_cols = st.columns(min(len(sedi), 4))
        for i, sede in enumerate(sedi):
            url_lista = f"{APP_BASE_URL}?lista={slug}&luogo={urllib.parse.quote(sede)}"
            n_vini = len([v for v in vini if v.get("luogo")==sede and v.get("tipo_cat")!="Provati" and to_int(v.get("qta",0))>0])

            qr = qrcode.QRCode(version=1, box_size=8, border=2,
                               error_correction=qrcode.constants.ERROR_CORRECT_M)
            qr.add_data(url_lista)
            qr.make(fit=True)
            img_qr = qr.make_image(fill_color="#8B1A1A", back_color="white").convert("RGB")
            qr_w, qr_h = img_qr.size

            card_w = qr_w + 60
            card_h = qr_h + 200
            card = Image.new("RGB", (card_w, card_h), color="#FFFFFF")
            from PIL import ImageDraw
            draw = ImageDraw.Draw(card)
            draw.rectangle([0, 0, card_w, 60], fill="#8B1A1A")
            draw.rectangle([0, 60, card_w, 120], fill="#F9F4F4")
            draw.text((card_w//2, 90), tenant.get("nome","Cantina")[:30], fill="#8B1A1A", anchor="mm")
            draw.text((card_w//2, 120), f"Sede: {sede}", fill="#555555", anchor="mm")
            card.paste(img_qr, (30, 145))
            y_txt = 145 + qr_h + 12
            draw.rectangle([0, y_txt-4, card_w, card_h], fill="#F9F4F4")
            draw.text((card_w//2, y_txt+10), "Scansiona per vedere la lista vini", fill="#8B1A1A", anchor="mm")
            draw.text((card_w//2, y_txt+28), f"{n_vini} etichette disponibili", fill="#999999", anchor="mm")
            draw.rectangle([0, 0, card_w-1, card_h-1], outline="#CCCCCC", width=2)

            buf_card = BytesIO()
            card.save(buf_card, format="PNG", dpi=(300,300))
            card_bytes = buf_card.getvalue()

            buf_preview = BytesIO()
            card.thumbnail((200,300))
            card.save(buf_preview, format="PNG")
            buf_preview.seek(0)
            prev_b64 = base64.b64encode(buf_preview.read()).decode()

            with qr_cols[i % 4]:
                st.markdown(f'<img src="data:image/png;base64,{prev_b64}" style="width:100%;border-radius:8px;margin-bottom:8px;border:1px solid #2A2A2A;"/>', unsafe_allow_html=True)
                st.download_button(
                    label=f"Scarica QR - {sede}",
                    data=card_bytes,
                    file_name=f"lista_qr_{sede.lower().replace(' ','_')}.png",
                    mime="image/png",
                    use_container_width=True,
                    key=f"qr_dl_{i}"
                )
                wa_msg = urllib.parse.quote(f"Lista vini {tenant.get('nome',sede)} - {sede}: {url_lista}")
                st.markdown(
                    f'<a href="https://wa.me/?text={wa_msg}" target="_blank" '
                    f'style="display:block;text-align:center;font-size:0.82em;'
                    f'color:#25D366;margin-top:6px;text-decoration:none;font-weight:600;">WhatsApp</a>',
                    unsafe_allow_html=True
                )
                st.markdown(
                    f'<div style="background:#1a1a1a;border:1px solid #333;border-radius:6px;'
                    f'padding:6px 8px;margin-top:2px;font-size:0.65em;color:#aaa;word-break:break-all;text-align:center;">'
                    f'<a href="{url_lista}" target="_blank" style="color:#C9A84C;text-decoration:none;">{url_lista}</a></div>',
                    unsafe_allow_html=True
                )


def grid_vini(tenant, tipo="vini"):
    tid = tenant["id"]
    data_fn = db.get_vini if tipo=="vini" else db.get_mignon
    data = data_fn(tid)

    # ── BARRA SUPERIORE FISSA (STICKY) ───────────────────────────────────────
    with st.container(border=True):
        st.markdown('<div class="cantina-sticky-bar" style="display:none;"></div>', unsafe_allow_html=True)
        # Selettore rapido visualizzazione (Auto / Cellulare / iPad / Desktop)
        render_view_selector(key="view_sel_topbar", compact=True)
        # Pulsanti rapidi nella barra superiore fissa: Foto a raffica + Chat Sommelier IA
        qa1, qa2 = st.columns([2, 1])
        if qa1.button("📸 Carica foto bottiglie a raffica con IA", key=f"btn_quick_batch_{tipo}", type="primary", use_container_width=True):
            st.session_state.page = "carica_rapido"
            st.session_state["batch_default_tipo"] = tipo
            st.rerun()
        if qa2.button("💬 Chat Sommelier IA", key=f"btn_quick_chat_{tipo}", type="secondary", use_container_width=True):
            st.session_state.page = "sommelier_ai"
            st.rerun()

        # Barra di ricerca libera sempre visibile (nome, cantina, tipo, vitigno, annata, sede, canzone, #ID...)
        txt = st.text_input(
            "🔍 Ricerca libera",
            "",
            key=f"free_search_{tipo}",
            label_visibility="collapsed",
            placeholder="🔍 Cerca liberamente per nome, cantina, tipo (es. Rossi, Brut, Metodo Classico), vitigno, annata, sede, canzone o #ID...",
        ).strip()

        # Filtri avanzati e Aggiungi affiancati per tenere la barra superiore compatta
        top_c1, top_c2 = st.columns(2)
        with top_c1:
            with st.expander("⚙️ Filtri avanzati", expanded=False):
                fc1, fc2 = st.columns(2)
                luoghi = sorted(set(v.get("luogo","") for v in data if v.get("luogo")))
                luogo_f = fc1.selectbox("📍 Sede", ["TUTTE", "⚠️ Nessuna sede"] + luoghi)
                cats = list(dict.fromkeys(CATEGORIE_BASE + [v.get("tipo_cat","") for v in data if v.get("tipo_cat") and v.get("tipo_cat") not in CATEGORIE_BASE]))
                cat_f = fc2.selectbox("🏷️ Categoria", ["TUTTI", "⚠️ Nessuna categoria"] + cats)
                fc3, fc4 = st.columns(2)
                tipi_disp = sorted(set(v.get("tipo_vino","") for v in data if v.get("tipo_vino")))
                tipo_v_f = fc3.selectbox("🍷 Tipo vino", ["TUTTI"] + tipi_disp, key=f"flt_tipov_{tipo}")
                formati = sorted(set(v.get("formato","") for v in data if v.get("formato")))
                fmt_f = fc4.selectbox("🍾 Formato", ["TUTTI", "⚠️ Nessun formato"] + formati)
                fc5, fc6 = st.columns(2)
                ai_f = fc5.selectbox(
                    "✨ Analisi IA",
                    ["TUTTI", "✨ Non analizzati con IA", "✅ Già analizzati con IA"],
                    key=f"flt_ai_{tipo}",
                )
                storia_f = fc6.selectbox(
                    "🏛️ Note storiche",
                    ["TUTTI", "⚠️ Senza note storiche", "✅ Con note storiche"],
                    key=f"flt_storia_{tipo}",
                )

        with top_c2:
            with st.expander("➕ Aggiungi nuovo vino", expanded=False):
                if form_vino(tid, tipo):
                    st.success("✅ Inserito!")
                    st.rerun()

        def _is_analizzato_ia(v_item: dict) -> bool:
            """Una bottiglia risulta analizzata/arricchita con IA se ha i campi enologici compilati."""
            nome_v = str(v_item.get("nome") or "").strip()
            if nome_v.startswith("⚠️ Da completare"):
                return False
            has_abb = bool(str(v_item.get("abbinamenti") or "").strip())
            has_tmp = bool(str(v_item.get("temperatura_servizio") or "").strip())
            has_vit = bool(str(v_item.get("vitigno") or "").strip())
            has_not = bool(str(v_item.get("note") or "").strip())
            has_sto = bool(str(v_item.get("storia") or "").strip())
            has_beva = bool(int(v_item.get("beva_da") or 0) or int(v_item.get("beva_a") or 0))
            # Considerata analizzata se ha almeno 2 tra i campi enologici tipici dell'IA
            return sum([has_abb, has_tmp, has_vit, has_not, has_sto, has_beva]) >= 2

        # Lista filtrata (calcolata qui per mostrare conteggio e paginazione nella barra fissa)
        vini_f = []
        for v in reversed(data):
            if txt and not _match_ricerca_libera(v, txt): continue

            luogo_v = str(v.get("luogo") or "").strip()
            if luogo_f == "⚠️ Nessuna sede":
                if luogo_v: continue
            elif luogo_f != "TUTTE" and luogo_v != luogo_f:
                continue

            if tipo_v_f != "TUTTI" and str(v.get("tipo_vino") or "").strip() != tipo_v_f:
                continue

            fmt_v = str(v.get("formato") or "").strip()
            if fmt_f == "⚠️ Nessun formato":
                if fmt_v: continue
            elif fmt_f != "TUTTI" and fmt_v != fmt_f:
                continue

            if ai_f == "✨ Non analizzati con IA" and _is_analizzato_ia(v):
                continue
            elif ai_f == "✅ Già analizzati con IA" and not _is_analizzato_ia(v):
                continue

            storia_v = str(v.get("storia") or "").strip()
            if storia_f == "⚠️ Senza note storiche" and storia_v:
                continue
            elif storia_f == "✅ Con note storiche" and not storia_v:
                continue

            q = to_int(v.get("qta",0))
            cat_v = str(v.get("tipo_cat") or "").strip()
            if cat_f == "TUTTI":
                if q <= 0: continue
            elif cat_f == "⚠️ Nessuna categoria":
                if (cat_v and cat_v != "⚠️ DA CATALOGARE") or q <= 0: continue
            elif cat_f == "Provati":
                if cat_v != "Provati" and q > 0: continue
            else:
                if cat_v != cat_f or q <= 0: continue
            vini_f.append(v)

        # ── PAGINAZIONE ──────────────────────────────────────────────────────
        PER_PAG = 50
        n_tot   = len(vini_f)
        n_pag   = max(1, (n_tot + PER_PAG - 1) // PER_PAG)

        _filtro_key = f"{tipo}|{txt}|{luogo_f}|{cat_f}|{tipo_v_f}|{fmt_f}|{ai_f}|{storia_f}"
        if st.session_state.get("inv_tipo_key") != _filtro_key:
            st.session_state.inv_pagina  = 0
            st.session_state.inv_tipo_key = _filtro_key

        pg = st.session_state.inv_pagina
        pg = max(0, min(pg, n_pag - 1))
        st.session_state.inv_pagina = pg

        inizio = pg * PER_PAG
        fine   = min(inizio + PER_PAG, n_tot)
        vini_pag = vini_f[inizio:fine]

        if n_pag > 1:
            pa1, pa2, pa3 = st.columns([1, 3, 1])
            if pa1.button("← Prec.", disabled=(pg == 0), key=f"pag_prec_{tipo}", use_container_width=True):
                st.session_state.inv_pagina = pg - 1; st.rerun()
            pa2.markdown(
                f"<div style='text-align:center;color:{TEXT_MUTED};font-size:0.85em;padding-top:6px;'>"
                f"<b>{n_tot} bottiglie</b> · Pagina <b>{pg+1}</b> di <b>{n_pag}</b> ({inizio+1}–{fine})"
                f"</div>", unsafe_allow_html=True)
            if pa3.button("Succ. →", disabled=(pg >= n_pag-1), key=f"pag_next_{tipo}", use_container_width=True):
                st.session_state.inv_pagina = pg + 1; st.rerun()
        else:
            st.markdown(f"<div style='font-size:0.86em;color:{TEXT_MUTED};'><b>{n_tot} bottiglie trovate</b></div>", unsafe_allow_html=True)

    # Arricchimento IA in blocco sui vini filtrati (fino a 10 alla volta)
    _lim_grid = stripe_billing.get_plan_limits(tenant.get("piano", "base"))
    _can_ai_grid = bool(_lim_grid.get("ai_scan", False) or st.session_state.get("ruolo") == "superadmin")
    if _can_ai_grid and ai_scanner.ai_disponibile() and vini_f:
        with st.expander("✨ Completa dati mancanti in blocco con IA (sui vini filtrati)", expanded=False):
            st.caption("Elabora in parallelo i primi vini dell'elenco filtrato qui sotto (es. dopo aver filtrato *Non analizzati con IA* o *Senza note storiche*): compila **solo i campi mancanti** senza mai sovrascrivere i tuoi dati.")
            ba1, ba2 = st.columns([1, 2])
            n_batch_ai = ba1.selectbox("Quanti vini elaborare", [5, 10], index=0, key=f"bulk_ai_n_{tipo}")
            candidati = vini_f[:n_batch_ai]
            if ba2.button(f"✨ Completa ora i primi {len(candidati)} vini filtrati", type="primary", use_container_width=True, key=f"bulk_ai_run_{tipo}"):
                from concurrent.futures import ThreadPoolExecutor, as_completed

                def _enrich_one(v_item: dict):
                    img_b = None
                    lp = db.resolve_image_path(str(v_item.get("foto_url") or ""))
                    if lp and os.path.exists(lp):
                        try:
                            with open(lp, "rb") as _fp:
                                img_b = _fp.read()
                        except Exception:
                            img_b = None
                    back_b = None
                    lbp = db.resolve_image_path(str(v_item.get("foto_retro_url") or ""))
                    if lbp and os.path.exists(lbp):
                        try:
                            with open(lbp, "rb") as _fpb:
                                back_b = _fpb.read()
                        except Exception:
                            back_b = None
                    dati_ai, err_ai = ai_scanner.completa_dati_vino(v_item, image_bytes=img_b, back_image_bytes=back_b)
                    return v_item, dati_ai, err_ai

                prog_b = st.progress(0, text="✨ Avvio arricchimento IA in blocco...")
                aggiornati_log = []
                errori_log = []
                done_b = 0
                with ThreadPoolExecutor(max_workers=min(3, len(candidati))) as pool:
                    futs = [pool.submit(_enrich_one, vc) for vc in candidati]
                    for fut in as_completed(futs):
                        v_item, dati_ai, err_ai = fut.result()
                        done_b += 1
                        prog_b.progress(done_b / len(candidati), text=f"✨ Elaborati {done_b} di {len(candidati)} vini...")
                        if not dati_ai:
                            errori_log.append(f"{v_item.get('nome','?')}: {err_ai}")
                            continue
                        upd = {}
                        for fk in ("azienda", "annata", "vitigno", "gradi", "provenienza", "temperatura_servizio", "abbinamenti", "note", "storia", "canzone", "youtube_url"):
                            if not str(v_item.get(fk) or "").strip() and dati_ai.get(fk):
                                upd[fk] = dati_ai[fk]
                        if not str(v_item.get("formato") or "").strip() and dati_ai.get("formato"):
                            upd["formato"] = calcola_formato(str(dati_ai["formato"]))
                        if (not v_item.get("tipo_cat") or v_item.get("tipo_cat") in ("⚠️ DA CATALOGARE", "Altro")) and dati_ai.get("tipo_cat"):
                            upd["tipo_cat"] = dati_ai["tipo_cat"]
                        if tipo == "vini":
                            if not str(v_item.get("tipo_vino") or "").strip() and dati_ai.get("tipo_vino") in TIPI_VINO:
                                upd["tipo_vino"] = dati_ai["tipo_vino"]
                            if (not v_item.get("zucchero") or v_item.get("zucchero") == "N.S.") and dati_ai.get("zucchero") in SCALA_ZUCCHERI and dati_ai.get("zucchero") != "N.S.":
                                upd["zucchero"] = dati_ai["zucchero"]
                            if not int(v_item.get("beva_da") or 0) and dati_ai.get("beva_da"):
                                upd["beva_da"] = dati_ai["beva_da"]
                            if not int(v_item.get("beva_a") or 0) and dati_ai.get("beva_a"):
                                upd["beva_a"] = dati_ai["beva_a"]
                        p_ind = to_float(dati_ai.get("prezzo_indicativo") or 0)
                        if _is_titolare() and to_float(v_item.get("prezzo", 0)) <= 0 and p_ind > 0:
                            upd["prezzo"] = p_ind
                        if upd:
                            if tipo == "vini":
                                db.update_vino(v_item["id"], tid, upd)
                            else:
                                db.update_mignon(v_item["id"], tid, upd)
                            aggiornati_log.append(f"{v_item.get('nome','')} ({len(upd)} campi)")
                prog_b.empty()
                _clear_data_caches()
                st.session_state["bulk_ai_summary"] = (aggiornati_log, errori_log)
                st.rerun()

    if st.session_state.get("bulk_ai_summary"):
        agg_l, err_l = st.session_state.pop("bulk_ai_summary")
        if agg_l:
            st.success(f"✅ Arricchimento IA completato: aggiornati **{len(agg_l)}** vini — " + ", ".join(agg_l[:6]) + ("..." if len(agg_l) > 6 else ""))
        else:
            st.info("ℹ️ Nessun campo mancante da aggiornare nei vini elaborati.")
        if err_l:
            st.warning(f"⚠️ {len(err_l)} vini non analizzati: " + "; ".join(err_l[:2]))

    # Modifica in pagina
    if st.session_state.id_modifica:
        vino_m = next((v for v in data if v["id"] == st.session_state.id_modifica), None)
        if vino_m:
            st.markdown(f"""
            <div style="background:#1E1E1E;border:1px solid {PRIMARY};border-radius:12px;
                        padding:20px;margin-bottom:20px;">
                <div style="font-size:1em;font-weight:600;color:{ACCENT};margin-bottom:12px;"
                >✏️ Modifica: {vino_m['nome']}</div>
            """, unsafe_allow_html=True)
            if form_vino(tid, tipo, vino_m):
                st.session_state.id_modifica = None
                st.success("✅ Salvato!")
                st.rerun()
            col_ann, _ = st.columns([1,3])
            if col_ann.button("✖ Chiudi", use_container_width=True, type="secondary"):
                st.session_state.id_modifica = None
                st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)

    num_cols = 1 if ACTIVE_VIEW == "mobile" else (2 if ACTIVE_VIEW == "ipad" else 3)
    grid_ctx = st.container(border=False) if ACTIVE_VIEW == "mobile" else st.container(height=680, border=True)
    with grid_ctx:
        cols = st.columns(num_cols)
        for j, v in enumerate(vini_pag):
            with cols[j % num_cols]:
                q = to_int(v.get("qta",0))
                cat = v.get("tipo_cat","")
                loc = v.get("luogo","")
                coll= v.get("collocazione","")

                # XSS guard: escape tutti i dati utente prima di inserirli in HTML
                _nome = _html.escape(str(v.get('nome', '')))
                _cat  = _html.escape(str(cat))
                _az   = _html.escape(str(v.get('azienda', '')))
                _ann  = _html.escape(str(v.get('annata', '')))
                _loc  = _html.escape(str(loc))
                _cll  = _html.escape(str(coll))
                _fmt  = _html.escape(str(v.get('formato', '0.75 L')))
                _giud = _html.escape(str(v.get('giudizio', '')[:50]))

                st.markdown(f"""
                <div class="wine-card">
                    <div class="wine-card-header">
                        {_nome}
                        <span class="wine-badge">{_cat}</span>
                    </div>
                """, unsafe_allow_html=True)

                if v.get("foto_url"): st.image(v["foto_url"], use_container_width=True)

                vid_short = str(v.get('id',''))[:8]
                _prezzo = to_float(v.get('prezzo', 0))
                _prezzo_v = to_float(v.get('prezzo_vendita', 0))
                _soglia = to_int(v.get('soglia_minima', 0))
                _mat_lbl, _ = analytics.stato_maturazione(v.get("beva_da"), v.get("beva_a"))
                _qta_color = '#C9A84C' if q > 3 else ('#f59e0b' if q > 0 else '#ef4444')
                _price_line = (
                    f'<div style="font-size:1.2em;font-weight:700;color:{ACCENT};">&#8364; {_prezzo:,.2f}'
                    + (f' <span style="font-size:0.65em;color:#888;font-weight:400;">(carta: € {_prezzo_v:,.2f})</span>' if _prezzo_v > 0 else '')
                    + '</div>'
                ) if _is_titolare() else (
                    f'<div style="font-size:1.1em;font-weight:700;color:{ACCENT};">Carta: &#8364; {_prezzo_v:,.2f}</div>' if _prezzo_v > 0 else ''
                )
                _soglia_html = (f' <span style="color:#f59e0b;font-size:0.78em;font-weight:600;">⚠️ sotto scorta</span>' if (_soglia > 0 and q <= _soglia) else '')
                _mat_html = (f'<div style="font-size:0.74em;color:#bbb;margin-top:3px;">{_html.escape(_mat_lbl)}</div>' if _mat_lbl else '')
                _loc_html = (f'<div style="font-size:0.78em;color:{TEXT_MUTED};">&#128205; {_loc}'
                             + (f' &middot; {_cll}' if _cll else '') + '</div>') if _loc else ''
                _giud_html = (f'<div style="font-size:0.78em;color:#d97706;margin-top:4px;font-style:italic;">🍷 {_giud}…</div>'
                              if v.get("giudizio") else '')
                _canz_raw = str(v.get("canzone") or "").strip()
                _yt_raw = ai_scanner.build_youtube_url(_canz_raw, str(v.get("youtube_url") or ""))
                _music_html = ""
                if _canz_raw or _yt_raw:
                    _yt_btn = f' <a href="{_html.escape(_yt_raw, quote=True)}" target="_blank" style="color:#ff6b6b;font-weight:700;text-decoration:none;">▶️ YouTube</a>' if _yt_raw else ""
                    _music_html = f'<div style="font-size:0.76em;color:#e5d8b8;margin-top:5px;">🎵 {_html.escape(_canz_raw[:44])}{_yt_btn}</div>'
                _retro_badge = ' <span style="background:#2A2218;color:#C9A84C;border:1px solid #C9A84C44;border-radius:4px;padding:1px 5px;font-size:0.88em;margin-left:4px;">🔄 Retro</span>' if v.get("foto_retro_url") else ""
                st.markdown(f"""
                <div style="padding:10px 12px;">
                    <div style="font-size:0.74em;color:{ACCENT};font-family:monospace;font-weight:700;margin-bottom:4px;">🏷️ Etichetta #{vid_short}{_retro_badge}</div>
                    {_price_line}
                    <div style="color:{TEXT_MUTED};font-size:0.8em;">{_az} &middot; {_ann}</div>
                    <div style="margin-top:6px;font-size:0.82em;">
                        🍾 {_fmt} &nbsp;|&nbsp;
                        📦 Qta: <b style="color:{_qta_color};">{q}</b>{_soglia_html}
                    </div>
                    {_mat_html}
                    {_loc_html}
                    {_music_html}
                    {_giud_html}
                </div>
                """, unsafe_allow_html=True)
                st.markdown("</div>", unsafe_allow_html=True)

                # Azioni (sempre affiancate in orizzontale anche su mobile/iPad)
                st.markdown('<div class="compact-row-marker"></div>', unsafe_allow_html=True)
                a1,a2,a3,a4,a5,a6 = st.columns(6)
                if a1.button("−", key=f"m_{tipo}_{v['id']}", help="Decrementa", use_container_width=True):
                    nuova_q = max(0, q - 1)
                    if tipo == "vini":
                        db.update_vino(v["id"], tid, {"qta": nuova_q})
                    else:
                        db.update_mignon(v["id"], tid, {"qta": nuova_q})
                    if q > 0:
                        db.log_movimento(tid, v["id"], v.get("nome",""), "scarico", -1, nuova_q, _prezzo, "Scarico rapido (-)", _current_actor_email())
                    _clear_data_caches(); st.rerun()
                if a2.button("+", key=f"p_{tipo}_{v['id']}", help="Incrementa", use_container_width=True):
                    nuova_q = q + 1
                    if tipo == "vini":
                        db.update_vino(v["id"], tid, {"qta": nuova_q})
                    else:
                        db.update_mignon(v["id"], tid, {"qta": nuova_q})
                    db.log_movimento(tid, v["id"], v.get("nome",""), "carico", +1, nuova_q, _prezzo, "Carico rapido (+)", _current_actor_email())
                    _clear_data_caches(); st.rerun()
                if a3.button("✏️", key=f"e_{tipo}_{v['id']}", help="Modifica", use_container_width=True):
                    st.session_state.id_modifica = v["id"]; st.rerun()
                if a4.button("📖", key=f"s_{tipo}_{v['id']}", help="Scheda", use_container_width=True):
                    dialog_scheda(v)
                if a5.button("🍷", key=f"sta_{tipo}_{v['id']}", help="Stappa", use_container_width=True) and tipo=="vini":
                    dialog_stappa(v, tid, tipo)
                if _is_titolare():
                    if a6.button("🗑️", key=f"del_{tipo}_{v['id']}", help="Elimina", use_container_width=True):
                        dialog_delete(v, tipo)

def page_admin_portale(tenant):
    tid = tenant["id"]
    st.markdown(f"<h2 style='color:{ACCENT};'>🌐 Portale di Vendita</h2>", unsafe_allow_html=True)

    attivo = tenant.get("portale_attivo", False)
    slug   = tenant.get("portale_slug","")

    if attivo and slug:
        url_pub = f"{APP_BASE_URL}?portale={slug}"
        st.success(f"✅ Portale attivo!")
        st.code(url_pub, language=None)
        st.markdown(f"[🔗 Apri il portale]({url_pub})")
        import urllib.parse as _up
        wa_msg = _up.quote(f"Visita il mio catalogo vini: {url_pub}")
        st.markdown(f'<a href="https://wa.me/?text={wa_msg}" target="_blank" style="font-size:0.85em;color:#25D366;font-weight:600;">📲 Condividi su WhatsApp</a>', unsafe_allow_html=True)
    else:
        st.warning("Il portale di vendita non è ancora attivo. Contatta l'amministratore per abilitarlo.")

    st.markdown("---")
    st.markdown("#### Anteprima catalogo pubblico")

    vini_pub = db.get_vini_portale(tid)
    st.markdown(f"**{len(vini_pub)} vini nel catalogo pubblico** (qta > 0, non Provati)")

    if vini_pub:
        cols = st.columns(4)
        for i, v in enumerate(vini_pub[:8]):
            with cols[i%4]:
                if v.get("foto_url"): st.image(v["foto_url"], use_container_width=True)
                st.caption(f"{v['nome']} · € {to_float(v.get('prezzo',0)):.2f}")

def page_admin_statistiche(tenant):
    tid = tenant["id"]
    st.markdown(f"<h2 style='color:{ACCENT};'>📈 Statistiche</h2>", unsafe_allow_html=True)

    vini = db.get_vini(tid)
    attivi = [v for v in vini if to_int(v.get("qta",0))>0 and v.get("tipo_cat")!="Provati"]

    # Per categoria
    cat_data = {}
    for v in attivi:
        c = v.get("tipo_cat","Altro")
        cat_data[c] = cat_data.get(c, {"n":0,"val":0})
        cat_data[c]["n"]   += to_int(v.get("qta",0))
        cat_data[c]["val"] += to_int(v.get("qta",0)) * to_float(v.get("prezzo",0))

    st.markdown("#### Per Categoria")
    if cat_data:
        for cat, d in sorted(cat_data.items(), key=lambda x: -x[1]["n"]):
            pct = int(d["n"] / sum(x["n"] for x in cat_data.values()) * 100)
            st.markdown(f"""
            <div style="margin-bottom:8px;">
                <div style="display:flex;justify-content:space-between;font-size:0.85em;">
                    <span>{cat}</span><span style="color:{ACCENT};">{d['n']} pz · € {d['val']:,.0f}</span>
                </div>
                <div style="background:#1E1E1E;border-radius:4px;height:6px;margin-top:4px;">
                    <div style="background:{PRIMARY};width:{pct}%;height:100%;border-radius:4px;"></div>
                </div>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.info("Nessun dato disponibile.")

    st.markdown("---")

    # Per sede
    sede_data = {}
    for v in attivi:
        s = v.get("luogo","N.D.")
        sede_data[s] = sede_data.get(s,{"n":0,"val":0})
        sede_data[s]["n"]   += to_int(v.get("qta",0))
        sede_data[s]["val"] += to_int(v.get("qta",0)) * to_float(v.get("prezzo",0))

    st.markdown("#### Per Sede")
    cols = st.columns(len(sede_data) if sede_data else 1)
    for i, (sede, d) in enumerate(sede_data.items()):
        cols[i].metric(f"📍 {sede}", f"{d['n']} pz", f"€ {d['val']:,.0f}")

def page_admin_settings(tenant):
    tid = tenant["id"]
    st.markdown(f"<h2 style='color:{ACCENT};'>⚙️ Impostazioni Cantina</h2>", unsafe_allow_html=True)

    with st.form("settings_tenant"):
        st.markdown("#### Dati Azienda")
        nn = st.text_input("Nome cantina", tenant.get("nome",""))
        nt = st.text_input("Telefono", tenant.get("telefono",""))
        nl = st.text_input("Logo URL", tenant.get("logo_url",""))
        st.markdown("#### Password")
        np = st.text_input("Nuova password", type="password", placeholder="lascia vuoto per non cambiare")

        if st.form_submit_button("💾 Salva impostazioni", type="primary"):
            # A-3: validazione URL logo
            def _url_sicuro(u):
                if not u: return True
                import urllib.parse
                p = urllib.parse.urlparse(u)
                return p.scheme in ("https", "http") and bool(p.netloc)
            if nl and not _url_sicuro(nl):
                st.error("❌ URL logo non valido. Usa un indirizzo https:// valido.")
            else:
                data = {"nome":nn, "telefono":nt, "logo_url":nl}
                if np: data["password"] = np
                db.update_tenant(tid, data)
                st.session_state.user = db.get_tenant(tid)
                if st.session_state.tenant_view: st.session_state.tenant_view = db.get_tenant(tid)
                st.success("✅ Impostazioni salvate!")
                st.rerun()

    st.markdown("---")

    # ── GESTIONE SEDI (tabella reale) ─────────────────────────────────
    st.markdown(f"<h3 style='color:{ACCENT};'>📍 Gestione Sedi</h3>", unsafe_allow_html=True)

    vini = db.get_vini(tid)
    mignon = db.get_mignon(tid)
    tutti = [x for x in (vini + mignon) if not str(x.get("nome", "")).startswith("[Sede:")]
    sedi_set = db.get_sedi(tid)

    if sedi_set:
        for sede in sedi_set:
            n_vini = len([v for v in tutti if v.get("luogo") == sede])
            sc1, sc2, sc3 = st.columns([3, 1, 1])
            with sc1:
                st.markdown(f"""<div style="padding:8px 12px;background:#1a1a1a;border:1px solid #2a2a2a;
                    border-radius:8px;margin-bottom:4px;">
                    <span style="font-weight:600;color:#F0EDE8;">📍 {_html.escape(str(sede))}</span>
                    <span style="color:{TEXT_MUTED};font-size:0.8em;margin-left:8px;">
                    ({n_vini} etichett{"a" if n_vini==1 else "e"})</span>
                </div>""", unsafe_allow_html=True)
            with sc2:
                if st.button("✏️ Rinomina", key=f"ren_{sede}", use_container_width=True):
                    st.session_state.sede_rinomina = sede
            with sc3:
                if n_vini == 0:
                    if st.button("🗑️ Elimina", key=f"del_{sede}", use_container_width=True):
                        db.delete_sede(tid, sede)
                        _clear_data_caches()
                        st.success(f"Sede '{sede}' eliminata.")
                        st.rerun()
                else:
                    st.button("🗑️ Elimina", key=f"del_{sede}", use_container_width=True,
                              disabled=True, help=f"Non puoi eliminare: {n_vini} etichette assegnate")

        if st.session_state.get("sede_rinomina"):
            old_name = st.session_state.sede_rinomina
            st.markdown(f"**Rinomina sede:** `{old_name}`")
            with st.form("form_rinomina_sede"):
                new_name = st.text_input("Nuovo nome sede", value=old_name)
                if st.form_submit_button("💾 Salva nuovo nome", type="primary"):
                    if new_name and new_name.strip() and new_name.strip() != old_name:
                        count = db.rename_sede(tid, old_name, new_name.strip())
                        _clear_data_caches()
                        st.session_state.sede_rinomina = None
                        st.success(f"✅ Sede rinominata: '{old_name}' → '{new_name.strip()}' ({count} bottiglie aggiornate)")
                        st.rerun()
                    else:
                        st.warning("Inserisci un nome diverso.")
            if st.button("Annulla"):
                st.session_state.sede_rinomina = None
                st.rerun()
    else:
        st.info("Nessuna sede configurata. Aggiungi la prima!")

    with st.form("form_nuova_sede"):
        st.markdown("**➕ Aggiungi nuova sede**")
        nuova_sede = st.text_input("Nome nuova sede", placeholder="es. Cantina, Frigo, Soggiorno...")
        if st.form_submit_button("Aggiungi sede"):
            if nuova_sede and nuova_sede.strip():
                nuova_sede = nuova_sede.strip()
                if nuova_sede in sedi_set:
                    st.warning(f"La sede '{nuova_sede}' esiste già.")
                else:
                    db.add_sede(tid, nuova_sede)
                    _clear_data_caches()
                    st.success(f"✅ Sede '{nuova_sede}' creata!")
                    st.rerun()
            else:
                st.warning("Inserisci un nome per la sede.")

    st.markdown("---")

    # ── IMPORT / EXPORT EXCEL & CSV ───────────────────────────────────
    st.markdown(f"<h3 style='color:{ACCENT};'>📥 Import / Export Excel & CSV</h3>", unsafe_allow_html=True)
    ic1, ic2 = st.columns(2)
    with ic1:
        st.download_button(
            "📄 Scarica Template Excel (.xlsx)",
            data=excel_io.export_template_excel(),
            file_name="template_import_cantinapro.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    with ic2:
        st.download_button(
            "📊 Esporta Tutta la Cantina (.xlsx)",
            data=excel_io.export_cantina_excel(vini, mignon, db.get_movimenti(tid, limit=1000), include_costi=True),
            file_name=f"backup_{tenant.get('nome','cantina').lower().replace(' ','_')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

    up_excel = st.file_uploader("Carica un file Excel (.xlsx) o CSV (.csv) per importare bottiglie in blocco", type=["xlsx", "csv"], key="import_excel_file")
    if up_excel:
        parsed_rows, err_imp = excel_io.parse_import_file(up_excel)
        if err_imp:
            st.error(err_imp)
        else:
            st.success(f"✅ Trovate **{len(parsed_rows)} etichette** pronte per l'importazione.")
            st.dataframe(parsed_rows[:10], use_container_width=True)
            if len(parsed_rows) > 10:
                st.caption(f"Mostrate le prime 10 di {len(parsed_rows)} righe.")
            if st.button(f"🚀 Importa {len(parsed_rows)} etichette ora", type="primary"):
                lim = stripe_billing.get_plan_limits(tenant.get("piano", "base"))
                attuali = db.count_etichette_attive(tid)
                spazio = max(0, lim["max_etichette"] - attuali)
                da_importare = parsed_rows[:spazio]
                for item in da_importare:
                    if item.get("luogo"):
                        db.add_sede(tid, item["luogo"])
                    ins = db.insert_vino(tid, item)
                    if to_int(item.get("qta", 0)) > 0:
                        db.log_movimento(
                            tid, ins.get("id"), item["nome"], "import",
                            to_int(item["qta"]), to_int(item["qta"]),
                            to_float(item.get("prezzo", 0)), "Importazione Excel/CSV",
                            _current_actor_email(),
                        )
                _clear_data_caches()
                if len(da_importare) < len(parsed_rows):
                    st.warning(f"Importate {len(da_importare)} di {len(parsed_rows)} etichette (raggiunto limite del piano {lim['label']}).")
                else:
                    st.success(f"🎉 Importate {len(da_importare)} etichette con successo!")
                st.rerun()

    st.markdown("---")

    # ── GESTIONE TEAM / STAFF (Multi-Utente) ──────────────────────────
    st.markdown(f"<h3 style='color:{ACCENT};'>👥 Team & Collaboratori</h3>", unsafe_allow_html=True)
    st.caption("Aggiungi sommelier o collaboratori: potranno cercare, stappare e aggiornare le giacenze senza vedere i prezzi di acquisto o modificare le impostazioni.")

    staff_list = db.get_staff(tid)
    lim_staff = stripe_billing.get_plan_limits(tenant.get("piano", "base"))["max_staff"]
    st.caption(f"Utenti staff attivi: **{len(staff_list)} / {lim_staff}**")

    for stf in staff_list:
        c1, c2, c3 = st.columns([3, 1, 1])
        ruolo_badge = "👑 Titolare" if stf["ruolo_interno"] == "titolare" else "🍷 Sommelier"
        stato_dot = "🟢" if stf["attivo"] else "🔴"
        c1.markdown(f"{stato_dot} **{stf['nome']}** — `{stf['email']}` · *{ruolo_badge}*")
        if c2.button("Disattiva" if stf["attivo"] else "Attiva", key=f"tog_stf_{stf['id']}", use_container_width=True):
            db.toggle_staff(stf["id"], tid, not stf["attivo"])
            st.rerun()
        if c3.button("🗑️ Rimuovi", key=f"del_stf_{stf['id']}", use_container_width=True):
            db.delete_staff(stf["id"], tid)
            st.rerun()

    if len(staff_list) < lim_staff:
        with st.form("form_nuovo_staff"):
            st.markdown("**➕ Aggiungi collaboratore**")
            sc1, sc2 = st.columns(2)
            s_nome = sc1.text_input("Nome *")
            s_email = sc2.text_input("Email *")
            sc3, sc4 = st.columns(2)
            s_pwd = sc3.text_input("Password iniziale *", type="password", placeholder="Min. 8 caratteri")
            s_ruolo = sc4.selectbox("Ruolo", ["sommelier", "titolare"], format_func=lambda r: "🍷 Sommelier / Staff" if r == "sommelier" else "👑 Co-Titolare")
            if st.form_submit_button("➕ Crea utente staff", type="primary"):
                if not s_nome.strip() or not re.match(r'^[^@]+@[^@]+\.[^@]+$', s_email.strip()) or len(s_pwd) < 8:
                    st.error("Compila nome, email valida e password di almeno 8 caratteri.")
                else:
                    created = db.create_staff(tid, s_nome, s_email, s_pwd, s_ruolo)
                    if created:
                        st.success(f"✅ Collaboratore '{s_nome}' creato! Può accedere dalla pagina di login.")
                        st.rerun()
                    else:
                        st.error("⚠️ Email già registrata nel sistema.")
    else:
        st.info(f"Hai raggiunto il limite di {lim_staff} collaboratori per il piano attuale. Aggiorna il piano nella sezione **💳 Abbonamento**.")

# ─────────────────────────────────────────────────────────────────────────────
# CARICAMENTO RAPIDO A RAFFICA DA CELLULARE (BATCH + AI VISION)
# ─────────────────────────────────────────────────────────────────────────────

def _salva_bottiglia_da_batch(tid: str, tipo: str, item: dict, img_bytes: bytes, sede_def: str, colloc_def: str, prezzo_def: float, qta_def: int) -> tuple[bool, str]:
    """Salva una singola bottiglia dal flusso batch su DB e storage foto."""
    folder = f"t_{tid}" if tipo == "vini" else f"t_{tid}_mignon"
    foto_url = salva_img_cloud(BytesIO(img_bytes), folder) if img_bytes else ""
    nome = (item.get("nome") or "").strip()
    if not nome:
        base_fn = os.path.splitext(item.get("_filename", "Bottiglia"))[0]
        nome = f"⚠️ Da completare ({base_fn[:24]})"
    final_luogo = (item.get("luogo") or sede_def or "Casa Principale").strip()
    db.add_sede(tid, final_luogo)
    qta_val = max(0, to_int(item.get("qta", qta_def)))
    raw_pr = item.get("prezzo")
    if raw_pr is None or to_float(raw_pr) <= 0:
        raw_pr = prezzo_def if to_float(prezzo_def) > 0 else item.get("prezzo_indicativo", 0.0)
    prezzo_val = max(0.0, to_float(raw_pr))
    payload = {
        "nome": nome,
        "azienda": (item.get("azienda") or "").strip(),
        "annata": (item.get("annata") or "").strip(),
        "vitigno": (item.get("vitigno") or "").strip(),
        "gradi": (item.get("gradi") or "").strip(),
        "prezzo": prezzo_val,
        "prezzo_vendita": 0.0,
        "qta": qta_val,
        "soglia_minima": 0,
        "formato": calcola_formato(str(item.get("formato") or "0.75")),
        "provenienza": (item.get("provenienza") or "").strip(),
        "luogo": final_luogo,
        "collocazione": (item.get("collocazione") if item.get("collocazione") is not None else colloc_def).strip(),
        "note": (item.get("note") or "").strip(),
        "storia": (item.get("storia") or "").strip(),
        "canzone": (item.get("canzone") or "").strip(),
        "youtube_url": ai_scanner.build_youtube_url((item.get("canzone") or "").strip(), (item.get("youtube_url") or "").strip()),
        "foto_url": foto_url,
        "foto_retro_url": "",
        "tipo_cat": (item.get("tipo_cat") or ("Mignon" if tipo == "mignon" else "⚠️ DA CATALOGARE")).strip(),
        "giudizio": "",
        "cat_origine": "",
        "beva_da": item.get("beva_da") if (item.get("beva_da") and int(item.get("beva_da") or 0) >= 1900) else None,
        "beva_a": item.get("beva_a") if (item.get("beva_a") and int(item.get("beva_a") or 0) >= 1900) else None,
        "temperatura_servizio": (item.get("temperatura_servizio") or "").strip(),
        "abbinamenti": (item.get("abbinamenti") or "").strip(),
    }
    if tipo == "vini":
        payload.update({
            "tipo_vino": item.get("tipo_vino") if item.get("tipo_vino") in TIPI_VINO else "Fermo",
            "zucchero": item.get("zucchero") if item.get("zucchero") in SCALA_ZUCCHERI else "N.S.",
        })
        res = db.insert_vino(tid, payload)
    else:
        res = db.insert_mignon(tid, payload)
    if qta_val > 0:
        db.log_movimento(
            tid, res.get("id"), nome, "nuovo", qta_val, qta_val,
            prezzo_val, f"Caricamento rapido AI ({final_luogo})", _current_actor_email()
        )
    return True, nome


def page_caricamento_rapido(tenant):
    from concurrent.futures import ThreadPoolExecutor, as_completed

    tid = tenant["id"]
    st.markdown(f"<h2 style='color:{ACCENT};margin-bottom:4px;'>📸 Scatta & Carica a Raffica</h2>", unsafe_allow_html=True)
    st.caption("Seleziona più foto dalla galleria del cellulare (o scattale sul momento): l'IA legge tutte le etichette in parallelo, raddrizza le foto e compila le schede.")

    plan_limits = stripe_billing.get_plan_limits(tenant.get("piano", "base"))
    is_super = st.session_state.get("ruolo") == "superadmin"
    can_ai = bool(plan_limits.get("ai_scan", False) or is_super)
    ai_ready = ai_scanner.ai_disponibile()

    if can_ai and not ai_ready:
        st.warning("⚠️ Servizio AI Vision non ancora configurato sul server (`GEMINI_API_KEY` mancante). Puoi comunque caricare le foto come bozze da completare.")
    elif not can_ai:
        st.info("✨ Il riconoscimento automatico AI è incluso dal piano **Pro**. Con il piano attuale puoi comunque caricare tutte le foto a raffica come bozze da completare.")

    # Impostazioni rapide del lotto (valori predefiniti per tutte le foto selezionate)
    sedi_db = db.get_sedi(tid)
    luoghi_full = sorted(set(["Casa Principale", "Casa al Mare", "Casa in Montagna", "Ufficio"] + sedi_db))
    default_tipo = st.session_state.get("batch_default_tipo", "vini")

    with st.expander("⚙️ Impostazioni del lotto (Sede, Scaffale, Quantità)", expanded=False):
        lc1, lc2 = st.columns(2)
        tipo_dest = lc1.selectbox(
            "Destinazione",
            ["vini", "mignon"],
            index=0 if default_tipo == "vini" else 1,
            format_func=lambda x: "🍷 Cantina Vini" if x == "vini" else "🥃 Mignon",
            key="batch_tipo_dest",
        )
        sede_def = lc2.selectbox("📍 Sede predefinita", luoghi_full, key="batch_sede_def")
        lc3, lc4, lc5 = st.columns([2, 1, 1])
        colloc_def = lc3.text_input("📦 Posizione / Scaffale (opz.)", "", placeholder="Es. Scaffale B", key="batch_colloc_def")
        qta_def = lc4.number_input("📦 Qta default", min_value=0, value=1, step=1, key="batch_qta_def")
        prezzo_def = lc5.number_input("💶 Prezzo €", min_value=0.0, value=0.0, step=1.0, key="batch_prezzo_def") if _is_titolare() else 0.0

    # Scelta tra Galleria/Multi-foto e Fotocamera diretta (con accumulo scatti in lotto)
    batch_src = st.radio(
        "Modalità acquisizione foto",
        ["📁 Galleria / Multi-foto (raffica)", "📷 Scatta ora con Fotocamera"],
        horizontal=True,
        key="batch_src_mode",
    )

    if "batch_cam_photos" not in st.session_state:
        st.session_state["batch_cam_photos"] = []
    if "batch_cam_ver" not in st.session_state:
        st.session_state["batch_cam_ver"] = 0

    payloads_ready = []
    if batch_src == "📷 Scatta ora con Fotocamera":
        cam_shot = st.camera_input(
            "📸 Inquadra l'etichetta della bottiglia e scatta",
            key=f"batch_cam_input_{st.session_state['batch_cam_ver']}",
        )
        cc1, cc2 = st.columns(2)
        if cam_shot is not None:
            if cc1.button("➕ Aggiungi scatto al lotto (scatta un'altra bottiglia)", use_container_width=True, key="batch_cam_add"):
                st.session_state["batch_cam_photos"].append(
                    (f"scatto_{len(st.session_state['batch_cam_photos']) + 1}.jpg", cam_shot.getvalue())
                )
                st.session_state["batch_cam_ver"] += 1
                st.rerun()
        if st.session_state["batch_cam_photos"]:
            if cc2.button(f"🗑️ Svuota coda scatti ({len(st.session_state['batch_cam_photos'])})", use_container_width=True, key="batch_cam_clear"):
                st.session_state["batch_cam_photos"] = []
                st.rerun()

        payloads_ready = list(st.session_state["batch_cam_photos"])
        if cam_shot is not None:
            payloads_ready.append((f"scatto_{len(payloads_ready) + 1}.jpg", cam_shot.getvalue()))
    else:
        # Chiave dinamica per resettare facilmente il file_uploader dopo il salvataggio
        up_ver = st.session_state.get("batch_up_ver", 0)
        files = st.file_uploader(
            "📸 Tocca qui per scegliere o scattare le foto delle bottiglie (anche 10-30 alla volta)",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key=f"batch_uploader_{up_ver}",
        )
        if files:
            payloads_ready = [(f.name, f.getvalue()) for f in files]

    if payloads_ready:
        n_files = len(payloads_ready)
        st.markdown(f"**{n_files} {'foto pronta' if n_files == 1 else 'foto pronte'}** per l'elaborazione.")

        # Verifica spazio residuo nel piano
        if tipo_dest == "vini":
            n_att = db.count_etichette_attive(tid)
            spazio = max(0, plan_limits["max_etichette"] - n_att)
            if spazio == 0:
                st.warning(f"⚠️ Hai raggiunto il limite di **{plan_limits['max_etichette']} etichette** del piano {plan_limits['label']}.")
                return
            if n_files > spazio:
                st.warning(f"⚠️ Puoi aggiungere ancora **{spazio}** etichette col piano attuale: verranno elaborate solo le prime {spazio} foto.")
                payloads_ready = payloads_ready[:spazio]
                n_files = len(payloads_ready)

        use_ai = can_ai and ai_ready

        bc1, bc2 = st.columns(2)
        btn_review = bc1.button(
            f"✨ {'Analizza con IA e rivedi' if use_ai else 'Prepara schede'} ({n_files})",
            type="primary",
            use_container_width=True,
            key="batch_btn_review",
        )
        btn_direct = bc2.button(
            f"🚀 {'Analizza e Salva subito' if use_ai else 'Salva tutte come bozze'} ({n_files})",
            type="secondary",
            use_container_width=True,
            key="batch_btn_direct",
        )

        if btn_review or btn_direct:
            payloads = payloads_ready
            # Svuota coda fotocamera dopo avvio elaborazione
            st.session_state["batch_cam_photos"] = []
            st.session_state["batch_cam_ver"] = st.session_state.get("batch_cam_ver", 0) + 1
            prog = st.progress(0, text="⏳ Avvio elaborazione foto...")
            results = [None] * len(payloads)

            if use_ai:
                done_count = 0
                max_workers = min(4, len(payloads))
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    fut_map = {
                        pool.submit(ai_scanner.analizza_etichetta_safe, fname, fbytes): idx
                        for idx, (fname, fbytes) in enumerate(payloads)
                    }
                    for fut in as_completed(fut_map):
                        idx = fut_map[fut]
                        results[idx] = fut.result()
                        done_count += 1
                        prog.progress(
                            done_count / len(payloads),
                            text=f"✨ IA Vision: analizzate {done_count} di {len(payloads)} etichette...",
                        )
            else:
                for idx, (fname, fbytes) in enumerate(payloads):
                    results[idx] = {
                        "filename": fname,
                        "ok": False,
                        "dati": {
                            "nome": "", "azienda": "", "annata": "", "vitigno": "", "gradi": "",
                            "formato": "0.75", "tipo_cat": "⚠️ DA CATALOGARE", "tipo_vino": "Fermo",
                            "zucchero": "N.S.", "provenienza": "", "temperatura_servizio": "",
                            "abbinamenti": "", "beva_da": None, "beva_a": None, "note": "",
                        },
                        "errore": None,
                        "image_bytes": fbytes,
                    }
                    prog.progress((idx + 1) / len(payloads), text=f"📸 Preparazione {idx + 1} di {len(payloads)}...")

            prog.empty()

            if btn_direct:
                salvati = []
                prog_save = st.progress(0, text="💾 Salvataggio bottiglie in cantina...")
                for i, r in enumerate(results):
                    item = dict(r["dati"])
                    item["_filename"] = r["filename"]
                    ok_s, nome_s = _salva_bottiglia_da_batch(
                        tid, tipo_dest, item, r["image_bytes"],
                        sede_def, colloc_def, prezzo_def, qta_def
                    )
                    if ok_s:
                        salvati.append(nome_s)
                    prog_save.progress((i + 1) / len(results), text=f"💾 Salvate {i + 1} di {len(results)} bottiglie...")
                prog_save.empty()
                _clear_data_caches()
                st.session_state.pop("batch_review_items", None)
                st.session_state["batch_up_ver"] = up_ver + 1
                st.session_state["batch_last_saved"] = salvati
                st.session_state["batch_last_tipo"] = tipo_dest
                st.rerun()
            else:
                st.session_state["batch_review_items"] = results
                st.session_state["batch_review_meta"] = {
                    "tipo": tipo_dest,
                    "sede": sede_def,
                    "colloc": colloc_def,
                    "qta": qta_def,
                    "prezzo": prezzo_def,
                }
                st.rerun()

    # Banner conferma dopo salvataggio completato
    if st.session_state.get("batch_last_saved"):
        saved_names = st.session_state.pop("batch_last_saved")
        saved_tipo = st.session_state.pop("batch_last_tipo", "vini")
        st.success(f"✅ **{len(saved_names)} bottiglie inserite in cantina!**")
        with st.expander("📋 Elenco bottiglie aggiunte", expanded=True):
            for nm in saved_names:
                st.markdown(f"- 🍷 {nm}")
        if st.button("🍷 Vai subito a I Miei Vini", type="primary", use_container_width=True, key="batch_go_vini"):
            st.session_state.page = saved_tipo
            st.rerun()

    # Schermata di revisione rapida pre-salvataggio
    review_items = st.session_state.get("batch_review_items")
    if review_items:
        meta = st.session_state.get("batch_review_meta") or {
            "tipo": "vini", "sede": "Casa Principale", "colloc": "", "qta": 1, "prezzo": 0.0
        }
        st.markdown("---")
        n_ok = sum(1 for r in review_items if r.get("ok"))
        st.markdown(
            f"<h3 style='color:{ACCENT};margin-bottom:4px;'>✅ Controllo rapido ({len(review_items)} bottiglie · {n_ok} lette da IA)</h3>",
            unsafe_allow_html=True,
        )
        st.caption("Verifica o ritocca al volo i campi principali e premi **Salva tutte in Cantina** in fondo.")

        tutti_vini = db.get_vini(tid) if meta["tipo"] == "vini" else db.get_mignon(tid)
        cats_in_db = sorted(set(x.get("tipo_cat", "") for x in tutti_vini if x.get("tipo_cat")))
        cats_full = list(dict.fromkeys(CATEGORIE_BASE + [c for c in cats_in_db if c not in CATEGORIE_BASE]))

        with st.form("form_batch_review"):
            edited_rows = []
            for idx, r in enumerate(review_items):
                d = r["dati"]
                st.markdown(
                    f"<div style='background:#1B1B1B;border:1px solid #2F2F2F;border-radius:10px;padding:10px 12px;margin-bottom:8px;'>"
                    f"<span style='color:{ACCENT};font-weight:700;'>#{idx+1}</span> · "
                    f"<span style='color:{TEXT_MUTED};font-size:0.85em;'>{_html.escape(r['filename'])}</span>"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                c_img, c_fields = st.columns([1, 3])
                with c_img:
                    try:
                        from PIL import ImageOps
                        thumb = ImageOps.exif_transpose(Image.open(BytesIO(r["image_bytes"])))
                        st.image(thumb, use_container_width=True)
                    except Exception:
                        st.caption("Anteprima non disponibile")
                    includi = st.checkbox("Includi", value=True, key=f"br_inc_{idx}")
                    if r.get("errore"):
                        st.caption(f"⚠️ {r['errore'][:80]}")

                with c_fields:
                    r1a, r1b = st.columns(2)
                    b_nome = r1a.text_input("🍷 Nome", value=d.get("nome", ""), key=f"br_nome_{idx}")
                    b_az = r1b.text_input("🏭 Cantina", value=d.get("azienda", ""), key=f"br_az_{idx}")
                    r2a, r2b, r2c = st.columns([1, 1, 2])
                    b_ann = r2a.text_input("📅 Annata", value=d.get("annata", ""), key=f"br_ann_{idx}")
                    b_qta = r2b.number_input("📦 Qta", min_value=0, value=int(meta["qta"]), step=1, key=f"br_qta_{idx}")
                    if meta["tipo"] == "vini":
                        cat_idx = cats_full.index(d.get("tipo_cat")) if d.get("tipo_cat") in cats_full else 0
                        b_cat = r2c.selectbox("Categoria", cats_full, index=cat_idx, key=f"br_cat_{idx}")
                    else:
                        b_cat = "Mignon"
                    r3a, r3b = st.columns(2)
                    p_init = float(meta["prezzo"]) if float(meta["prezzo"]) > 0 else float(d.get("prezzo_indicativo") or 0.0)
                    pr_lbl = "💶 Prezzo €  ✨ [IA]" if (float(meta["prezzo"]) <= 0 and float(d.get("prezzo_indicativo") or 0.0) > 0) else "💶 Prezzo €"
                    b_prezzo = r3a.number_input(pr_lbl, min_value=0.0, value=p_init, step=0.5, key=f"br_pr_{idx}") if _is_titolare() else 0.0
                    b_colloc = r3b.text_input("📦 Posizione", value=meta["colloc"], key=f"br_col_{idx}")

                edited_rows.append((includi, idx, {
                    **d,
                    "_filename": r["filename"],
                    "nome": b_nome,
                    "azienda": b_az,
                    "annata": b_ann,
                    "qta": b_qta,
                    "tipo_cat": b_cat,
                    "prezzo": b_prezzo,
                    "collocazione": b_colloc,
                    "luogo": meta["sede"],
                }))

            sc1, sc2 = st.columns([2, 1])
            salva_tutto = sc1.form_submit_button("💾 Salva tutte le bottiglie selezionate", type="primary", use_container_width=True)
            annulla_lotto = sc2.form_submit_button("✖ Scarta lotto", use_container_width=True)

            if annulla_lotto:
                st.session_state.pop("batch_review_items", None)
                st.session_state["batch_up_ver"] = up_ver + 1
                st.rerun()

            if salva_tutto:
                selezionate = [(idx, row) for inc, idx, row in edited_rows if inc]
                if not selezionate:
                    st.warning("Nessuna bottiglia selezionata.")
                else:
                    salvati = []
                    for idx, row in selezionate:
                        ok_s, nome_s = _salva_bottiglia_da_batch(
                            tid, meta["tipo"], row, review_items[idx]["image_bytes"],
                            meta["sede"], meta["colloc"], meta["prezzo"], meta["qta"]
                        )
                        if ok_s:
                            salvati.append(nome_s)
                    _clear_data_caches()
                    st.session_state.pop("batch_review_items", None)
                    st.session_state["batch_up_ver"] = up_ver + 1
                    st.session_state["batch_last_saved"] = salvati
                    st.session_state["batch_last_tipo"] = meta["tipo"]
                    st.rerun()


# ─────────────────────────────────────────────────────────────────────────────
# CHAT SOMMELIER IA — ANALISI E SUGGERIMENTI SULLA CANTINA
# ─────────────────────────────────────────────────────────────────────────────

def page_sommelier_ai(tenant):
    tid = tenant["id"]
    st.markdown(f"<h2 style='color:{ACCENT};margin-bottom:4px;'>💬 Sommelier IA della tua Cantina</h2>", unsafe_allow_html=True)
    st.caption("Chiedi consigli sui vini presenti in cantina: quali bere prima che scadano, analisi dell'inventario, abbinamenti per una cena o selezioni per occasioni speciali.")

    plan_limits = stripe_billing.get_plan_limits(tenant.get("piano", "base"))
    is_super = st.session_state.get("ruolo") == "superadmin"
    can_ai = bool(plan_limits.get("ai_scan", False) or is_super)
    if not can_ai:
        st.warning("✨ Il **Sommelier IA** è disponibile dal piano **Pro** (sezione **💳 Abbonamento**).")
        return
    if not ai_scanner.ai_disponibile():
        st.warning("⚠️ Servizio AI non configurato sul server (`GEMINI_API_KEY` mancante).")
        return

    vini = db.get_vini(tid)
    attivi = [
        v for v in vini
        if to_int(v.get("qta", 0)) > 0
        and v.get("tipo_cat") != "Provati"
        and not str(v.get("nome") or "").startswith("[Sede:")
    ]
    tot_bott = sum(to_int(v.get("qta", 0)) for v in attivi)
    anno_oggi = datetime.date.today().year
    in_scad = sum(
        1 for v in attivi
        if v.get("beva_a") and 1900 <= to_int(v.get("beva_a")) <= anno_oggi + 1
    )

    k1, k2, k3 = st.columns(3)
    k1.metric("🍷 Etichette disponibili", len(attivi))
    k2.metric("📦 Bottiglie in cantina", tot_bott)
    k3.metric("⏳ Da bere presto", in_scad)

    if not attivi:
        st.info("La tua cantina non ha ancora bottiglie disponibili (qta > 0). Aggiungi qualche vino per iniziare la chat con il Sommelier IA!")
        return

    # ── LISTE PRONTE: DA STAPPARE PRESTO & LISTA SPESA (PDF + WHATSAPP) ──────
    da_stappare = sorted(
        [v for v in attivi if v.get("beva_a") and 1900 <= to_int(v.get("beva_a")) <= anno_oggi + 1],
        key=lambda x: to_int(x.get("beva_a") or 9999),
    )
    da_riordinare = [
        v for v in attivi
        if (to_int(v.get("soglia_minima", 0)) > 0 and to_int(v.get("qta", 0)) <= to_int(v.get("soglia_minima", 0)))
        or to_int(v.get("qta", 0)) == 1
    ]

    def _genera_pdf_lista_rapida(titolo_doc: str, items: list[dict], tipo_lista: str) -> bytes:
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=14)
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 15)
        pdf.set_text_color(123, 30, 60)
        pdf.cell(0, 9, pp(f"{titolo_doc} - {tenant.get('nome', 'Cantina')}"), new_x="LMARGIN", new_y="NEXT", align="C")
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(110, 110, 110)
        pdf.cell(0, 6, pp(f"Generato il {datetime.date.today().strftime('%d/%m/%Y')}  |  {len(items)} bottiglie"), new_x="LMARGIN", new_y="NEXT", align="C")
        pdf.ln(4)
        pdf.set_text_color(30, 30, 30)
        for idx_i, v_i in enumerate(items, 1):
            vid_i = str(v_i.get("id", ""))[:8]
            id_pref = f"[#{vid_i}] " if vid_i else ""
            nome_i = pp(v_i.get("nome", ""))
            az_i = pp(v_i.get("azienda", ""))
            ann_i = pp(v_i.get("annata", ""))
            sede_i = pp(v_i.get("luogo", ""))
            q_i = to_int(v_i.get("qta", 0))
            extra = (
                f"Beva fino al {v_i.get('beva_a')} | Qta: {q_i} | Sede: {sede_i}"
                if tipo_lista == "stappare"
                else f"Rimaste: {q_i} bott. | Sede: {sede_i}" + (f" | € {to_float(v_i.get('prezzo',0)):,.2f}" if (_is_titolare() and to_float(v_i.get("prezzo",0)) > 0) else "")
            )
            pdf.set_font("Helvetica", "B", 10)
            pdf.cell(0, 6, pp(f"{idx_i}. {id_pref}{nome_i} ({az_i} {ann_i})"), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 8.5)
            pdf.set_text_color(90, 90, 90)
            pdf.cell(0, 5, pp(f"    {extra}"), new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_color(30, 30, 30)
            pdf.ln(1)
        return bytes(pdf.output())

    def _wa_url_lista(titolo_wa: str, items: list[dict], tipo_lista: str) -> str:
        righe = [f"*{titolo_wa} — {tenant.get('nome', 'Cantina')}* ({datetime.date.today().strftime('%d/%m/%Y')})", ""]
        for v_i in items[:25]:
            vid_i = str(v_i.get("id", ""))[:8]
            id_pref = f"[#{vid_i}] " if vid_i else ""
            det = f"beva ≤ {v_i.get('beva_a')}" if tipo_lista == "stappare" else f"rimaste: {to_int(v_i.get('qta',0))}"
            righe.append(f"• {id_pref}{v_i.get('nome','')} ({v_i.get('azienda','')} {v_i.get('annata','')}) — {det}")
        if len(items) > 25:
            righe.append(f"...e altre {len(items) - 25} etichette")
        return "https://wa.me/?text=" + urllib.parse.quote("\n".join(righe))

    with st.expander(f"📋 Liste Pronte da Esportare (⏳ Da stappare: {len(da_stappare)} · 🛒 Spesa/Ultime bottiglie: {len(da_riordinare)})", expanded=False):
        lt1, lt2 = st.columns(2)
        with lt1:
            st.markdown(f"**⏳ Da stappare presto ({len(da_stappare)})**")
            if da_stappare:
                for idx_s, v_s in enumerate(da_stappare[:6]):
                    vid_s = str(v_s.get("id", ""))[:8]
                    cs_id, cs_txt = st.columns([1.3, 4.5])
                    with cs_id:
                        if vid_s and st.button(f"🏷️ #{vid_s}", key=f"som_stappa_id_{vid_s}_{idx_s}", use_container_width=True, help="Apri Scheda Tecnica"):
                            dialog_scheda(v_s)
                    with cs_txt:
                        st.caption(f"**{v_s.get('nome','')}** ({v_s.get('annata','')}) — entro {v_s.get('beva_a')} · {to_int(v_s.get('qta',0))} bott.")
                if len(da_stappare) > 6:
                    st.caption(f"...e altre {len(da_stappare) - 6} etichette")
                st.download_button(
                    "📄 Scarica PDF Da Stappare",
                    data=_genera_pdf_lista_rapida("Vini da Stappare Presto", da_stappare, "stappare"),
                    file_name=f"da_stappare_{datetime.date.today().isoformat()}.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                    key="dl_pdf_stappare",
                )
                st.markdown(
                    f'<a href="{_wa_url_lista("⏳ Vini da Stappare Presto", da_stappare, "stappare")}" target="_blank" '
                    f'style="display:block;text-align:center;background:#25D36622;color:#25D366;border:1px solid #25D36655;'
                    f'padding:6px 10px;border-radius:8px;text-decoration:none;font-size:0.84em;font-weight:600;margin-top:4px;">📲 Invia lista su WhatsApp</a>',
                    unsafe_allow_html=True,
                )
            else:
                st.caption("Nessun vino con finestra di beva in scadenza.")
        with lt2:
            st.markdown(f"**🛒 Lista Spesa / Ultime bottiglie ({len(da_riordinare)})**")
            if da_riordinare:
                for v_r in da_riordinare[:6]:
                    st.caption(f"• **{v_r.get('nome','')}** ({v_r.get('azienda','')}) — rimaste: {to_int(v_r.get('qta',0))} bott.")
                if len(da_riordinare) > 6:
                    st.caption(f"...e altre {len(da_riordinare) - 6} etichette")
                st.download_button(
                    "📄 Scarica PDF Lista Spesa",
                    data=_genera_pdf_lista_rapida("Lista Spesa Enoteca", da_riordinare, "spesa"),
                    file_name=f"lista_spesa_{datetime.date.today().isoformat()}.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                    key="dl_pdf_spesa",
                )
                st.markdown(
                    f'<a href="{_wa_url_lista("🛒 Lista Spesa Enoteca", da_riordinare, "spesa")}" target="_blank" '
                    f'style="display:block;text-align:center;background:#25D36622;color:#25D366;border:1px solid #25D36655;'
                    f'padding:6px 10px;border-radius:8px;text-decoration:none;font-size:0.84em;font-weight:600;margin-top:4px;">📲 Invia lista su WhatsApp</a>',
                    unsafe_allow_html=True,
                )
            else:
                st.caption("Nessuna bottiglia sotto scorta o ultima rimasta.")

    chat_key = f"sommelier_chat_{tid}"
    if chat_key not in st.session_state:
        st.session_state[chat_key] = []

    # Suggerimenti rapidi 1-tap
    st.markdown(f"<div style='font-size:0.84em;color:{TEXT_MUTED};margin:6px 0;'>💡 Domande rapide (1 tap):</div>", unsafe_allow_html=True)
    p1, p2, p3, p4 = st.columns(4)
    prompt_rapido = None
    if p1.button("⏳ Quali bere subito?", key="som_q1", use_container_width=True):
        prompt_rapido = "Analizza i vini presenti nella mia cantina e dimmi quali dovrei bere al più presto (perché vicini o oltre la fine della finestra di beva, oppure per annata/tipologia), in ordine di priorità."
    if p2.button("📊 Analizza la cantina", key="som_q2", use_container_width=True):
        prompt_rapido = "Fai un'analisi completa della mia cantina: equilibrio tra tipologie/categorie, punti di forza, eventuali squilibri e 3-4 suggerimenti mirati su cosa potrei comprare per completarla."
    if p3.button("🍽️ Menu & abbinamenti", key="som_q3", use_container_width=True):
        prompt_rapido = "Scegliendo solo tra i vini presenti nella mia cantina, proponi 3 abbinamenti top (uno per pesce, uno per carne rossa, uno per aperitivo/formaggi) spiegando perché e a che temperatura servirli."
    if p4.button("💎 Migliori bottiglie", key="som_q4", use_container_width=True):
        prompt_rapido = "Quali sono le bottiglie più pregiate o da grande occasione presenti nella mia cantina e qual è il momento ideale per aprirle?"

    # Intestazione conversazione + pulsante reset
    h1, h2 = st.columns([4, 1])
    h1.markdown("---")
    if st.session_state[chat_key]:
        if h2.button("🗑️ Nuova chat", key="som_reset", use_container_width=True):
            st.session_state[chat_key] = []
            st.rerun()

    # Render storico messaggi
    for msg in st.session_state[chat_key]:
        with st.chat_message("user" if msg["role"] == "user" else "assistant", avatar="🧑" if msg["role"] == "user" else "🍷"):
            st.markdown(msg["content"])

    user_input = st.chat_input("Scrivi al Sommelier IA (es. Cosa abbino a un risotto ai funghi? Quali bianchi stanno invecchiando troppo?)")
    domanda = prompt_rapido or user_input

    if domanda:
        history_prev = list(st.session_state[chat_key])
        st.session_state[chat_key].append({"role": "user", "content": domanda})
        with st.chat_message("user", avatar="🧑"):
            st.markdown(domanda)

        with st.chat_message("assistant", avatar="🍷"):
            with st.spinner("🍷 Il Sommelier IA sta analizzando la tua cantina..."):
                risposta, err = ai_scanner.chat_sommelier_cantina(
                    domanda=domanda,
                    vini=attivi,
                    history=history_prev,
                    nome_cantina=tenant.get("nome", "La Mia Cantina"),
                    anno_corrente=anno_oggi,
                    mostra_prezzi=_is_titolare(),
                )
            if risposta:
                st.markdown(risposta)
                st.session_state[chat_key].append({"role": "assistant", "content": risposta})
            else:
                st.error(err or "Errore durante l'analisi della cantina.")
        if prompt_rapido:
            st.rerun()


# ─────────────────────────────────────────────────────────────────────────────
# ROUTER PRINCIPALE
# ─────────────────────────────────────────────────────────────────────────────

if not st.session_state.logged_in:
    show_login()
    st.stop()

user  = st.session_state.user
ruolo = st.session_state.ruolo

# Superadmin che sta visualizzando la cantina di un cliente
if ruolo == "superadmin" and st.session_state.tenant_view:
    tenant = st.session_state.tenant_view
    sidebar_admin(tenant)
    page = st.session_state.page
    if page == "dashboard":     page_admin_dashboard(tenant)
    elif page == "novita":      page_novita()
    elif page == "carica_rapido": page_caricamento_rapido(tenant)
    elif page == "sommelier_ai":  page_sommelier_ai(tenant)
    elif page == "vini":        grid_vini(tenant, "vini")
    elif page == "mignon":      grid_vini(tenant, "mignon")
    elif page == "movimenti":   analytics.render_page_movimenti(tenant, db, mostra_costi=True, accent=ACCENT)
    elif page == "portale":     page_admin_portale(tenant)
    elif page == "statistiche": page_admin_statistiche(tenant)
    elif page == "abbonamento": stripe_billing.render_page_abbonamento(tenant, db, APP_BASE_URL, ACCENT, PRIMARY)
    elif page == "impostazioni":page_admin_settings(tenant)
    else:                       page_admin_dashboard(tenant)

elif ruolo == "superadmin":
    sidebar_superadmin()
    page = st.session_state.page
    if page == "dashboard":    page_superadmin_dashboard()
    elif page == "novita":     page_novita()
    elif page == "clienti":    page_superadmin_clienti()
    elif page == "cantina_view":
        st.session_state.tenant_view = user
        st.session_state.page = "dashboard"
        st.rerun()
    elif page == "impostazioni": page_superadmin_settings()
    else: page_superadmin_dashboard()

else:
    # Admin normale / Staff — verifica trial
    _banner_trial(user)
    sidebar_admin(user)
    page = st.session_state.page
    if page == "dashboard":     page_admin_dashboard(user)
    elif page == "novita":      page_novita()
    elif page == "carica_rapido": page_caricamento_rapido(user)
    elif page == "sommelier_ai":  page_sommelier_ai(user)
    elif page == "vini":        grid_vini(user, "vini")
    elif page == "mignon":      grid_vini(user, "mignon")
    elif page == "movimenti":   analytics.render_page_movimenti(user, db, mostra_costi=_is_titolare(), accent=ACCENT)
    elif page == "portale":     page_admin_portale(user)
    elif page == "statistiche": page_admin_statistiche(user)
    elif page == "abbonamento" and _is_titolare():
        stripe_billing.render_page_abbonamento(user, db, APP_BASE_URL, ACCENT, PRIMARY)
    elif page == "impostazioni" and _is_titolare():
        page_admin_settings(user)
    else: page_admin_dashboard(user)
