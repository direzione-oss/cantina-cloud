# -*- coding: utf-8 -*-
"""
modules/analytics.py — Storico Movimenti, Sotto-Scorta e Finestra di Maturazione
"""
import datetime
import html as _html
import streamlit as st


def stato_maturazione(beva_da, beva_a) -> tuple[str, str]:
    """Ritorna (etichetta, codice) per la finestra di maturazione del vino."""
    anno = datetime.date.today().year
    try:
        da = int(beva_da) if beva_da else None
    except Exception:
        da = None
    try:
        a = int(beva_a) if beva_a else None
    except Exception:
        a = None

    if not da and not a:
        return ("", "nd")
    if a and anno > a:
        return ("🔴 Oltre apice — bere subito", "oltre")
    if a and anno == a:
        return ("🟠 Ultimo anno ideale", "urgente")
    if da and anno < da:
        return (f"🟡 In evoluzione (dal {da})", "evoluzione")
    if da and a:
        return (f"🟢 Pronto ({da}–{a})", "pronto")
    if da:
        return (f"🟢 Pronto (dal {da})", "pronto")
    return (f"🟢 Entro il {a}", "pronto")


def render_dashboard_alerts(vini: list[dict], accent: str = "#C9A84C", on_open_scheda=None):
    """Mostra alert sotto-scorta e finestra di maturazione in Dashboard."""
    attivi = [
        v for v in vini
        if int(str(v.get("qta") or 0).split()[0] or 0) > 0
        and v.get("tipo_cat") != "Provati"
        and not str(v.get("nome", "")).startswith("[Sede:")
    ]

    sotto_scorta = []
    da_bere = []
    for v in attivi:
        q = int(str(v.get("qta") or 0).split()[0] or 0)
        soglia = int(v.get("soglia_minima") or 0)
        if soglia > 0 and q <= soglia:
            sotto_scorta.append((v, q, soglia))
        lbl, code = stato_maturazione(v.get("beva_da"), v.get("beva_a"))
        if code in ("oltre", "urgente"):
            da_bere.append((v, lbl))

    if not sotto_scorta and not da_bere:
        return

    c1, c2 = st.columns(2)
    with c1:
        if sotto_scorta:
            with st.expander(f"⚠️ Sotto-Scorta ({len(sotto_scorta)} etichette)", expanded=True):
                for idx, (v, q, soglia) in enumerate(sotto_scorta[:15]):
                    vid = str(v.get("id", ""))[:8]
                    vid_esc = _html.escape(vid)
                    if on_open_scheda is not None and vid:
                        r_id, r_txt = st.columns([1.35, 5.2])
                        with r_id:
                            if st.button(
                                f"🏷️ #{vid}",
                                key=f"dash_scorta_id_{vid}_{idx}",
                                use_container_width=True,
                                help="Apri Scheda Tecnica della bottiglia",
                            ):
                                on_open_scheda(v)
                        with r_txt:
                            st.markdown(
                                f"<div style='padding:7px 0 6px;border-bottom:1px solid #2A2A2A;font-size:0.88em;color:#F0EDE8;'>"
                                f"<b style='color:#F0EDE8;'>{_html.escape(str(v.get('nome','')))}</b> "
                                f"<span style='color:#B0A89E;'>({_html.escape(str(v.get('luogo','')))})</span> — "
                                f"<span style='color:#f59e0b;font-weight:700;'>{q} pz</span> "
                                f"<span style='color:#999;'>(soglia {soglia})</span></div>",
                                unsafe_allow_html=True,
                            )
                    else:
                        id_badge = (
                            f"<span style='display:inline-block;background:#C9A84C22;color:{accent};"
                            f"border:1px solid #C9A84C55;border-radius:6px;padding:1px 6px;"
                            f"font-family:monospace;font-size:0.84em;font-weight:700;margin-right:6px;'>"
                            f"🏷️ #{vid_esc}</span>"
                        ) if vid_esc else ""
                        st.markdown(
                            f"<div style='padding:6px 0;border-bottom:1px solid #2A2A2A;font-size:0.88em;color:#F0EDE8;'>"
                            f"{id_badge}<b style='color:#F0EDE8;'>{_html.escape(str(v.get('nome','')))}</b> "
                            f"<span style='color:#B0A89E;'>({_html.escape(str(v.get('luogo','')))})</span> — "
                            f"<span style='color:#f59e0b;font-weight:700;'>{q} pz</span> "
                            f"<span style='color:#999;'>(soglia {soglia})</span></div>",
                            unsafe_allow_html=True,
                        )
    with c2:
        if da_bere:
            with st.expander(f"🍷 Finestra di Beva — Da Stappare ({len(da_bere)})", expanded=True):
                for idx, (v, lbl) in enumerate(da_bere[:15]):
                    vid = str(v.get("id", ""))[:8]
                    vid_esc = _html.escape(vid)
                    if on_open_scheda is not None and vid:
                        r_id, r_txt = st.columns([1.35, 5.2])
                        with r_id:
                            if st.button(
                                f"🏷️ #{vid}",
                                key=f"dash_beva_id_{vid}_{idx}",
                                use_container_width=True,
                                help="Apri Scheda Tecnica della bottiglia",
                            ):
                                on_open_scheda(v)
                        with r_txt:
                            st.markdown(
                                f"<div style='padding:7px 0 6px;border-bottom:1px solid #2A2A2A;font-size:0.88em;color:#F0EDE8;'>"
                                f"<b style='color:#F0EDE8;'>{_html.escape(str(v.get('nome','')))}</b> "
                                f"<span style='color:#B0A89E;'>{_html.escape(str(v.get('annata','')))}</span> — "
                                f"<span style='color:{accent};font-weight:600;'>{_html.escape(lbl)}</span></div>",
                                unsafe_allow_html=True,
                            )
                    else:
                        id_badge = (
                            f"<span style='display:inline-block;background:#C9A84C22;color:{accent};"
                            f"border:1px solid #C9A84C55;border-radius:6px;padding:1px 6px;"
                            f"font-family:monospace;font-size:0.84em;font-weight:700;margin-right:6px;'>"
                            f"🏷️ #{vid_esc}</span>"
                        ) if vid_esc else ""
                        st.markdown(
                            f"<div style='padding:6px 0;border-bottom:1px solid #2A2A2A;font-size:0.88em;color:#F0EDE8;'>"
                            f"{id_badge}<b style='color:#F0EDE8;'>{_html.escape(str(v.get('nome','')))}</b> "
                            f"<span style='color:#B0A89E;'>{_html.escape(str(v.get('annata','')))}</span> — "
                            f"<span style='color:{accent};font-weight:600;'>{_html.escape(lbl)}</span></div>",
                            unsafe_allow_html=True,
                        )


def render_page_movimenti(tenant: dict, db, mostra_costi: bool = True, accent: str = "#C9A84C"):
    tid = tenant["id"]
    st.markdown(f"<h2 style='color:{accent};'>📜 Storico Movimenti & Consumi</h2>", unsafe_allow_html=True)

    movimenti = db.get_movimenti(tid, limit=500)
    if not movimenti:
        st.info("Nessun movimento registrato finora. Ogni carico, scarico, inserimento o stappo apparirà qui automaticamente.")
        return

    # KPI ultimi 30 giorni
    cutoff = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)).isoformat()
    ultimi30 = [m for m in movimenti if (m.get("created_at") or "") >= cutoff]
    carichi_30 = sum(int(m.get("delta") or 0) for m in ultimi30 if int(m.get("delta") or 0) > 0)
    scarichi_30 = sum(abs(int(m.get("delta") or 0)) for m in ultimi30 if int(m.get("delta") or 0) < 0)
    valore_bevuto_30 = sum(
        abs(int(m.get("delta") or 0)) * float(m.get("prezzo_unit") or 0)
        for m in ultimi30 if int(m.get("delta") or 0) < 0
    )

    k1, k2, k3 = st.columns(3)
    k1.metric("📦 Carichi (30gg)", f"+{carichi_30} bott.")
    k2.metric("🍷 Stappi / Scarichi (30gg)", f"-{scarichi_30} bott.")
    if mostra_costi:
        k3.metric("💶 Valore Consumato (30gg)", f"€ {valore_bevuto_30:,.2f}")
    else:
        k3.metric("📋 Movimenti Totali", len(movimenti))

    st.markdown("---")

    f1, f2 = st.columns([1, 2])
    tipi_disp = ["TUTTI"] + sorted(set(m.get("tipo", "") for m in movimenti if m.get("tipo")))
    tipo_sel = f1.selectbox("Filtra tipo", tipi_disp)
    cerca = f2.text_input("🔍 Cerca vino o nota...", "").strip().lower()

    filtrati = [
        m for m in movimenti
        if (tipo_sel == "TUTTI" or m.get("tipo") == tipo_sel)
        and (not cerca or cerca in (m.get("vino_nome") or "").lower() or cerca in (m.get("note") or "").lower())
    ]

    st.caption(f"{len(filtrati)} movimenti trovati")
    badge_colors = {
        "carico": "#4ade80",
        "nuovo": "#4ade80",
        "import": "#60a5fa",
        "scarico": "#f59e0b",
        "stappo": "#C9A84C",
        "elimina": "#f87171",
    }

    for m in filtrati[:150]:
        dt = str(m.get("created_at", ""))[:16].replace("T", " ")
        delta = int(m.get("delta") or 0)
        delta_str = f"+{delta}" if delta > 0 else str(delta)
        tipo = str(m.get("tipo") or "")
        col = badge_colors.get(tipo, "#AAAAAA")
        nota = _html.escape(str(m.get("note") or ""))
        utente = _html.escape(str(m.get("utente_email") or ""))
        vino = _html.escape(str(m.get("vino_nome") or ""))
        q_dopo = int(m.get("qta_dopo") or 0)
        st.markdown(
            f"""
            <div style="display:flex;justify-content:space-between;align-items:center;
                        padding:10px 14px;background:#161616;border:1px solid #242424;
                        border-radius:10px;margin-bottom:6px;">
                <div>
                    <span style="color:#777;font-size:0.78em;font-family:monospace;">{dt}</span>
                    &nbsp;<span style="background:{col}22;color:{col};padding:2px 8px;border-radius:12px;font-size:0.75em;font-weight:600;">{_html.escape(tipo.upper())}</span>
                    <div style="font-weight:600;color:#F0EDE8;margin-top:3px;">{vino}</div>
                    {f'<div style="color:#999;font-size:0.8em;">{nota}</div>' if nota else ''}
                    {f'<div style="color:#666;font-size:0.72em;">👤 {utente}</div>' if utente else ''}
                </div>
                <div style="text-align:right;min-width:90px;">
                    <div style="font-size:1.2em;font-weight:700;color:{col};">{delta_str}</div>
                    <div style="font-size:0.75em;color:#888;">saldo: {q_dopo} pz</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
