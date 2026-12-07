#!/bin/bash
# Text-to-SQL over the warehouse (GPU). From the repo root inside the venv.
set -euo pipefail
NETID=${NETID:-mgul2}
mkdir -p logs results
python text2sql/gen_dataset.py --n 3500 --out data/text2sql          2>&1 | tee logs/t2s_dataset.log
python text2sql/run_warehouse.py baseline --netid $NETID             2>&1 | tee logs/t2s_baseline.log
python text2sql/run_warehouse.py adapter  --netid $NETID             2>&1 | tee logs/t2s_adapter.log
python text2sql/run_warehouse.py lora     --netid $NETID             2>&1 | tee logs/t2s_lora.log
