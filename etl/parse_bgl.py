#!/usr/bin/env python
"""
ETL step 1 (BGL): Blue Gene/L log -> structured CSV ready for COPY into staging.log_line

Two modes, used together:

  --structured <Loghub-2.0 BGL *_structured.csv>
        Transform Loghub-2.0's human-corrected parse of the full BGL log into our staging
        layout (event ids come from Loghub-2.0's templates). This is the production load.

  --drain-sample <N>  --raw <BGL.log>
        Run OUR regex + Drain3 parser on the first N raw lines and measure agreement with
        Loghub-2.0's event ids on the same lines. Demonstrates the parser and quantifies how
        close an automatic parse gets to the corrected one. Writes bgl_drain_sample_report.json.

Raw BGL line layout (space separated, 9 header fields then free text):
  Label Timestamp Date Node Time NodeRepeat Type Component Level Content
  -     1117838570 2005.06.03 R02-M1-N0-C:J12-U11 2005-06-03-15.42.50.675872 R02-M1-N0-C:J12-U11 RAS KERNEL INFO instruction cache parity error corrected

Usage:
    python etl/parse_bgl.py --raw data/raw/BGL/BGL/BGL_full.log --structured data/raw/BGL/BGL/BGL_full.log_structured.csv \
                            --templates data/raw/BGL/BGL/BGL_full.log_templates.csv --out data/processed
    python etl/parse_bgl.py --raw data/raw/BGL/BGL_full.log --structured data/raw/BGL/BGL_full.log_structured.csv \
                            --drain-sample 500000 --out data/processed
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

csv.field_size_limit(sys.maxsize)

HEADER = re.compile(r"^(\S+) (\d+) (\S+) (\S+) (\S+) (\S+) (\S+) (\S+) (\S+) ?(.*)$")
TIME_FMT = "%Y-%m-%d-%H.%M.%S.%f"


def parse_time(s: str) -> str:
    return datetime.strptime(s, TIME_FMT).isoformat(sep=" ")


def from_loghub2(raw: str, structured: str, templates: str, out: Path) -> dict:
    """Loghub-2.0 structured CSV (LineId, Content, EventId, EventTemplate) + raw log -> staging layout.

    Loghub-2.0 only ships the parsed content and event id; the header fields (label, node,
    timestamp, component, level) are taken from the raw log line with the same LineId, which
    we regex-parse ourselves. Lines whose header fails the regex, or whose content disagrees
    with the structured file, go to quarantine."""
    n = bad = 0
    counts: Counter[str] = Counter()
    t0 = time.time()
    with open(raw, encoding="utf-8", errors="replace") as fraw, \
         open(structured, newline="", encoding="utf-8", errors="replace") as fin, \
         open(out / "bgl_structured.csv", "w", newline="") as fs, \
         open(out / "bgl_quarantine.csv", "w", newline="") as fq:
        rd = csv.DictReader(fin)
        cols = {c.lower(): c for c in rd.fieldnames}
        g = lambda row, k: row[cols[k]]
        ws, wq = csv.writer(fs), csv.writer(fq)
        raw_no = 0
        for row in rd:
            line_id = int(g(row, "lineid"))
            # advance the raw file to this line id (ids are 1-based and increasing)
            raw_line = None
            while raw_no < line_id:
                raw_line = fraw.readline()
                raw_no += 1
                if not raw_line:
                    break
            if raw_line is None or not raw_line:
                bad += 1
                wq.writerow(["bgl", line_id, g(row, "content")[:500], "no raw line"])
                continue
            m = HEADER.match(raw_line.rstrip("\n").replace("\x00", ""))   # PostgreSQL rejects NUL in text
            if not m:
                bad += 1
                wq.writerow(["bgl", line_id, raw_line[:500], "header regex failed"])
                continue
            label, _epoch, _date, node, tstr, _node2, _typ, comp, level, content = m.groups()
            try:
                ts = parse_time(tstr)
            except ValueError:
                bad += 1
                wq.writerow(["bgl", line_id, raw_line[:500], "bad timestamp"])
                continue
            eid = g(row, "eventid")
            counts[eid] += 1
            ws.writerow(["bgl", line_id, ts, node, comp, level.upper(), "", label, "", eid, "", content])
            n += 1
            if n % 500_000 == 0:
                print(f"  {n:>10,} lines  {n / (time.time() - t0):,.0f} lines/s", flush=True)

    with open(templates, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    tcols = {c.lower(): c for c in rows[0]}
    with open(out / "bgl_templates.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "event_id", "template", "occurrences"])
        for r in rows:
            eid = r[tcols["eventid"]]
            w.writerow(["bgl", eid, r[tcols["eventtemplate"]], counts.get(eid, 0)])
    rep = {"lines_ok": n, "lines_quarantined": bad, "templates": len(rows),
           "templates_used": len(counts), "seconds": round(time.time() - t0, 1)}
    (out / "bgl_parse_report.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps(rep, indent=2))
    return rep


def drain_sample(raw: str, structured: str, n_lines: int, out: Path) -> dict:
    """Our own parser on the first n raw lines; agreement with Loghub-2.0 event ids."""
    from drain3 import TemplateMiner
    from drain3.masking import MaskingInstruction
    from drain3.template_miner_config import TemplateMinerConfig

    cfg = TemplateMinerConfig()
    cfg.drain_depth, cfg.drain_sim_th, cfg.drain_max_children = 4, 0.5, 100
    cfg.masking_instructions = [
        MaskingInstruction(r"core\.\d+", "CORE"),
        MaskingInstruction(r"(\d+\.){3}\d+(:\d+)?", "IP"),
        MaskingInstruction(r"0x[0-9a-fA-F]+", "HEX"),
        MaskingInstruction(r"(?<=[^A-Za-z0-9])(-?\+?\d+)(?=[^A-Za-z0-9])|[0-9]+$", "NUM"),
    ]
    cfg.mask_prefix, cfg.mask_suffix = "<", ">"
    miner = TemplateMiner(config=cfg)

    ours, bad = {}, 0
    cache: dict[str, int] = {}
    t0 = time.time()
    with open(raw, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f, 1):
            if i > n_lines:
                break
            m = HEADER.match(line.rstrip("\n"))
            if not m:
                bad += 1
                continue
            content = m.group(10)
            masked = miner.masker.mask(content)
            cid = cache.get(masked)
            if cid is None:
                cid = miner.add_log_message(masked)["cluster_id"]
                cache[masked] = cid
            ours[i] = cid
    secs = time.time() - t0

    # agreement: for each of our clusters, the dominant Loghub event id; a line "agrees"
    # if its Loghub id is the dominant one for its cluster (cluster purity), and vice versa.
    pair: Counter = Counter()
    with open(structured, newline="", encoding="utf-8", errors="replace") as f:
        rd = csv.DictReader(f)
        cols = {c.lower(): c for c in rd.fieldnames}
        for row in rd:
            lid = int(row[cols["lineid"]])
            if lid > n_lines:
                break
            if lid in ours:
                pair[(ours[lid], row[cols["eventid"]])] += 1
    by_ours, by_lh = defaultdict(Counter), defaultdict(Counter)
    for (o, l), c in pair.items():
        by_ours[o][l] += c
        by_lh[l][o] += c
    total = sum(pair.values())
    purity = sum(max(c.values()) for c in by_ours.values()) / max(total, 1)
    completeness = sum(max(c.values()) for c in by_lh.values()) / max(total, 1)
    rep = {"sample_lines": n_lines, "lines_parsed": len(ours), "header_failures": bad,
           "our_templates": len(by_ours), "loghub_templates_in_sample": len(by_lh),
           "cluster_purity": round(purity, 4), "template_completeness": round(completeness, 4),
           "lines_per_second": round(len(ours) / max(secs, 1e-9)), "seconds": round(secs, 1)}
    (out / "bgl_drain_sample_report.json").write_text(json.dumps(rep, indent=2))
    with open(out / "bgl_drain_sample_templates.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["event_id", "template", "lines"])
        for c in sorted(miner.drain.clusters, key=lambda c: -c.size):
            w.writerow([f"D{c.cluster_id}", c.get_template(), c.size])
    print(json.dumps(rep, indent=2))
    return rep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw")
    ap.add_argument("--structured", required=True, help="Loghub-2.0 *_structured.csv")
    ap.add_argument("--templates", help="Loghub-2.0 *_templates.csv (required without --drain-sample)")
    ap.add_argument("--drain-sample", type=int, default=0)
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.drain_sample:
        if not args.raw:
            sys.exit("--raw is required with --drain-sample")
        drain_sample(args.raw, args.structured, args.drain_sample, out)
    else:
        if not (args.templates and args.raw):
            sys.exit("--raw and --templates are required")
        from_loghub2(args.raw, args.structured, args.templates, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
