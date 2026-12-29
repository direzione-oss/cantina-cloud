# -*- coding: utf-8 -*-
"""
modules/ai_scanner.py — Scansione Etichetta Vino con AI Vision (Gemini / OpenAI)
Usa solo libreria standard Python (urllib) + Pillow.
"""
import os
import re
import json
import base64
import urllib.parse
import urllib.request
import urllib.error
from io import BytesIO
from PIL import Image, ImageOps
import streamlit as st


PROMPT_ETICHETTA = """Sei un sommelier esperto e appassionato di musica. Analizza attentamente le immagini fornite di questa bottiglia di vino/distillato (etichetta frontale e/o retro-etichetta).
Se sono presenti due immagini, integra le informazioni di ENTRAMBE le etichette (sul retro si trovano spesso vitigno, gradazione alcolica, formato, temperatura di servizio, abbinamenti, denominazione, note di degustazione e storia della cantina).
Restituisci SOLO un oggetto JSON valido (senza markdown, senza ```json) con questi campi esatti:
{
  "nome": "Nome del vino o denominazione principale (es. Barolo DOCG Cannubi)",
  "azienda": "Nome della cantina / produttore",
  "annata": "Anno a 4 cifre (es. 2019) oppure stringa vuota se non presente",
  "vitigno": "Vitigno/i principali (es. Nebbiolo 100%)",
  "gradi": "Gradazione alcolica solo numero (es. 14.5) oppure stringa vuota",
  "formato": "Formato in litri solo numero (es. 0.75 o 1.5)",
  "tipo_cat": "Uno tra: Rossi, Bianchi, Spumanti, Champagne, Frizzanti, Liquori, Birre, Altro",
  "tipo_vino": "Uno tra: Fermo, Mosso, Frizzante, Metodo Classico, Charmat, Passito",
  "zucchero": "Uno tra: N.S., Pas Dosé, Extra Brut, Brut, Extra Dry, Dry, Demi Sec, Dolce",
  "provenienza": "Regione/Nazione (es. Piemonte, Italia)",
  "temperatura_servizio": "Es. 16-18 °C",
  "abbinamenti": "2-3 abbinamenti gastronomici brevi separati da virgola",
  "beva_da": 2024,
  "beva_a": 2032,
  "note": "Breve nota degustativa e dettagli utili letti anche dal retro etichetta (max 2 frasi)",
  "storia": "Breve storia e curiosità sulla cantina, sul territorio o su questo vino (2-3 frasi coinvolgenti per l'ospite, in italiano)",
  "canzone": "Artista - Titolo di una canzone famosa e reale che si abbina perfettamente all'atmosfera e al territorio di degustazione di questo vino (es. Paolo Conte - Via con me)",
  "prezzo_indicativo": 25.0
}
Per prezzo_indicativo inserisci il prezzo medio indicativo in euro in enoteca/online per questo formato (solo numero, oppure 0 se non determinabile).
Se un campo non è leggibile o determinabile, usa stringa vuota "" (o null per beva_da/beva_a, 0 per prezzo_indicativo)."""


def build_youtube_url(canzone: str, raw_url: str = "") -> str:
    """Restituisce un link YouTube valido: mantiene un URL YouTube esplicito o genera la ricerca ufficiale."""
    u = str(raw_url or "").strip()
    if u.startswith(("https://www.youtube.com/", "https://youtube.com/", "https://m.youtube.com/", "https://youtu.be/", "http://www.youtube.com/", "http://youtu.be/")):
        return u
    c = str(canzone or "").strip()
    if not c:
        return ""
    return f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(c)}"


def _get_key(name: str) -> str:
    val = os.environ.get(name, "")
    if val:
        return val
    try:
        return st.secrets.get(name, "") or ""
    except Exception:
        return ""


def ai_disponibile() -> bool:
    return bool(_get_key("GEMINI_API_KEY") or _get_key("OPENAI_API_KEY"))


def _prepare_jpeg_b64(image_bytes: bytes) -> str:
    img = Image.open(BytesIO(image_bytes))
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass
    img = img.convert("RGB")
    img.thumbnail((1024, 1024))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=82)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _extract_json(raw_text: str) -> dict:
    txt = raw_text.strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```[a-zA-Z]*\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
    start = txt.find("{")
    end = txt.rfind("}")
    if start != -1 and end != -1 and end > start:
        txt = txt[start : end + 1]
    return json.loads(txt)


def _call_gemini(b64_imgs: list[str], api_key: str) -> dict:
    last_err = None
    parts = [{"text": PROMPT_ETICHETTA}]
    for b64_img in b64_imgs:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64_img}})
    for model in ("gemini-flash-latest", "gemini-3-flash-preview", "gemini-flash-lite-latest"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=35) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            return _extract_json(text)
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:220]
            except Exception:
                err_body = ""
            last_err = f"{model} HTTP {e.code}: {err_body or e.reason}"
            continue
        except Exception as e:
            last_err = f"{model}: {e}"
            continue
    raise RuntimeError(f"Gemini Vision errore: {last_err}")


def _call_openai(b64_imgs: list[str], api_key: str) -> dict:
    url = "https://api.openai.com/v1/chat/completions"
    content = [{"type": "text", "text": PROMPT_ETICHETTA}]
    for b64_img in b64_imgs:
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}})
    payload = {
        "model": "gpt-4o-mini",
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": content,
            }
        ],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    text = body["choices"][0]["message"]["content"]
    return _extract_json(text)


def analizza_etichetta(image_bytes: bytes | None = None, back_image_bytes: bytes | None = None) -> tuple[dict | None, str | None]:
    """Analizza una o due foto etichetta (fronte e/o retro) e ritorna (dati_dict, errore_str)."""
    gemini_key = _get_key("GEMINI_API_KEY")
    openai_key = _get_key("OPENAI_API_KEY")
    if not gemini_key and not openai_key:
        return (
            None,
            "Chiave AI non configurata. Imposta la variabile d'ambiente `GEMINI_API_KEY` (o `OPENAI_API_KEY`) su Coolify.",
        )
    if not image_bytes and not back_image_bytes:
        return None, "Carica almeno una foto (fronte o retro etichetta)."
    try:
        b64_imgs = []
        if image_bytes:
            b64_imgs.append(_prepare_jpeg_b64(image_bytes))
        if back_image_bytes:
            b64_imgs.append(_prepare_jpeg_b64(back_image_bytes))
        if gemini_key:
            data = _call_gemini(b64_imgs, gemini_key)
        else:
            data = _call_openai(b64_imgs, openai_key)

        # Normalizzazione sicura
        def _clean_int(val):
            try:
                v = int(str(val).strip())
                return v if 1900 <= v <= 2100 else None
            except Exception:
                return None

        def _clean_price(val):
            try:
                if val is None or val == "":
                    return 0.0
                if isinstance(val, (int, float)):
                    return round(max(0.0, float(val)), 2)
                s = str(val).replace("€", "").replace(",", ".").strip()
                nums = re.findall(r"\d+(?:\.\d+)?", s)
                if not nums:
                    return 0.0
                if len(nums) >= 2 and ("-" in s or "–" in s):
                    return round((float(nums[0]) + float(nums[1])) / 2.0, 2)
                return round(max(0.0, float(nums[0])), 2)
            except Exception:
                return 0.0

        canzone_clean = str(data.get("canzone") or "").strip()
        cleaned = {
            "nome": str(data.get("nome") or "").strip(),
            "azienda": str(data.get("azienda") or "").strip(),
            "annata": str(data.get("annata") or "").strip(),
            "vitigno": str(data.get("vitigno") or "").strip(),
            "gradi": str(data.get("gradi") or "").replace("%", "").strip(),
            "formato": str(data.get("formato") or "0.75").strip(),
            "tipo_cat": str(data.get("tipo_cat") or "⚠️ DA CATALOGARE").strip(),
            "tipo_vino": str(data.get("tipo_vino") or "Fermo").strip(),
            "zucchero": str(data.get("zucchero") or "N.S.").strip(),
            "provenienza": str(data.get("provenienza") or "").strip(),
            "temperatura_servizio": str(data.get("temperatura_servizio") or "").strip(),
            "abbinamenti": str(data.get("abbinamenti") or "").strip(),
            "beva_da": _clean_int(data.get("beva_da")),
            "beva_a": _clean_int(data.get("beva_a")),
            "note": str(data.get("note") or "").strip(),
            "storia": str(data.get("storia") or "").strip(),
            "canzone": canzone_clean,
            "youtube_url": build_youtube_url(canzone_clean, str(data.get("youtube_url") or "")),
            "prezzo_indicativo": _clean_price(data.get("prezzo_indicativo")),
        }
        return cleaned, None
    except Exception as e:
        return None, f"Impossibile analizzare l'etichetta: {e}"


def analizza_etichetta_safe(filename: str, image_bytes: bytes, back_image_bytes: bytes | None = None) -> dict:
    """Wrapper thread-safe per analisi batch: non solleva mai eccezioni."""
    dati, err = analizza_etichetta(image_bytes, back_image_bytes=back_image_bytes)
    if dati:
        return {
            "filename": filename,
            "ok": True,
            "dati": dati,
            "errore": None,
            "image_bytes": image_bytes,
        }
    return {
        "filename": filename,
        "ok": False,
        "dati": {
            "nome": "",
            "azienda": "",
            "annata": "",
            "vitigno": "",
            "gradi": "",
            "formato": "0.75",
            "tipo_cat": "⚠️ DA CATALOGARE",
            "tipo_vino": "Fermo",
            "zucchero": "N.S.",
            "provenienza": "",
            "temperatura_servizio": "",
            "abbinamenti": "",
            "beva_da": None,
            "beva_a": None,
            "note": "",
            "storia": "",
            "canzone": "",
            "youtube_url": "",
            "prezzo_indicativo": 0.0,
        },
        "errore": err or "Errore sconosciuto",
        "image_bytes": image_bytes,
    }


PROMPT_COMPLETA_VINO = """Sei un sommelier esperto e appassionato di musica con conoscenza approfondita di vini, cantine, denominazioni DOC/DOCG/IGT e distillati italiani e internazionali.
Ti fornisco i dati attualmente presenti di una bottiglia (ed eventualmente le foto dell'etichetta frontale e/o della retro-etichetta). Leggi attentamente tutte le informazioni visibili anche sulla retro-etichetta e cerca le informazioni enologiche più accurate su questo vino. Restituisci SOLO un oggetto JSON valido (senza markdown, senza ```json) con questi campi esatti:
{
  "azienda": "Nome della cantina / produttore",
  "annata": "Anno a 4 cifre solo se certo o leggibile dalla foto, altrimenti stringa vuota",
  "vitigno": "Vitigno/i principali (es. Sangiovese 100% oppure Nebbiolo)",
  "gradi": "Gradazione alcolica tipica solo numero (es. 14.0) oppure stringa vuota",
  "formato": "Formato in litri solo numero (es. 0.75)",
  "tipo_cat": "Uno tra: Rossi, Bianchi, Spumanti, Champagne, Frizzanti, Liquori, Birre, Altro",
  "tipo_vino": "Uno tra: Fermo, Mosso, Frizzante, Metodo Classico, Charmat, Passito",
  "zucchero": "Uno tra: N.S., Pas Dosé, Extra Brut, Brut, Extra Dry, Dry, Demi Sec, Dolce",
  "provenienza": "Regione, Nazione (es. Toscana, Italia)",
  "temperatura_servizio": "Es. 16-18 °C",
  "abbinamenti": "2-3 abbinamenti gastronomici brevi separati da virgola",
  "beva_da": 2024,
  "beva_a": 2032,
  "note": "Breve nota degustativa e profilo organolettico integrando eventuali info lette dal retro etichetta (max 2 frasi, in italiano)",
  "storia": "Storia della cantina, del territorio e/o curiosità storiche su questo specifico vino recuperate da fonti affidabili (2-4 frasi coinvolgenti per gli ospiti, in italiano)",
  "canzone": "Artista - Titolo di una canzone famosa e reale che si abbina perfettamente alla degustazione di questo vino (es. Lucio Dalla - Caruso)",
  "prezzo_indicativo": 25.0
}
Per prezzo_indicativo cerca il prezzo medio indicativo in euro in enoteca/online in Italia per questo vino e annata (solo numero, es. 28.5, oppure 0 se non trovabile).
Non inventare annate a caso se non sono note. Se un campo non è determinabile con ragionevole certezza, lascia stringa vuota "" (o null per beva_da/beva_a, 0 per prezzo_indicativo)."""


def _call_gemini_parts(parts: list, api_key: str, use_search: bool = False) -> dict:
    last_err = None
    # Se use_search=True tenta prima con Google Search Grounding (senza responseMimeType) poi fallback standard
    attempts = []
    for model in ("gemini-flash-latest", "gemini-3-flash-preview", "gemini-flash-lite-latest"):
        if use_search:
            attempts.append((model, True))
        attempts.append((model, False))

    for model, with_search in attempts:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        gen_cfg = {"temperature": 0.2}
        if not with_search:
            gen_cfg["responseMimeType"] = "application/json"
        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": gen_cfg,
        }
        if with_search:
            payload["tools"] = [{"google_search": {}}]
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=35) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            cand_parts = body["candidates"][0]["content"].get("parts", [])
            text = "".join(p.get("text", "") for p in cand_parts if isinstance(p, dict))
            return _extract_json(text)
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:220]
            except Exception:
                err_body = ""
            last_err = f"{model}{'+search' if with_search else ''} HTTP {e.code}: {err_body or e.reason}"
            continue
        except Exception as e:
            last_err = f"{model}{'+search' if with_search else ''}: {e}"
            continue
    raise RuntimeError(f"Gemini errore: {last_err}")


def completa_dati_vino(vino: dict, image_bytes: bytes | None = None, back_image_bytes: bytes | None = None) -> tuple[dict | None, str | None]:
    """Cerca informazioni enologiche su un vino esistente (usando anche fronte e/o retro etichetta) per compilare i campi mancanti."""
    gemini_key = _get_key("GEMINI_API_KEY")
    openai_key = _get_key("OPENAI_API_KEY")
    if not gemini_key and not openai_key:
        return (
            None,
            "Chiave AI non configurata. Imposta la variabile d'ambiente `GEMINI_API_KEY` (o `OPENAI_API_KEY`) su Coolify.",
        )

    nome = str(vino.get("nome") or "").strip()
    azienda = str(vino.get("azienda") or "").strip()
    annata = str(vino.get("annata") or "").strip()
    if not nome and not azienda and not image_bytes and not back_image_bytes:
        return None, "Inserisci almeno il Nome o la Cantina prima di cercare con l'IA."

    info_lines = [
        f"- Nome: {nome}" if nome else "",
        f"- Cantina / Produttore: {azienda}" if azienda else "",
        f"- Annata: {annata}" if annata else "",
        f"- Vitigno attuale: {vino.get('vitigno')}" if vino.get("vitigno") else "",
        f"- Categoria attuale: {vino.get('tipo_cat')}" if vino.get("tipo_cat") else "",
        f"- Provenienza attuale: {vino.get('provenienza')}" if vino.get("provenienza") else "",
    ]
    scheda_txt = "\n".join(x for x in info_lines if x)
    prompt_finale = f"{PROMPT_COMPLETA_VINO}\n\nDati attualmente presenti della bottiglia:\n{scheda_txt}"

    try:
        b64_imgs = []
        if image_bytes:
            b64_imgs.append(_prepare_jpeg_b64(image_bytes))
        if back_image_bytes:
            b64_imgs.append(_prepare_jpeg_b64(back_image_bytes))
        if gemini_key:
            parts = [{"text": prompt_finale}]
            for b64_img in b64_imgs:
                parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64_img}})
            data = _call_gemini_parts(parts, gemini_key, use_search=True)
        else:
            content = [{"type": "text", "text": prompt_finale}]
            for b64_img in b64_imgs:
                content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}})
            url = "https://api.openai.com/v1/chat/completions"
            payload = {
                "model": "gpt-4o-mini",
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": content}],
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {openai_key}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            data = _extract_json(body["choices"][0]["message"]["content"])

        def _clean_int(val):
            try:
                iv = int(str(val).strip())
                return iv if 1900 <= iv <= 2100 else None
            except Exception:
                return None

        def _clean_price(val):
            try:
                if val is None or val == "":
                    return 0.0
                if isinstance(val, (int, float)):
                    return round(max(0.0, float(val)), 2)
                s = str(val).replace("€", "").replace(",", ".").strip()
                nums = re.findall(r"\d+(?:\.\d+)?", s)
                if not nums:
                    return 0.0
                if len(nums) >= 2 and ("-" in s or "–" in s):
                    return round((float(nums[0]) + float(nums[1])) / 2.0, 2)
                return round(max(0.0, float(nums[0])), 2)
            except Exception:
                return 0.0

        canzone_clean = str(data.get("canzone") or "").strip()
        cleaned = {
            "azienda": str(data.get("azienda") or "").strip(),
            "annata": str(data.get("annata") or "").strip(),
            "vitigno": str(data.get("vitigno") or "").strip(),
            "gradi": str(data.get("gradi") or "").replace("%", "").strip(),
            "formato": str(data.get("formato") or "").strip(),
            "tipo_cat": str(data.get("tipo_cat") or "").strip(),
            "tipo_vino": str(data.get("tipo_vino") or "").strip(),
            "zucchero": str(data.get("zucchero") or "").strip(),
            "provenienza": str(data.get("provenienza") or "").strip(),
            "temperatura_servizio": str(data.get("temperatura_servizio") or "").strip(),
            "abbinamenti": str(data.get("abbinamenti") or "").strip(),
            "beva_da": _clean_int(data.get("beva_da")),
            "beva_a": _clean_int(data.get("beva_a")),
            "note": str(data.get("note") or "").strip(),
            "storia": str(data.get("storia") or "").strip(),
            "canzone": canzone_clean,
            "youtube_url": build_youtube_url(canzone_clean, str(data.get("youtube_url") or "")),
            "prezzo_indicativo": _clean_price(data.get("prezzo_indicativo")),
        }
        return cleaned, None
    except Exception as e:
        return None, f"Impossibile cercare le informazioni con IA: {e}"


def _build_cantina_context(vini: list[dict], nome_cantina: str, anno_corrente: int, mostra_prezzi: bool = True) -> str:
    """Costruisce un riepilogo strutturato e compatto della cantina per il Sommelier IA."""
    attivi = [
        v for v in vini
        if int(str(v.get("qta") or 0).split()[0] or 0) > 0
        and v.get("tipo_cat") != "Provati"
        and not str(v.get("nome") or "").startswith("[Sede:")
    ]
    tot_bott = sum(int(str(v.get("qta") or 0).split()[0] or 0) for v in attivi)

    # Conteggio per categoria e sede
    per_cat: dict[str, int] = {}
    per_sede: dict[str, int] = {}
    in_scadenza = []
    for v in attivi:
        q = int(str(v.get("qta") or 0).split()[0] or 0)
        cat = str(v.get("tipo_cat") or "Altro")
        sede = str(v.get("luogo") or "Senza sede")
        per_cat[cat] = per_cat.get(cat, 0) + q
        per_sede[sede] = per_sede.get(sede, 0) + q
        ba = v.get("beva_a")
        try:
            ba_int = int(ba) if ba else 0
        except Exception:
            ba_int = 0
        if 1900 <= ba_int <= anno_corrente + 1:
            in_scadenza.append(v)

    lines = [
        f"CANTINA: {nome_cantina or 'La Mia Cantina'} | ANNO CORRENTE: {anno_corrente}",
        f"TOTALE: {len(attivi)} etichette disponibili, {tot_bott} bottiglie totali.",
        "PER CATEGORIA: " + (", ".join(f"{k}: {val} bott." for k, val in sorted(per_cat.items(), key=lambda x: -x[1])) or "nessuna"),
        "PER SEDE: " + (", ".join(f"{k}: {val} bott." for k, val in sorted(per_sede.items(), key=lambda x: -x[1])) or "nessuna"),
        f"VINI VICINI O OLTRE FINE BEVA (<= {anno_corrente + 1}): {len(in_scadenza)}",
        "",
        "ELENCO VINI PRESENTI IN CANTINA:",
    ]

    # Limite ampio (fino a 350 etichette) con priorità ai vini con beva_a più vicina
    def _sort_key(item):
        try:
            ba = int(item.get("beva_a") or 9999)
        except Exception:
            ba = 9999
        return (ba if ba >= 1900 else 9999, str(item.get("nome") or "").lower())

    for v in sorted(attivi, key=_sort_key)[:350]:
        parts = [f"- {v.get('nome', '')}"]
        if v.get("azienda"):
            parts.append(f"({v['azienda']})")
        if v.get("annata"):
            parts.append(f"[{v['annata']}]")
        parts.append(f"| Cat: {v.get('tipo_cat') or 'N.D.'}")
        parts.append(f"| Qta: {v.get('qta', 0)}")
        if v.get("vitigno"):
            parts.append(f"| Vitigno: {v['vitigno']}")
        if v.get("formato"):
            parts.append(f"| Fmt: {v['formato']}")
        if v.get("luogo"):
            loc = v["luogo"] + (f" ({v['collocazione']})" if v.get("collocazione") else "")
            parts.append(f"| Sede: {loc}")
        if v.get("beva_da") or v.get("beva_a"):
            parts.append(f"| Beva: {v.get('beva_da') or '?'}–{v.get('beva_a') or '?'}")
        if mostra_prezzi and v.get("prezzo"):
            try:
                pr = float(str(v["prezzo"]).replace(",", "."))
                if pr > 0:
                    parts.append(f"| € {pr:.2f}")
            except Exception:
                pass
        if v.get("abbinamenti"):
            parts.append(f"| Abbin: {str(v['abbinamenti'])[:80]}")
        if v.get("note"):
            parts.append(f"| Note: {str(v['note'])[:90]}")
        lines.append(" ".join(parts))

    return "\n".join(lines)


def chat_sommelier_cantina(
    domanda: str,
    vini: list[dict],
    history: list[dict] | None = None,
    nome_cantina: str = "",
    anno_corrente: int | None = None,
    mostra_prezzi: bool = True,
) -> tuple[str | None, str | None]:
    """Chat Sommelier IA che analizza i vini reali presenti in cantina e risponde in italiano."""
    import datetime as _dt

    gemini_key = _get_key("GEMINI_API_KEY")
    openai_key = _get_key("OPENAI_API_KEY")
    if not gemini_key and not openai_key:
        return None, "Chiave AI non configurata (`GEMINI_API_KEY` o `OPENAI_API_KEY`)."

    anno = anno_corrente or _dt.date.today().year
    contesto = _build_cantina_context(vini, nome_cantina, anno, mostra_prezzi=mostra_prezzi)

    system_prompt = (
        "Sei il Sommelier IA personale di CantinaPro. Rispondi sempre in italiano, in modo chiaro, concreto, elegante e utile.\n"
        "REGOLE FONDAMENTALI:\n"
        "1. Basati ESCLUSIVAMENTE sui vini realmente presenti nell'inventario fornito sotto (non inventare bottiglie non presenti).\n"
        "2. Quando suggerisci un vino della cantina, cita sempre Nome, Cantina, Annata, Quantità e Sede (se presente).\n"
        "3. Per i vini da bere presto/in scadenza, considera sia la finestra di beva (Beva DA–A) sia l'annata e la tipologia (es. bianchi/rosati/bollicine giovani oltre 3-5 anni vanno bevuti prima dei grandi rossi da invecchiamento).\n"
        "4. Usa elenchi puntati puliti e brevi, facili da leggere anche da smartphone.\n\n"
        f"{contesto}"
    )

    hist = (history or [])[-10:]

    try:
        if gemini_key:
            contents = []
            for m in hist:
                role = "user" if m.get("role") == "user" else "model"
                txt = str(m.get("content") or "").strip()
                if txt:
                    contents.append({"role": role, "parts": [{"text": txt}]})
            contents.append({"role": "user", "parts": [{"text": domanda}]})

            last_err = None
            for model in ("gemini-flash-latest", "gemini-3-flash-preview", "gemini-flash-lite-latest"):
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
                payload = {
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                    "generationConfig": {"temperature": 0.4},
                }
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=35) as resp:
                        body = json.loads(resp.read().decode("utf-8"))
                    cand_parts = body["candidates"][0]["content"].get("parts", [])
                    reply = "".join(p.get("text", "") for p in cand_parts if isinstance(p, dict)).strip()
                    if reply:
                        return reply, None
                except urllib.error.HTTPError as e:
                    try:
                        err_body = e.read().decode("utf-8", errors="ignore")[:220]
                    except Exception:
                        err_body = ""
                    last_err = f"{model} HTTP {e.code}: {err_body or e.reason}"
                    continue
                except Exception as e:
                    last_err = f"{model}: {e}"
                    continue
            return None, f"Errore Sommelier IA: {last_err}"

        # Fallback OpenAI
        messages = [{"role": "system", "content": system_prompt}]
        for m in hist:
            role = "user" if m.get("role") == "user" else "assistant"
            txt = str(m.get("content") or "").strip()
            if txt:
                messages.append({"role": role, "content": txt})
        messages.append({"role": "user", "content": domanda})
        url = "https://api.openai.com/v1/chat/completions"
        payload = {"model": "gpt-4o-mini", "temperature": 0.4, "messages": messages}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {openai_key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=35) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"].strip(), None
    except Exception as e:
        return None, f"Errore Sommelier IA: {e}"
