"""
supabase_client.py — CantinaPro SaaS (Persistenza SQLite + Storage Locale VPS)
Client database locale con supporto multi-tenant, autenticazione custom, CRUD e immagini.
"""
import os
import json
import shutil
import sqlite3
import hashlib
import secrets
import datetime
import bcrypt
import streamlit as st

BUCKET = "cantina-images"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SEED_DIR = os.path.join(BASE_DIR, "seed_storage")
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(BASE_DIR, "storage"))
IMAGES_DIR = os.path.join(DATA_DIR, "images")
DB_PATH = os.path.join(DATA_DIR, "cantina.db")
STATIC_DIR = os.path.join(BASE_DIR, "static")


def _ensure_storage():
    """Inizializza la cartella storage persistente copiando i dati seed al primo avvio."""
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(os.path.join(IMAGES_DIR, "vini"), exist_ok=True)
    os.makedirs(os.path.join(IMAGES_DIR, "mignon"), exist_ok=True)

    # Se esiste seed_storage (nel container Docker), copia DB e immagini mancanti
    if os.path.exists(SEED_DIR) and os.path.abspath(SEED_DIR) != os.path.abspath(DATA_DIR):
        seed_db = os.path.join(SEED_DIR, "cantina.db")
        if os.path.exists(seed_db) and not os.path.exists(DB_PATH):
            shutil.copy2(seed_db, DB_PATH)
        seed_imgs = os.path.join(SEED_DIR, "images")
        if os.path.exists(seed_imgs):
            for root, _, files in os.walk(seed_imgs):
                rel = os.path.relpath(root, seed_imgs)
                target_dir = os.path.join(IMAGES_DIR, rel) if rel != "." else IMAGES_DIR
                os.makedirs(target_dir, exist_ok=True)
                for fn in files:
                    src_f = os.path.join(root, fn)
                    dst_f = os.path.join(target_dir, fn)
                    if not os.path.exists(dst_f):
                        shutil.copy2(src_f, dst_f)

    # Assicura che /app/static punti a IMAGES_DIR per lo static serving di Streamlit
    if not os.path.exists(STATIC_DIR):
        try:
            os.symlink(IMAGES_DIR, STATIC_DIR, target_is_directory=True)
        except Exception:
            pass


def _get_conn() -> sqlite3.Connection:
    _ensure_storage()
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    return conn


def _normalize_foto_url(url: str) -> str:
    if not url:
        return ""
    if "/cantina-images/" in url:
        rel = url.split("/cantina-images/")[1].split("?")[0]
        return f"/app/static/{rel}"
    return url


def _ensure_column(conn: sqlite3.Connection, table: str, col: str, col_def: str):
    existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")


def _init_db():
    with _get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS tenants (
            id TEXT PRIMARY KEY,
            nome TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            ruolo TEXT DEFAULT 'admin',
            attivo INTEGER DEFAULT 1,
            piano TEXT DEFAULT 'base',
            portale_attivo INTEGER DEFAULT 0,
            portale_slug TEXT UNIQUE,
            logo_url TEXT DEFAULT '',
            telefono TEXT DEFAULT '',
            note_admin TEXT DEFAULT '',
            created_at TEXT,
            sito_web TEXT DEFAULT '',
            reset_token TEXT,
            reset_token_expires TEXT,
            trial_expires_at TEXT,
            login_attempts INTEGER DEFAULT 0,
            login_blocked_until TEXT,
            stripe_customer_id TEXT DEFAULT '',
            stripe_subscription_id TEXT DEFAULT '',
            novita_lette TEXT DEFAULT '[]'
        );

        CREATE TABLE IF NOT EXISTS vini (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id TEXT NOT NULL,
            nome TEXT DEFAULT '',
            azienda TEXT DEFAULT '',
            provenienza TEXT DEFAULT '',
            luogo TEXT DEFAULT '',
            collocazione TEXT DEFAULT '',
            annata TEXT DEFAULT '',
            gradi TEXT DEFAULT '',
            formato TEXT DEFAULT '0.75 L',
            vitigno TEXT DEFAULT '',
            tipo_vino TEXT DEFAULT '',
            zucchero TEXT DEFAULT '',
            prezzo REAL DEFAULT 0,
            qta INTEGER DEFAULT 0,
            foto_url TEXT DEFAULT '',
            note TEXT DEFAULT '',
            giudizio TEXT DEFAULT '',
            tipo_cat TEXT DEFAULT '',
            cat_origine TEXT DEFAULT '',
            created_at TEXT,
            soglia_minima INTEGER DEFAULT 0,
            beva_da INTEGER,
            beva_a INTEGER,
            prezzo_vendita REAL DEFAULT 0,
            temperatura_servizio TEXT DEFAULT '',
            abbinamenti TEXT DEFAULT '',
            storia TEXT DEFAULT '',
            foto_retro_url TEXT DEFAULT '',
            canzone TEXT DEFAULT '',
            youtube_url TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS mignon (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id TEXT NOT NULL,
            nome TEXT DEFAULT '',
            azienda TEXT DEFAULT '',
            provenienza TEXT DEFAULT '',
            luogo TEXT DEFAULT '',
            collocazione TEXT DEFAULT '',
            annata TEXT DEFAULT '',
            gradi TEXT DEFAULT '',
            formato TEXT DEFAULT '',
            vitigno TEXT DEFAULT '',
            tipo_vino TEXT DEFAULT '',
            zucchero TEXT DEFAULT '',
            prezzo REAL DEFAULT 0,
            qta INTEGER DEFAULT 0,
            foto_url TEXT DEFAULT '',
            note TEXT DEFAULT '',
            giudizio TEXT DEFAULT '',
            tipo_cat TEXT DEFAULT '',
            cat_origine TEXT DEFAULT '',
            created_at TEXT,
            storia TEXT DEFAULT '',
            foto_retro_url TEXT DEFAULT '',
            canzone TEXT DEFAULT '',
            youtube_url TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS sedi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id TEXT NOT NULL,
            nome TEXT NOT NULL,
            created_at TEXT,
            UNIQUE(tenant_id, nome)
        );

        CREATE TABLE IF NOT EXISTS movimenti (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id TEXT NOT NULL,
            vino_id INTEGER,
            vino_nome TEXT DEFAULT '',
            tipo TEXT NOT NULL,
            delta INTEGER NOT NULL,
            qta_dopo INTEGER DEFAULT 0,
            prezzo_unit REAL DEFAULT 0,
            note TEXT DEFAULT '',
            utente_email TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS staff_users (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            nome TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            ruolo_interno TEXT DEFAULT 'sommelier',
            attivo INTEGER DEFAULT 1,
            login_attempts INTEGER DEFAULT 0,
            login_blocked_until TEXT,
            created_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_vini_tenant ON vini(tenant_id);
        CREATE INDEX IF NOT EXISTS idx_mignon_tenant ON mignon(tenant_id);
        CREATE INDEX IF NOT EXISTS idx_tenants_email ON tenants(email);
        CREATE INDEX IF NOT EXISTS idx_tenants_slug ON tenants(portale_slug);
        CREATE INDEX IF NOT EXISTS idx_sedi_tenant ON sedi(tenant_id);
        CREATE INDEX IF NOT EXISTS idx_movimenti_tenant ON movimenti(tenant_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_staff_tenant ON staff_users(tenant_id);
        """)

        # Migrazioni incrementali sicure per DB esistenti
        for col, cdef in (
            ("soglia_minima", "INTEGER DEFAULT 0"),
            ("beva_da", "INTEGER"),
            ("beva_a", "INTEGER"),
            ("prezzo_vendita", "REAL DEFAULT 0"),
            ("temperatura_servizio", "TEXT DEFAULT ''"),
            ("abbinamenti", "TEXT DEFAULT ''"),
            ("storia", "TEXT DEFAULT ''"),
            ("foto_retro_url", "TEXT DEFAULT ''"),
            ("canzone", "TEXT DEFAULT ''"),
            ("youtube_url", "TEXT DEFAULT ''"),
        ):
            _ensure_column(conn, "vini", col, cdef)

        for col, cdef in (
            ("storia", "TEXT DEFAULT ''"),
            ("foto_retro_url", "TEXT DEFAULT ''"),
            ("canzone", "TEXT DEFAULT ''"),
            ("youtube_url", "TEXT DEFAULT ''"),
        ):
            _ensure_column(conn, "mignon", col, cdef)

        for col, cdef in (
            ("stripe_customer_id", "TEXT DEFAULT ''"),
            ("stripe_subscription_id", "TEXT DEFAULT ''"),
            ("novita_lette", "TEXT DEFAULT '[]'"),
        ):
            _ensure_column(conn, "tenants", col, cdef)

        # Migra trial_expires_at da note_admin se mancante
        rows_t = conn.execute(
            "SELECT id, note_admin, trial_expires_at FROM tenants WHERE (trial_expires_at IS NULL OR trial_expires_at = '') AND note_admin LIKE '%TRIAL_UNTIL:%'"
        ).fetchall()
        for rt in rows_t:
            note = rt["note_admin"] or ""
            scad = next((p.split(":", 1)[1].strip() for p in note.split("|") if p.startswith("TRIAL_UNTIL:")), None)
            if scad:
                conn.execute("UPDATE tenants SET trial_expires_at = ? WHERE id = ?", (scad, rt["id"]))

        # Popola tabella sedi dai luoghi esistenti (vini + mignon)
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for tbl in ("vini", "mignon"):
            loc_rows = conn.execute(
                f"SELECT DISTINCT tenant_id, luogo FROM {tbl} WHERE luogo IS NOT NULL AND trim(luogo) != '' AND luogo != 'None'"
            ).fetchall()
            for lr in loc_rows:
                conn.execute(
                    "INSERT OR IGNORE INTO sedi (tenant_id, nome, created_at) VALUES (?, ?, ?)",
                    (lr["tenant_id"], lr["luogo"].strip(), now_iso)
                )
        conn.commit()

        # Se il DB è vuoto e abbiamo supabase_backup.json, importa automaticamente
        cur = conn.execute("SELECT COUNT(*) FROM tenants")
        if cur.fetchone()[0] == 0:
            backup_candidates = [
                os.path.join(DATA_DIR, "supabase_backup.json"),
                os.path.join(SEED_DIR, "supabase_backup.json"),
            ]
            for bp in backup_candidates:
                if os.path.exists(bp):
                    with open(bp, "r", encoding="utf-8") as f:
                        dump = json.load(f)
                    for t in dump.get("tenants", []):
                        conn.execute("""
                            INSERT OR IGNORE INTO tenants (
                                id, nome, email, password_hash, ruolo, attivo, piano,
                                portale_attivo, portale_slug, logo_url, telefono, note_admin,
                                created_at, sito_web, reset_token, reset_token_expires,
                                trial_expires_at, login_attempts, login_blocked_until
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            t.get("id"), t.get("nome", ""), t.get("email", ""), t.get("password_hash", ""),
                            t.get("ruolo", "admin"), 1 if t.get("attivo", True) else 0, t.get("piano", "base"),
                            1 if t.get("portale_attivo", False) else 0, t.get("portale_slug"),
                            _normalize_foto_url(t.get("logo_url", "")), t.get("telefono", ""),
                            t.get("note_admin", ""), t.get("created_at"), t.get("sito_web", ""),
                            t.get("reset_token"), t.get("reset_token_expires"), t.get("trial_expires_at"),
                            t.get("login_attempts", 0) or 0, t.get("login_blocked_until")
                        ))
                    for table_name in ("vini", "mignon"):
                        for v in dump.get(table_name, []):
                            conn.execute(f"""
                                INSERT OR IGNORE INTO {table_name} (
                                    id, tenant_id, nome, azienda, provenienza, luogo, collocazione,
                                    annata, gradi, formato, vitigno, tipo_vino, zucchero,
                                    prezzo, qta, foto_url, note, giudizio, tipo_cat, cat_origine, created_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (
                                v.get("id"), v.get("tenant_id", ""), v.get("nome", ""), v.get("azienda", ""),
                                v.get("provenienza", ""), v.get("luogo", ""), v.get("collocazione", ""),
                                v.get("annata", ""), v.get("gradi", ""), v.get("formato", ""),
                                v.get("vitigno", ""), v.get("tipo_vino", ""), v.get("zucchero", ""),
                                v.get("prezzo", 0) or 0, v.get("qta", 0) or 0,
                                _normalize_foto_url(v.get("foto_url", "")),
                                v.get("note", ""), v.get("giudizio", ""), v.get("tipo_cat", ""),
                                v.get("cat_origine", ""), v.get("created_at")
                            ))
                    conn.commit()
                    break


_init_db()


def _row_to_tenant(r: sqlite3.Row | None) -> dict:
    if not r:
        return {}
    d = dict(r)
    d["attivo"] = bool(d.get("attivo", 1))
    d["portale_attivo"] = bool(d.get("portale_attivo", 0))
    d["logo_url"] = _normalize_foto_url(d.get("logo_url", ""))
    return d


def _row_to_vino(r: sqlite3.Row | None) -> dict:
    if not r:
        return {}
    d = dict(r)
    d["foto_url"] = _normalize_foto_url(d.get("foto_url", ""))
    d["foto_retro_url"] = _normalize_foto_url(d.get("foto_retro_url", ""))
    return d


# ── Mock Storage compatibile con cantina_app.py ──────────────────────────────

class _LocalBucket:
    def remove(self, paths: list[str]):
        base_real = os.path.realpath(IMAGES_DIR)
        for p in paths:
            rel = p.lstrip("/").replace("/", os.sep)
            full = os.path.realpath(os.path.join(IMAGES_DIR, rel))
            if os.path.commonpath([base_real, full]) != base_real:
                continue
            if os.path.exists(full) and os.path.isfile(full):
                try:
                    os.remove(full)
                except Exception:
                    pass


class _LocalStorage:
    def from_(self, _bucket: str) -> _LocalBucket:
        return _LocalBucket()


class _LocalClient:
    def __init__(self):
        self.storage = _LocalStorage()


def get_sb() -> _LocalClient:
    return _LocalClient()


# ── Auth ──────────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return False
    try:
        if stored_hash.startswith(("$2b$", "$2a$", "$2y$")):
            return bcrypt.checkpw(password.encode(), stored_hash.encode())
        return hashlib.sha256(password.encode()).hexdigest() == stored_hash
    except Exception:
        return False


def verify_login(email: str, password: str):
    with _get_conn() as conn:
        now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        row = conn.execute(
            "SELECT * FROM tenants WHERE lower(email) = lower(?) AND attivo = 1",
            (email.strip(),)
        ).fetchone()

        if row:
            tenant = _row_to_tenant(row)
            tid = tenant["id"]
            blocked_until = tenant.get("login_blocked_until")
            if blocked_until and blocked_until > now_utc:
                return "__blocked__"

            if not _verify_password(password, tenant.get("password_hash", "")):
                attempts = (tenant.get("login_attempts") or 0) + 1
                if attempts >= 5:
                    bl = (datetime.datetime.now(datetime.timezone.utc)
                          + datetime.timedelta(minutes=5)).isoformat()
                    conn.execute(
                        "UPDATE tenants SET login_attempts = 0, login_blocked_until = ? WHERE id = ?",
                        (bl, tid)
                    )
                else:
                    conn.execute(
                        "UPDATE tenants SET login_attempts = ? WHERE id = ?",
                        (attempts, tid)
                    )
                conn.commit()
                return None

            stored = tenant.get("password_hash", "")
            if not stored.startswith(("$2b$", "$2a$", "$2y$")):
                new_hash = hash_password(password)
                conn.execute(
                    "UPDATE tenants SET login_attempts = 0, login_blocked_until = NULL, password_hash = ? WHERE id = ?",
                    (new_hash, tid)
                )
                tenant["password_hash"] = new_hash
            else:
                conn.execute(
                    "UPDATE tenants SET login_attempts = 0, login_blocked_until = NULL WHERE id = ?",
                    (tid,)
                )
            conn.commit()
            tenant["ruolo_interno"] = "titolare"
            tenant["utente_nome"] = tenant.get("nome", "")
            tenant["utente_email"] = tenant.get("email", "")
            return tenant

        # Fallback: verifica su staff_users (collaboratori / sommelier di una cantina)
        srow = conn.execute(
            "SELECT * FROM staff_users WHERE lower(email) = lower(?) AND attivo = 1",
            (email.strip(),)
        ).fetchone()
        if not srow:
            return None
        staff = dict(srow)
        sid = staff["id"]
        blocked_until = staff.get("login_blocked_until")
        if blocked_until and blocked_until > now_utc:
            return "__blocked__"

        if not _verify_password(password, staff.get("password_hash", "")):
            attempts = (staff.get("login_attempts") or 0) + 1
            if attempts >= 5:
                bl = (datetime.datetime.now(datetime.timezone.utc)
                      + datetime.timedelta(minutes=5)).isoformat()
                conn.execute(
                    "UPDATE staff_users SET login_attempts = 0, login_blocked_until = ? WHERE id = ?",
                    (bl, sid)
                )
            else:
                conn.execute(
                    "UPDATE staff_users SET login_attempts = ? WHERE id = ?",
                    (attempts, sid)
                )
            conn.commit()
            return None

        conn.execute(
            "UPDATE staff_users SET login_attempts = 0, login_blocked_until = NULL WHERE id = ?",
            (sid,)
        )
        conn.commit()

        trow = conn.execute(
            "SELECT * FROM tenants WHERE id = ? AND attivo = 1",
            (staff["tenant_id"],)
        ).fetchone()
        if not trow:
            return None
        tenant = _row_to_tenant(trow)
        tenant["ruolo"] = "admin"
        tenant["ruolo_interno"] = staff.get("ruolo_interno", "sommelier")
        tenant["utente_nome"] = staff.get("nome", "")
        tenant["utente_email"] = staff.get("email", "")
        tenant["staff_id"] = sid
        return tenant


def generate_reset_token(email: str) -> str | None:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM tenants WHERE lower(email) = lower(?) AND attivo = 1",
            (email.strip(),)
        ).fetchone()
        if not row:
            return None
        token = secrets.token_urlsafe(32)
        expires = (datetime.datetime.now(datetime.timezone.utc)
                   + datetime.timedelta(minutes=30)).isoformat()
        conn.execute(
            "UPDATE tenants SET reset_token = ?, reset_token_expires = ? WHERE id = ?",
            (token, expires, row["id"])
        )
        conn.commit()
        return token


def verify_reset_token(token: str) -> dict | None:
    if not token or len(token) < 10:
        return None
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT id, email, nome FROM tenants WHERE reset_token = ? AND reset_token_expires > ?",
            (token, now)
        ).fetchone()
        return dict(row) if row else None


def update_password_by_token(token: str, new_password: str) -> bool:
    tenant = verify_reset_token(token)
    if not tenant:
        return False
    with _get_conn() as conn:
        conn.execute(
            """UPDATE tenants
               SET password_hash = ?, reset_token = NULL, reset_token_expires = NULL,
                   login_attempts = 0, login_blocked_until = NULL
               WHERE id = ?""",
            (hash_password(new_password), tenant["id"])
        )
        conn.commit()
    return True


def email_exists(email: str) -> bool:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM tenants WHERE lower(email) = lower(?)",
            (email.strip(),)
        ).fetchone()
        return row is not None


# ── Tenants (clienti) ─────────────────────────────────────────────────────────

def get_all_tenants() -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute("SELECT * FROM tenants ORDER BY created_at DESC").fetchall()
        return [_row_to_tenant(r) for r in rows]


def get_tenant(tenant_id: str) -> dict:
    with _get_conn() as conn:
        row = conn.execute("SELECT * FROM tenants WHERE id = ?", (tenant_id,)).fetchone()
        return _row_to_tenant(row)


TENANTS_COLS = {
    "nome", "email", "password_hash", "ruolo", "attivo", "piano",
    "portale_attivo", "portale_slug", "logo_url", "telefono", "note_admin",
    "sito_web", "trial_expires_at", "login_attempts", "login_blocked_until",
    "stripe_customer_id", "stripe_subscription_id", "novita_lette"
}


def create_tenant(data: dict) -> dict:
    import uuid as _uuid
    payload = dict(data)
    if "password" in payload:
        payload["password_hash"] = hash_password(payload.pop("password"))
    tid = payload.get("id") or str(_uuid.uuid4())
    now = payload.get("created_at") or datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        with _get_conn() as conn:
            conn.execute("""
                INSERT INTO tenants (
                    id, nome, email, password_hash, ruolo, attivo, piano,
                    portale_attivo, portale_slug, logo_url, telefono, note_admin,
                    created_at, sito_web, trial_expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                tid,
                payload.get("nome", ""),
                payload.get("email", "").strip().lower(),
                payload.get("password_hash", ""),
                payload.get("ruolo", "admin"),
                1 if payload.get("attivo", True) else 0,
                payload.get("piano", "base"),
                1 if payload.get("portale_attivo", False) else 0,
                payload.get("portale_slug"),
                payload.get("logo_url", ""),
                payload.get("telefono", ""),
                payload.get("note_admin", ""),
                now,
                payload.get("sito_web", ""),
                payload.get("trial_expires_at"),
            ))
            conn.commit()
    except sqlite3.IntegrityError:
        return {}
    return get_tenant(tid)


def update_tenant(tenant_id: str, data: dict) -> dict:
    payload = dict(data)
    if "password" in payload and payload["password"]:
        payload["password_hash"] = hash_password(payload.pop("password"))
    elif "password" in payload:
        payload.pop("password")
    if "attivo" in payload:
        payload["attivo"] = 1 if payload["attivo"] else 0
    if "portale_attivo" in payload:
        payload["portale_attivo"] = 1 if payload["portale_attivo"] else 0
    payload = {k: v for k, v in payload.items() if k in TENANTS_COLS}
    if not payload:
        return get_tenant(tenant_id)
    cols = ", ".join(f"{k} = ?" for k in payload.keys())
    vals = list(payload.values()) + [tenant_id]
    with _get_conn() as conn:
        conn.execute(f"UPDATE tenants SET {cols} WHERE id = ?", vals)
        conn.commit()
    return get_tenant(tenant_id)


def toggle_tenant(tenant_id: str, attivo: bool):
    with _get_conn() as conn:
        conn.execute("UPDATE tenants SET attivo = ? WHERE id = ?", (1 if attivo else 0, tenant_id))
        conn.commit()


def get_tenant_by_slug(slug: str) -> dict:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM tenants WHERE portale_slug = ? AND portale_attivo = 1",
            (slug,)
        ).fetchone()
        return _row_to_tenant(row)


def get_tenant_by_slug_lista(slug: str) -> dict:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM tenants WHERE portale_slug = ? AND attivo = 1",
            (slug,)
        ).fetchone()
        return _row_to_tenant(row)


# ── Vini / Mignon (filtrati per tenant) ───────────────────────────────────────

@st.cache_data(ttl=60)
def get_vini(tenant_id: str) -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute("SELECT * FROM vini WHERE tenant_id = ? ORDER BY id", (tenant_id,)).fetchall()
        return [_row_to_vino(r) for r in rows]


@st.cache_data(ttl=60)
def get_mignon(tenant_id: str) -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute("SELECT * FROM mignon WHERE tenant_id = ? ORDER BY id", (tenant_id,)).fetchall()
        return [_row_to_vino(r) for r in rows]


@st.cache_data(ttl=60)
def get_vini_portale(tenant_id: str) -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM vini WHERE tenant_id = ? AND qta > 0 AND tipo_cat != 'Provati' ORDER BY tipo_cat",
            (tenant_id,)
        ).fetchall()
        return [_row_to_vino(r) for r in rows]


VINI_COLS = {
    "tenant_id", "nome", "azienda", "provenienza", "luogo", "collocazione",
    "annata", "gradi", "formato", "vitigno", "tipo_vino", "zucchero",
    "prezzo", "qta", "foto_url", "foto_retro_url", "note", "giudizio", "tipo_cat", "cat_origine", "created_at",
    "soglia_minima", "beva_da", "beva_a", "prezzo_vendita", "temperatura_servizio", "abbinamenti", "storia",
    "canzone", "youtube_url"
}

MIGNON_COLS = {
    "tenant_id", "nome", "azienda", "annata", "vitigno", "gradi",
    "prezzo", "qta", "formato", "provenienza", "luogo",
    "note", "foto_url", "foto_retro_url", "tipo_cat", "collocazione", "tipo_vino", "zucchero", "giudizio", "cat_origine",
    "storia", "canzone", "youtube_url"
}


def insert_vino(tenant_id: str, data: dict) -> dict:
    payload = {k: v for k, v in data.items() if k in VINI_COLS}
    payload["tenant_id"] = tenant_id
    payload.setdefault("created_at", datetime.datetime.now(datetime.timezone.utc).isoformat())
    cols = ", ".join(payload.keys())
    placeholders = ", ".join("?" for _ in payload)
    with _get_conn() as conn:
        cur = conn.execute(f"INSERT INTO vini ({cols}) VALUES ({placeholders})", list(payload.values()))
        conn.commit()
        row = conn.execute("SELECT * FROM vini WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_vino(row)


def insert_mignon(tenant_id: str, data: dict) -> dict:
    payload = {k: v for k, v in data.items() if k in MIGNON_COLS}
    payload["tenant_id"] = tenant_id
    cols = ", ".join(payload.keys())
    placeholders = ", ".join("?" for _ in payload)
    with _get_conn() as conn:
        cur = conn.execute(f"INSERT INTO mignon ({cols}) VALUES ({placeholders})", list(payload.values()))
        conn.commit()
        row = conn.execute("SELECT * FROM mignon WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_vino(row)


def update_vino(record_id: int, tenant_id: str, data: dict) -> dict:
    payload = {k: v for k, v in data.items() if k in VINI_COLS and k != "tenant_id"}
    if not payload:
        return {}
    cols = ", ".join(f"{k} = ?" for k in payload.keys())
    vals = list(payload.values()) + [record_id, tenant_id]
    with _get_conn() as conn:
        conn.execute(f"UPDATE vini SET {cols} WHERE id = ? AND tenant_id = ?", vals)
        conn.commit()
        row = conn.execute("SELECT * FROM vini WHERE id = ? AND tenant_id = ?", (record_id, tenant_id)).fetchone()
        return _row_to_vino(row)


def update_mignon(record_id: int, tenant_id: str, data: dict) -> dict:
    payload = {k: v for k, v in data.items() if k in MIGNON_COLS and k != "tenant_id"}
    if not payload:
        return {}
    cols = ", ".join(f"{k} = ?" for k in payload.keys())
    vals = list(payload.values()) + [record_id, tenant_id]
    with _get_conn() as conn:
        conn.execute(f"UPDATE mignon SET {cols} WHERE id = ? AND tenant_id = ?", vals)
        conn.commit()
        row = conn.execute("SELECT * FROM mignon WHERE id = ? AND tenant_id = ?", (record_id, tenant_id)).fetchone()
        return _row_to_vino(row)


def delete_vino(record_id: int, tenant_id: str):
    with _get_conn() as conn:
        conn.execute("DELETE FROM vini WHERE id = ? AND tenant_id = ?", (record_id, tenant_id))
        conn.commit()


def delete_mignon(record_id: int, tenant_id: str):
    with _get_conn() as conn:
        conn.execute("DELETE FROM mignon WHERE id = ? AND tenant_id = ?", (record_id, tenant_id))
        conn.commit()


# ── Storage Immagini Locale ──────────────────────────────────────────────────

def upload_image(file_bytes: bytes, filename: str, folder: str = "vini") -> str:
    _ensure_storage()
    safe_folder = "mignon" if folder == "mignon" else "vini"
    safe_name = os.path.basename(filename)
    target_dir = os.path.join(IMAGES_DIR, safe_folder)
    os.makedirs(target_dir, exist_ok=True)
    file_path = os.path.realpath(os.path.join(target_dir, safe_name))
    base_real = os.path.realpath(IMAGES_DIR)
    if os.path.commonpath([base_real, file_path]) != base_real:
        raise ValueError("Percorso immagine non valido")
    with open(file_path, "wb") as f:
        f.write(file_bytes)
    return f"/app/static/{safe_folder}/{safe_name}"


def resolve_image_path(foto_url: str) -> str | None:
    """Risolve un URL /app/static/... o /cantina-images/... nel percorso locale su disco."""
    if not foto_url:
        return None
    if os.path.isfile(foto_url):
        return foto_url
    for marker in ("/app/static/", "/cantina-images/"):
        if marker in foto_url:
            rel = foto_url.split(marker, 1)[1].split("?", 1)[0].lstrip("/").replace("/", os.sep)
            base_real = os.path.realpath(IMAGES_DIR)
            cand = os.path.realpath(os.path.join(IMAGES_DIR, rel))
            if os.path.commonpath([base_real, cand]) == base_real and os.path.isfile(cand):
                return cand
    return None


def get_public_url(path: str) -> str:
    clean = path.lstrip("/")
    return f"/app/static/{clean}"


# ── Statistiche globali (superadmin) ─────────────────────────────────────────

def get_stats_globali() -> dict:
    with _get_conn() as conn:
        n_clienti = conn.execute("SELECT COUNT(*) FROM tenants WHERE attivo = 1").fetchone()[0]
        rows = conn.execute("SELECT qta, prezzo FROM vini WHERE qta > 0 AND tipo_cat != 'Provati'").fetchall()
        tot_bottiglie = sum(int(r["qta"] or 0) for r in rows)
        tot_valore = sum(int(r["qta"] or 0) * float(str(r["prezzo"] or 0).replace(",", ".")) for r in rows)
        return {
            "n_clienti": n_clienti,
            "n_bottiglie": tot_bottiglie,
            "valore_totale": tot_valore,
            "n_vini_records": len(rows),
        }


# ── Sedi (tabella reale) ─────────────────────────────────────────────────────

def get_sedi(tenant_id: str) -> list[str]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT nome FROM sedi WHERE tenant_id = ? ORDER BY nome",
            (tenant_id,)
        ).fetchall()
        sedi = {r["nome"] for r in rows if r["nome"]}
        # Includi anche eventuali luoghi ancora presenti su vini/mignon
        for tbl in ("vini", "mignon"):
            for r in conn.execute(
                f"SELECT DISTINCT luogo FROM {tbl} WHERE tenant_id = ? AND luogo IS NOT NULL AND trim(luogo) != '' AND luogo != 'None'",
                (tenant_id,)
            ).fetchall():
                sedi.add(r["luogo"].strip())
        return sorted(sedi)


def add_sede(tenant_id: str, nome: str) -> bool:
    clean = nome.strip()
    if not clean:
        return False
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with _get_conn() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO sedi (tenant_id, nome, created_at) VALUES (?, ?, ?)",
            (tenant_id, clean, now)
        )
        conn.commit()
        return cur.rowcount > 0


def rename_sede(tenant_id: str, old_name: str, new_name: str) -> int:
    clean_new = new_name.strip()
    if not clean_new or clean_new == old_name:
        return 0
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with _get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO sedi (tenant_id, nome, created_at) VALUES (?, ?, ?)",
            (tenant_id, clean_new, now)
        )
        conn.execute("DELETE FROM sedi WHERE tenant_id = ? AND nome = ?", (tenant_id, old_name))
        c1 = conn.execute(
            "UPDATE vini SET luogo = ? WHERE tenant_id = ? AND luogo = ?",
            (clean_new, tenant_id, old_name)
        ).rowcount
        c2 = conn.execute(
            "UPDATE mignon SET luogo = ? WHERE tenant_id = ? AND luogo = ?",
            (clean_new, tenant_id, old_name)
        ).rowcount
        conn.commit()
        return c1 + c2


def delete_sede(tenant_id: str, nome: str) -> bool:
    with _get_conn() as conn:
        # Rimuove anche eventuali vecchi segnaposto "[Sede: ...]" con qta=0
        conn.execute(
            "DELETE FROM vini WHERE tenant_id = ? AND luogo = ? AND qta = 0 AND nome LIKE '[Sede:%'",
            (tenant_id, nome)
        )
        n_v = conn.execute("SELECT COUNT(*) FROM vini WHERE tenant_id = ? AND luogo = ?", (tenant_id, nome)).fetchone()[0]
        n_m = conn.execute("SELECT COUNT(*) FROM mignon WHERE tenant_id = ? AND luogo = ?", (tenant_id, nome)).fetchone()[0]
        if n_v + n_m > 0:
            return False
        conn.execute("DELETE FROM sedi WHERE tenant_id = ? AND nome = ?", (tenant_id, nome))
        conn.commit()
        return True


# ── Movimenti Cantina (storico carichi / scarichi / stappi) ──────────────────

def log_movimento(
    tenant_id: str,
    vino_id: int | None,
    vino_nome: str,
    tipo: str,
    delta: int,
    qta_dopo: int,
    prezzo_unit: float = 0.0,
    note: str = "",
    utente_email: str = "",
):
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with _get_conn() as conn:
        conn.execute("""
            INSERT INTO movimenti (
                tenant_id, vino_id, vino_nome, tipo, delta, qta_dopo,
                prezzo_unit, note, utente_email, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            tenant_id, vino_id, vino_nome, tipo, int(delta), int(qta_dopo),
            float(prezzo_unit or 0), note or "", utente_email or "", now
        ))
        conn.commit()


def get_movimenti(tenant_id: str, limit: int = 300) -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM movimenti WHERE tenant_id = ? ORDER BY created_at DESC LIMIT ?",
            (tenant_id, int(limit))
        ).fetchall()
        return [dict(r) for r in rows]


# ── Staff / Multi-utente per Cantina ─────────────────────────────────────────

def get_staff(tenant_id: str) -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT id, tenant_id, nome, email, ruolo_interno, attivo, created_at FROM staff_users WHERE tenant_id = ? ORDER BY created_at DESC",
            (tenant_id,)
        ).fetchall()
        res = []
        for r in rows:
            d = dict(r)
            d["attivo"] = bool(d.get("attivo", 1))
            res.append(d)
        return res


def create_staff(tenant_id: str, nome: str, email: str, password: str, ruolo_interno: str = "sommelier") -> dict:
    import uuid as _uuid
    clean_email = email.strip().lower()
    if email_exists(clean_email):
        return {}
    sid = str(_uuid.uuid4())
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        with _get_conn() as conn:
            conn.execute("""
                INSERT INTO staff_users (id, tenant_id, nome, email, password_hash, ruolo_interno, attivo, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """, (sid, tenant_id, nome.strip(), clean_email, hash_password(password), ruolo_interno, now))
            conn.commit()
    except sqlite3.IntegrityError:
        return {}
    return {"id": sid, "nome": nome.strip(), "email": clean_email, "ruolo_interno": ruolo_interno}


def toggle_staff(staff_id: str, tenant_id: str, attivo: bool):
    with _get_conn() as conn:
        conn.execute(
            "UPDATE staff_users SET attivo = ? WHERE id = ? AND tenant_id = ?",
            (1 if attivo else 0, staff_id, tenant_id)
        )
        conn.commit()


def delete_staff(staff_id: str, tenant_id: str):
    with _get_conn() as conn:
        conn.execute("DELETE FROM staff_users WHERE id = ? AND tenant_id = ?", (staff_id, tenant_id))
        conn.commit()


def count_etichette_attive(tenant_id: str) -> int:
    with _get_conn() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM vini WHERE tenant_id = ? AND tipo_cat != 'Provati' AND nome NOT LIKE '[Sede:%'",
            (tenant_id,)
        ).fetchone()[0]


def get_novita_lette(tenant_id: str) -> list[str]:
    if not tenant_id:
        return []
    with _get_conn() as conn:
        row = conn.execute("SELECT novita_lette FROM tenants WHERE id = ?", (tenant_id,)).fetchone()
        if not row or not row["novita_lette"]:
            return []
        try:
            data = json.loads(row["novita_lette"])
            return [str(x) for x in data] if isinstance(data, list) else []
        except Exception:
            return []


def set_novita_lette(tenant_id: str, lette: list[str]):
    if not tenant_id:
        return
    clean = sorted(set(str(x) for x in (lette or []) if x))
    with _get_conn() as conn:
        conn.execute(
            "UPDATE tenants SET novita_lette = ? WHERE id = ?",
            (json.dumps(clean, ensure_ascii=False), tenant_id)
        )
        conn.commit()
