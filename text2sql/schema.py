"""Compact schema context shown to the model (kept short so prompts stay under ~400 tokens).
Table names are unqualified; the executor sets search_path = dw."""

SCHEMA = """CREATE TABLE dim_time (time_key INT PRIMARY KEY, hour_start TIMESTAMP, hour SMALLINT, day DATE, day_of_week SMALLINT, week INT, month SMALLINT, year SMALLINT);
CREATE TABLE dim_event_template (template_key INT PRIMARY KEY, source TEXT, event_id TEXT, template TEXT);
CREATE TABLE dim_node_component (node_comp_key INT PRIMARY KEY, source TEXT, node TEXT, component TEXT);
CREATE TABLE dim_severity (severity_key INT PRIMARY KEY, level TEXT, rank SMALLINT);
CREATE TABLE dim_session_window (window_key INT PRIMARY KEY, source TEXT, kind TEXT, window_id TEXT, start_ts TIMESTAMP, end_ts TIMESTAMP, label SMALLINT);
CREATE TABLE fact_log_event (source TEXT, line_id BIGINT, ts TIMESTAMP, time_key INT REFERENCES dim_time, template_key INT REFERENCES dim_event_template, node_comp_key INT REFERENCES dim_node_component, severity_key INT REFERENCES dim_severity, window_key INT REFERENCES dim_session_window, pid INT, is_alert SMALLINT, message TEXT);
CREATE TABLE fact_window_event_count (window_key INT REFERENCES dim_session_window, template_key INT REFERENCES dim_event_template, event_count INT);
-- source is 'hdfs' or 'bgl'. kind is 'block' (hdfs), 'fixed_1h' or 'sliding_6h' (bgl). label 1 = failure/anomaly. is_alert 1 = BGL alert line."""

SYSTEM = ("You translate questions into a single PostgreSQL query over a log warehouse. "
          "Output only the SQL. No explanation, no markdown fences.")
