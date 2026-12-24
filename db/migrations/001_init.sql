-- 001_init.sql
-- Esquema inicial SQLite (modo WAL) para Directorio Abierto de Repetidores (Europa)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    applied_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS repeaters (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    slug            TEXT NOT NULL UNIQUE,
    dedup_key       TEXT NOT NULL UNIQUE,
    callsign        TEXT NOT NULL,
    base_callsign   TEXT NOT NULL,
    country_code    TEXT NOT NULL,               -- ISO-3166-1 alpha-2 ('ES','PT','FR',...'XX')
    region          TEXT,
    city            TEXT,
    locator         TEXT NOT NULL,               -- Maidenhead 6 chars uppercase
    lat             REAL NOT NULL,
    lon             REAL NOT NULL,
    band            TEXT NOT NULL,               -- '10m','6m','2m','70cm','23cm','other'
    rx_freq_mhz     REAL NOT NULL DEFAULT 0.0,   -- Frecuencia TX del repetidor / RX del usuario (MHz)
    tx_freq_mhz     REAL,                        -- Frecuencia RX del repetidor / TX del usuario (MHz)
    offset_mhz      REAL,                        -- Desplazamiento usuario (tx - rx) en MHz
    duplex          TEXT NOT NULL DEFAULT '',    -- '+', '-', '', 'split'
    tone_mode       TEXT NOT NULL DEFAULT '',    -- '', 'Tone', 'TSQL', 'DTCS'
    ctcss_tx        REAL,                        -- Subtono CTCSS codificación usuario (Hz)
    ctcss_rx        REAL,                        -- Subtono CTCSS decodificación usuario (Hz)
    dcs_code        TEXT,                        -- Código DCS 3 dígitos ej. '023'
    modes_json      TEXT NOT NULL DEFAULT '[]',  -- JSON array: ["FM","DMR","D-STAR","C4FM","EchoLink"]
    primary_mode    TEXT NOT NULL DEFAULT 'FM',
    dmr_id          INTEGER,
    dmr_cc          INTEGER,
    echolink_node   INTEGER,
    echolink_type   TEXT,                        -- 'R' (repeater), 'L' (link) o NULL
    power_watts     REAL,
    agl_m           REAL,
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'testing', 'unverified')),
    notes           TEXT,
    restriction     TEXT,
    trustee_group   TEXT,
    sources_json    TEXT NOT NULL DEFAULT '[]',  -- JSON array de fuentes contribuyentes
    primary_source  TEXT NOT NULL,               -- 'hearham','brandmeister','echolink','manual'
    has_override    INTEGER NOT NULL DEFAULT 0 CHECK (has_override IN (0, 1)),
    last_seen_at    TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS source_records (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    source_name         TEXT NOT NULL,           -- 'hearham','brandmeister','echolink','anfr','oevsv'
    external_id         TEXT NOT NULL,
    repeater_id         INTEGER REFERENCES repeaters(id) ON DELETE SET NULL,
    callsign            TEXT,
    raw_hash            TEXT NOT NULL,           -- SHA-256 de payload canónico
    raw_payload         TEXT NOT NULL,
    normalized_payload  TEXT NOT NULL,
    is_active           INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    first_seen_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_seen_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (source_name, external_id)
);

-- Correcciones aprobadas propias/comunitarias (publicables bajo CC-BY-4.0 / ODbL).
-- NUNCA pueden ser sobrescritas por una ejecución automática del ETL.
CREATE TABLE IF NOT EXISTS overrides (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    repeater_id     INTEGER NOT NULL REFERENCES repeaters(id) ON DELETE CASCADE,
    field_name      TEXT NOT NULL,               -- Nombre de columna permitida en repeaters
    field_value     TEXT,                        -- Valor codificado en JSON
    reason          TEXT,
    license         TEXT NOT NULL DEFAULT 'CC-BY-4.0',
    author          TEXT NOT NULL DEFAULT 'admin',
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (repeater_id, field_name)
);

-- Cola de reportes comunitarios (sin almacenar IPs en texto plano).
CREATE TABLE IF NOT EXISTS community_reports (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    repeater_id             INTEGER REFERENCES repeaters(id) ON DELETE SET NULL,
    report_type             TEXT NOT NULL CHECK (report_type IN ('correction', 'offline', 'online', 'new_repeater', 'duplicate')),
    proposed_changes_json   TEXT NOT NULL DEFAULT '{}',
    comment                 TEXT,
    reporter_callsign       TEXT,
    reporter_ip_hash        TEXT NOT NULL,       -- SHA-256 con salt (no IP en claro)
    status                  TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    reviewed_by             TEXT,
    reviewed_at             TEXT,
    created_at              TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS etl_runs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    source_name         TEXT NOT NULL,
    started_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    finished_at         TEXT,
    status              TEXT NOT NULL CHECK (status IN ('running', 'success', 'aborted_threshold', 'skipped', 'failed')),
    fetched_count       INTEGER NOT NULL DEFAULT 0,
    europe_count        INTEGER NOT NULL DEFAULT 0,
    upserted_count      INTEGER NOT NULL DEFAULT 0,
    deactivated_count   INTEGER NOT NULL DEFAULT 0,
    error_message       TEXT,
    dataset_etag        TEXT
);

-- Índices para consultas espaciales y filtros
CREATE INDEX IF NOT EXISTS idx_repeaters_country_active ON repeaters(country_code, is_active);
CREATE INDEX IF NOT EXISTS idx_repeaters_lat_lon        ON repeaters(lat, lon);
CREATE INDEX IF NOT EXISTS idx_repeaters_callsign       ON repeaters(callsign);
CREATE INDEX IF NOT EXISTS idx_repeaters_base_callsign  ON repeaters(base_callsign);
CREATE INDEX IF NOT EXISTS idx_repeaters_band           ON repeaters(band);
CREATE INDEX IF NOT EXISTS idx_repeaters_region         ON repeaters(country_code, region);
CREATE INDEX IF NOT EXISTS idx_repeaters_dmr_id         ON repeaters(dmr_id) WHERE dmr_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_repeaters_echolink       ON repeaters(echolink_node) WHERE echolink_node IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_source_records_repeater  ON source_records(repeater_id);
CREATE INDEX IF NOT EXISTS idx_source_records_active    ON source_records(source_name, is_active);

CREATE INDEX IF NOT EXISTS idx_reports_status_created   ON community_reports(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_etl_runs_source_started  ON etl_runs(source_name, started_at DESC);

-- Búsqueda de texto completo (FTS5)
CREATE VIRTUAL TABLE IF NOT EXISTS repeaters_fts USING fts5(
    callsign, city, region, locator, trustee_group, notes,
    content='repeaters',
    content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);
