#!/usr/bin/env python
"""Figures for the report and slides, generated from results/ CSV/JSON. Run from the repo root."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "report" / "figures"
FIG.mkdir(parents=True, exist_ok=True)

C = {"ink": "#1f2937", "muted": "#6b7280", "grid": "#e5e7eb",
     "a": "#2563eb", "b": "#f59e0b", "c": "#10b981", "d": "#ef4444", "e": "#8b5cf6", "f": "#64748b"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": C["muted"],
                     "axes.labelcolor": C["ink"], "xtick.color": C["ink"], "ytick.color": C["ink"],
                     "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.color": C["grid"], "grid.linewidth": 0.6, "axes.axisbelow": True})


def save(fig, name):
    fig.tight_layout()
    fig.savefig(FIG / name, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print("wrote", FIG / name)


# ---------------------------------------------------------------- 1. star schema
def schema():
    fig, ax = plt.subplots(figsize=(10, 6.2))
    ax.set_xlim(0, 10); ax.set_ylim(0, 6.5); ax.axis("off"); ax.grid(False)

    def box(x, y, w, h, title, lines, fill, title_fill):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                    fc=fill, ec=C["ink"], lw=1.1))
        ax.add_patch(FancyBboxPatch((x, y + h - 0.42), w, 0.42, boxstyle="round,pad=0.02,rounding_size=0.08",
                                    fc=title_fill, ec=C["ink"], lw=1.1))
        ax.text(x + w / 2, y + h - 0.21, title, ha="center", va="center", fontsize=9.5, weight="bold", color="white")
        for i, l in enumerate(lines):
            ax.text(x + 0.12, y + h - 0.62 - i * 0.235, l, fontsize=7.6, va="center", color=C["ink"],
                    family="DejaVu Sans Mono")

    dims = {
        "dim_time": (0.2, 4.3, ["time_key (PK)", "hour_start, hour, day", "day_of_week, week", "month, year"]),
        "dim_event_template": (0.2, 2.25, ["template_key (PK)", "source, event_id", "template"]),
        "dim_node_component": (0.2, 0.3, ["node_comp_key (PK)", "source, node", "component"]),
        "dim_severity": (7.4, 4.3, ["severity_key (PK)", "level, rank"]),
        "dim_session_window": (7.4, 2.0, ["window_key (PK)", "source, kind", "window_id", "start_ts, end_ts", "label (1 = failure)"]),
    }
    for name, (x, y, lines) in dims.items():
        box(x, y, 2.4, 0.55 + 0.235 * len(lines), name, lines, "#f8fafc", C["f"])
    box(3.5, 2.6, 3.0, 2.95, "fact_log_event  (1 row / log line)",
        ["source, line_id (PK)", "ts, time_key (FK)", "template_key (FK)", "node_comp_key (FK)",
         "severity_key (FK)", "window_key (FK)", "pid, is_alert", "message"], "#eff6ff", C["a"])
    box(3.5, 0.3, 3.0, 1.55, "fact_window_event_count",
        ["window_key (FK)", "template_key (FK)", "event_count"], "#fffbeb", C["b"])
    # connectors
    def line(p, q):
        ax.annotate("", xy=q, xytext=p, arrowprops=dict(arrowstyle="-", color=C["muted"], lw=1.1))
    line((2.6, 5.0), (3.5, 4.9)); line((2.6, 2.9), (3.5, 3.8)); line((2.6, 1.0), (3.5, 3.1))
    line((7.4, 4.8), (6.5, 4.9)); line((7.4, 3.0), (6.5, 3.6))
    line((2.6, 2.6), (3.5, 1.1)); line((7.4, 2.6), (6.5, 1.1))
    ax.text(5.0, 6.3, "LogMart star schema (PostgreSQL, schema dw)", ha="center", fontsize=12, weight="bold", color=C["ink"])
    ax.text(5.0, 6.05, "15.8 M fact rows · 366 templates · 583,613 windows · 4.3 M window-feature rows", ha="center",
            fontsize=8.5, color=C["muted"])
    save(fig, "fig1_star_schema.png")


# ---------------------------------------------------------------- 2. classification
def classification():
    df = pd.read_csv(ROOT / "results/mining/classification_summary.csv")
    order = ["DecisionTree", "LogisticRegression", "LinearSVM", "RandomForest", "XGBoost"]
    short = {"DecisionTree": "Decision tree", "LogisticRegression": "Logistic reg.", "LinearSVM": "Linear SVM",
             "RandomForest": "Random forest*", "XGBoost": "XGBoost*"}
    sets = [("hdfs", "block", "HDFS blocks"), ("bgl", "fixed_1h", "BGL 1 h fixed"), ("bgl", "sliding_6h", "BGL 6 h sliding")]
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
    for ax, (s, k, title) in zip(axes, sets):
        d = df[(df.source == s) & (df.kind == k)].set_index("model").loc[order]
        cols = [C["f"]] * 3 + [C["a"], C["a"]]
        bars = ax.bar(range(5), d.f1, yerr=d.f1_std.fillna(0), color=cols, capsize=3, width=0.7)
        for b, v, sd in zip(bars, d.f1, d.f1_std.fillna(0)):
            ax.text(b.get_x() + b.get_width() / 2, v + sd + 0.02, f"{v:.3f}" if s == "hdfs" else f"{v:.2f}",
                    ha="center", fontsize=8)
        ax.set_xticks(range(5)); ax.set_xticklabels([short[m] for m in order], rotation=30, ha="right", fontsize=8.5)
        ax.set_title(title, fontsize=10.5); ax.set_ylim(0, 1.12)
        ref = {"hdfs": 0.98, "bgl": None}[s]
    axes[0].set_ylabel("F1 on failure class (test, time-ordered 80/20)")
    axes[1].axhline(0.85, ls="--", color=C["d"], lw=1); axes[2].axhline(0.85, ls="--", color=C["d"], lw=1)
    axes[1].text(4.4, 0.87, "He et al. 2016 SVM 0.85", color=C["d"], fontsize=7.5, ha="right")
    fig.suptitle("Supervised failure detection — grey: He et al. baseline (raw counts); blue*: TF-IDF + class weighting",
                 fontsize=10, color=C["ink"])
    save(fig, "fig3_classification_f1.png")


# ---------------------------------------------------------------- 3. OLAP Q2: hour of day
def hour_of_day():
    q = pd.read_csv(ROOT / "results/olap/Q2.csv")
    fig, ax1 = plt.subplots(figsize=(9, 3.4))
    ax1.bar(q.hour - 0.2, q.bgl_alert_pct, width=0.4, color=C["a"], label="BGL: % of lines that are alerts")
    ax1.set_ylabel("BGL alert %", color=C["a"]); ax1.set_xlabel("hour of day (log timestamp)")
    ax1.set_xticks(range(0, 24))
    ax2 = ax1.twinx(); ax2.grid(False)
    rate = (100 * q.hdfs_anomalous_blocks / q.hdfs_blocks_started.where(q.hdfs_blocks_started > 0)).fillna(0)
    ax2.bar(q.hour + 0.2, rate, width=0.4, color=C["b"], label="HDFS: % of blocks started that are anomalous")
    ax2.set_ylabel("HDFS anomalous block %", color=C["b"])
    h1, l1 = ax1.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=8, frameon=False)
    ax1.set_title("OLAP Q2 — failure rate by hour of day (roll-up on dim_time)", fontsize=10.5, pad=26)
    save(fig, "fig2_q2_hour_of_day.png")


# ---------------------------------------------------------------- 4. OLAP Q5: weekly trend
def weekly():
    q = pd.read_csv(ROOT / "results/olap/Q5.csv")
    w = q[q.grouping_level == 0].copy()
    w["label"] = w.year.astype(int).astype(str) + "-W" + w.week.astype(int).astype(str).str.zfill(2)
    fig, ax = plt.subplots(figsize=(9, 3.2))
    ax.bar(range(len(w)), w.alert_lines, color=C["a"])
    ax.set_xticks(range(len(w))); ax.set_xticklabels(w.label, rotation=90, fontsize=7)
    ax.set_ylabel("BGL alert lines per ISO week"); ax.set_yscale("log")
    ax.set_title("OLAP Q5 — weekly alert volume (GROUP BY ROLLUP year, month, week), log scale", fontsize=10.5)
    top = w.sort_values("alert_lines", ascending=False).head(1).iloc[0]
    ax.annotate(f"{top.label}: {int(top.alert_lines):,}\n(data TLB storm on one node)",
                xy=(list(w.label).index(top.label), top.alert_lines), xytext=(8, top.alert_lines * 0.6),
                fontsize=8, arrowprops=dict(arrowstyle="->", color=C["muted"]))
    save(fig, "fig2b_q5_weekly.png")


# ---------------------------------------------------------------- 5. text-to-SQL
def text2sql():
    rows = []
    b = json.load(open(ROOT / "results/text2sql_baseline.json"))
    rows.append(("Zero-shot", b["zero-shot"]))
    rows.append(("3-shot", b["3-shot"]))
    a = ROOT / "results/text2sql_adapter.json"
    if a.exists():
        rows.append(("sql-create-context\nadapter (no WH data)", list(json.load(open(a)).values())[0]))
    l = ROOT / "results/text2sql_lora.json"
    if l.exists():
        rows.append(("LoRA r32 on\nwarehouse pairs", json.load(open(l))["lora"]))
    names = [r[0] for r in rows]
    em = [r[1]["exact_match"] for r in rows]; ex = [r[1]["exec_accuracy"] for r in rows]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    x = range(len(rows))
    b1 = ax.bar([i - 0.2 for i in x], em, width=0.4, color=C["f"], label="exact match (normalised text)")
    b2 = ax.bar([i + 0.2 for i in x], ex, width=0.4, color=C["a"], label="execution accuracy (PostgreSQL)")
    for bars in (b1, b2):
        for bb in bars:
            ax.text(bb.get_x() + bb.get_width() / 2, bb.get_height() + 0.02, f"{bb.get_height():.2f}", ha="center", fontsize=8)
    ax.axhline(0.80, ls="--", color=C["d"], lw=1); ax.text(-0.4, 0.82, "proposal target 0.80", color=C["d"], fontsize=8)
    ax.set_xticks(list(x)); ax.set_xticklabels(names, fontsize=8.5); ax.set_ylim(0, 1.1)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax.set_title(f"Text-to-SQL over the warehouse — Qwen2.5-Coder-1.5B, n = {rows[0][1]['n']} held-out questions", fontsize=10.5)
    save(fig, "fig4_text2sql.png")


# ---------------------------------------------------------------- 6. sweep
def sweep():
    import glob, os
    recs = []
    for f in sorted(glob.glob(str(ROOT / "results/*.json"))):
        if "text2sql" in f:
            continue
        d = json.load(open(f)); cfg = d["config"]
        recs.append(dict(name=os.path.basename(f)[:-5], em=d["eval"]["exact_match"], rank=cfg["rank"], lr=cfg["lr"],
                         ep=cfg["epochs"], n=cfg["train_n"], mlp="gate_proj" in cfg["target_modules"]))
    df = pd.DataFrame(recs).sort_values("em")
    base = json.load(open(ROOT / "results_baseline.json"))
    fig, ax = plt.subplots(figsize=(8, 4))
    colors = [C["a"] if m else C["f"] for m in df.mlp]
    ax.barh(range(len(df)), df.em, color=colors)
    ax.set_yticks(range(len(df)))
    ax.set_yticklabels([f"{r.name}  (r={r.rank}, lr={r.lr:g}, {r.ep:g} ep, n={r.n})" for r in df.itertuples()], fontsize=7.5)
    for i, v in enumerate(df.em):
        ax.text(v + 0.005, i, f"{v:.3f}", va="center", fontsize=7.5)
    ax.axvline(base["3-shot"]["exact_match"], ls="--", color=C["d"], lw=1)
    ax.text(base["3-shot"]["exact_match"] + 0.005, -0.8, f"3-shot prompting {base['3-shot']['exact_match']:.3f}", color=C["d"], fontsize=7.5)
    ax.set_xlim(0.5, 0.85); ax.set_xlabel("exact match on 500 held-out sql-create-context examples")
    ax.set_title("LoRA sweep, Sep 27 (blue = attention + MLP targets, grey = attention only)", fontsize=10)
    save(fig, "fig5_sweep.png")


if __name__ == "__main__":
    schema(); classification(); hour_of_day(); weekly(); text2sql(); sweep()
