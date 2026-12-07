#!/usr/bin/env python
"""
Generate a question -> SQL dataset over the LogMart star schema.

Each template has several English paraphrases and parameter slots filled with real values
sampled from the warehouse (nodes, components, event ids, dates, hours...).  Every gold query
is executed against PostgreSQL; pairs whose SQL fails, times out, or returns no rows are dropped,
so the dataset is execution-checked by construction.

    python text2sql/gen_dataset.py --n 2500 --out data/text2sql
Writes train.jsonl / eval.jsonl (80/20, seed 7050, stratified by template) + stats.json
"""
from __future__ import annotations

import argparse
import json
import os
import random
from collections import Counter, defaultdict
from pathlib import Path

import psycopg2

from schema import SCHEMA

DSN = os.environ.get("LOGMART_DSN", "postgresql://logmart:logmart@localhost:5432/logmart")

# ---------------------------------------------------------------------------
# templates: (id, [paraphrases], sql, slots)
# slot names map to value pools sampled from the warehouse (see pools())
# ---------------------------------------------------------------------------
T = [
 ("count_lines_source",
  ["How many log lines are there for {source}?", "Count the {source} log lines.", "Total number of {source} events in the warehouse?"],
  "SELECT COUNT(*) FROM fact_log_event WHERE source = '{source}'", ["source"]),
 ("count_alert_lines",
  ["How many BGL lines are alerts?", "Number of alert-labelled lines in BGL?", "Count BGL failure lines."],
  "SELECT COUNT(*) FROM fact_log_event WHERE source = 'bgl' AND is_alert = 1", []),
 ("alerts_by_node_top",
  ["Which {n} BGL nodes have the most alert lines?", "Top {n} nodes by number of alerts.", "List the {n} nodes with the highest alert count."],
  "SELECT nc.node, COUNT(*) AS alert_lines FROM fact_log_event f JOIN dim_node_component nc ON nc.node_comp_key = f.node_comp_key WHERE f.source = 'bgl' AND f.is_alert = 1 GROUP BY nc.node ORDER BY alert_lines DESC LIMIT {n}", ["n"]),
 ("alerts_for_node",
  ["How many alert lines did node {node} produce?", "Count the alerts on node {node}.", "Number of failure lines for {node}?"],
  "SELECT COUNT(*) FROM fact_log_event f JOIN dim_node_component nc ON nc.node_comp_key = f.node_comp_key WHERE f.source = 'bgl' AND f.is_alert = 1 AND nc.node = '{node}'", ["node"]),
 ("lines_for_component",
  ["How many {source} lines come from component {component}?", "Count lines of the {component} component in {source}.", "Number of {component} events for {source}?"],
  "SELECT COUNT(*) FROM fact_log_event f JOIN dim_node_component nc ON nc.node_comp_key = f.node_comp_key WHERE f.source = '{source}' AND nc.component = '{component}'", ["source_component"]),
 ("severity_mix",
  ["How many {source} lines per severity level?", "Break down {source} lines by severity.", "Count of {source} events for each log level."],
  "SELECT s.level, COUNT(*) AS lines FROM fact_log_event f JOIN dim_severity s ON s.severity_key = f.severity_key WHERE f.source = '{source}' GROUP BY s.level ORDER BY lines DESC", ["source"]),
 ("lines_by_level",
  ["How many {source} lines have level {level}?", "Count {level} lines in {source}.", "Number of {source} events at severity {level}?"],
  "SELECT COUNT(*) FROM fact_log_event f JOIN dim_severity s ON s.severity_key = f.severity_key WHERE f.source = '{source}' AND s.level = '{level}'", ["source_level"]),
 ("top_templates",
  ["What are the {n} most frequent event templates in {source}?", "Top {n} {source} event templates by line count.", "Which {n} templates occur most often in {source}?"],
  "SELECT t.event_id, t.template, COUNT(*) AS lines FROM fact_log_event f JOIN dim_event_template t ON t.template_key = f.template_key WHERE f.source = '{source}' GROUP BY t.event_id, t.template ORDER BY lines DESC LIMIT {n}", ["source", "n"]),
 ("lines_for_event",
  ["How many lines match event {event_id} in {source}?", "Count occurrences of template {event_id} for {source}.", "How often does {source} event {event_id} appear?"],
  "SELECT COUNT(*) FROM fact_log_event f JOIN dim_event_template t ON t.template_key = f.template_key WHERE f.source = '{source}' AND t.event_id = '{event_id}'", ["source_event"]),
 ("template_text",
  ["What is the template text of {source} event {event_id}?", "Show the message template for {event_id} in {source}.", "Which template does {source} {event_id} stand for?"],
  "SELECT template FROM dim_event_template WHERE source = '{source}' AND event_id = '{event_id}'", ["source_event"]),
 ("anomalous_blocks",
  ["How many HDFS blocks are labelled anomalous?", "Count the anomalous HDFS block sessions.", "Number of HDFS blocks with label 1?"],
  "SELECT COUNT(*) FROM dim_session_window WHERE source = 'hdfs' AND kind = 'block' AND label = 1", []),
 ("blocks_total",
  ["How many HDFS block sessions are there in total?", "Count all HDFS blocks.", "Total number of HDFS block windows?"],
  "SELECT COUNT(*) FROM dim_session_window WHERE source = 'hdfs' AND kind = 'block'", []),
 ("anomaly_rate",
  ["What share of HDFS blocks is anomalous?", "Anomaly rate of HDFS blocks?", "Fraction of HDFS block sessions labelled 1?"],
  "SELECT AVG(label) FROM dim_session_window WHERE source = 'hdfs' AND kind = 'block'", []),
 ("events_in_block",
  ["Which events occur in block {block} and how often?", "List the event counts for HDFS block {block}.", "Event templates inside block {block}?"],
  "SELECT t.event_id, c.event_count FROM fact_window_event_count c JOIN dim_session_window w ON w.window_key = c.window_key JOIN dim_event_template t ON t.template_key = c.template_key WHERE w.source = 'hdfs' AND w.kind = 'block' AND w.window_id = '{block}' ORDER BY c.event_count DESC", ["block"]),
 ("block_label",
  ["Is block {block} anomalous?", "What is the label of HDFS block {block}?", "Show the anomaly label for {block}."],
  "SELECT label FROM dim_session_window WHERE source = 'hdfs' AND kind = 'block' AND window_id = '{block}'", ["block"]),
 ("blocks_with_event",
  ["How many HDFS blocks contain event {event_id}?", "Number of block sessions where {event_id} appears?", "Count blocks with at least one {event_id} event."],
  "SELECT COUNT(DISTINCT c.window_key) FROM fact_window_event_count c JOIN dim_session_window w ON w.window_key = c.window_key JOIN dim_event_template t ON t.template_key = c.template_key WHERE w.source = 'hdfs' AND w.kind = 'block' AND t.source = 'hdfs' AND t.event_id = '{event_id}'", ["hdfs_event"]),
 ("anomalous_blocks_with_event",
  ["How many anomalous blocks contain event {event_id}?", "Count failing HDFS blocks that include {event_id}.", "Among anomalous blocks, how many have {event_id}?"],
  "SELECT COUNT(DISTINCT c.window_key) FROM fact_window_event_count c JOIN dim_session_window w ON w.window_key = c.window_key JOIN dim_event_template t ON t.template_key = c.template_key WHERE w.source = 'hdfs' AND w.kind = 'block' AND w.label = 1 AND t.source = 'hdfs' AND t.event_id = '{event_id}'", ["hdfs_event"]),
 ("alerts_by_hour_of_day",
  ["How many BGL alerts happened in each hour of the day?", "BGL alert lines grouped by hour of day.", "Distribution of BGL alerts over the 24 hours of the day?"],
  "SELECT d.hour, SUM(f.is_alert) AS alerts FROM fact_log_event f JOIN dim_time d ON d.time_key = f.time_key WHERE f.source = 'bgl' GROUP BY d.hour ORDER BY d.hour", []),
 ("alerts_on_day",
  ["How many BGL alert lines were logged on {day}?", "Count BGL alerts on {day}.", "Number of failure lines in BGL for {day}?"],
  "SELECT COUNT(*) FROM fact_log_event f JOIN dim_time d ON d.time_key = f.time_key WHERE f.source = 'bgl' AND f.is_alert = 1 AND d.day = '{day}'", ["bgl_day"]),
 ("lines_on_day",
  ["How many {source} lines were logged on {day}?", "Count {source} events dated {day}.", "Line count for {source} on {day}?"],
  "SELECT COUNT(*) FROM fact_log_event f JOIN dim_time d ON d.time_key = f.time_key WHERE f.source = '{source}' AND d.day = '{day}'", ["source_day"]),
 ("busiest_hours_on_day",
  ["Which {n} hours on {day} had the most BGL alerts?", "Top {n} alert hours for {day} in BGL.", "On {day}, list the {n} hours with most BGL failures."],
  "SELECT d.hour, SUM(f.is_alert) AS alerts FROM fact_log_event f JOIN dim_time d ON d.time_key = f.time_key WHERE f.source = 'bgl' AND d.day = '{day}' GROUP BY d.hour ORDER BY alerts DESC LIMIT {n}", ["bgl_day", "n"]),
 ("weekly_alerts",
  ["How many BGL alerts per ISO week in {year}?", "Weekly BGL alert counts for {year}.", "Alert lines by week during {year} in BGL."],
  "SELECT d.week, SUM(f.is_alert) AS alerts FROM fact_log_event f JOIN dim_time d ON d.time_key = f.time_key WHERE f.source = 'bgl' AND d.year = {year} GROUP BY d.week ORDER BY d.week", ["bgl_year"]),
 ("failed_windows",
  ["How many {kind} BGL windows contain a failure?", "Count labelled {kind} windows in BGL.", "Number of BGL {kind} windows with label 1?"],
  "SELECT COUNT(*) FROM dim_session_window WHERE source = 'bgl' AND kind = '{kind}' AND label = 1", ["kind"]),
 ("window_failure_rate",
  ["What fraction of BGL {kind} windows is labelled as failure?", "Failure rate of {kind} windows in BGL?", "Share of BGL {kind} windows with a failure?"],
  "SELECT AVG(label) FROM dim_session_window WHERE source = 'bgl' AND kind = '{kind}'", ["kind"]),
 ("node_components",
  ["Which components appear on node {node} and with how many lines?", "Line count per component for node {node}.", "Break down node {node} by component."],
  "SELECT nc.component, COUNT(*) AS lines FROM fact_log_event f JOIN dim_node_component nc ON nc.node_comp_key = f.node_comp_key WHERE nc.node = '{node}' GROUP BY nc.component ORDER BY lines DESC", ["node"]),
 ("node_top_event",
  ["What is the most common event on node {node}?", "Most frequent template for node {node}?", "Which event id appears most on {node}?"],
  "SELECT t.event_id, COUNT(*) AS lines FROM fact_log_event f JOIN dim_node_component nc ON nc.node_comp_key = f.node_comp_key JOIN dim_event_template t ON t.template_key = f.template_key WHERE nc.node = '{node}' GROUP BY t.event_id ORDER BY lines DESC LIMIT 1", ["node"]),
 ("first_last_ts",
  ["What is the time range covered by the {source} log?", "First and last timestamp in {source}?", "When does the {source} data start and end?"],
  "SELECT MIN(ts), MAX(ts) FROM fact_log_event WHERE source = '{source}'", ["source"]),
 ("distinct_nodes",
  ["How many distinct nodes are there in BGL?", "Count the BGL nodes.", "Number of different BGL node ids?"],
  "SELECT COUNT(DISTINCT node) FROM dim_node_component WHERE source = 'bgl'", []),
 ("templates_per_source",
  ["How many event templates does {source} have?", "Number of distinct templates for {source}?", "Count {source} event ids."],
  "SELECT COUNT(*) FROM dim_event_template WHERE source = '{source}'", ["source"]),
 ("avg_events_per_block",
  ["What is the average number of log lines per HDFS block?", "Mean lines per HDFS block session?", "Average block size in lines for HDFS?"],
  "SELECT AVG(n) FROM (SELECT COUNT(*) AS n FROM fact_log_event WHERE source = 'hdfs' GROUP BY window_key) x", []),
 ("alert_share_component",
  ["What share of lines is an alert for each BGL component?", "Alert percentage per BGL component.", "For every BGL component, the fraction of alert lines?"],
  "SELECT nc.component, AVG(f.is_alert) AS alert_share FROM fact_log_event f JOIN dim_node_component nc ON nc.node_comp_key = f.node_comp_key WHERE f.source = 'bgl' GROUP BY nc.component ORDER BY alert_share DESC", []),
 ("event_lift_anomalous",
  ["In how many anomalous and how many normal HDFS blocks does {event_id} occur?", "Occurrences of {event_id} split by block label.", "Count blocks containing {event_id} per label."],
  "SELECT w.label, COUNT(DISTINCT c.window_key) AS blocks FROM fact_window_event_count c JOIN dim_session_window w ON w.window_key = c.window_key JOIN dim_event_template t ON t.template_key = c.template_key WHERE w.source = 'hdfs' AND w.kind = 'block' AND t.source = 'hdfs' AND t.event_id = '{event_id}' GROUP BY w.label ORDER BY w.label", ["hdfs_event"]),
 ("messages_sample",
  ["Show {n} example messages for {source} event {event_id}.", "Give me {n} raw lines of template {event_id} from {source}.", "Sample {n} messages matching {event_id} in {source}."],
  "SELECT f.message FROM fact_log_event f JOIN dim_event_template t ON t.template_key = f.template_key WHERE f.source = '{source}' AND t.event_id = '{event_id}' ORDER BY f.line_id LIMIT {n}", ["source_event", "n"]),
 ("lines_in_week",
  ["How many {source} lines were logged in ISO week {week} of {year}?", "Count {source} events in week {week}, {year}.", "{source} line count for week {week} of {year}?"],
  "SELECT COUNT(*) FROM fact_log_event f JOIN dim_time d ON d.time_key = f.time_key WHERE f.source = '{source}' AND d.year = {year} AND d.week = {week}", ["source_week"]),
 ("alerts_by_level",
  ["How many BGL alert lines per severity level?", "Severity breakdown of BGL alerts.", "Count BGL failure lines by log level."],
  "SELECT s.level, COUNT(*) AS alerts FROM fact_log_event f JOIN dim_severity s ON s.severity_key = f.severity_key WHERE f.source = 'bgl' AND f.is_alert = 1 GROUP BY s.level ORDER BY alerts DESC", []),
]


# two extra paraphrases per template, generated from the first one so every template has >= 5 wordings
def _expand(paraphrases):
    base = paraphrases[0].rstrip("?.")
    extra = [f"Please tell me: {base[0].lower() + base[1:]}?", f"Query the warehouse: {base[0].lower() + base[1:]}."]
    return paraphrases + [e for e in extra if e not in paraphrases]


T = [(tid, _expand(ps), sql, pools_) for tid, ps, sql, pools_ in T]


def pools(cur):
    q = lambda sql: [r for r in (cur.execute(sql) or cur.fetchall())]
    p = {}
    p["source"] = [("hdfs",), ("bgl",)]
    p["n"] = [(3,), (5,), (10,), (20,)]
    p["kind"] = [("fixed_1h",), ("sliding_6h",)]
    p["node"] = q("SELECT nc.node FROM fact_log_event f JOIN dim_node_component nc USING (node_comp_key) WHERE f.source='bgl' AND f.is_alert=1 GROUP BY nc.node ORDER BY COUNT(*) DESC LIMIT 120")
    p["source_component"] = q("SELECT source, component FROM dim_node_component GROUP BY 1,2 HAVING COUNT(*)>0 ORDER BY random() LIMIT 80")
    p["source_level"] = q("SELECT DISTINCT f.source, s.level FROM fact_log_event f JOIN dim_severity s USING (severity_key)")
    p["source_event"] = q("SELECT source, event_id FROM (SELECT t.source, t.event_id, COUNT(*) n FROM fact_log_event f JOIN dim_event_template t USING (template_key) GROUP BY 1,2 ORDER BY n DESC LIMIT 150) x")
    p["hdfs_event"] = q("SELECT event_id FROM dim_event_template WHERE source='hdfs'")
    p["block"] = q("(SELECT window_id FROM dim_session_window WHERE source='hdfs' AND kind='block' AND label=1 ORDER BY random() LIMIT 80) UNION ALL (SELECT window_id FROM dim_session_window WHERE source='hdfs' AND kind='block' AND label=0 ORDER BY random() LIMIT 80)")
    p["bgl_day"] = q("SELECT d.day::text FROM fact_log_event f JOIN dim_time d USING (time_key) WHERE f.source='bgl' AND f.is_alert=1 GROUP BY d.day ORDER BY COUNT(*) DESC LIMIT 120")
    p["source_day"] = q("SELECT f.source, d.day::text FROM fact_log_event f JOIN dim_time d USING (time_key) GROUP BY 1,2 ORDER BY random() LIMIT 120")
    p["bgl_year"] = q("SELECT DISTINCT d.year FROM fact_log_event f JOIN dim_time d USING (time_key) WHERE f.source='bgl'")
    p["source_week"] = q("SELECT f.source, d.year, d.week FROM fact_log_event f JOIN dim_time d USING (time_key) GROUP BY 1,2,3 ORDER BY random() LIMIT 120")
    return p


SLOT_NAMES = {  # pool -> slot names in order
    "source": ["source"], "n": ["n"], "kind": ["kind"], "node": ["node"], "block": ["block"],
    "source_component": ["source", "component"], "source_level": ["source", "level"],
    "source_event": ["source", "event_id"], "hdfs_event": ["event_id"], "bgl_day": ["day"],
    "source_day": ["source", "day"], "bgl_year": ["year"], "source_week": ["source", "year", "week"],
}


def fill(template_pools, rng, pool):
    vals = {}
    for pname in template_pools:
        row = rng.choice(pool[pname])
        for k, v in zip(SLOT_NAMES[pname], row):
            vals[k] = v
    return vals


def execute_ok(cur, sql):
    try:
        cur.execute("SAVEPOINT s")
        cur.execute(sql)
        rows = cur.fetchall()
        cur.execute("RELEASE SAVEPOINT s")
        return len(rows) > 0 and not (len(rows) == 1 and all(v is None for v in rows[0]))
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT s")
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=2500)
    ap.add_argument("--out", default="data/text2sql")
    ap.add_argument("--seed", type=int, default=7050)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)

    conn = psycopg2.connect(DSN)
    cur = conn.cursor()
    cur.execute("SET search_path TO dw, public; SET statement_timeout = '20s'")
    pool = pools(cur)

    per_template = max(args.n // len(T), 1)
    examples, seen, dropped = [], set(), Counter()
    import time
    t_start = time.time()
    for i, (tid, paraphrases, sql, tpools) in enumerate(T, 1):
        t0 = time.time()
        tries = 0
        made = 0
        while made < per_template and tries < per_template * 6:
            tries += 1
            vals = fill(tpools, rng, pool)
            q = rng.choice(paraphrases).format(**vals)
            s = sql.format(**vals)
            key = (q, s)
            if key in seen:
                dropped["duplicate"] += 1
                continue
            if not execute_ok(cur, s):
                dropped["exec_failed_or_empty"] += 1
                continue
            seen.add(key)
            examples.append({"template_id": tid, "question": q, "context": SCHEMA, "answer": s})
            made += 1
        print(f"  [{i:>2}/{len(T)}] {tid:<28} {made:>3} pairs  {time.time()-t0:5.1f}s  (total {time.time()-t_start:5.0f}s)", flush=True)

    # stratified 80/20 split by template
    by_t = defaultdict(list)
    for e in examples:
        by_t[e["template_id"]].append(e)
    train, ev = [], []
    for tid, items in by_t.items():
        rng.shuffle(items)
        k = max(1, int(round(len(items) * 0.2)))
        ev += items[:k]; train += items[k:]
    rng.shuffle(train); rng.shuffle(ev)
    for name, data in (("train", train), ("eval", ev)):
        with open(out / f"{name}.jsonl", "w") as f:
            for e in data:
                f.write(json.dumps(e) + "\n")
    stats = {"templates": len(T), "examples": len(examples), "train": len(train), "eval": len(ev),
             "dropped": dict(dropped), "per_template": {t: len(v) for t, v in by_t.items()}}
    (out / "stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps({k: v for k, v in stats.items() if k != "per_template"}, indent=2))


if __name__ == "__main__":
    main()
