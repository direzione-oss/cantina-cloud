# -*- coding: utf-8 -*-
"""
modules/stripe_billing.py — Gestione Piani SaaS, Limiti e Checkout Stripe
Usa solo urllib.request (nessuna dipendenza esterna obbligatoria).
"""
import os
import json
import urllib.request
import urllib.parse
import urllib.error
import streamlit as st

PLAN_CATALOG = {
    "trial": {
        "label": "🌟 Trial 14gg",
        "prezzo_mese": "Gratis",
        "max_etichette": 100,
        "max_staff": 1,
        "ai_scan": True,
        "portale": True,
        "desc": "Prova gratuita 14 giorni con tutte le funzioni attive fino a 100 etichette.",
    },
    "base": {
        "label": "🥈 Base",
        "prezzo_mese": "€ 19 / mese",
        "max_etichette": 200,
        "max_staff": 1,
        "ai_scan": False,
        "portale": True,
        "desc": "Ideale per collezionisti e piccole cantine. Fino a 200 etichette + QR Ospiti + PDF.",
    },
    "pro": {
        "label": "🥇 Pro",
        "prezzo_mese": "€ 39 / mese",
        "max_etichette": 999999,
        "max_staff": 5,
        "ai_scan": True,
        "portale": True,
        "desc": "Per ristoranti, enoteche e grandi cantine. Etichette illimitate, AI Scan, 5 utenti staff, Carta QR 2.0.",
    },
    "enterprise": {
        "label": "💎 Enterprise",
        "prezzo_mese": "€ 79 / mese",
        "max_etichette": 999999,
        "max_staff": 50,
        "ai_scan": True,
        "portale": True,
        "desc": "Multi-sede avanzato, staff fino a 50 collaboratori, supporto prioritario dedicato.",
    },
}


def _get_secret(key: str, default: str = "") -> str:
    val = os.environ.get(key, "")
    if val:
        return val
    try:
        return st.secrets.get(key, default) or default
    except Exception:
        return default


def get_plan_limits(piano: str) -> dict:
    return PLAN_CATALOG.get((piano or "base").lower(), PLAN_CATALOG["base"])


def stripe_configurato() -> bool:
    return bool(_get_secret("STRIPE_SECRET_KEY"))


def _stripe_request(method: str, endpoint: str, form_data: dict | None = None) -> dict:
    secret = _get_secret("STRIPE_SECRET_KEY")
    if not secret:
        raise RuntimeError("STRIPE_SECRET_KEY non configurata.")
    url = f"https://api.stripe.com/v1/{endpoint.lstrip('/')}"
    data = urllib.parse.urlencode(form_data).encode("utf-8") if form_data else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Authorization": f"Bearer {secret}"},
        method=method.upper(),
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def create_checkout_session(tenant: dict, target_plan: str, app_base_url: str) -> tuple[str | None, str | None]:
    """Crea una sessione Stripe Checkout e ritorna (checkout_url, errore)."""
    price_env = f"STRIPE_PRICE_{target_plan.upper()}"
    price_id = _get_secret(price_env)
    if not price_id:
        return None, f"Price ID Stripe mancante ({price_env}). Configuralo su Coolify."

    base = app_base_url.rstrip("/")
    form = {
        "mode": "subscription",
        "line_items[0][price]": price_id,
        "line_items[0][quantity]": "1",
        "success_url": f"{base}/?billing=success&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{base}/?billing=cancel",
        "client_reference_id": tenant["id"],
        "customer_email": tenant.get("email", ""),
        "metadata[tenant_id]": tenant["id"],
        "metadata[target_plan]": target_plan,
    }
    if tenant.get("stripe_customer_id"):
        form.pop("customer_email", None)
        form["customer"] = tenant["stripe_customer_id"]

    try:
        sess = _stripe_request("POST", "/checkout/sessions", form)
        return sess.get("url"), None
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")
        return None, f"Errore Stripe ({e.code}): {detail[:200]}"
    except Exception as e:
        return None, f"Errore connessione Stripe: {e}"


def verify_checkout_session(session_id: str) -> tuple[dict | None, str | None]:
    """Verifica la sessione Stripe completata e ritorna i dati per attivare il piano."""
    if not session_id or not stripe_configurato():
        return None, "Stripe non configurato."
    try:
        sess = _stripe_request("GET", f"/checkout/sessions/{urllib.parse.quote(session_id)}")
        if sess.get("payment_status") not in ("paid", "no_payment_required") and sess.get("status") != "complete":
            return None, "Pagamento non ancora completato."
        meta = sess.get("metadata") or {}
        return {
            "tenant_id": meta.get("tenant_id") or sess.get("client_reference_id"),
            "piano": meta.get("target_plan") or "pro",
            "stripe_customer_id": sess.get("customer") or "",
            "stripe_subscription_id": sess.get("subscription") or "",
        }, None
    except Exception as e:
        return None, f"Impossibile verificare il pagamento: {e}"


def create_portal_session(customer_id: str, app_base_url: str) -> tuple[str | None, str | None]:
    if not customer_id:
        return None, "Nessun abbonamento Stripe attivo collegato."
    try:
        sess = _stripe_request(
            "POST",
            "/billing_portal/sessions",
            {"customer": customer_id, "return_url": app_base_url.rstrip("/")},
        )
        return sess.get("url"), None
    except Exception as e:
        return None, f"Errore apertura portale Stripe: {e}"


def render_page_abbonamento(tenant: dict, db, app_base_url: str, accent: str = "#C9A84C", primary: str = "#8B1A1A"):
    tid = tenant["id"]
    piano_att = (tenant.get("piano") or "base").lower()
    limits = get_plan_limits(piano_att)
    n_etichette = db.count_etichette_attive(tid)
    n_staff = len(db.get_staff(tid))

    st.markdown(f"<h2 style='color:{accent};'>💳 Abbonamento & Piani</h2>", unsafe_allow_html=True)

    c1, c2, c3 = st.columns(3)
    c1.metric("Piano Attuale", limits["label"])
    max_et_lbl = "Illimitate" if limits["max_etichette"] >= 999999 else str(limits["max_etichette"])
    c2.metric("Etichette Usate", f"{n_etichette} / {max_et_lbl}")
    c3.metric("Utenti Staff", f"{n_staff} / {limits['max_staff']}")

    if tenant.get("trial_expires_at") and piano_att == "trial":
        st.info(f"⏳ Scadenza periodo di prova: **{tenant['trial_expires_at'][:10]}**")

    if tenant.get("stripe_customer_id") and stripe_configurato():
        if st.button("⚙️ Gestisci abbonamento / Fatture (Stripe Portal)", type="secondary"):
            portal_url, err = create_portal_session(tenant["stripe_customer_id"], app_base_url)
            if portal_url:
                st.link_button("🔗 Apri Portale Fatturazione Stripe", portal_url, type="primary")
            else:
                st.error(err)

    st.markdown("---")
    st.markdown("#### Scegli o aggiorna il tuo piano")

    cols = st.columns(3)
    for idx, plan_key in enumerate(("base", "pro", "enterprise")):
        p = PLAN_CATALOG[plan_key]
        is_current = piano_att == plan_key
        border = accent if is_current else "#2A2A2A"
        with cols[idx]:
            st.markdown(
                f"""
                <div style="background:#1A1A1A;border:2px solid {border};border-radius:14px;padding:20px;min-height:240px;">
                    <div style="font-size:1.2em;font-weight:700;color:{accent};">{p['label']}</div>
                    <div style="font-size:1.5em;font-weight:700;color:#F0EDE8;margin:8px 0;">{p['prezzo_mese']}</div>
                    <div style="font-size:0.85em;color:#AAAAAA;margin-bottom:12px;">{p['desc']}</div>
                    <div style="font-size:0.82em;color:#F0EDE8;line-height:1.7;">
                        • Etichette: <b>{'Illimitate' if p['max_etichette'] >= 999999 else p['max_etichette']}</b><br>
                        • Utenti Staff: <b>fino a {p['max_staff']}</b><br>
                        • AI Scan Etichetta: <b>{'✅ Incluso' if p['ai_scan'] else '—'}</b><br>
                        • Carta QR 2.0 & Portale: <b>✅ Incluso</b>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
            if is_current:
                st.button("✅ Piano attuale", key=f"plan_curr_{plan_key}", disabled=True, use_container_width=True)
            elif stripe_configurato():
                if st.button(f"Attiva {p['label']}", key=f"plan_buy_{plan_key}", type="primary", use_container_width=True):
                    url, err = create_checkout_session(tenant, plan_key, app_base_url)
                    if url:
                        st.link_button(f"💳 Procedi al pagamento ({p['prezzo_mese']})", url, type="primary", use_container_width=True)
                    else:
                        st.error(err)
            else:
                msg = urllib.parse.quote(
                    f"Ciao, vorrei attivare il piano {p['label']} di CantinaPro per la cantina '{tenant.get('nome','')}' ({tenant.get('email','')})."
                )
                st.markdown(
                    f'<a href="mailto:direzione@serrastudio.it?subject=Upgrade%20CantinaPro%20{plan_key.upper()}&body={msg}" '
                    f'style="display:block;text-align:center;background:{primary};color:white;padding:10px;border-radius:8px;text-decoration:none;font-weight:600;">'
                    f'📧 Richiedi attivazione {p["label"]}</a>',
                    unsafe_allow_html=True,
                )
