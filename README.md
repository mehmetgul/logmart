# LogMart — a star-schema log warehouse with failure mining and a LoRA-tuned text-to-SQL interface

CS 7050 Data Warehousing and Data Mining, Kennesaw State University, Fall 2026. Mehmet Gul (mgul2).

Two public log datasets from [Loghub](https://github.com/logpai/loghub) — **HDFS** (11.2 M lines, block-session labels)
and **BGL** (4.6 M lines, line-level alert labels) — are parsed into typed events, loaded into a dimensional warehouse in
PostgreSQL, analysed with OLAP queries, mined for failure signatures (classification, association rules, clustering),
and exposed through Qwen2.5-Coder-1.5B fine-tuned with LoRA to turn plain-English questions into SQL over the warehouse,
scored by executing the SQL.

| Deliverable | Where |
|---|---|
| Report | `report/LogMart_Final_Report.docx` |
| Presentation (speaker notes = video narration) | `report/LogMart_Presentation.pptx` |
| Results (CSV/JSON that the report is generated from) | `results/` |
| GPU run receipts (course recorder) | `receipts/` |

## Headline numbers

- 15,806,890 lines loaded, 0 quarantined, staging and facts reconcile; HDFS anomalous-block count equals Loghub's label file.
- Five OLAP questions in 0.4–4.6 s on the full warehouse.
- Classification F1: HDFS 0.996–0.999 (all models); BGL 6 h sliding windows: decision tree 0.93, XGBoost / random forest 0.82, logistic regression 0.78, linear SVM 0.41.
- 33,451 BGL and 165 HDFS association rules with support ≥ 1 %, lift ≥ 3 and a failure-event consequent.
- Text-to-SQL: see `results/text2sql_*.json` (zero-shot, 3-shot, sql-create-context adapter, LoRA on 1,468 warehouse pairs).

## Layout

```
sql/        01_schema.sql           staging + star schema DDL (5 dimensions, 2 facts)
            04_olap_queries.sql     the five OLAP questions (+ one drill-down)
etl/        parse_hdfs.py           raw HDFS.log -> regex header + Drain3 templates -> structured CSV; validates vs Loghub
            parse_bgl.py            Loghub-2.0 BGL structured CSV + raw log -> staging layout; Drain3 agreement on a sample
            load_warehouse.py       COPY -> staging -> dims -> facts, reconciliation report (--check)
mining/     run_olap.py             runs and times sql/04_olap_queries.sql, writes results/olap/
            features.py             event-count matrices straight from the warehouse
            classify.py             DT / LR / SVM baseline (He et al. 2016) + RF / XGBoost, 5 seeds, time-ordered split
            rules.py                FP-Growth, rules with a failure-event consequent
            cluster.py              PCA (Q-statistic) and k-means, unsupervised comparison
text2sql/   schema.py               compact DDL shown to the model
            gen_dataset.py          templated, execution-checked question/SQL pairs over the warehouse
            run_warehouse.py        baseline | adapter | lora, with PostgreSQL execution accuracy; wrapped in record_run
report/     collect.py, make_figures.py, build_report.js, build_slides.js   report + deck generated from results/
01_prompting_baseline.py, 02_lora_finetune.py, common.py, cs7050_receipt.py   course starter code
results/    sql-create-context LoRA sweep (13 configs, Sep 27), OLAP, mining and text-to-SQL outputs
receipts/   JSON receipts from cs7050_receipt.py for every GPU run
run_etl.sh · run_mining.sh · run_text2sql.sh                                 the three stages, end to end
```

## Reproduce

Tested on Ubuntu 24.04 under WSL2, Python 3.12, PostgreSQL 16, one RTX 5090 (32 GB). Times are from that machine.

### 0. Environment (once)

```bash
git clone https://github.com/mehmetgul/logmart.git && cd logmart
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# PyTorch for your CUDA (the project used 2.11.0+cu128 for a Blackwell GPU):
pip install torch --index-url https://download.pytorch.org/whl/cu128

sudo apt install -y postgresql postgresql-contrib
sudo service postgresql start
sudo -u postgres psql -c "CREATE USER logmart WITH PASSWORD 'logmart' CREATEDB;" -c "CREATE DATABASE logmart OWNER logmart;"
# connection string used by every script (override with LOGMART_DSN):
#   postgresql://logmart:logmart@localhost:5432/logmart
```

### 1. Data (once, ~2 GB download)

```bash
mkdir -p data/raw && cd data/raw
wget -c "https://zenodo.org/records/8196385/files/HDFS_v1.zip?download=1" -O HDFS_v1.zip
wget -c "https://zenodo.org/records/8275861/files/BGL.zip?download=1"     -O BGL_loghub2.zip
unzip -q HDFS_v1.zip -d HDFS_v1 && unzip -q BGL_loghub2.zip -d BGL
cd ../..
# expected: data/raw/HDFS_v1/HDFS.log (+ preprocessed/), data/raw/BGL/BGL/BGL_full.log(_structured.csv, _templates.csv)
```

### 2. ETL (~10 min)

```bash
mkdir -p logs
./run_etl.sh 2>&1 | tee logs/etl.log
python etl/load_warehouse.py --check        # reconciliation tables, any time
```

### 3. OLAP and mining (~30 min, CPU; FP-Growth needs ~4 GB RAM with the default pruning)

```bash
./run_mining.sh
```

Outputs: `results/olap/Q*.csv` + `timings.json`, `results/mining/classification_*.csv|md`, `rules_*.csv`, `clustering.*`.

### 4. Text-to-SQL (~30 min, GPU)

```bash
NETID=yournetid ./run_text2sql.sh
```

Runs, in order: dataset generation (`data/text2sql/{train,eval}.jsonl`), zero-shot and 3-shot baselines, the
sql-create-context adapter ablation (expects `out/mlp-r32-lr5e-4-3ep/adapter` from the September sweep; skip with
`python text2sql/run_warehouse.py lora --netid …` alone if you don't have it), and the LoRA fine-tune + evaluation.
Each GPU run writes a receipt to `~/.cs7050/receipts/<netid>/`.

### 5. Report and slides (optional)

```bash
cp ~/.cs7050/receipts/<netid>/*.json receipts/
python report/collect.py && python report/make_figures.py
node report/build_report.js            # -> report/LogMart_Final_Report.docx
PPTX_SKILL=<path to pptx skill> node report/build_slides.js   # -> report/LogMart_Presentation.pptx
```

## Notes that saved hours

- `ANALYZE` staging and the dimensions **inside** the loading transaction. Freshly copied rows have no statistics; the planner assumed one row and nested-looped 71,486 node/components per line.
- Build the 6-hour sliding windows as a roll-up of the 1-hour windows (label = max, counts = sum): 1.4 s instead of 417 s.
- Strip `\x00` from log messages before COPY.
- Prune items below minimum support before FP-Growth and cap itemset length; otherwise 320 items × 4,536 windows exhausted 60 GB.
- Execute the model's raw SQL for execution accuracy, not the lowercased string used for text metrics (`'E226'` ≠ `'e226'`).

## References

He, Zhu, He, Lyu. *Experience Report: System Log Analysis for Anomaly Detection.* ISSRE 2016 ·
He et al. *Drain.* ICWS 2017 · Zhu et al. *Loghub.* ISSRE 2023 · Jiang et al. *Loghub-2.0.* ISSTA 2024 ·
Xu et al. *Detecting Large-Scale System Problems by Mining Console Logs.* SOSP 2009 · Hu et al. *LoRA.* ICLR 2022 ·
Qwen2.5-Coder Technical Report, 2024.
