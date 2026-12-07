#!/usr/bin/env python
"""
Unsupervised comparison: PCA subspace anomaly detection (Xu et al. 2009 / He et al. 2016 setting)
and k-means on event-count vectors.  Labels are used only for scoring.

PCA : TF-IDF + zero-mean; keep the components explaining 95 % of variance (normal subspace);
      squared prediction error (SPE) in the residual subspace; threshold = Q-statistic at alpha 0.001.
k-means : log1p counts, standardised; k clusters; anomaly score = distance to own centroid;
      threshold = the (1 - failure rate) quantile of scores on the training part (time-ordered 80 %).

    python mining/cluster.py
Outputs results/mining/clustering.csv / clustering.md
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.metrics import precision_recall_fscore_support
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import load_matrix  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "results" / "mining"
OUT.mkdir(parents=True, exist_ok=True)


def q_statistic_threshold(eigvals_residual: np.ndarray, alpha: float = 0.001) -> float:
    """Jackson & Mudholkar Q-statistic threshold for the SPE."""
    th = [np.sum(eigvals_residual ** i) for i in (1, 2, 3)]
    if th[0] <= 0:
        return np.inf
    h0 = 1 - 2 * th[0] * th[2] / (3 * th[1] ** 2)
    c = norm.ppf(1 - alpha)
    return th[0] * (c * np.sqrt(2 * th[1] * h0 ** 2) / th[0] + 1 + th[1] * h0 * (h0 - 1) / th[0] ** 2) ** (1 / h0)


def pca_detect(Xtr, Xte, var=0.95, alpha=0.001):
    tfidf = TfidfTransformer(sublinear_tf=False).fit(Xtr)
    A, B = tfidf.transform(Xtr).toarray(), tfidf.transform(Xte).toarray()
    mu = A.mean(0)
    A, B = A - mu, B - mu
    full = PCA().fit(A)
    k = int(np.searchsorted(np.cumsum(full.explained_variance_ratio_), var) + 1)
    P = full.components_[:k].T                       # normal subspace
    resid = lambda M: M - (M @ P) @ P.T
    spe = lambda M: np.sum(resid(M) ** 2, axis=1)
    thr = q_statistic_threshold(full.explained_variance_[k:], alpha)
    return (spe(B) > thr).astype(int), k, float(thr)


def kmeans_detect(Xtr, Xte, ytr, k=8, seed=0):
    sc = StandardScaler().fit(np.log1p(Xtr))
    A, B = sc.transform(np.log1p(Xtr)), sc.transform(np.log1p(Xte))
    km = KMeans(n_clusters=k, n_init=10, random_state=seed).fit(A)
    dist = lambda M: np.min(km.transform(M), axis=1)
    thr = np.quantile(dist(A), 1 - max(ytr.mean(), 1e-4))
    return (dist(B) > thr).astype(int), float(thr)


def prf(y, p):
    a, b, c, _ = precision_recall_fscore_support(y, p, average="binary", zero_division=0)
    return a, b, c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datasets", nargs="+", default=["hdfs:block", "bgl:fixed_1h", "bgl:sliding_6h"])
    ap.add_argument("--k", type=int, default=8)
    args = ap.parse_args()
    rows = []
    for ds in args.datasets:
        s, kind = ds.split(":")
        X, y, _ = load_matrix(s, kind)
        n = int(len(X) * 0.8)
        Xtr, Xte, ytr, yte = X.values[:n], X.values[n:], y.iloc[:n], y.iloc[n:]
        print(f"\n### {s}:{kind}  test windows={len(Xte):,} failures={int(yte.sum()):,}")
        pred, k, thr = pca_detect(Xtr, Xte)
        p, r, f = prf(yte, pred)
        rows.append(dict(source=s, kind=kind, method=f"PCA (k={k}, Q-stat)", precision=p, recall=r, f1=f))
        print(f"  PCA  k={k} thr={thr:.3g}  P={p:.3f} R={r:.3f} F1={f:.3f}")
        pred, thr = kmeans_detect(Xtr, Xte, ytr, k=args.k)
        p, r, f = prf(yte, pred)
        rows.append(dict(source=s, kind=kind, method=f"k-means (k={args.k}, dist)", precision=p, recall=r, f1=f))
        print(f"  k-means k={args.k} thr={thr:.3f}  P={p:.3f} R={r:.3f} F1={f:.3f}")
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "clustering.csv", index=False)
    (OUT / "clustering.md").write_text(df.to_markdown(index=False, floatfmt=".3f") + "\n")
    print("\n" + df.to_markdown(index=False, floatfmt=".3f"))


if __name__ == "__main__":
    main()
