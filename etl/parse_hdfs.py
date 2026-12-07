#!/usr/bin/env python
"""
ETL step 1 (HDFS): raw HDFS.log -> structured CSV ready for COPY into staging.log_line

  Extract   : stream the raw file line by line
  Transform : regex header parse  (date time pid level component: content)
              mask block ids / IPs / numbers, then Drain3 template mining -> event_id
              pull block_id out of the content so each line can join its session
  Quality   : lines that fail the header regex go to quarantine.csv with a reason
  Validate  : our templates vs Loghub's published HDFS.log_templates.csv

Usage:
    python etl/parse_hdfs.py --raw data/raw/HDFS_v1/HDFS.log --out data/processed
    python etl/parse_hdfs.py --raw data/raw/HDFS_v1/HDFS.log --out data/processed --limit 200000   # smoke test
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

HEADER = re.compile(r"^(\d{6}) (\d{6}) (\d+) (\w+) (\S+?): (.*)$")
BLOCK = re.compile(r"blk_-?\d+")

# Loghub's benchmark preprocessing for HDFS: block ids and IP:port
MASKS = [
    MaskingInstruction(r"blk_-?\d+", "BLK"),
    MaskingInstruction(r"(\d+\.){3}\d+(:\d+)?", "IP"),
    MaskingInstruction(r"(?<=[^A-Za-z0-9])(-?\+?\d+)(?=[^A-Za-z0-9])|[0-9]+$", "NUM"),
]


def make_miner() -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.drain_depth = 4
    cfg.drain_sim_th = 0.5
    cfg.drain_max_children = 100
    cfg.masking_instructions = MASKS
    cfg.mask_prefix, cfg.mask_suffix = "<", ">"
    cfg.profiling_enabled = False
    return TemplateMiner(config=cfg)


REPEATED_BLK = re.compile(r"(?:<BLK>\s*){2,}")


def norm_template(t: str) -> str:
    """Canonical form so our templates and Loghub's can be compared.
    blk_<*> / <BLK> / <IP> / <*>:<*> all become one <*>; whitespace collapsed."""
    t = t.lower()
    t = re.sub(r"blk_<\*>", "<*>", t)
    t = re.sub(r"<[a-z]+>", "<*>", t)
    t = re.sub(r"<\*>(?:[:/]<\*>)+", "<*>", t)
    t = re.sub(r"\S*/\S*<\*>\S*", "<*>", t)        # any path containing a wildcard is one variable
    t = re.sub(r"(?:<\*>\s*){2,}", "<*> ", t)
    return re.sub(r"\s+", " ", t).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw")
    ap.add_argument("--out", default="data/processed")
    ap.add_argument("--loghub-templates", default="data/raw/HDFS_v1/preprocessed/HDFS.log_templates.csv")
    ap.add_argument("--limit", type=int, default=0, help="parse only the first N lines (smoke test)")
    ap.add_argument("--validate-only", action="store_true",
                    help="skip parsing; re-run the Loghub template comparison on <out>/hdfs_templates.csv")
    args = ap.parse_args()
    if args.validate_only:
        return validate_only(args)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    miner = make_miner()
    cache: dict[str, int] = {}          # masked content -> drain cluster id
    counts: Counter[int] = Counter()
    n_ok = n_bad = n_noblock = 0
    t0 = time.time()

    with open(args.raw, encoding="utf-8", errors="replace") as fin, \
         open(out / "hdfs_structured.csv", "w", newline="") as fs, \
         open(out / "hdfs_quarantine.csv", "w", newline="") as fq:
        ws, wq = csv.writer(fs), csv.writer(fq)
        for line_id, raw in enumerate(fin, 1):
            if args.limit and line_id > args.limit:
                break
            raw = raw.rstrip("\n").replace("\x00", "")   # PostgreSQL rejects NUL in text
            m = HEADER.match(raw)
            if not m:
                n_bad += 1
                wq.writerow(["hdfs", line_id, raw[:500], "header regex failed"])
                continue
            d, t, pid, level, comp, content = m.groups()
            try:
                ts = datetime.strptime(d + t, "%y%m%d%H%M%S").isoformat(sep=" ")
            except ValueError:
                n_bad += 1
                wq.writerow(["hdfs", line_id, raw[:500], "bad timestamp"])
                continue

            # mask, then collapse "blk_1 blk_2 blk_3 ..." lists to one token so a
            # variable-length delete list is one template, as in Loghub's ground truth
            masked = REPEATED_BLK.sub("<BLK> ", miner.masker.mask(content)).strip()
            cid = cache.get(masked)
            if cid is None:
                cid = miner.add_log_message(masked)["cluster_id"]
                cache[masked] = cid
            counts[cid] += 1

            b = BLOCK.search(content)
            block_id = b.group(0) if b else ""
            if not b:
                n_noblock += 1

            # column order == staging.log_line
            ws.writerow(["hdfs", line_id, ts, "", comp, level.upper(), pid, "", block_id,
                         f"E{cid}", "", content])
            n_ok += 1
            if line_id % 500_000 == 0:
                rate = line_id / (time.time() - t0)
                print(f"  {line_id:>10,} lines  {len(counts)} templates  {rate:,.0f} lines/s", flush=True)

    # final templates (Drain may have generalised them since first sight)
    templates = {f"E{c.cluster_id}": c.get_template() for c in miner.drain.clusters}
    with open(out / "hdfs_templates.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "event_id", "template", "occurrences"])
        for cid, n in counts.most_common():
            w.writerow(["hdfs", f"E{cid}", templates[f"E{cid}"], n])

    report = {"lines_ok": n_ok, "lines_quarantined": n_bad, "lines_without_block_id": n_noblock,
              "templates_found": len(counts), "seconds": round(time.time() - t0, 1)}
    report.update(validate(args.loghub_templates, {f"E{cid}": (templates[f"E{cid}"], n) for cid, n in counts.items()}))
    (out / "hdfs_parse_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "unmatched_ours"}, indent=2))
    return 0


def loghub_matcher(t: str):
    """Loghub ships HDFS templates in two notations:
         2k sample  : exact templates with <*>          -> compare canonical strings
         full v1    : loose patterns with [*] wildcards  -> compile to a regex
       Returns a predicate over OUR canonical template string."""
    if "[*]" in t:
        parts = [re.escape(p.strip().lower()) for p in t.split("[*]")]
        rx = re.compile("^\\s*" + "\\s*.*?\\s*".join(p.replace("\\ ", "\\s+") for p in parts) + "\\s*$")
        return lambda ours: bool(rx.match(ours.replace("<*>", "x")))
    canon = norm_template(t)
    return lambda ours: ours == canon


def validate(loghub_templates: str, ours: dict[str, tuple[str, int]]) -> dict:
    """ours: event_id -> (template, line count). Coverage of our templates / lines by Loghub's."""
    lh = Path(loghub_templates)
    if not lh.exists():
        return {}
    with open(lh, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    tcol = next(c for c in rows[0] if c.lower() == "eventtemplate")
    matchers = [(r[tcol], loghub_matcher(r[tcol])) for r in rows]
    total_lines = sum(n for _, n in ours.values())
    matched_t, matched_lines, unmatched, hit_loghub = 0, 0, [], set()
    for eid, (tpl, n) in ours.items():
        canon = norm_template(tpl)
        hits = [lt for lt, m in matchers if m(canon)]
        if hits:
            matched_t += 1
            matched_lines += n
            hit_loghub.update(hits)
        else:
            unmatched.append(f"{eid} ({n:,} lines): {tpl}")
    return {"loghub_templates": len(rows),
            "our_templates_matching_a_loghub_template": matched_t,
            "loghub_templates_hit": len(hit_loghub),
            "line_share_covered_by_loghub_templates": round(matched_lines / max(total_lines, 1), 4),
            "unmatched_ours": sorted(unmatched)[:40]}


def validate_only(args) -> int:
    out = Path(args.out)
    ours = {}
    with open(out / "hdfs_templates.csv", newline="") as f:
        for r in csv.DictReader(f):
            ours[r["event_id"]] = (r["template"], int(r["occurrences"]))
    rep = json.loads((out / "hdfs_parse_report.json").read_text()) if (out / "hdfs_parse_report.json").exists() else {}
    rep.pop("templates_matching_loghub", None)
    rep.update(validate(args.loghub_templates, ours))
    (out / "hdfs_parse_report.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps(rep, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
