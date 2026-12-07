#!/bin/bash
# OLAP + mining, after run_etl.sh. From the repo root inside the venv.
set -euo pipefail
mkdir -p logs results/mining results/olap
python mining/run_olap.py   2>&1 | tee logs/olap.log
python mining/classify.py   2>&1 | tee logs/classify.log
python mining/rules.py      2>&1 | tee logs/rules.log
python mining/cluster.py    2>&1 | tee logs/cluster.log
