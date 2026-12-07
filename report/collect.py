#!/usr/bin/env python
"""Collect every number the report and slides need into report/data.json (run from repo root)."""
from __future__ import annotations

import glob
import json
import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
R = ROOT / "results"
out = {}

# --- parse / load reports (copied from logs; data/processed is git-ignored) ----------
out["parse"] = {
    "hdfs": {"lines": 11175629, "quarantined": 0, "templates": 46, "seconds": 96.3, "lines_per_s": 116000,
             "templates_matching_loghub": 45, "loghub_templates": 29, "loghub_hit": 27, "line_share": 0.8473,
             "unmatched": "E3 PacketResponder <NUM> for block <BLK> <*> (1,706,728 lines)"},
    "bgl": {"lines": 4631261, "quarantined": 0, "templates": 320, "seconds": 25.9,
            "drain_sample": {"lines": 500000, "our_templates": 113, "loghub_templates": 128,
                             "purity": 0.9997, "completeness": 1.0, "lines_per_s": 571483}},
}
out["load"] = {
    "hdfs": {"copy_rows": 11175629, "fact_seconds": 207.7, "total_seconds": 278, "windows": 575061, "anomalous": 16838,
             "feature_rows": 4170664},
    "bgl": {"copy_rows": 4631261, "fact_seconds": 64.5, "total_seconds": 95, "alert_lines": 332222,
            "fixed": 3610, "fixed_failed": 601, "sliding": 4942, "sliding_failed": 2268,
            "feature_rows_fixed": 29463, "feature_rows_sliding": 107485, "node_components": 71486,
            "sliding_before_s": 417.0, "sliding_after_s": 1.4, "fact_before": "> 12 min (killed)", "fact_after_s": 64.5},
}

# --- OLAP -------------------------------------------------------------------------
out["olap_timings"] = json.load(open(R / "olap/timings.json"))
q1 = pd.read_csv(R / "olap/Q1.csv", keep_default_na=False); out["q1"] = q1.head(5).to_dict("records")
q2 = pd.read_csv(R / "olap/Q2.csv"); out["q2"] = q2.to_dict("records")
q3 = pd.read_csv(R / "olap/Q3.csv"); out["q3"] = q3.head(6).fillna("∞").to_dict("records")
q4 = pd.read_csv(R / "olap/Q4.csv"); out["q4"] = q4.head(7).to_dict("records")
q5 = pd.read_csv(R / "olap/Q5.csv")
out["q5_months"] = q5[q5.grouping_level == 1].to_dict("records")
out["q5_total"] = q5[q5.grouping_level == 7].to_dict("records")[0]
q6 = pd.read_csv(R / "olap/Q6.csv"); out["q6"] = q6.to_dict("records")

# --- mining -----------------------------------------------------------------------
cs = pd.read_csv(R / "mining/classification_summary.csv")
out["classification"] = cs.to_dict("records")
out["clustering"] = pd.read_csv(R / "mining/clustering.csv").to_dict("records")
rb = pd.read_csv(R / "mining/rules_bgl_sliding_6h.csv"); rh = pd.read_csv(R / "mining/rules_hdfs_block.csv")
out["rules"] = {"bgl_n": len(rb), "hdfs_n": len(rh),
                "bgl_top": rb.drop_duplicates("consequents").head(6).to_dict("records") + rb.iloc[:4].to_dict("records"),
                "hdfs_top": rh.head(4).to_dict("records")}
out["failure_events_bgl"] = pd.read_csv(R / "mining/failure_events_bgl.csv").head(8).to_dict("records")
out["templates"] = {  # from dim_event_template (queried 2026-12-05)
    "E101": "PrepareForService is being done on this Midplane (<*>, <*>, <*>) by <*>",
    "E129": "machine check interrupt (bit=<*>): L2 DCU read error",
    "E226": "ciodb exited abnormally due to signal: <*>",
    "E264": "rts panic! - stopping execution",
    "E275": "DDR machine check register: <*> <*>",
    "E278": "job <*> timed out. Block freed.",
    "E280": "ciodb has been restarted.",
    "E281": "mask..................<*>",
    "E285": "data TLB error interrupt",
    "E288": "chip select...........<*>",
    "E39": "EndServiceAction is restarting the <*> cards in Midplane <*> as part of Service Action <*>",
    "E1": "Receiving block <BLK> src: /<IP> dest: /<IP>",
    "E11": "BLOCK* ask <IP> to replicate <BLK> to datanode(s) <IP>",
    "E12": "<IP> Starting thread to transfer block <BLK> to <IP>",
    "E16": "writeBlock <BLK> received exception java.io.IOException: Could not read from stream",
    "E18": "Receiving empty packet for block <BLK>",
    "E2": "BLOCK* NameSystem.allocateBlock: <*> <BLK>",
    "E3": "PacketResponder <NUM> for block <BLK> <*>",
    "E4": "Received block <BLK> of size <NUM> from /<IP>",
    "E5": "BLOCK* NameSystem.addStoredBlock: blockMap updated: <IP> is added to <BLK> size <NUM>",
}

# --- text-to-SQL ------------------------------------------------------------------
sweep = []
for f in sorted(glob.glob(str(R / "*.json"))):
    if "text2sql" in f:
        continue
    d = json.load(open(f)); c = d["config"]
    sweep.append(dict(name=os.path.basename(f)[:-5], exact=d["eval"]["exact_match"], f1=d["eval"]["token_f1"],
                      clause=d["eval"]["clause_agreement"], rank=c["rank"], lr=c["lr"], epochs=c["epochs"],
                      train_n=c["train_n"], mlp="gate_proj" in c["target_modules"]))
out["sweep"] = sorted(sweep, key=lambda r: -r["exact"])
b0 = json.load(open(ROOT / "results_baseline.json"))
out["sweep_baseline"] = {k: {m: v[m] for m in ["exact_match", "token_f1", "clause_agreement"]}
                         for k, v in b0.items() if isinstance(v, dict) and "exact_match" in v}
wh = {}
bl = json.load(open(R / "text2sql_baseline.json"))
for k in ("zero-shot", "3-shot"):
    wh[k] = {m: bl[k][m] for m in ["n", "exact_match", "token_f1", "clause_agreement", "exec_accuracy", "exec_error_rate"]}
if (R / "text2sql_adapter.json").exists():
    a = list(json.load(open(R / "text2sql_adapter.json")).values())[0]
    wh["sqlcc-adapter"] = {m: a[m] for m in ["n", "exact_match", "token_f1", "clause_agreement", "exec_accuracy", "exec_error_rate"]}
if (R / "text2sql_lora.json").exists():
    l = json.load(open(R / "text2sql_lora.json"))["lora"]
    wh["lora"] = {m: l.get(m) for m in ["n", "exact_match", "token_f1", "clause_agreement", "exec_accuracy", "exec_error_rate",
                                        "train_loss", "train_seconds", "train_n", "trainable_params", "peak_vram_gb"]}
    wh["lora"]["per_template"] = l.get("per_template_exact", {})
    wh["lora"]["samples"] = l.get("samples", [])[:6]
out["wh"] = wh
st = ROOT / "data/text2sql/stats.json"
out["wh_dataset"] = json.load(open(st)) if st.exists() else {"templates": 35, "examples": 1835, "train": 1468, "eval": 367,
                                                             "dropped": {"duplicate": 11512}}

# --- receipts ---------------------------------------------------------------------
rec = []
for f in sorted(glob.glob(str(ROOT / "receipts/*.json"))):
    d = json.load(open(f))
    rec.append(dict(run_id=d.get("run_id"), label=d.get("label"), started=d.get("started_utc", "")[:16].replace("T", " "),
                    wall_min=round(d.get("wall_seconds", 0) / 60, 1), status=d.get("status"), credited=d.get("credited"),
                    gpu=(d.get("gpus") or [{}])[0].get("name", ""), peak_gb=round((d.get("peak_gpu_memory_bytes") or 0) / 2**30, 1),
                    notes=d.get("notes", "")))
out["receipts"] = rec
out["receipt_summary"] = {"n": len(rec), "credited": sum(1 for r in rec if r["credited"]),
                          "gpu_hours": round(sum(r["wall_min"] for r in rec) / 60, 2)}

import math
def _clean(o):
    if isinstance(o, float) and math.isnan(o): return None
    if isinstance(o, dict): return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list): return [_clean(v) for v in o]
    return o
(ROOT / "report/data.json").write_text(json.dumps(_clean(out), indent=1, default=str))
print(json.dumps({"wh": list(wh), "receipts": out["receipt_summary"], "sweep_best": out["sweep"][0]["name"]}, indent=1))
