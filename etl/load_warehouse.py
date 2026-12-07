#!/usr/bin/env python
"""
ETL step 2: structured CSV -> staging -> star schema (PostgreSQL)

    python etl/load_warehouse.py --init                       # (re)create schemas
    python etl/load_warehouse.py --source hdfs \
        --structured data/processed/hdfs_structured.csv \
        --templates  data/processed/hdfs_templates.csv \
        --labels     data/raw/HDFS_v1/preprocessed/anomaly_label.csv
    python etl/load_warehouse.py --source bgl \
        --structured data/processed/bgl_structured.csv \
        --templates  data/processed/bgl_templates.csv
    python etl/load_warehouse.py --check                      # row-count reconciliation

Connection: env LOGMART_DSN or default postgresql://logmart:logmart@localhost:5432/logmart
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import psycopg2

DSN = os.environ.get("LOGMART_DSN", "postgresql://logmart:logmart@localhost:5432/logmart")
ROOT = Path(__file__).resolve().parent.parent


def run(cur, label, sql, **params):
    t = time.time()
    cur.execute(sql, params or None)
    n = cur.rowcount
    print(f"  {label:<45} {n if n >= 0 else '':>12}  {time.time() - t:6.1f}s", flush=True)


def copy_csv(cur, table, path, columns=None, header=False):
    cols = f"({','.join(columns)})" if columns else ""
    hdr = "HEADER," if header else ""
    with open(path, encoding="utf-8") as f:
        cur.copy_expert(f"COPY {table}{cols} FROM STDIN WITH (FORMAT csv, {hdr} NULL '')", f)
    print(f"  COPY {path} -> {table:<30} {cur.rowcount:>12,} rows", flush=True)


def init(cur):
    cur.execute((ROOT / "sql" / "01_schema.sql").read_text())
    print("  schemas staging + dw created")


def load_source(cur, source, structured, templates, labels=None):
    cur.execute("SET work_mem = '512MB'; SET maintenance_work_mem = '1GB'; SET synchronous_commit = off;")

    run(cur, "clear staging for source", "DELETE FROM staging.log_line WHERE source = %(s)s", s=source)
    copy_csv(cur, "staging.log_line", structured)
    run(cur, "analyze staging", "ANALYZE staging.log_line")   # fresh row estimates: without this the
                                                              # planner assumes ~1 row and nests loops
    q = Path(structured).with_name(Path(structured).name.replace("_structured", "_quarantine"))
    if q.exists() and q.stat().st_size > 0:
        copy_csv(cur, "staging.quarantine", q)

    # --- dimensions --------------------------------------------------------
    cur.execute("CREATE TEMP TABLE tmp_tpl (source TEXT, event_id TEXT, template TEXT, occurrences BIGINT) ON COMMIT DROP")
    copy_csv(cur, "tmp_tpl", templates, header=True)
    run(cur, "dim_event_template",
        """INSERT INTO dw.dim_event_template (source, event_id, template)
           SELECT source, event_id, template FROM tmp_tpl
           ON CONFLICT (source, event_id) DO UPDATE SET template = EXCLUDED.template""")

    run(cur, "dim_node_component",
        """INSERT INTO dw.dim_node_component (source, node, component)
           SELECT DISTINCT source, COALESCE(NULLIF(node,''), '(none)'), COALESCE(NULLIF(component,''), '(none)')
           FROM staging.log_line WHERE source = %(s)s
           ON CONFLICT DO NOTHING""", s=source)

    run(cur, "dim_severity (new levels)",
        """INSERT INTO dw.dim_severity (level, rank)
           SELECT DISTINCT UPPER(COALESCE(NULLIF(level,''),'UNKNOWN')), 0 FROM staging.log_line WHERE source = %(s)s
           ON CONFLICT DO NOTHING""", s=source)

    run(cur, "dim_time",
        """INSERT INTO dw.dim_time
           SELECT (to_char(h,'YYYYMMDDHH24'))::int, h, EXTRACT(hour FROM h), h::date,
                  EXTRACT(isodow FROM h) - 1, EXTRACT(week FROM h), EXTRACT(month FROM h), EXTRACT(year FROM h)
           FROM (SELECT generate_series(date_trunc('hour', MIN(ts)), date_trunc('hour', MAX(ts)), '1 hour') h
                 FROM staging.log_line WHERE source = %(s)s) g
           ON CONFLICT DO NOTHING""", s=source)

    # --- session / window dimension ---------------------------------------
    if source == "hdfs":
        if labels:
            run(cur, "clear hdfs labels", "TRUNCATE staging.hdfs_label")
            copy_csv(cur, "staging.hdfs_label", labels, header=True)
        run(cur, "dim_session_window (block)",
            """INSERT INTO dw.dim_session_window (source, kind, window_id, start_ts, end_ts, label)
               SELECT 'hdfs', 'block', l.block_id, MIN(l.ts), MAX(l.ts),
                      CASE WHEN lb.label = 'Anomaly' THEN 1 ELSE 0 END
               FROM staging.log_line l LEFT JOIN staging.hdfs_label lb USING (block_id)
               WHERE l.source = 'hdfs' AND l.block_id <> ''
               GROUP BY l.block_id, lb.label
               ON CONFLICT DO NOTHING""")
    else:  # bgl: fixed one-hour windows + six-hour sliding windows (one-hour step), He et al. 2016
        run(cur, "dim_session_window (fixed_1h)",
            """INSERT INTO dw.dim_session_window (source, kind, window_id, start_ts, end_ts, label)
               SELECT 'bgl', 'fixed_1h', to_char(h,'YYYY-MM-DD HH24:00'), h, h + interval '1 hour',
                      MAX(CASE WHEN alert <> '-' THEN 1 ELSE 0 END)
               FROM staging.log_line, LATERAL (SELECT date_trunc('hour', ts) h) x
               WHERE source = 'bgl' GROUP BY h
               ON CONFLICT DO NOTHING""")
        run(cur, "index windows by start_ts",
            "CREATE INDEX IF NOT EXISTS ix_win_start ON dw.dim_session_window (source, kind, start_ts)")
        # six-hour sliding windows (one-hour step) rolled up from the hourly windows:
        # label = any hourly window inside is labelled, which is exactly "window contains an alert line"
        run(cur, "dim_session_window (sliding_6h)",
            """INSERT INTO dw.dim_session_window (source, kind, window_id, start_ts, end_ts, label)
               SELECT 'bgl', 'sliding_6h', to_char(g.h,'YYYY-MM-DD HH24:00'), g.h, g.h + interval '6 hours', MAX(f.label)
               FROM (SELECT generate_series(MIN(start_ts), MAX(start_ts), '1 hour') h
                     FROM dw.dim_session_window WHERE source='bgl' AND kind='fixed_1h') g
               JOIN dw.dim_session_window f
                 ON f.source='bgl' AND f.kind='fixed_1h' AND f.start_ts >= g.h AND f.start_ts < g.h + interval '6 hours'
               GROUP BY g.h
               ON CONFLICT DO NOTHING""")

    # --- fact_log_event ----------------------------------------------------
    run(cur, "analyze dimensions",
        "ANALYZE dw.dim_event_template, dw.dim_node_component, dw.dim_severity, dw.dim_session_window, dw.dim_time")
    run(cur, "clear fact_log_event for source", "DELETE FROM dw.fact_log_event WHERE source = %(s)s", s=source)
    win_join = ("LEFT JOIN dw.dim_session_window w ON w.source='hdfs' AND w.kind='block' AND w.window_id = l.block_id"
                if source == "hdfs" else
                "LEFT JOIN dw.dim_session_window w ON w.source='bgl' AND w.kind='fixed_1h' AND w.start_ts = date_trunc('hour', l.ts)")
    run(cur, "fact_log_event",
        f"""INSERT INTO dw.fact_log_event
               (source, line_id, ts, time_key, template_key, node_comp_key, severity_key, window_key, pid, is_alert, message)
            SELECT l.source, l.line_id, l.ts, (to_char(date_trunc('hour', l.ts),'YYYYMMDDHH24'))::int,
                   t.template_key, nc.node_comp_key, sv.severity_key, w.window_key, l.pid,
                   CASE WHEN l.alert IS NOT NULL AND l.alert <> '-' THEN 1 ELSE 0 END, l.message
            FROM staging.log_line l
            JOIN dw.dim_event_template t  ON t.source = l.source AND t.event_id = l.event_id
            JOIN dw.dim_node_component nc ON nc.source = l.source
                                          AND nc.node = COALESCE(NULLIF(l.node,''),'(none)')
                                          AND nc.component = COALESCE(NULLIF(l.component,''),'(none)')
            JOIN dw.dim_severity sv       ON sv.level = UPPER(COALESCE(NULLIF(l.level,''),'UNKNOWN'))
            {win_join}
            WHERE l.source = %(s)s""", s=source)

    # --- fact_window_event_count (mining input) ---------------------------
    run(cur, "analyze fact", "ANALYZE dw.fact_log_event")
    run(cur, "clear fact_window_event_count for source",
        """DELETE FROM dw.fact_window_event_count c USING dw.dim_session_window w
           WHERE c.window_key = w.window_key AND w.source = %(s)s""", s=source)
    run(cur, "fact_window_event_count (block / fixed_1h)",
        """INSERT INTO dw.fact_window_event_count
           SELECT window_key, template_key, COUNT(*) FROM dw.fact_log_event
           WHERE source = %(s)s AND window_key IS NOT NULL
           GROUP BY window_key, template_key""", s=source)
    if source == "bgl":
        run(cur, "fact_window_event_count (sliding_6h = sum of 6 hourly)",
            """INSERT INTO dw.fact_window_event_count
               SELECT s.window_key, c.template_key, SUM(c.event_count)
               FROM dw.dim_session_window s
               JOIN dw.dim_session_window f
                 ON f.source='bgl' AND f.kind='fixed_1h' AND f.start_ts >= s.start_ts AND f.start_ts < s.end_ts
               JOIN dw.fact_window_event_count c ON c.window_key = f.window_key
               WHERE s.source='bgl' AND s.kind='sliding_6h'
               GROUP BY s.window_key, c.template_key""")

def indexes(cur):
    for name, sql in [
        ("ix_fact_time", "CREATE INDEX IF NOT EXISTS ix_fact_time ON dw.fact_log_event (time_key)"),
        ("ix_fact_tpl", "CREATE INDEX IF NOT EXISTS ix_fact_tpl ON dw.fact_log_event (template_key)"),
        ("ix_fact_nc", "CREATE INDEX IF NOT EXISTS ix_fact_nc ON dw.fact_log_event (node_comp_key)"),
        ("ix_fact_win", "CREATE INDEX IF NOT EXISTS ix_fact_win ON dw.fact_log_event (window_key)"),
        ("ix_fact_ts", "CREATE INDEX IF NOT EXISTS ix_fact_ts ON dw.fact_log_event (source, ts)"),
        ("ix_win_kind", "CREATE INDEX IF NOT EXISTS ix_win_kind ON dw.dim_session_window (source, kind, label)"),
        ("analyze", "ANALYZE"),
    ]:
        run(cur, name, sql)


def check(cur):
    print("\n=== reconciliation ===")
    for sql in [
        "SELECT source, COUNT(*) staged FROM staging.log_line GROUP BY 1 ORDER BY 1",
        "SELECT source, COUNT(*) quarantined FROM staging.quarantine GROUP BY 1 ORDER BY 1",
        "SELECT source, COUNT(*) fact_rows, COUNT(window_key) with_window, SUM(is_alert) alert_lines FROM dw.fact_log_event GROUP BY 1 ORDER BY 1",
        "SELECT source, kind, COUNT(*) windows, SUM(label) labeled_failures FROM dw.dim_session_window GROUP BY 1,2 ORDER BY 1,2",
        "SELECT source, COUNT(*) templates FROM dw.dim_event_template GROUP BY 1",
        "SELECT (SELECT COUNT(*) FROM dw.fact_log_event f LEFT JOIN dw.dim_time t USING (time_key) WHERE t.time_key IS NULL) orphan_time_keys",
        "SELECT w.source, w.kind, COUNT(*) feature_rows FROM dw.fact_window_event_count c JOIN dw.dim_session_window w USING (window_key) GROUP BY 1,2 ORDER BY 1,2",
    ]:
        cur.execute(sql)
        cols = [d[0] for d in cur.description]
        print("  " + " | ".join(cols))
        for row in cur.fetchall():
            print("  " + " | ".join(f"{v:,}" if isinstance(v, int) else str(v) for v in row))
        print()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", action="store_true")
    ap.add_argument("--source", choices=["hdfs", "bgl"])
    ap.add_argument("--structured")
    ap.add_argument("--templates")
    ap.add_argument("--labels")
    ap.add_argument("--no-index", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    conn = psycopg2.connect(DSN)
    conn.autocommit = False
    cur = conn.cursor()
    t0 = time.time()
    if args.init:
        init(cur)
    if args.source:
        if not (args.structured and args.templates):
            sys.exit("--structured and --templates are required with --source")
        load_source(cur, args.source, args.structured, args.templates, args.labels)
        if not args.no_index:
            indexes(cur)
    conn.commit()
    if args.check or args.source:
        check(cur)
    print(f"done in {time.time() - t0:,.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
