#!/usr/bin/env python
"""
Supervised failure detection on event-count vectors from the warehouse.

Baseline (reproduces He et al., ISSRE 2016): decision tree, logistic regression, linear SVM
on raw event counts.  Proposed: random forest and gradient-boosted trees (XGBoost) on
TF-IDF-weighted counts with class weighting.

Protocol: time-ordered 80/20 split (train on the earliest 80 % of windows, test on the latest
20 %), five runs with seeds 0-4, precision / recall / F1 on the failure class.

    python mining/classify.py                      # all datasets
    python mining/classify.py --datasets hdfs:block bgl:sliding_6h --seeds 3
Outputs results/mining/classification_runs.csv and classification_summary.csv (+ markdown).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_fscore_support
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC
from sklearn.tree import DecisionTreeClassifier

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import load_matrix  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "results" / "mining"
OUT.mkdir(parents=True, exist_ok=True)

BASELINE = {
    "DecisionTree": lambda s: DecisionTreeClassifier(random_state=s),
    "LogisticRegression": lambda s: LogisticRegression(max_iter=2000, random_state=s),
    "LinearSVM": lambda s: LinearSVC(random_state=s, max_iter=5000, dual="auto"),
}
PROPOSED = {
    "RandomForest": lambda s: RandomForestClassifier(n_estimators=300, n_jobs=-1, class_weight="balanced",
                                                     random_state=s),
    "XGBoost": None,  # built per run (needs scale_pos_weight from the training fold)
}


def xgb(seed, pos_weight):
    from xgboost import XGBClassifier
    return XGBClassifier(n_estimators=400, max_depth=6, learning_rate=0.1, subsample=0.9,
                         colsample_bytree=0.9, scale_pos_weight=pos_weight, random_state=seed,
                         n_jobs=-1, tree_method="hist", eval_metric="logloss")


def time_split(X, y, frac=0.8):
    n = int(len(X) * frac)
    return X.iloc[:n], X.iloc[n:], y.iloc[:n], y.iloc[n:]


def prf(y_true, y_pred):
    p, r, f, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
    return p, r, f


def run_dataset(source, kind, seeds):
    X, y, meta = load_matrix(source, kind)
    Xtr, Xte, ytr, yte = time_split(X, y)
    print(f"\n### {source}:{kind}  windows={len(X):,} templates={X.shape[1]} "
          f"failures={int(y.sum()):,} ({y.mean():.2%})  train={len(Xtr):,} test={len(Xte):,} "
          f"test failures={int(yte.sum()):,}", flush=True)
    rows = []

    # --- baseline: raw counts (He et al. 2016 setting) ----------------------
    for name, mk in BASELINE.items():
        for s in seeds:
            t0 = time.time()
            clf = mk(s)
            A, B = Xtr.values, Xte.values
            if name != "DecisionTree":          # linear models want scaled inputs
                sc = StandardScaler().fit(A)
                A, B = sc.transform(A), sc.transform(B)
            clf.fit(A, ytr)
            p, r, f = prf(yte, clf.predict(B))
            rows.append(dict(source=source, kind=kind, group="baseline", model=name, weighting="counts",
                             seed=s, precision=p, recall=r, f1=f, seconds=time.time() - t0))
            print(f"  {name:<20} counts  seed={s}  P={p:.3f} R={r:.3f} F1={f:.3f}  {time.time()-t0:5.1f}s", flush=True)

    # --- proposed: TF-IDF weighting + class weighting -----------------------
    tfidf = TfidfTransformer(sublinear_tf=True).fit(Xtr.values)
    A, B = tfidf.transform(Xtr.values).toarray(), tfidf.transform(Xte.values).toarray()
    pos_w = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    for name in PROPOSED:
        for s in seeds:
            t0 = time.time()
            clf = xgb(s, pos_w) if name == "XGBoost" else PROPOSED[name](s)
            clf.fit(A, ytr)
            p, r, f = prf(yte, clf.predict(B))
            rows.append(dict(source=source, kind=kind, group="proposed", model=name, weighting="tfidf+classweight",
                             seed=s, precision=p, recall=r, f1=f, seconds=time.time() - t0))
            print(f"  {name:<20} tfidf   seed={s}  P={p:.3f} R={r:.3f} F1={f:.3f}  {time.time()-t0:5.1f}s", flush=True)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datasets", nargs="+", default=["hdfs:block", "bgl:fixed_1h", "bgl:sliding_6h"])
    ap.add_argument("--seeds", type=int, default=5)
    args = ap.parse_args()
    seeds = list(range(args.seeds))

    rows = []
    for ds in args.datasets:
        source, kind = ds.split(":")
        rows += run_dataset(source, kind, seeds)

    runs = pd.DataFrame(rows)
    runs.to_csv(OUT / "classification_runs.csv", index=False)
    summ = (runs.groupby(["source", "kind", "group", "model", "weighting"])
                .agg(precision=("precision", "mean"), recall=("recall", "mean"),
                     f1=("f1", "mean"), f1_std=("f1", "std"), seconds=("seconds", "mean"))
                .reset_index().sort_values(["source", "kind", "group", "f1"], ascending=[True, True, True, False]))
    summ.to_csv(OUT / "classification_summary.csv", index=False)

    md = ["| dataset | model | weighting | P | R | F1 (±sd) |", "|---|---|---|---|---|---|"]
    for r in summ.itertuples():
        md.append(f"| {r.source}:{r.kind} | {r.model} | {r.weighting} | {r.precision:.3f} | {r.recall:.3f} | "
                  f"{r.f1:.3f} (±{0 if np.isnan(r.f1_std) else r.f1_std:.3f}) |")
    (OUT / "classification_summary.md").write_text("\n".join(md) + "\n")
    print("\n" + "\n".join(md))
    print("\nHe et al. 2016 reference: HDFS ≈0.98 F1 for all three; BGL sliding-window SVM 0.85, DT 0.74, LR 0.80")


if __name__ == "__main__":
    main()
