"""Pull event-count matrices for mining straight from the warehouse.

X rows = windows (sorted by start time), columns = event templates, values = counts.
Returns (X: DataFrame, y: Series of 0/1 labels, meta: DataFrame with window_id/start_ts)."""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

DSN = os.environ.get("LOGMART_DSN", "postgresql://logmart:logmart@localhost:5432/logmart")
CACHE = Path(__file__).resolve().parent.parent / "data" / "processed"


def engine():
    return create_engine(DSN.replace("postgresql://", "postgresql+psycopg2://"))


def load_matrix(source: str, kind: str, use_cache: bool = True):
    """source: 'hdfs' | 'bgl'; kind: 'block' | 'fixed_1h' | 'sliding_6h'"""
    f = CACHE / f"features_{source}_{kind}.parquet"
    if use_cache and f.exists():
        df = pd.read_parquet(f)
    else:
        q = text("""
            SELECT w.window_key, w.window_id, w.start_ts, w.label, et.event_id, c.event_count
            FROM dw.fact_window_event_count c
            JOIN dw.dim_session_window w USING (window_key)
            JOIN dw.dim_event_template et USING (template_key)
            WHERE w.source = :s AND w.kind = :k
        """)
        with engine().connect() as con:
            long = pd.read_sql(q, con, params={"s": source, "k": kind})
        X = long.pivot_table(index="window_key", columns="event_id", values="event_count",
                             aggfunc="sum", fill_value=0)
        meta = long.drop_duplicates("window_key").set_index("window_key")[["window_id", "start_ts", "label"]]
        df = meta.join(X).sort_values("start_ts")
        CACHE.mkdir(parents=True, exist_ok=True)
        df.to_parquet(f)
    meta = df[["window_id", "start_ts", "label"]]
    X = df.drop(columns=["window_id", "start_ts", "label"]).astype("int32")
    return X, meta["label"].astype(int), meta
