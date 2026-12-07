-- LogMart star schema  (PostgreSQL 16)
-- One warehouse for two log sources: HDFS (block sessions) and BGL (time windows).
--
--   dim_time ──┐
--   dim_event_template ──┤
--   dim_node_component ──┼── fact_log_event (one row per log line)
--   dim_severity ────────┤
--   dim_session_window ──┘
--
--   dim_session_window ──┬── fact_window_event_count (one row per window × template; mining input)
--   dim_event_template ──┘

CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS dw;

-- ---------------------------------------------------------------------------
-- staging: raw structured lines straight from the parser (COPY target)
-- ---------------------------------------------------------------------------
DROP TABLE IF EXISTS staging.log_line CASCADE;
CREATE TABLE staging.log_line (
    source      TEXT        NOT NULL,          -- 'hdfs' | 'bgl'
    line_id     BIGINT      NOT NULL,          -- line number in the raw file
    ts          TIMESTAMP   NOT NULL,
    node        TEXT,                          -- BGL node id; NULL for HDFS
    component   TEXT,
    level       TEXT,
    pid         INTEGER,                       -- HDFS pid; NULL for BGL
    alert       TEXT,                          -- BGL alert tag ('-' = normal); NULL for HDFS
    block_id    TEXT,                          -- HDFS blk_ id; NULL for BGL
    event_id    TEXT        NOT NULL,          -- parser template id, e.g. 'E5'
    event_template TEXT,                       -- filled from the templates file at load time
    message     TEXT
);

DROP TABLE IF EXISTS staging.quarantine CASCADE;
CREATE TABLE staging.quarantine (
    source   TEXT, line_id BIGINT, raw TEXT, reason TEXT
);

DROP TABLE IF EXISTS staging.hdfs_label CASCADE;
CREATE TABLE staging.hdfs_label (block_id TEXT PRIMARY KEY, label TEXT NOT NULL);

-- ---------------------------------------------------------------------------
-- dimensions
-- ---------------------------------------------------------------------------
DROP TABLE IF EXISTS dw.dim_time CASCADE;
CREATE TABLE dw.dim_time (
    time_key    INTEGER PRIMARY KEY,           -- yyyymmddhh
    hour_start  TIMESTAMP NOT NULL,
    hour        SMALLINT NOT NULL,
    day         DATE     NOT NULL,
    day_of_week SMALLINT NOT NULL,             -- 0 = Monday
    week        INTEGER  NOT NULL,             -- ISO week number
    month       SMALLINT NOT NULL,
    year        SMALLINT NOT NULL
);

DROP TABLE IF EXISTS dw.dim_event_template CASCADE;
CREATE TABLE dw.dim_event_template (
    template_key SERIAL PRIMARY KEY,
    source       TEXT NOT NULL,
    event_id     TEXT NOT NULL,
    template     TEXT NOT NULL,
    UNIQUE (source, event_id)
);

DROP TABLE IF EXISTS dw.dim_node_component CASCADE;
CREATE TABLE dw.dim_node_component (
    node_comp_key SERIAL PRIMARY KEY,
    source        TEXT NOT NULL,
    node          TEXT NOT NULL,               -- '(none)' for HDFS
    component     TEXT NOT NULL,
    UNIQUE (source, node, component)
);

DROP TABLE IF EXISTS dw.dim_severity CASCADE;
CREATE TABLE dw.dim_severity (
    severity_key SERIAL PRIMARY KEY,
    level        TEXT NOT NULL UNIQUE,
    rank         SMALLINT NOT NULL             -- 0 info ... 4 fatal
);

DROP TABLE IF EXISTS dw.dim_session_window CASCADE;
CREATE TABLE dw.dim_session_window (
    window_key  SERIAL PRIMARY KEY,
    source      TEXT NOT NULL,
    kind        TEXT NOT NULL,                 -- 'block' | 'fixed_1h' | 'sliding_6h'
    window_id   TEXT NOT NULL,                 -- blk_... or window start iso
    start_ts    TIMESTAMP NOT NULL,
    end_ts      TIMESTAMP NOT NULL,
    label       SMALLINT NOT NULL,             -- 1 = anomaly / failure
    UNIQUE (source, kind, window_id)
);

-- ---------------------------------------------------------------------------
-- facts
-- ---------------------------------------------------------------------------
DROP TABLE IF EXISTS dw.fact_log_event CASCADE;
CREATE TABLE dw.fact_log_event (
    source        TEXT      NOT NULL,
    line_id       BIGINT    NOT NULL,
    ts            TIMESTAMP NOT NULL,
    time_key      INTEGER   NOT NULL REFERENCES dw.dim_time,
    template_key  INTEGER   NOT NULL REFERENCES dw.dim_event_template,
    node_comp_key INTEGER   NOT NULL REFERENCES dw.dim_node_component,
    severity_key  INTEGER   NOT NULL REFERENCES dw.dim_severity,
    window_key    INTEGER   REFERENCES dw.dim_session_window,  -- block (HDFS) or fixed_1h (BGL)
    pid           INTEGER,
    is_alert      SMALLINT  NOT NULL DEFAULT 0,                 -- BGL line-level failure label
    message       TEXT,
    PRIMARY KEY (source, line_id)
);

DROP TABLE IF EXISTS dw.fact_window_event_count CASCADE;
CREATE TABLE dw.fact_window_event_count (
    window_key   INTEGER NOT NULL REFERENCES dw.dim_session_window,
    template_key INTEGER NOT NULL REFERENCES dw.dim_event_template,
    event_count  INTEGER NOT NULL,
    PRIMARY KEY (window_key, template_key)
);

-- severity ranks (populated now; parser levels are upper-cased on load)
INSERT INTO dw.dim_severity (level, rank) VALUES
 ('INFO',0),('WARN',1),('WARNING',1),('ERROR',2),('SEVERE',3),('FATAL',4),('FAILURE',3),('UNKNOWN',0)
ON CONFLICT DO NOTHING;
