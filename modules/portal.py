# -*- coding: utf-8 -*-
"""
modules/portal.py — Carta dei Vini Interattiva (QR 2.0) e Portale Vendita Pubblico
"""
import html as _html
import re
import urllib.parse
import streamlit as st
from modules.analytics import stato_maturazione


def _to_int(x) -> int:
    try:
        return int(str(x).split()[0])
    except Exception:
        return 0


def _to_float(x) -> float:
    try:
        return float(str(x).replace(",", "."))
    except Exception:
        return 0.0


def _clean_phone_wa(telefono: str) -> str:
    digits = re.sub(r"[^\d]", "", telefono or "")
    if digits and len(digits) == 10 and not digits.startswith("39"):
        digits = "39" + digits
    return digits


def render_lista_qr(tenant: dict, tutti_vini: list[dict], lista_luogo: str, categorie_base: list[str], app_base_url: str):
    """Carta dei Vini Interattiva QR 2.0 (mobile-first, con ricerca, filtri e WhatsApp)."""
    if lista_luogo:
        vini_base = [
            v for v in tutti_vini
            if v.get("luogo", "").lower() == lista_luogo.lower()
            and _to_int(v.get("qta", 0)) > 0
            and v.get("tipo_cat") != "Provati"
            and not str(v.get("nome", "")).startswith("[Sede:")
        ]
        titolo_luogo = lista_luogo
    else:
        vini_base = [
            v for v in tutti_vini
            if _to_int(v.get("qta", 0)) > 0
            and v.get("tipo_cat") != "Provati"
            and not str(v.get("nome", "")).startswith("[Sede:")
        ]
        titolo_luogo = "Tutta la Cantina"

    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@400;600;700&family=Inter:wght@300;400;500;600&display=swap');
        html, body, .stApp, [data-testid="stAppViewContainer"] {
            background: linear-gradient(135deg, #1a0a0a 0%, #0d0d0d 100%) !important;
            font-family: 'Inter', sans-serif !important;
        }
        [data-testid="stSidebar"], [data-testid="stHeader"] { display: none !important; }
        .block-container { padding: 0 0 32px 0 !important; max-width: 820px !important; margin: 0 auto !important; }
        .lista-hero {
            background: linear-gradient(180deg, #2d0808 0%, #1a0505 60%, #0d0d0d 100%);
            padding: 40px 24px 28px; text-align: center; border-bottom: 1px solid #3a1a1a;
        }
        .lista-cantina { font-family: 'Playfair Display', serif; font-size: 2em; color: #C9A84C; font-weight: 700; }
        .lista-sede { font-size: 0.92em; color: rgba(255,255,255,0.6); margin-top: 6px; letter-spacing: 2px; text-transform: uppercase; }
        .lista-count { font-size: 0.82em; color: #888; margin-top: 10px; }
        .cat-header {
            font-family: 'Playfair Display', serif; font-size: 1.3em; color: #C9A84C;
            border-bottom: 1px solid #3a1a1a; padding: 20px 20px 8px; margin: 0; letter-spacing: 1px;
        }
        .wine-row {
            display: flex; align-items: flex-start; gap: 12px;
            padding: 14px 20px; border-bottom: 1px solid #1e1e1e; transition: background 0.15s;
        }
        .wine-row:hover { background: #1a1005; }
        .wine-thumb { width: 46px; height: 62px; object-fit: cover; border-radius: 6px; border: 1px solid #2a2a2a; flex-shrink: 0; }
        .wine-thumb-empty {
            width: 46px; height: 62px; border-radius: 6px; flex-shrink: 0;
            background: #1a1a1a; border: 1px solid #2a2a2a;
            display: flex; align-items: center; justify-content: center; font-size: 1.2em; color: #444;
        }
        .wine-info { flex: 1; }
        .wine-nome { font-weight: 600; color: #F0EDE8; font-size: 1em; }
        .wine-sub { color: #999; font-size: 0.8em; margin-top: 2px; }
        .wine-meta { color: #C9A84C; font-size: 0.76em; margin-top: 4px; }
        .wine-pair { color: #888; font-size: 0.75em; margin-top: 3px; font-style: italic; }
        .wine-right { text-align: right; min-width: 72px; }
        .wine-price { font-size: 1.05em; font-weight: 700; color: #C9A84C; }
        .wine-qta { font-size: 0.76em; color: #888; margin-top: 2px; }
        .wa-pill {
            display: inline-block; margin-top: 6px; padding: 3px 9px; border-radius: 12px;
            background: #25D36622; color: #25D366 !important; border: 1px solid #25D36644;
            font-size: 0.72em; font-weight: 600; text-decoration: none;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    logo = _html.escape(tenant.get("logo_url", ""), quote=True)
    logo_tag = f'<img src="{logo}" style="height:64px;border-radius:50%;margin-bottom:12px;display:block;margin:0 auto 12px;"/>' if logo else ""
    n = len(vini_base)
    st.markdown(
        f'<div class="lista-hero">{logo_tag}'
        f'<div style="font-size:2.2em;margin-bottom:4px;">🍷</div>'
        f'<div class="lista-cantina">{_html.escape(str(tenant.get("nome","")))}</div>'
        f'<div class="lista-sede">📍 {_html.escape(str(titolo_luogo))}</div>'
        f'<div class="lista-count">{n} vin{"o" if n==1 else "i"} in carta</div>'
        f"</div>",
        unsafe_allow_html=True,
    )

    # Filtri interattivi Carta Vini 2.0
    cats_presenti = [c for c in categorie_base if any(v.get("tipo_cat") == c for v in vini_base)]
    cats_extra = sorted({v.get("tipo_cat", "Altro") for v in vini_base if v.get("tipo_cat") not in cats_presenti})
    tutte_cat = ["Tutte"] + cats_presenti + cats_extra

    st.markdown("<div style='padding:12px 16px 0;'>", unsafe_allow_html=True)
    fc1, fc2, fc3 = st.columns([2, 1.4, 1.2])
    cerca = fc1.text_input("🔍 Cerca vino, cantina, vitigno...", "", key="qr_search", label_visibility="collapsed", placeholder="🔍 Cerca vino, cantina, vitigno...").strip().lower()
    cat_sel = fc2.selectbox("Categoria", tutte_cat, key="qr_cat", label_visibility="collapsed")
    ord_sel = fc3.selectbox("Ordina", ["Nome A-Z", "Annata ↓", "Prezzo ↑", "Prezzo ↓"], key="qr_ord", label_visibility="collapsed")
    st.markdown("</div>", unsafe_allow_html=True)

    vini_filtrati = [
        v for v in vini_base
        if (cat_sel == "Tutte" or v.get("tipo_cat", "Altro") == cat_sel)
        and (
            not cerca
            or cerca in str(v.get("nome", "")).lower()
            or cerca in str(v.get("azienda", "")).lower()
            or cerca in str(v.get("vitigno", "")).lower()
            or cerca in str(v.get("abbinamenti", "")).lower()
        )
    ]

    if ord_sel == "Annata ↓":
        vini_filtrati.sort(key=lambda x: str(x.get("annata") or "0"), reverse=True)
    elif ord_sel == "Prezzo ↑":
        vini_filtrati.sort(key=lambda x: _to_float(x.get("prezzo_vendita") or x.get("prezzo") or 0))
    elif ord_sel == "Prezzo ↓":
        vini_filtrati.sort(key=lambda x: _to_float(x.get("prezzo_vendita") or x.get("prezzo") or 0), reverse=True)
    else:
        vini_filtrati.sort(key=lambda x: str(x.get("nome") or "").lower())

    if not vini_filtrati:
        st.info("Nessun vino corrisponde ai filtri selezionati.")
    else:
        wa_phone = _clean_phone_wa(tenant.get("telefono", ""))
        categorie = {}
        for v in vini_filtrati:
            categorie.setdefault(v.get("tipo_cat", "Altro") or "Altro", []).append(v)
        ord_cat = [c for c in categorie_base if c in categorie] + [c for c in categorie if c not in categorie_base]

        for cat in ord_cat:
            vini_cat = categorie[cat]
            st.markdown(
                f'<div class="cat-header">🍾 {_html.escape(str(cat))} '
                f'<span style="font-size:0.6em;color:#666;font-family:Inter;">({len(vini_cat)})</span></div>',
                unsafe_allow_html=True,
            )
            for v in vini_cat:
                nome = _html.escape(str(v.get("nome", "")))
                sub = _html.escape(" · ".join(filter(None, [v.get("azienda", ""), v.get("annata", ""), v.get("vitigno", "")])))
                fmt = _html.escape(str(v.get("formato", "0.75 L")))
                gradi = f"{_html.escape(str(v.get('gradi')))}%" if v.get("gradi") else ""
                temp = f"🌡️ {_html.escape(str(v.get('temperatura_servizio')))}" if v.get("temperatura_servizio") else ""
                meta = " · ".join(filter(None, [f"🍾 {fmt}", gradi, temp]))
                abbin = _html.escape(str(v.get("abbinamenti") or ""))
                mat_lbl, _ = stato_maturazione(v.get("beva_da"), v.get("beva_a"))
                foto = _html.escape(str(v.get("foto_url", "")), quote=True)
                thumb_html = f'<img class="wine-thumb" src="{foto}" alt=""/>' if foto else '<div class="wine-thumb-empty">🍷</div>'

                q = _to_int(v.get("qta", 0))
                p_carta = _to_float(v.get("prezzo_vendita") or 0)
                price_html = f'<div class="wine-price">€ {p_carta:,.2f}</div>' if p_carta > 0 else ""

                wa_html = ""
                if wa_phone:
                    wa_txt = urllib.parse.quote(
                        f"Ciao {tenant.get('nome','')}, vorrei informazioni/richiedere: {v.get('nome','')} ({v.get('annata','')}) - {titolo_luogo}."
                    )
                    wa_html = f'<a class="wa-pill" href="https://wa.me/{wa_phone}?text={wa_txt}" target="_blank">📲 Richiedi</a>'

                st.markdown(
                    f"""
                    <div class="wine-row">
                        {thumb_html}
                        <div class="wine-info">
                            <div class="wine-nome">{nome}</div>
                            {f'<div class="wine-sub">{sub}</div>' if sub else ''}
                            <div class="wine-meta">{meta}</div>
                            {f'<div class="wine-pair">🍽️ {abbin}</div>' if abbin else ''}
                            {f'<div style="font-size:0.72em;color:#aaa;margin-top:2px;">{_html.escape(mat_lbl)}</div>' if mat_lbl else ''}
                        </div>
                        <div class="wine-right">
                            {price_html}
                            <div class="wine-qta">{q} bott.</div>
                            {wa_html}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    st.markdown(
        '<div style="border-top:1px solid #2a1a1a;margin-top:24px;padding:28px 20px 12px;text-align:center;">'
        '<div style="font-family:Playfair Display,serif;font-size:1em;color:#C9A84C;margin-bottom:6px;">'
        'Desideri gestire la tua cantina digitale?</div>'
        f'<a href="{app_base_url}/" target="_blank" '
        'style="display:inline-block;background:#8B1A1A;color:white;text-decoration:none;'
        'padding:10px 28px;border-radius:8px;font-size:0.88em;font-weight:600;margin:8px 0;">🍷 Scopri CantinaPro</a>'
        '<div style="font-size:0.72em;color:#555;margin-top:12px;">Carta aggiornata in tempo reale · CantinaPro</div>'
        "</div>",
        unsafe_allow_html=True,
    )


def render_portale_vendita(tenant: dict, vini: list[dict]):
    """Portale di vendita pubblico potenziato con ricerca, abbinamenti e richiesta WhatsApp."""
    logo = _html.escape(tenant.get("logo_url", ""), quote=True)
    st.markdown(
        f"""
        <div class="portale-hero">
            {'<img src="'+logo+'" style="height:80px;border-radius:50%;margin-bottom:16px;" />' if logo else '<div style="font-size:2.4em;">🍷</div>'}
            <h1 style="color:white;font-size:2.3em;margin:0;">{_html.escape(str(tenant.get("nome","")))}</h1>
            <p style="color:rgba(255,255,255,0.75);margin-top:8px;">Selezione vini pregiati — Catalogo aggiornato in tempo reale</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    cats = sorted(list(set(v.get("tipo_cat", "") for v in vini if v.get("tipo_cat"))))
    fc1, fc2 = st.columns([1, 2])
    cat_scelta = fc1.selectbox("🍾 Categoria", ["Tutte"] + cats)
    cerca = fc2.text_input("🔍 Cerca vino, cantina o vitigno...", "").strip().lower()

    vini_filtrati = [
        v for v in vini
        if (cat_scelta == "Tutte" or v.get("tipo_cat") == cat_scelta)
        and (
            not cerca
            or cerca in v.get("nome", "").lower()
            or cerca in v.get("azienda", "").lower()
            or cerca in v.get("vitigno", "").lower()
        )
    ]

    wa_phone = _clean_phone_wa(tenant.get("telefono", ""))
    st.markdown(f"**{len(vini_filtrati)} vini disponibili**")
    cols = st.columns(3)
    for i, v in enumerate(vini_filtrati):
        with cols[i % 3]:
            with st.container():
                if v.get("foto_url"):
                    st.image(v["foto_url"], use_container_width=True)
                st.markdown(f"**{v['nome']}**")
                st.caption(f"{v.get('azienda','')} · {v.get('annata','')}")
                meta = f"🍇 {v.get('vitigno','') or 'N.D.'} · {v.get('formato','0.75 L')}"
                if v.get("temperatura_servizio"):
                    meta += f" · 🌡️ {v['temperatura_servizio']}"
                st.markdown(meta)
                if v.get("abbinamenti"):
                    st.caption(f"🍽️ {v['abbinamenti']}")
                prezzo_pub = _to_float(v.get("prezzo_vendita") or v.get("prezzo") or 0)
                st.markdown(f"💶 **€ {prezzo_pub:,.2f}** · Disp.: {v['qta']}")
                if wa_phone:
                    wa_txt = urllib.parse.quote(
                        f"Ciao {tenant.get('nome','')}, vorrei ordinare/chiedere info su: {v.get('nome','')} ({v.get('annata','')}) - € {prezzo_pub:,.2f}."
                    )
                    st.markdown(
                        f'<a href="https://wa.me/{wa_phone}?text={wa_txt}" target="_blank" '
                        f'style="display:inline-block;background:#25D36622;color:#25D366;border:1px solid #25D36655;'
                        f'padding:6px 14px;border-radius:8px;text-decoration:none;font-size:0.85em;font-weight:600;">📲 Richiedi su WhatsApp</a>',
                        unsafe_allow_html=True,
                    )
                st.markdown("---")
