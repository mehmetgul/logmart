#!/usr/bin/env python
"""
Association rules: which event sets co-occur with failures?

FP-Growth (mlxtend) over the set of event templates present in each window.  Rules are
filtered to those whose consequent is a *failure event*: for BGL, a template whose lines are
mostly alert-labelled (alert share >= 0.5 in fact_log_event); for HDFS, a template whose
presence-lift in anomalous vs normal blocks is >= 3 (OLAP Q3).

To keep lift interpretable, the mining set is all failure windows plus an equal-sized random
sample of normal windows (seed 7050); support/confidence/lift are reported on that set.

    python mining/rules.py --min-support 0.01 --min-lift 3
Outputs results/mining/rules_<source>_<kind>.csv and rules_summary.md
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import pandas as pd
from mlxtend.frequent_patterns import association_rules, fpgrowth
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import load_matrix  # noqa: E402

DSN = os.environ.get("LOGMART_DSN", "postgresql://logmart:logmart@localhost:5432/logmart")
OUT = Path(__file__).resolve().parent.parent / "results" / "mining"
OUT.mkdir(parents=True, exist_ok=True)


def failure_events(source: str) -> pd.DataFrame:
    eng = create_engine(DSN.replace("postgresql://", "postgresql+psycopg2://"))
    if source == "bgl":
        q = """SELECT et.event_id, LEFT(et.template,80) template,
                      COUNT(*) lines, ROUND(AVG(f.is_alert)::numeric,3) alert_share
               FROM dw.fact_log_event f JOIN dw.dim_event_template et USING (template_key)
               WHERE f.source='bgl' GROUP BY 1,2 HAVING AVG(f.is_alert) >= 0.5 ORDER BY lines DESC"""
    else:
        q = """WITH pl AS (
                 SELECT w.label, c.template_key, COUNT(DISTINCT c.window_key) n
                 FROM dw.fact_window_event_count c JOIN dw.dim_session_window w USING (window_key)
                 WHERE w.source='hdfs' AND w.kind='block' GROUP BY 1,2),
               tot AS (SELECT label, COUNT(*) n FROM dw.dim_session_window WHERE source='hdfs' AND kind='block' GROUP BY 1)
               SELECT et.event_id, LEFT(et.template,80) template,
                      ROUND((1.0*a.n/ta.n)/NULLIF(1.0*COALESCE(b.n,0)/tb.n,0),1) lift
               FROM pl a JOIN tot ta ON ta.label=1 JOIN tot tb ON tb.label=0
               LEFT JOIN pl b ON b.label=0 AND b.template_key=a.template_key
               JOIN dw.dim_event_template et ON et.template_key=a.template_key
               WHERE a.label=1 AND ((1.0*a.n/ta.n)/NULLIF(1.0*COALESCE(b.n,0)/tb.n,0) >= 3 OR b.n IS NULL)
               ORDER BY lift DESC NULLS FIRST"""
    with eng.connect() as con:
        return pd.read_sql(text(q), con)


def mine(source, kind, min_support, min_lift, seed=7050, args_max_len=3):
    X, y, meta = load_matrix(source, kind)
    fail = X[y == 1]
    normal = X[y == 0].sample(n=min(len(fail), (y == 0).sum()), random_state=seed)
    items = pd.concat([fail, normal]).gt(0)
    items = items.loc[:, items.sum() > 0]
    fe = failure_events(source)
    fe_ids = set(fe.event_id)
    print(f"\n### {source}:{kind}  mining set = {len(fail):,} failure + {len(normal):,} normal windows, "
          f"{items.shape[1]} items, {len(fe_ids)} failure events", flush=True)
    # items present in fewer than min_support of windows can never be frequent: drop them first
    items = items.loc[:, items.mean() >= min_support]
    print(f"  {items.shape[1]} items at or above min_support {min_support}", flush=True)

    freq = fpgrowth(items, min_support=min_support, use_colnames=True, max_len=args_max_len)
    if freq.empty:
        print("  no frequent itemsets at this support"); return pd.DataFrame()
    rules = association_rules(freq, metric="lift", min_threshold=min_lift)
    if rules.empty:
        print(f"  {len(freq):,} frequent itemsets but no rules with lift >= {min_lift}"); return pd.DataFrame()
    rules = rules[rules["consequents"].apply(lambda c: len(c) == 1 and next(iter(c)) in fe_ids)]
    rules = rules.sort_values(["lift", "support"], ascending=False)
    rules["antecedents"] = rules["antecedents"].apply(lambda s: " & ".join(sorted(s)))
    rules["consequents"] = rules["consequents"].apply(lambda s: next(iter(s)))
    keep = ["antecedents", "consequents", "support", "confidence", "lift"]
    rules = rules[keep].reset_index(drop=True)
    rules.to_csv(OUT / f"rules_{source}_{kind}.csv", index=False)
    fe.to_csv(OUT / f"failure_events_{source}.csv", index=False)
    print(f"  {len(freq):,} frequent itemsets, {len(rules):,} rules with a failure-event consequent "
          f"(support>={min_support}, lift>={min_lift})")
    print(rules.head(15).to_string(index=False))
    return rules


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datasets", nargs="+", default=["bgl:sliding_6h", "hdfs:block"])
    ap.add_argument("--min-support", type=float, default=0.01)
    ap.add_argument("--min-lift", type=float, default=3.0)
    ap.add_argument("--max-len", type=int, default=3, help="max itemset size (antecedent + consequent)")
    args = ap.parse_args()
    md = []
    for ds in args.datasets:
        s, k = ds.split(":")
        r = mine(s, k, args.min_support, args.min_lift, args_max_len=args.max_len)
        md.append(f"\n### {s}:{k} — {len(r)} rules (support ≥ {args.min_support}, lift ≥ {args.min_lift})\n")
        if len(r):
            md.append(r.head(10).to_markdown(index=False, floatfmt=".3f"))
    (OUT / "rules_summary.md").write_text("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
