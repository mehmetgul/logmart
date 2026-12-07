#!/usr/bin/env python
"""Run every query in sql/04_olap_queries.sql, time it, save results to results/olap/Qn.csv
and a timing table to results/olap/timings.json (the <5 s success criterion)."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import pandas as pd
import psycopg2

DSN = os.environ.get("LOGMART_DSN", "postgresql://logmart:logmart@localhost:5432/logmart")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "olap"
OUT.mkdir(parents=True, exist_ok=True)

sql = (ROOT / "sql" / "04_olap_queries.sql").read_text()
sql = re.sub(r"^\\.*$", "", sql, flags=re.M)             # drop psql meta-commands
blocks = re.split(r"^-- -+\n-- (Q\d[^\n]*)\n", sql, flags=re.M)
# blocks = [preamble, title1, body1, title2, body2, ...]
preamble = blocks[0]
conn = psycopg2.connect(DSN)
cur = conn.cursor()
cur.execute(preamble)

timings = []
for title, body in zip(blocks[1::2], blocks[2::2]):
    qid = title.split(".")[0].split(" ")[0]
    stmt = "\n".join(l for l in body.splitlines() if not l.startswith("--")).strip().rstrip(";")
    t0 = time.time()
    cur.execute(stmt)
    rows = cur.fetchall()
    secs = time.time() - t0
    cols = [d[0] for d in cur.description]
    df = pd.DataFrame(rows, columns=cols)
    df.to_csv(OUT / f"{qid}.csv", index=False)
    timings.append({"query": qid, "title": title, "rows": len(df), "seconds": round(secs, 3)})
    print(f"\n=== {title}  [{secs:.2f}s, {len(df)} rows] ===")
    with pd.option_context("display.width", 160, "display.max_columns", 20):
        print(df.head(12).to_string(index=False))

(OUT / "timings.json").write_text(json.dumps(timings, indent=2))
print("\n" + pd.DataFrame(timings)[["query", "rows", "seconds"]].to_string(index=False))
