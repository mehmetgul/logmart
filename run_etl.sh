#!/bin/bash
# LogMart ETL, end to end. Run from the repo root inside the venv:
#   source .venv/bin/activate && ./run_etl.sh 2>&1 | tee logs/etl_$(date +%Y%m%d_%H%M).log
set -euo pipefail
mkdir -p data/processed logs

HDFS_RAW=data/raw/HDFS_v1/HDFS.log
HDFS_LABELS=data/raw/HDFS_v1/preprocessed/anomaly_label.csv
HDFS_LH_TPL=data/raw/HDFS_v1/preprocessed/HDFS.log_templates.csv
BGL_RAW=data/raw/BGL/BGL/BGL_full.log
BGL_STRUCT=data/raw/BGL/BGL/BGL_full.log_structured.csv
BGL_TPL=data/raw/BGL/BGL/BGL_full.log_templates.csv

for f in "$HDFS_RAW" "$HDFS_LABELS" "$HDFS_LH_TPL" "$BGL_RAW" "$BGL_STRUCT" "$BGL_TPL"; do
  [ -f "$f" ] || { echo "missing input: $f"; exit 1; }
done
echo "inputs OK"

echo "== HDFS: parse (regex + Drain3) =="
if [ -s data/processed/hdfs_structured.csv ] && [ "${FORCE_PARSE:-0}" != "1" ]; then
  echo "   hdfs_structured.csv exists, skipping parse (FORCE_PARSE=1 to redo); re-running validation only"
  python etl/parse_hdfs.py --validate-only --out data/processed --loghub-templates "$HDFS_LH_TPL"
else
  python etl/parse_hdfs.py --raw "$HDFS_RAW" --out data/processed --loghub-templates "$HDFS_LH_TPL"
fi

echo "== BGL: Loghub-2.0 structured -> staging layout =="
python etl/parse_bgl.py --raw "$BGL_RAW" --structured "$BGL_STRUCT" --templates "$BGL_TPL" --out data/processed

echo "== BGL: our Drain3 parser on a 500k-line sample (agreement with Loghub-2.0) =="
python etl/parse_bgl.py --raw "$BGL_RAW" --structured "$BGL_STRUCT" --drain-sample 500000 --out data/processed

echo "== warehouse: schema =="
python etl/load_warehouse.py --init

echo "== warehouse: load HDFS =="
python etl/load_warehouse.py --source hdfs --structured data/processed/hdfs_structured.csv \
       --templates data/processed/hdfs_templates.csv --labels "$HDFS_LABELS" --no-index

echo "== warehouse: load BGL (+ indexes) =="
python etl/load_warehouse.py --source bgl --structured data/processed/bgl_structured.csv \
       --templates data/processed/bgl_templates.csv

echo "== done =="
