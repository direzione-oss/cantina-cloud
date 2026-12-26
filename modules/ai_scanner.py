# -*- coding: utf-8 -*-
"""
modules/ai_scanner.py — Scansione Etichetta Vino con AI Vision (Gemini / OpenAI)
Usa solo libreria standard Python (urllib) + Pillow.
"""
import os
import re
import json
import base64
import urllib.request
import urllib.error
from io import BytesIO
from PIL import Image, ImageOps
import streamlit as st


PROMPT_ETICHETTA = """Sei un sommelier esperto. Analizza l'immagine di questa etichetta di vino/distillato e restituisci SOLO un oggetto JSON valido (senza markdown, senza ```json) con questi campi esatti:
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
  "note": "Breve nota degustativa (max 1 frase)",
  "storia": "Breve storia e curiosità sulla cantina, sul territorio o su questo vino (2-3 frasi coinvolgenti per l'ospite, in italiano)",
  "prezzo_indicativo": 25.0
}
Per prezzo_indicativo inserisci il prezzo medio indicativo in euro in enoteca/online per questo formato (solo numero, oppure 0 se non determinabile).
Se un campo non è leggibile o determinabile, usa stringa vuota "" (o null per beva_da/beva_a, 0 per prezzo_indicativo)."""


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


def _call_gemini(b64_img: str, api_key: str) -> dict:
    last_err = None
    for model in ("gemini-flash-latest", "gemini-3-flash-preview", "gemini-flash-lite-latest"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": PROMPT_ETICHETTA},
                        {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                    ]
                }
            ],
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
            with urllib.request.urlopen(req, timeout=30) as resp:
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


def _call_openai(b64_img: str, api_key: str) -> dict:
    url = "https://api.openai.com/v1/chat/completions"
    payload = {
        "model": "gpt-4o-mini",
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT_ETICHETTA},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"},
                    },
                ],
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
    with urllib.request.urlopen(req, timeout=25) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    text = body["choices"][0]["message"]["content"]
    return _extract_json(text)


def analizza_etichetta(image_bytes: bytes) -> tuple[dict | None, str | None]:
    """Analizza una foto etichetta e ritorna (dati_dict, errore_str)."""
    gemini_key = _get_key("GEMINI_API_KEY")
    openai_key = _get_key("OPENAI_API_KEY")
    if not gemini_key and not openai_key:
        return (
            None,
            "Chiave AI non configurata. Imposta la variabile d'ambiente `GEMINI_API_KEY` (o `OPENAI_API_KEY`) su Coolify.",
        )
    try:
        b64_img = _prepare_jpeg_b64(image_bytes)
        if gemini_key:
            data = _call_gemini(b64_img, gemini_key)
        else:
            data = _call_openai(b64_img, openai_key)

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
            "prezzo_indicativo": _clean_price(data.get("prezzo_indicativo")),
        }
        return cleaned, None
    except Exception as e:
        return None, f"Impossibile analizzare l'etichetta: {e}"


def analizza_etichetta_safe(filename: str, image_bytes: bytes) -> dict:
    """Wrapper thread-safe per analisi batch: non solleva mai eccezioni."""
    dati, err = analizza_etichetta(image_bytes)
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
            "prezzo_indicativo": 0.0,
        },
        "errore": err or "Errore sconosciuto",
        "image_bytes": image_bytes,
    }


PROMPT_COMPLETA_VINO = """Sei un sommelier esperto con conoscenza approfondita di vini, cantine, denominazioni DOC/DOCG/IGT e distillati italiani e internazionali.
Ti fornisco i dati attualmente presenti di una bottiglia (ed eventualmente la sua foto). Cerca le informazioni enologiche più accurate su questo vino e restituisci SOLO un oggetto JSON valido (senza markdown, senza ```json) con questi campi esatti:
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
  "note": "Breve nota degustativa e profilo organolettico (max 2 frasi, in italiano)",
  "storia": "Storia della cantina, del territorio e/o curiosità storiche su questo specifico vino recuperate da fonti affidabili (2-4 frasi coinvolgenti per gli ospiti, in italiano)",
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


def completa_dati_vino(vino: dict, image_bytes: bytes | None = None) -> tuple[dict | None, str | None]:
    """Cerca informazioni enologiche su un vino esistente per compilare i campi mancanti."""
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
    if not nome and not azienda and not image_bytes:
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
        b64_img = _prepare_jpeg_b64(image_bytes) if image_bytes else None
        if gemini_key:
            parts = [{"text": prompt_finale}]
            if b64_img:
                parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64_img}})
            data = _call_gemini_parts(parts, gemini_key, use_search=True)
        else:
            content = [{"type": "text", "text": prompt_finale}]
            if b64_img:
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
            "prezzo_indicativo": _clean_price(data.get("prezzo_indicativo")),
        }
        return cleaned, None
    except Exception as e:
        return None, f"Impossibile cercare le informazioni con IA: {e}"
