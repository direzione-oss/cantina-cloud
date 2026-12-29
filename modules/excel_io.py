# -*- coding: utf-8 -*-
"""
modules/excel_io.py — Import / Export Excel (.xlsx) e CSV per CantinaPro
"""
import csv
import io
from io import BytesIO
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment


EXPORT_HEADERS = [
    ("nome", "Nome Vino"),
    ("azienda", "Cantina / Produttore"),
    ("annata", "Annata"),
    ("tipo_cat", "Categoria"),
    ("vitigno", "Vitigno"),
    ("tipo_vino", "Tipo Vino"),
    ("zucchero", "Zucchero"),
    ("gradi", "Gradi %"),
    ("formato", "Formato"),
    ("luogo", "Sede"),
    ("collocazione", "Posizione"),
    ("qta", "Quantità"),
    ("soglia_minima", "Soglia Minima"),
    ("prezzo", "Prezzo Acquisto (€)"),
    ("prezzo_vendita", "Prezzo Carta/Vendita (€)"),
    ("beva_da", "Beva Da (Anno)"),
    ("beva_a", "Beva A (Anno)"),
    ("temperatura_servizio", "Temp. Servizio"),
    ("abbinamenti", "Abbinamenti"),
    ("provenienza", "Provenienza / Fonte"),
    ("canzone", "Canzone Degustazione"),
    ("youtube_url", "Link YouTube"),
    ("note", "Note"),
    ("giudizio", "Giudizio"),
]

# Sinonimi flessibili per importazione da fogli Excel/CSV dei clienti
COL_ALIASES = {
    "nome": ["nome", "nome vino", "vino", "etichetta", "denominazione", "prodotto", "name"],
    "azienda": ["azienda", "cantina", "produttore", "cantina / produttore", "produttore/cantina", "producer", "winery"],
    "annata": ["annata", "anno", "vintage", "year"],
    "tipo_cat": ["categoria", "tipo_cat", "tipologia", "cat", "category"],
    "vitigno": ["vitigno", "vitigni", "uvaggio", "uva", "grape"],
    "tipo_vino": ["tipo vino", "tipo_vino", "stile"],
    "zucchero": ["zucchero", "zuccheri", "dosaggio"],
    "gradi": ["gradi", "gradi %", "alcol", "gradazione", "abv"],
    "formato": ["formato", "bottiglia", "cl", "litri", "size"],
    "luogo": ["sede", "luogo", "cantina/sede", "stanza", "location"],
    "collocazione": ["posizione", "collocazione", "scaffale", "ripiano", "rack"],
    "qta": ["quantità", "quantita", "qta", "qty", "bottiglie", "pezzi", "pz", "giacenza"],
    "soglia_minima": ["soglia minima", "soglia_minima", "soglia", "minimo", "riordino"],
    "prezzo": ["prezzo", "prezzo acquisto", "prezzo acquisto (€)", "costo", "valore", "price"],
    "prezzo_vendita": ["prezzo vendita", "prezzo carta", "prezzo carta/vendita (€)", "prezzo_vendita", "listino"],
    "beva_da": ["beva da", "beva da (anno)", "beva_da", "da anno"],
    "beva_a": ["beva a", "beva a (anno)", "beva_a", "entro anno"],
    "temperatura_servizio": ["temp. servizio", "temperatura", "temperatura_servizio", "servizio"],
    "abbinamenti": ["abbinamenti", "abbinamento", "pairing"],
    "provenienza": ["provenienza", "provenienza / fonte", "regione", "fonte", "regalo"],
    "canzone": ["canzone", "canzone degustazione", "musica", "brano", "song"],
    "youtube_url": ["youtube", "link youtube", "youtube_url", "url youtube"],
    "note": ["note", "descrizione", "commenti"],
    "giudizio": ["giudizio", "voto", "recensione"],
}


def _style_header_row(ws):
    fill = PatternFill(start_color="8B1A1A", end_color="8B1A1A", fill_type="solid")
    font = Font(color="FFFFFF", bold=True, size=10)
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"


def _autofit(ws):
    for col in ws.columns:
        max_len = 10
        col_letter = col[0].column_letter
        for cell in col:
            val = str(cell.value or "")
            if len(val) > max_len:
                max_len = min(len(val), 42)
        ws.column_dimensions[col_letter].width = max_len + 3


def export_cantina_excel(vini: list[dict], mignon: list[dict], movimenti: list[dict] | None = None, include_costi: bool = True) -> bytes:
    wb = openpyxl.Workbook()
    headers = [h for h in EXPORT_HEADERS if include_costi or h[0] != "prezzo"]

    # Foglio 1: Vini
    ws_v = wb.active
    ws_v.title = "Vini"
    ws_v.append([lbl for _, lbl in headers])
    _style_header_row(ws_v)
    for v in vini:
        if str(v.get("nome", "")).startswith("[Sede:"):
            continue
        ws_v.append([v.get(k, "") for k, _ in headers])
    _autofit(ws_v)

    # Foglio 2: Mignon
    ws_m = wb.create_sheet("Mignon")
    ws_m.append([lbl for _, lbl in headers])
    _style_header_row(ws_m)
    for m in mignon:
        ws_m.append([m.get(k, "") for k, _ in headers])
    _autofit(ws_m)

    # Foglio 3: Movimenti
    if movimenti is not None:
        ws_mov = wb.create_sheet("Movimenti")
        mov_cols = ["Data", "Vino", "Tipo", "Variazione", "Qta Dopo", "Note", "Utente"]
        if include_costi:
            mov_cols.insert(5, "Prezzo Unit. (€)")
        ws_mov.append(mov_cols)
        _style_header_row(ws_mov)
        for mv in movimenti:
            row = [
                str(mv.get("created_at", ""))[:16].replace("T", " "),
                mv.get("vino_nome", ""),
                mv.get("tipo", ""),
                mv.get("delta", 0),
                mv.get("qta_dopo", 0),
                mv.get("note", ""),
                mv.get("utente_email", ""),
            ]
            if include_costi:
                row.insert(5, mv.get("prezzo_unit", 0))
            ws_mov.append(row)
        _autofit(ws_mov)

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_template_excel() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Import_Vini"
    ws.append([lbl for _, lbl in EXPORT_HEADERS])
    _style_header_row(ws)
    ws.append([
        "Barolo DOCG Cannubi", "Marchesi di Barolo", "2019", "Rossi", "Nebbiolo",
        "Fermo", "N.S.", "14.5", "0.75 L (Standard)", "Casa Principale", "Scaffale A1",
        6, 2, 48.0, 95.0, 2024, 2034, "18 °C", "Brasati, selvaggina, formaggi stagionati",
        "Piemonte", "Paolo Conte - Via con me", "https://www.youtube.com/results?search_query=Paolo+Conte+Via+con+me", "Ottima annata", ""
    ])
    _autofit(ws)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _map_headers(raw_headers: list[str]) -> dict[int, str]:
    mapping = {}
    for idx, h in enumerate(raw_headers):
        norm = str(h or "").strip().lower()
        for field, aliases in COL_ALIASES.items():
            if norm in aliases:
                mapping[idx] = field
                break
    return mapping


def _to_float(val) -> float:
    try:
        return float(str(val).replace("€", "").replace(",", ".").strip())
    except Exception:
        return 0.0


def _to_int(val, default: int = 0) -> int:
    try:
        return int(float(str(val).replace(",", ".").strip()))
    except Exception:
        return default


def _to_year(val) -> int | None:
    try:
        y = int(float(str(val).strip()))
        return y if 1900 <= y <= 2100 else None
    except Exception:
        return None


def parse_import_file(uploaded_file) -> tuple[list[dict], str | None]:
    """Legge un file .xlsx o .csv e ritorna (lista_vini, errore_str)."""
    fname = (uploaded_file.name or "").lower()
    raw_bytes = uploaded_file.getvalue()
    rows = []

    try:
        if fname.endswith(".csv"):
            text = raw_bytes.decode("utf-8-sig", errors="replace")
            sample = text[:2048]
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample.strip() else csv.excel
            reader = csv.reader(io.StringIO(text), dialect)
            rows = list(reader)
        elif fname.endswith(".xlsx"):
            wb = openpyxl.load_workbook(BytesIO(raw_bytes), data_only=True)
            ws = wb.active
            rows = [[cell for cell in r] for r in ws.iter_rows(values_only=True)]
        else:
            return [], "Formato non supportato. Carica un file .xlsx o .csv."
    except Exception as e:
        return [], f"Errore lettura file: {e}"

    if len(rows) < 2:
        return [], "Il file non contiene righe di dati (servono intestazioni + almeno 1 vino)."

    col_map = _map_headers(rows[0])
    if "nome" not in col_map.values():
        return [], "Colonna 'Nome Vino' non trovata. Scarica il template Excel per vedere le intestazioni attese."

    parsed = []
    for r in rows[1:]:
        if not any(cell is not None and str(cell).strip() for cell in r):
            continue
        item = {
            "nome": "",
            "azienda": "",
            "annata": "",
            "tipo_cat": "⚠️ DA CATALOGARE",
            "vitigno": "",
            "tipo_vino": "Fermo",
            "zucchero": "N.S.",
            "gradi": "",
            "formato": "0.75 L (Standard)",
            "luogo": "Casa Principale",
            "collocazione": "",
            "qta": 1,
            "soglia_minima": 0,
            "prezzo": 0.0,
            "prezzo_vendita": 0.0,
            "beva_da": None,
            "beva_a": None,
            "temperatura_servizio": "",
            "abbinamenti": "",
            "provenienza": "",
            "canzone": "",
            "youtube_url": "",
            "note": "",
            "giudizio": "",
        }
        for idx, field in col_map.items():
            if idx >= len(r) or r[idx] is None:
                continue
            val = r[idx]
            if field in ("prezzo", "prezzo_vendita"):
                item[field] = _to_float(val)
            elif field in ("qta", "soglia_minima"):
                item[field] = max(0, _to_int(val, 1 if field == "qta" else 0))
            elif field in ("beva_da", "beva_a"):
                item[field] = _to_year(val)
            else:
                s = str(val).strip()
                if s:
                    item[field] = s
        if item["nome"]:
            parsed.append(item)

    if not parsed:
        return [], "Nessun vino valido trovato nel file."
    return parsed, None
