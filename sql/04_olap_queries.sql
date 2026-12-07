-- LogMart: the five OLAP questions from the proposal, plus the cube navigation each one uses.
-- Run:  psql "$LOGMART_DSN" -f sql/04_olap_queries.sql        (or python mining/run_olap.py for timings + CSVs)
\timing on
SET search_path TO dw, public;

-- ---------------------------------------------------------------------------
-- Q1. Busiest failing node (BGL)
--     roll-up: line -> node (dice on alert lines only), ranked
-- ---------------------------------------------------------------------------
SELECT nc.node,
       COUNT(*)                                   AS alert_lines,
       COUNT(DISTINCT f.time_key)                 AS hours_with_alerts,
       MIN(f.ts)                                  AS first_alert,
       MAX(f.ts)                                  AS last_alert
FROM fact_log_event f
JOIN dim_node_component nc USING (node_comp_key)
WHERE f.source = 'bgl' AND f.is_alert = 1
GROUP BY nc.node
ORDER BY alert_lines DESC
LIMIT 10;

-- ---------------------------------------------------------------------------
-- Q2. Failure rate by hour of day (both sources)
--     roll-up along the time dimension: hour-of-day; HDFS uses block labels, BGL uses alert lines
-- ---------------------------------------------------------------------------
SELECT t.hour,
       SUM(CASE WHEN f.source='bgl' THEN 1 ELSE 0 END)                                   AS bgl_lines,
       SUM(CASE WHEN f.source='bgl' THEN f.is_alert ELSE 0 END)                          AS bgl_alerts,
       ROUND(100.0 * SUM(CASE WHEN f.source='bgl' THEN f.is_alert ELSE 0 END)
             / NULLIF(SUM(CASE WHEN f.source='bgl' THEN 1 ELSE 0 END),0), 3)             AS bgl_alert_pct,
       COUNT(DISTINCT CASE WHEN w.source='hdfs' THEN w.window_key END)                   AS hdfs_blocks_started,
       COUNT(DISTINCT CASE WHEN w.source='hdfs' AND w.label=1 THEN w.window_key END)     AS hdfs_anomalous_blocks
FROM fact_log_event f
JOIN dim_time t USING (time_key)
LEFT JOIN dim_session_window w ON w.window_key = f.window_key AND w.kind = 'block'
                               AND date_trunc('hour', w.start_ts) = t.hour_start
GROUP BY t.hour
ORDER BY t.hour;

-- ---------------------------------------------------------------------------
-- Q3. Top event templates inside failure windows vs. normal windows (lift)
--     slice on window label, roll-up to template; HDFS block sessions
-- ---------------------------------------------------------------------------
WITH per_label AS (
    SELECT w.label, c.template_key,
           SUM(c.event_count)            AS events,
           COUNT(DISTINCT c.window_key)  AS windows_with_event
    FROM fact_window_event_count c
    JOIN dim_session_window w USING (window_key)
    WHERE w.source = 'hdfs' AND w.kind = 'block'
    GROUP BY w.label, c.template_key
), totals AS (
    SELECT label, COUNT(*) AS n_windows FROM dim_session_window
    WHERE source='hdfs' AND kind='block' GROUP BY label
)
SELECT et.event_id, LEFT(et.template, 70) AS template,
       ROUND(100.0 * a.windows_with_event / ta.n_windows, 2) AS pct_anomalous_blocks,
       ROUND(100.0 * COALESCE(n.windows_with_event,0) / tn.n_windows, 2) AS pct_normal_blocks,
       ROUND((1.0 * a.windows_with_event / ta.n_windows)
             / NULLIF(1.0 * COALESCE(n.windows_with_event,0) / tn.n_windows, 0), 1) AS lift
FROM per_label a
JOIN totals ta ON ta.label = 1
JOIN totals tn ON tn.label = 0
LEFT JOIN per_label n ON n.label = 0 AND n.template_key = a.template_key
JOIN dim_event_template et ON et.template_key = a.template_key
WHERE a.label = 1
ORDER BY lift DESC NULLS FIRST, pct_anomalous_blocks DESC
LIMIT 10;

-- ---------------------------------------------------------------------------
-- Q4. Severity mix per component (BGL)  — drill-down node_component -> severity, as a pivot
-- ---------------------------------------------------------------------------
SELECT nc.component,
       COUNT(*) AS lines,
       SUM(CASE WHEN s.level='INFO'    THEN 1 ELSE 0 END) AS info,
       SUM(CASE WHEN s.level IN ('WARN','WARNING') THEN 1 ELSE 0 END) AS warning,
       SUM(CASE WHEN s.level='ERROR'   THEN 1 ELSE 0 END) AS error,
       SUM(CASE WHEN s.level='SEVERE'  THEN 1 ELSE 0 END) AS severe,
       SUM(CASE WHEN s.level='FATAL'   THEN 1 ELSE 0 END) AS fatal,
       SUM(CASE WHEN s.level='FAILURE' THEN 1 ELSE 0 END) AS failure,
       ROUND(100.0 * SUM(f.is_alert) / COUNT(*), 2) AS alert_pct
FROM fact_log_event f
JOIN dim_node_component nc USING (node_comp_key)
JOIN dim_severity s USING (severity_key)
WHERE f.source = 'bgl'
GROUP BY nc.component
ORDER BY lines DESC;

-- ---------------------------------------------------------------------------
-- Q5. Weekly failure trend with ROLLUP (BGL alerts by week, subtotal by month, grand total)
--     roll-up hour -> week -> month -> all, in one query
-- ---------------------------------------------------------------------------
SELECT t.year, t.month, t.week,
       COUNT(*)        AS lines,
       SUM(f.is_alert) AS alert_lines,
       ROUND(100.0 * SUM(f.is_alert) / COUNT(*), 3) AS alert_pct,
       GROUPING(t.year, t.month, t.week) AS grouping_level
FROM fact_log_event f
JOIN dim_time t USING (time_key)
WHERE f.source = 'bgl'
GROUP BY ROLLUP (t.year, t.month, t.week)
ORDER BY t.year NULLS LAST, t.month NULLS LAST, t.week NULLS LAST;

-- ---------------------------------------------------------------------------
-- Q6 (bonus). Drill-down: for the busiest failing node, which components and templates fail
-- ---------------------------------------------------------------------------
WITH top_node AS (
    SELECT nc.node FROM fact_log_event f JOIN dim_node_component nc USING (node_comp_key)
    WHERE f.source='bgl' AND f.is_alert=1 GROUP BY nc.node ORDER BY COUNT(*) DESC LIMIT 1
)
SELECT nc.node, nc.component, et.event_id, LEFT(et.template, 60) AS template, COUNT(*) AS alert_lines
FROM fact_log_event f
JOIN dim_node_component nc USING (node_comp_key)
JOIN dim_event_template et USING (template_key)
WHERE f.source='bgl' AND f.is_alert=1 AND nc.node = (SELECT node FROM top_node)
GROUP BY nc.node, nc.component, et.event_id, et.template
ORDER BY alert_lines DESC
LIMIT 10;
