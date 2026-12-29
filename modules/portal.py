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
        .wine-origin { color: #b8b0a4; font-size: 0.75em; margin-top: 3px; }
        .wine-pair { color: #a89f91; font-size: 0.76em; margin-top: 4px; }
        .wine-note {
            color: #d6cfc5; font-size: 0.78em; margin-top: 6px; line-height: 1.45;
            background: #171210; border-left: 2px solid #C9A84C66; padding: 6px 10px; border-radius: 0 6px 6px 0;
        }
        .wine-story {
            color: #cfc8be; font-size: 0.77em; margin-top: 6px; line-height: 1.5;
            background: #141016; border-left: 2px solid #8B1A1A; padding: 7px 10px; border-radius: 0 6px 6px 0;
        }
        .wine-story-title {
            color: #C9A84C; font-weight: 600; font-size: 0.9em; margin-bottom: 2px;
        }
        .wine-giudizio {
            color: #e6c97a; font-size: 0.76em; margin-top: 5px; font-style: italic;
        }
        .wine-music {
            display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap;
            margin-top: 6px; padding: 4px 10px; border-radius: 14px;
            background: #231419; border: 1px solid #C9A84C44; color: #F0EDE8; font-size: 0.75em;
        }
        .wine-music a {
            color: #ff6b6b !important; font-weight: 700; text-decoration: none;
        }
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
            or cerca in str(v.get("provenienza", "")).lower()
            or cerca in str(v.get("abbinamenti", "")).lower()
            or cerca in str(v.get("note", "")).lower()
            or cerca in str(v.get("storia", "")).lower()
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
                tipo_v = str(v.get("tipo_vino") or "").strip()
                zucch_v = str(v.get("zucchero") or "").strip()
                stile_parts = [p for p in (tipo_v, zucch_v if zucch_v and zucch_v != "N.S." else "") if p]
                stile = _html.escape(" · ".join(stile_parts))
                meta = " · ".join(filter(None, [f"🍾 {fmt}", gradi, stile, temp]))

                prov = _html.escape(str(v.get("provenienza") or "").strip())
                abbin = _html.escape(str(v.get("abbinamenti") or "").strip())
                note_deg = _html.escape(str(v.get("note") or "").strip())
                storia_txt = _html.escape(str(v.get("storia") or "").strip())
                giudizio = _html.escape(str(v.get("giudizio") or "").strip())
                canzone_raw = str(v.get("canzone") or "").strip()
                yt_raw = str(v.get("youtube_url") or "").strip()
                if canzone_raw and not yt_raw:
                    yt_raw = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(canzone_raw)}"
                music_html = ""
                if canzone_raw or yt_raw:
                    yt_link = f' · <a href="{_html.escape(yt_raw, quote=True)}" target="_blank">▶️ YouTube</a>' if yt_raw else ""
                    music_html = f'<div class="wine-music">🎵 {_html.escape(canzone_raw or "Brano consigliato")}{yt_link}</div>'
                mat_lbl, _ = stato_maturazione(v.get("beva_da"), v.get("beva_a"))
                mat_full = _html.escape(mat_lbl) if mat_lbl else ""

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

                info_parts = [
                    f'<div class="wine-nome">{nome}</div>',
                    f'<div class="wine-sub">{sub}</div>' if sub else "",
                    f'<div class="wine-origin">🌍 {prov}</div>' if prov else "",
                    f'<div class="wine-meta">{meta}</div>',
                    f'<div class="wine-pair">🍽️ <b>Abbinamenti:</b> {abbin}</div>' if abbin else "",
                    f'<div style="font-size:0.74em;color:#bdb5a8;margin-top:3px;">⏳ {mat_full}</div>' if mat_full else "",
                    f'<div class="wine-note">📝 {note_deg}</div>' if note_deg else "",
                    f'<div class="wine-story"><div class="wine-story-title">🏛️ Storia &amp; Cantina</div>{storia_txt}</div>' if storia_txt else "",
                    music_html,
                    f'<div class="wine-giudizio">⭐ Note d’assaggio: {giudizio}</div>' if giudizio else "",
                ]
                info_html = "".join(p for p in info_parts if p)
                right_html = f'{price_html}<div class="wine-qta">{q} bott.</div>{wa_html}'
                row_html = (
                    f'<div class="wine-row">{thumb_html}'
                    f'<div class="wine-info">{info_html}</div>'
                    f'<div class="wine-right">{right_html}</div></div>'
                )
                st.markdown(row_html, unsafe_allow_html=True)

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
                sub_p = " · ".join(filter(None, [v.get("azienda", ""), v.get("annata", ""), v.get("provenienza", "")]))
                if sub_p:
                    st.caption(sub_p)
                stile_p = [x for x in (v.get("tipo_vino", ""), v.get("zucchero", "") if v.get("zucchero") not in ("", "N.S.", None) else "") if x]
                meta_parts = [
                    f"🍇 {v.get('vitigno')}" if v.get("vitigno") else "",
                    f"🍾 {v.get('formato', '0.75 L')}",
                    f"{v.get('gradi')}%" if v.get("gradi") else "",
                    " · ".join(stile_p),
                    f"🌡️ {v['temperatura_servizio']}" if v.get("temperatura_servizio") else "",
                ]
                st.markdown(" · ".join(filter(None, meta_parts)))
                mat_lbl, _ = stato_maturazione(v.get("beva_da"), v.get("beva_a"))
                if mat_lbl:
                    st.caption(f"⏳ {mat_lbl}")
                if v.get("abbinamenti"):
                    st.caption(f"🍽️ **Abbinamenti:** {v['abbinamenti']}")
                if v.get("note"):
                    st.caption(f"📝 {v['note']}")
                if v.get("storia"):
                    st.caption(f"🏛️ **Storia:** {v['storia']}")
                _canz_p = str(v.get("canzone") or "").strip()
                _yt_p = str(v.get("youtube_url") or "").strip()
                if _canz_p and not _yt_p:
                    _yt_p = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(_canz_p)}"
                if _canz_p or _yt_p:
                    _yt_a = f' · <a href="{_html.escape(_yt_p, quote=True)}" target="_blank" style="color:#ff6b6b;font-weight:700;text-decoration:none;">▶️ YouTube</a>' if _yt_p else ""
                    st.markdown(f'<div style="font-size:0.82em;color:#e5d8b8;margin:4px 0;">🎵 {_html.escape(_canz_p or "Brano consigliato")}{_yt_a}</div>', unsafe_allow_html=True)
                if v.get("giudizio"):
                    st.caption(f"⭐ *Note d’assaggio: {v['giudizio']}*")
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
