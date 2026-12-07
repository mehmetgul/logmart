// Build the final report (.docx) from report/data.json and report/figures/*.png
// node report/build_report.js  -> report/LogMart_Final_Report.docx
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, Table, TableRow, TableCell, WidthType,
  ShadingType, AlignmentType, ImageRun, PageBreak, LevelFormat, BorderStyle, Footer, PageNumber,
} = require("docx");

const ROOT = path.resolve(__dirname, "..");
const D = JSON.parse(fs.readFileSync(path.join(__dirname, "data.json"), "utf8"));
const FIG = (n) => fs.readFileSync(path.join(__dirname, "figures", n));
const SECTION = process.env.SECTION || "W01";
const DATE = process.env.DATE || "December 6, 2026";
const REPO = "https://github.com/mehmetgul/logmart";

const f3 = (x) => (x == null || x === "" ? "—" : Number(x).toFixed(3));
const f2 = (x) => (x == null || x === "" ? "—" : Number(x).toFixed(2));
const pct = (x) => (x == null ? "—" : (100 * Number(x)).toFixed(1) + " %");
const n0 = (x) => Number(x).toLocaleString("en-US");

// ------------------------------------------------------------------ helpers
const P = (text, opts = {}) =>
  new Paragraph({
    spacing: { after: 120, line: 276 },
    ...opts,
    children: Array.isArray(text) ? text : [new TextRun({ text, ...(opts.run || {}) })],
  });
const H1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const H2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const H3 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(t)] });
const B = (t) => new TextRun({ text: t, bold: true });
const I = (t) => new TextRun({ text: t, italics: true });
const Code = (t) => new TextRun({ text: t, font: "Consolas", size: 19 });
const bullet = (children) =>
  new Paragraph({ numbering: { reference: "bullets", level: 0 }, spacing: { after: 60, line: 276 },
    children: Array.isArray(children) ? children : [new TextRun(children)] });
const numbered = (children, ref = "numbers") =>
  new Paragraph({ numbering: { reference: ref, level: 0 }, spacing: { after: 60, line: 276 },
    children: Array.isArray(children) ? children : [new TextRun(children)] });
const codeBlock = (lines) =>
  lines.map((l) => new Paragraph({ spacing: { after: 0, line: 240 }, indent: { left: 360 },
    shading: { type: ShadingType.CLEAR, fill: "F3F4F6" },
    children: [new TextRun({ text: l || " ", font: "Consolas", size: 17 })] }));
const caption = (t) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 60, after: 200 },
  children: [new TextRun({ text: t, italics: true, size: 19, color: "4B5563" })] });
const img = (name, w, h) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 0 },
  children: [new ImageRun({ type: "png", data: FIG(name), transformation: { width: w, height: h } })] });

const border = { style: BorderStyle.SINGLE, size: 4, color: "D1D5DB" };
function table(header, rows, widths, opts = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  const cell = (t, i, isHead, shade) =>
    new TableCell({
      width: { size: widths[i], type: WidthType.DXA },
      shading: { type: ShadingType.CLEAR, fill: isHead ? "1F2937" : shade || "FFFFFF" },
      margins: { top: 50, bottom: 50, left: 80, right: 80 },
      borders: { top: border, bottom: border, left: border, right: border },
      children: [new Paragraph({ spacing: { after: 0, line: 240 },
        alignment: (opts.align && opts.align[i]) || AlignmentType.LEFT,
        children: [new TextRun({ text: String(t), bold: isHead, size: opts.size || 18,
          color: isHead ? "FFFFFF" : "111827", font: opts.mono && opts.mono.includes(i) ? "Consolas" : "Arial" })] })],
    });
  return new Table({
    width: { size: total, type: WidthType.DXA }, columnWidths: widths,
    rows: [new TableRow({ tableHeader: true, children: header.map((h, i) => cell(h, i, true)) }),
      ...rows.map((r, ri) => new TableRow({ children: r.map((c, i) => cell(c, i, false, ri % 2 ? "F9FAFB" : "FFFFFF")) }))],
  });
}
const spacer = () => new Paragraph({ spacing: { after: 120 }, children: [] });

// ------------------------------------------------------------------ data views
const cls = D.classification;
const clsRow = (s, k, m) => cls.find((r) => r.source === s && r.kind === k && r.model === m);
const clu = D.clustering;
const cluRow = (s, k, meth) => clu.find((r) => r.source === s && r.kind === k && r.method.startsWith(meth));
const wh = D.wh;
const lora = wh.lora || null;
const sw = D.sweep;
const best = sw[0];
const T = D.templates;
const rec = D.receipt_summary;

// ------------------------------------------------------------------ content
const children = [];

// Title block
children.push(
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 1200, after: 200 },
    children: [new TextRun({ text: "LogMart", bold: true, size: 56 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 400 },
    children: [new TextRun({ text: "A Star-Schema Log Warehouse with Failure Mining and a LoRA-Tuned Text-to-SQL Interface", size: 30, color: "374151" })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 100 }, children: [new TextRun({ text: "CS 7050 Data Warehousing and Data Mining — Final Project Report", size: 24 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 100 }, children: [new TextRun({ text: "Kennesaw State University, Fall 2026", size: 24 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 400, after: 100 }, children: [new TextRun({ text: `Mehmet Gul (mgul2) · Section ${SECTION}`, size: 24, bold: true })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 100 }, children: [new TextRun({ text: DATE, size: 24 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 400, after: 100 }, children: [new TextRun({ text: "Code: ", size: 22 }), new TextRun({ text: REPO, size: 22, font: "Consolas", color: "1D4ED8" })] }),
  new Paragraph({ children: [new PageBreak()] }),
);

// 1 Summary
children.push(H1("1. Summary"));
children.push(P(
  `I built a dimensional warehouse over two public system logs, HDFS (${n0(D.parse.hdfs.lines)} lines) and Blue Gene/L (${n0(D.parse.bgl.lines)} lines), ` +
  `parsed every line into a typed event with a regex header parser and the Drain3 template miner, and loaded the result into a PostgreSQL star schema ` +
  `with five dimensions and two fact tables. All ${n0(D.parse.hdfs.lines + D.parse.bgl.lines)} lines reconcile between staging and the fact table with zero rows quarantined. ` +
  `On top of the warehouse I answered five OLAP questions (all under 5 seconds), ran the failure-classification benchmark of He et al. (2016) and two newer models, ` +
  `mined association rules with FP-Growth, and compared PCA and k-means as unsupervised detectors. Finally I fine-tuned Qwen2.5-Coder-1.5B with LoRA to turn plain-English questions into SQL over this schema, ` +
  `and measured it by executing the generated SQL against the warehouse.`));
children.push(P("The headline results:"));
children.push(bullet([B("Warehouse and ETL: "), new TextRun(`HDFS parsed at ~116k lines/s; 45 of our 46 HDFS templates match a Loghub reference pattern; the HDFS block labels reproduce Loghub's published counts exactly (${n0(D.load.hdfs.windows)} blocks, ${n0(D.load.hdfs.anomalous)} anomalous).`)]));
children.push(bullet([B("Classification: "), new TextRun(`F1 ${f3(clsRow("hdfs","block","RandomForest").f1)} on HDFS and ${f2(clsRow("bgl","sliding_6h","DecisionTree").f1)} (decision tree) / ${f2(clsRow("bgl","sliding_6h","XGBoost").f1)} (XGBoost) on BGL 6-hour windows, against the paper's 0.98 and 0.85.`)]));
children.push(bullet([B("Rules: "), new TextRun(`${n0(D.rules.bgl_n)} BGL and ${n0(D.rules.hdfs_n)} HDFS rules with support ≥ 1 % and lift ≥ 3 whose consequent is a known failure event; the strongest ones are readable hardware and daemon-crash signatures.`)]));
children.push(bullet([B("Text-to-SQL: "), new TextRun(lora
  ? `exact match ${f3(lora.exact_match)} and execution accuracy ${f3(lora.exec_accuracy)} on ${lora.n} held-out warehouse questions after LoRA, up from ${f3(wh["3-shot"].exec_accuracy)} for 3-shot prompting of the same base model.`
  : `3-shot prompting of the base model reaches execution accuracy ${f3(wh["3-shot"].exec_accuracy)}; LoRA results are in Section 8.`)]));
children.push(P(`Everything runs from one repository with three scripts (ETL, mining, text-to-SQL). GPU work ran on a local RTX 5090 under WSL2 with the course receipt recorder; ${rec.n} receipts are attached (Appendix A).`));

// 2 Problem
children.push(H1("2. Problem and goals"));
children.push(P("System logs are the first thing an operator reads when a cluster misbehaves, and the last thing anyone wants to analyse at scale: millions of free-text lines with no schema, from many components, with failures buried in the noise. The project asks a warehousing question and a mining question about the same data:"));
children.push(numbered([B("Warehousing: "), new TextRun("can raw logs from two very different systems be parsed into typed events and stored in one star schema that answers operational questions interactively?")]));
children.push(numbered([B("Mining: "), new TextRun("do event-count vectors from that warehouse predict failures, and which event combinations are the signatures of failure?")]));
children.push(numbered([B("Interface: "), new TextRun("can a small code model, fine-tuned on this schema, let someone ask those questions in English?")]));
children.push(P("The proposal set measurable targets for each part. Section 9 scores the final results against every one of them."));

// 3 Data
children.push(H1("3. Data"));
children.push(table(
  ["Dataset", "Source", "Size", "Labels", "Role"],
  [["HDFS v1", "Loghub (Zenodo 8196385)", `${n0(D.parse.hdfs.lines)} lines, 1.5 GB, 38 h of a 203-node Hadoop cluster`, `${n0(D.load.hdfs.windows)} block sessions, ${n0(D.load.hdfs.anomalous)} labelled anomalous (2.9 %)`, "Session-based failure detection"],
   ["BGL (Loghub-2.0)", "Loghub-2.0 (Zenodo 8275861)", `${n0(D.parse.bgl.lines)} lines, 7 months of a Blue Gene/L supercomputer`, `${n0(D.load.bgl.alert_lines)} alert-tagged lines (7.2 %)`, "Time-window failure detection, rules"],
   ["sql-create-context", "Hugging Face (b-mc2)", "78 k question/schema/SQL triples", "gold SQL", "LoRA warm-up sweep (Sep 27)"],
   ["LogMart Q/SQL pairs", "generated here", `${n0(D.wh_dataset.examples)} pairs from ${D.wh_dataset.templates} templates`, "execution-checked gold SQL", "Text-to-SQL fine-tune and evaluation"]],
  [1500, 1800, 2700, 2300, 1900], { size: 17 }));
children.push(spacer());
children.push(P("HDFS is labelled per block (a block id appears in every line of a session, and a session is anomalous or not). BGL is labelled per line (the first field of each line is '-' or an alert tag). The two labelling schemes drove the warehouse design: HDFS sessions are natural windows, BGL needs time windows, and the schema has to hold both without special cases."));
children.push(P("For BGL I used Loghub-2.0's human-corrected event ids for the production load and ran my own Drain3 parser on a 500,000-line sample to quantify how close an automatic parse gets (Section 5). For HDFS the whole 1.5 GB raw file goes through my parser."));

// 4 Warehouse design
children.push(H1("4. Warehouse design"));
children.push(img("fig1_star_schema.png", 600, 390));
children.push(caption("Figure 1. The LogMart star schema. Two fact tables share the same conformed dimensions."));
children.push(P([B("Grain. "), new TextRun("fact_log_event holds one row per raw log line, 15,806,890 rows in total. It is the finest grain the data offers, so every OLAP question can be answered without going back to the files. fact_window_event_count is the mining fact: one row per (window, event template) with the count, the long form of the event-count vector that every detector in Section 7 consumes.")]));
children.push(P([B("Dimensions. "), new TextRun("dim_time is at hourly grain with day, ISO week, month and year attributes for roll-ups. dim_event_template is the parsed vocabulary (46 HDFS + 320 BGL templates). dim_node_component holds the (node, component) pair; BGL has 71,486 of them, HDFS has 9 components and no node field. dim_severity maps the log level to a rank. dim_session_window is the one design decision worth explaining.")]));
children.push(P([B("One window dimension, three kinds. "), new TextRun("A row in dim_session_window is a labelled span of time of a given kind: an HDFS block session, a BGL one-hour fixed window, or a BGL six-hour sliding window stepping every hour (the setting of He et al.). Every fact line points at its block (HDFS) or its hour (BGL). The sliding windows are not materialised by re-scanning the fact table: their label is the maximum of the six hourly labels they cover and their event counts are the sum of the six hourly counts, which is a roll-up of the hourly windows and takes seconds. This replaced a range join that took 417 s for the labels alone.")]));
children.push(P("A staging schema with one wide table receives the parser output by COPY, and a quarantine table receives any line that fails the header regex or the timestamp parse, with a reason. The loader reconciles staging against the facts at the end of every run."));

// 5 ETL
children.push(H1("5. ETL pipeline"));
children.push(P("The pipeline is three scripts and one shell runner. Extract streams the raw file line by line. Transform parses the fixed header with a regex, masks block ids, IPs, hex values and numbers, and hands the masked content to Drain3 (depth 4, similarity 0.5), caching the cluster id per distinct masked string so that 11 M lines only call the miner a few thousand times. Load is COPY into staging, then INSERT … SELECT into dimensions and facts in one transaction."));
children.push(H2("5.1 Parsing results"));
children.push(table(
  ["", "HDFS", "BGL"],
  [["Lines parsed", n0(D.parse.hdfs.lines), n0(D.parse.bgl.lines)],
   ["Lines quarantined", "0", "0"],
   ["Lines without a session key", "0 (every line carries a blk_ id)", "0 (every line maps to an hour)"],
   ["Templates", `${D.parse.hdfs.templates} (Drain3, ours)`, `${D.parse.bgl.templates} (Loghub-2.0 corrected)`],
   ["Parse throughput", `${n0(D.parse.hdfs.lines_per_s)} lines/s, ${D.parse.hdfs.seconds} s total`, `${n0(D.parse.bgl.drain_sample.lines_per_s)} lines/s (Drain3 sample), ${D.parse.bgl.seconds} s transform`],
   ["Validation against Loghub", `${D.parse.hdfs.templates_matching_loghub} of ${D.parse.hdfs.templates} templates match a Loghub pattern; ${pct(D.parse.hdfs.line_share)} of lines covered`, `Drain3 on 500k lines: cluster purity ${D.parse.bgl.drain_sample.purity}, template completeness ${D.parse.bgl.drain_sample.completeness}`]],
  [2600, 3600, 3600]));
children.push(spacer());
children.push(P(`The one HDFS template that does not match Loghub is E3, "${T.E3}", with ${n0(1706728)} lines. Drain merged the "terminating" and "Interrupted" variants of the PacketResponder message into one template because both lines have the same token count and differ in one position. That is a known weakness of fixed-depth parse trees, and it is why Loghub-2.0 ships human-corrected templates. For BGL the comparison runs the other way: my Drain3 parser puts 99.97 % of lines into a cluster whose dominant Loghub event matches, which says an automatic parse is good enough for mining and the corrected ids mainly fix long-tail templates.`));
children.push(H2("5.2 Load performance and reconciliation"));
children.push(table(
  ["Step", "HDFS", "BGL"],
  [["COPY into staging", `${n0(D.load.hdfs.copy_rows)} rows`, `${n0(D.load.bgl.copy_rows)} rows`],
   ["fact_log_event insert", `${D.load.hdfs.fact_seconds} s`, `${D.load.bgl.fact_seconds} s (first attempt: ${D.load.bgl.fact_before})`],
   ["Sliding-window dimension", "—", `${D.load.bgl.sliding_after_s} s (first attempt: ${D.load.bgl.sliding_before_s} s)`],
   ["Whole load incl. indexes", `${D.load.hdfs.total_seconds} s`, `${D.load.bgl.total_seconds} s`],
   ["Windows", `${n0(D.load.hdfs.windows)} blocks, ${n0(D.load.hdfs.anomalous)} anomalous`, `${n0(D.load.bgl.fixed)} hourly (${n0(D.load.bgl.fixed_failed)} with failures), ${n0(D.load.bgl.sliding)} sliding (${n0(D.load.bgl.sliding_failed)})`],
   ["Window-feature rows", n0(D.load.hdfs.feature_rows), `${n0(D.load.bgl.feature_rows_fixed)} + ${n0(D.load.bgl.feature_rows_sliding)}`]],
  [2600, 3600, 3600]));
children.push(spacer());
children.push(P("Reconciliation after the final load: staged rows equal fact rows for both sources, every fact row has a window, there are no orphan time keys, and the HDFS anomalous-block count equals the count in Loghub's anomaly_label.csv. Three problems showed up on the way and each one is a lesson I would not have learned on a toy dataset:"));
children.push(bullet([B("A NUL byte. "), new TextRun("One BGL message out of 4.6 M contained 0x00, which PostgreSQL rejects in text. The parser now strips it; the line is kept.")]));
children.push(bullet([B("Stale planner statistics. "), new TextRun(`Rows copied into staging inside the same transaction have no statistics, so the planner estimated one BGL row and chose nested loops. The node/component lookup then walked all ${n0(D.load.bgl.node_components)} BGL entries per line; the insert ran 12 minutes and was still going. An ANALYZE after COPY and after the dimensions brought it to ${D.load.bgl.fact_seconds} s.`)]));
children.push(bullet([B("A missing index. "), new TextRun("The BGL fact insert looks up its window by start timestamp, which had no index. One index on (source, kind, start_ts) turned a scan per line into a lookup.")]));

// 6 OLAP
children.push(H1("6. OLAP queries"));
children.push(P("The five questions from the proposal, the cube operation each one uses, the time on the full warehouse, and what it found."));
const tm = Object.fromEntries(D.olap_timings.map((t) => [t.query, t.seconds]));
children.push(table(
  ["#", "Question", "Operation", "Time", "Finding"],
  [["Q1", "Busiest failing node (BGL)", "roll-up line → node, dice on alert lines, rank", `${tm.Q1} s`, `${D.q1[0].node}: ${n0(D.q1[0].alert_lines)} alert lines in ${D.q1[0].hours_with_alerts} hours, 46 % of all BGL alerts`],
   ["Q2", "Failure rate by hour of day", "roll-up on dim_time.hour, both sources", `${tm.Q2} s`, "BGL alert share peaks at 22:00 (38.8 %) and 9:00 (16 %); HDFS anomalies peak at 1:00 (6.2 % of blocks started)"],
   ["Q3", "Events in failure vs. normal windows", "slice on label, roll-up to template, lift", `${tm.Q3} s`, `${D.q3[0].event_id} "${T.E16}" appears in 19.2 % of anomalous HDFS blocks and in no normal block`],
   ["Q4", "Severity mix per component (BGL)", "drill-down node_component → severity, pivot", `${tm.Q4} s`, "KERNEL writes 92 % of lines; APP is 100 % FATAL by level but only 22.7 % alert-labelled"],
   ["Q5", "Weekly failure trend", "GROUP BY ROLLUP (year, month, week)", `${tm.Q5} s`, "Week 23 of 2005: 58.6 % of lines are alerts; the whole log averages 7.2 %"],
   ["Q6", "Drill-down on the Q1 node", "slice node, roll-up to template", `${tm.Q6} s`, `${n0(D.q6[0].alert_lines)} of its alerts are one template: "${T.E285}"`]],
  [500, 2200, 2300, 700, 4100], { size: 17 }));
children.push(spacer());
children.push(img("fig2_q2_hour_of_day.png", 600, 230));
children.push(caption("Figure 2. Q2: failure rate by hour of day. HDFS covers only 38 hours, so hours 13 and 17–19 have no block starts."));
children.push(img("fig2b_q5_weekly.png", 600, 215));
children.push(caption("Figure 3. Q5 leaf rows: BGL alert lines per ISO week. One node's TLB-error storm dominates June 2005."));
children.push(P("Two things stood out. First, BGL's alert volume is not a background rate: it is a handful of incidents. A single node emitted 152,185 copies of one kernel message in eight hours, and the ROLLUP subtotals make that visible at week, month and total level in one query. Second, the HDFS lift table (Q3) is already a failure signature list before any mining: ten templates occur only in anomalous blocks. All queries finish under the 5 s target on the full warehouse with the indexes built by the loader; Q2 is the slowest because it joins the block dimension back to the fact table per hour."));

// 7 Mining
children.push(H1("7. Mining"));
children.push(P("All methods consume the same input: the event-count matrix pulled from fact_window_event_count (windows × templates). Splits are time-ordered, train on the earliest 80 % of windows and test on the latest 20 %, so no model sees the future. Supervised models are run with five seeds."));
children.push(H2("7.1 Failure classification"));
children.push(img("fig3_classification_f1.png", 620, 205));
children.push(caption("Figure 4. F1 on the failure class. Grey: the He et al. (2016) baseline models on raw counts. Blue: random forest and XGBoost on TF-IDF-weighted counts with class weighting. Error bars: standard deviation over five seeds."));
const clsTable = [];
for (const [s, k, lbl] of [["hdfs", "block", "HDFS blocks"], ["bgl", "fixed_1h", "BGL 1 h fixed"], ["bgl", "sliding_6h", "BGL 6 h sliding"]])
  for (const m of ["DecisionTree", "LogisticRegression", "LinearSVM", "RandomForest", "XGBoost"]) {
    const r = clsRow(s, k, m);
    clsTable.push([lbl, m, r.weighting, f3(r.precision), f3(r.recall), `${f3(r.f1)} ± ${f3(r.f1_std || 0)}`]);
  }
children.push(table(["Dataset", "Model", "Features", "P", "R", "F1 ± sd"], clsTable, [1700, 1900, 2000, 1200, 1200, 1800],
  { size: 17, align: [0, 0, 0, AlignmentType.RIGHT, AlignmentType.RIGHT, AlignmentType.RIGHT] }));
children.push(spacer());
children.push(P(`On HDFS every model is at or above the paper's 0.98: the three baseline models reach ${f3(clsRow("hdfs","block","LogisticRegression").f1)}–${f3(clsRow("hdfs","block","DecisionTree").f1)} and the two proposed models ${f3(clsRow("hdfs","block","XGBoost").f1)}, with precision 1.000 everywhere. Session-based HDFS detection is close to solved by event counts alone, which matches the literature.`));
children.push(P(`BGL is where the models separate. On six-hour sliding windows the decision tree reaches ${f2(clsRow("bgl","sliding_6h","DecisionTree").f1)} (the paper reports 0.74), logistic regression ${f2(clsRow("bgl","sliding_6h","LogisticRegression").f1)} (paper 0.80), and the linear SVM only ${f2(clsRow("bgl","sliding_6h","LinearSVM").f1)} against the paper's 0.85. Random forest and XGBoost land at ${f2(clsRow("bgl","sliding_6h","RandomForest").f1)}–${f2(clsRow("bgl","sliding_6h","XGBoost").f1)}, above the linear models and the paper's SVM but below the tree. So the proposal's criterion, "RF or GBT beats the BGL decision tree and SVM", is met for the SVM and not for the tree. Two notes on this. The tree's F1 has the highest variance of any model (± ${f3(clsRow("bgl","sliding_6h","DecisionTree").f1_std)}; one seed drops to 0.82), while the ensembles are stable at ± 0.007, which is the usual trade. And my SVM is a LinearSVC on standardised raw counts without class weighting, i.e. the paper's recipe as I read it; the paper's higher number likely reflects different feature weighting, and the TF-IDF ensembles show how much weighting matters on this data.`));
children.push(P(`One-hour fixed windows are harder for every model than six-hour sliding ones (best F1 ${f2(clsRow("bgl","fixed_1h","DecisionTree").f1)} vs ${f2(clsRow("bgl","sliding_6h","DecisionTree").f1)}). A failure's symptoms are spread over hours, so a longer window sees more of the signature; the sliding windows also quadruple the number of positive examples.`));

children.push(H2("7.2 Association rules"));
children.push(P(`FP-Growth (mlxtend) over the set of templates present in each window, on all failure windows plus an equal-sized random sample of normal windows so lift is interpretable. A consequent counts as a failure event when its lines are at least 50 % alert-labelled (BGL) or when its presence-lift in anomalous blocks is at least 3 (HDFS). With support ≥ 1 %, lift ≥ 3 and itemsets of at most three events, this yields ${n0(D.rules.bgl_n)} BGL rules and ${n0(D.rules.hdfs_n)} HDFS rules. The proposal asked for three. The readable ones:`));
const ruleRows = [
  ["BGL", `E281 "${T.E281}"`, `E275 "${T.E275}"`, "3.2 %", "1.00", "31.5"],
  ["BGL", `E288 "${T.E288}"`, `E275 "${T.E275}"`, "3.2 %", "1.00", "31.5"],
  ["BGL", `E101 "${T.E101.slice(0, 44)}…" & E278 "${T.E278}"`, `E226 "${T.E226}"`, "1.1 %", "0.86", "39.3"],
  ["BGL", `E280 "${T.E280}" & E39 "EndServiceAction is restarting…"`, `E226 "${T.E226}"`, "1.1 %", "0.76", "34.9"],
  ["HDFS", `E12 "${T.E12}"`, `E11 "${T.E11}"`, "10.3 %", "1.00", "9.7"],
];
children.push(table(["Set", "Antecedent", "Consequent (failure event)", "Supp.", "Conf.", "Lift"], ruleRows, [700, 3900, 3000, 700, 700, 700], { size: 16 }));
children.push(spacer());
children.push(P("The BGL rules are two incident types. The first is a memory hardware fault: the lines that dump a machine-check register ('mask', 'chip select', and a dozen siblings) always travel with the DDR machine-check event, so any one of them predicts it with confidence 1.0. The second is a control-daemon crash: a job timing out and a service action being prepared on a midplane precede ciodb exiting abnormally in 86 % of the windows where they co-occur. The HDFS rule is recovery, not damage: a datanode starting a transfer thread and the namenode asking for re-replication occur together in 10 % of the balanced set and almost never in normal blocks, which is the system repairing a lost replica. An operator who sees the antecedent can look for the consequent before it is reported."));
children.push(P("A note on cost: with 320 BGL items and itemsets up to four, FP-Growth exhausted 60 GB of RAM. Pruning items below minimum support before mining and capping itemsets at three brought it to under a minute; the itemset count is what explodes, not the data."));

children.push(H2("7.3 Unsupervised comparison: PCA and k-means"));
const cluRows = [];
for (const [s, k, lbl] of [["hdfs", "block", "HDFS blocks"], ["bgl", "fixed_1h", "BGL 1 h fixed"], ["bgl", "sliding_6h", "BGL 6 h sliding"]])
  for (const meth of ["PCA", "k-means"]) { const r = cluRow(s, k, meth); cluRows.push([lbl, r.method, f3(r.precision), f3(r.recall), f3(r.f1)]); }
children.push(table(["Dataset", "Method", "P", "R", "F1"], cluRows, [2200, 2600, 1400, 1400, 1400], { size: 17, align: [0, 0, AlignmentType.RIGHT, AlignmentType.RIGHT, AlignmentType.RIGHT] }));
children.push(spacer());
children.push(P(`PCA follows Xu et al. (2009): TF-IDF and zero-mean, keep the components that explain 95 % of variance as the normal subspace, flag a window when its squared prediction error in the residual subspace exceeds the Q-statistic threshold at α = 0.001. k-means uses eight clusters on standardised log counts and flags windows whose distance to their centroid is above the training-set quantile matching the failure rate. On HDFS, PCA reaches F1 ${f3(cluRow("hdfs","block","PCA").f1)} with no labels at all, well above the 0.79 the He et al. benchmark reports for PCA on HDFS, and k-means ${f3(cluRow("hdfs","block","k-means").f1)}. On BGL both methods find most failures (recall ${f2(cluRow("bgl","sliding_6h","PCA").recall)}–${f2(cluRow("bgl","sliding_6h","k-means").recall)} on sliding windows) at precision ${f2(cluRow("bgl","sliding_6h","k-means").precision)}, i.e. they raise about one false alarm per real failure. That is the gap the labels close: the supervised tree on the same windows has precision ${f3(clsRow("bgl","sliding_6h","DecisionTree").precision)}.`));

// 8 Text-to-SQL
children.push(H1("8. Text-to-SQL over the warehouse"));
children.push(H2("8.1 Warm-up: LoRA sweep on sql-create-context (September 27)"));
children.push(P(`Before the warehouse existed I established the fine-tuning recipe on the course starter task. Qwen2.5-Coder-1.5B-Instruct was evaluated on 500 held-out sql-create-context examples zero-shot (exact match ${f3(D.sweep_baseline["zero-shot"].exact_match)}) and 3-shot (${f3(D.sweep_baseline["3-shot"].exact_match)}), then fine-tuned with LoRA in ${sw.length} configurations varying rank, learning rate, epochs, training-set size and target modules.`));
children.push(img("fig5_sweep.png", 560, 280));
children.push(caption("Figure 5. The sweep. Adding the MLP projections to the LoRA targets was worth more than any other single change."));
children.push(P(`The best configuration, rank 32, alpha 64, attention + MLP targets, learning rate 5e-4, three epochs on 4,000 examples, reached exact match ${f3(best.exact)} (token F1 ${f3(best.f1)}, clause agreement ${f3(best.clause)}), ${(best.exact - D.sweep_baseline["3-shot"].exact_match).toFixed(3)} above 3-shot prompting. Three regularities carried over to the warehouse task: MLP targets beat attention-only at every rank (+0.03 to +0.05), training-set size mattered most below 2,000 examples, and learning rate 5e-4 beat 2e-4 and 1e-4 consistently.`));
children.push(H2("8.2 A question/SQL dataset for this schema"));
children.push(P(`There is no public text-to-SQL data for a log warehouse, so I generated one. ${D.wh_dataset.templates} question templates cover the schema the way an operator would use it: counts and rates by source, node, component, severity, template, day, week and hour; top-N rankings; block-level lookups; window labels and failure rates; event co-occurrence by label; and message samples. Each template has five English paraphrases and parameter slots filled with real values sampled from the warehouse (120 nodes, 80 blocks, 120 days, and so on). Every candidate gold query is executed against PostgreSQL and kept only if it runs and returns rows, so the dataset is execution-checked by construction. After de-duplication this gives ${n0(D.wh_dataset.examples)} unique pairs, split ${n0(D.wh_dataset.train)} / ${n0(D.wh_dataset.eval)} stratified by template (seed 7050). The evaluation set therefore contains unseen parameter values and paraphrases of seen templates, not unseen templates; Section 10 discusses that limit.`));
children.push(P("The prompt gives the model a compact DDL of the seven tables (about 350 tokens) and the question; the system message asks for a single PostgreSQL query and nothing else. I added one metric to the starter's three: execution accuracy, where the predicted and gold queries are both run against the warehouse (search_path = dw, 30 s timeout) and the sorted result sets compared. It is the metric that matters for an interface, because two different queries can be right and one exact-match miss can be a harmless alias."));
children.push(H2("8.3 Results"));
children.push(img("fig4_text2sql.png", 560, 250));
children.push(caption(`Figure 6. Exact match and execution accuracy on ${wh["zero-shot"].n} held-out warehouse questions.`));
const whRows = [["Zero-shot, base model", wh["zero-shot"]], ["3-shot, base model", wh["3-shot"]]];
if (wh["sqlcc-adapter"]) whRows.push(["sql-create-context adapter (no warehouse training)", wh["sqlcc-adapter"]]);
if (lora) whRows.push([`LoRA r32 on ${n0(lora.train_n)} warehouse pairs`, lora]);
children.push(table(["Model", "Exact", "Token F1", "Clause", "Exec. acc.", "Query errors"],
  whRows.map(([n, r]) => [n, f3(r.exact_match), f3(r.token_f1), f3(r.clause_agreement), f3(r.exec_accuracy), pct(r.exec_error_rate)]),
  [3400, 1200, 1200, 1200, 1400, 1400], { size: 17, align: [0, AlignmentType.RIGHT, AlignmentType.RIGHT, AlignmentType.RIGHT, AlignmentType.RIGHT, AlignmentType.RIGHT] }));
children.push(spacer());
if (lora) {
  children.push(P(`After fine-tuning for ${lora.train_seconds ? Math.round(lora.train_seconds / 60) : "~10"} minutes on the RTX 5090 (${n0(lora.trainable_params || 36929536)} trainable parameters, 2.3 % of the model, peak ${lora.peak_vram_gb || "—"} GB VRAM), the model writes the gold query verbatim for ${pct(lora.exact_match)} of held-out questions and ${pct(lora.exec_accuracy)} of its queries return exactly the right rows, with ${pct(lora.exec_error_rate)} failing to execute. The proposal's target was execution accuracy ≥ 0.80, and 3-shot prompting of the same model sits at ${f3(wh["3-shot"].exec_accuracy)}, so the customisation is doing almost all of the work.`));
  children.push(P(`The adapter trained on sql-create-context, applied with no warehouse data, does worse than the untouched base model (execution accuracy ${f3(wh["sqlcc-adapter"].exec_accuracy)}): it learned SQLite habits and a different schema style. Task-specific pairs matter more than generic SQL pairs, which is the practical finding of this section.`));
  const pt = Object.entries(lora.per_template || {}).sort((a, b) => a[1] - b[1]).slice(0, 5);
  if (pt.length) children.push(P(`Where the fine-tuned model still misses is concentrated, not spread: by template, exact match is ${pt.slice(0, 3).map(([k, v]) => `${k} ${f2(v)}`).join(", ")}, and 1.00 or close to it everywhere else. Those three templates all ask about severity levels with near-identical wording ("how many lines per severity level", "how many lines have level X", "how many alert lines per severity level"), and the model sometimes answers one with the query for another. Execution accuracy is slightly higher than exact match because a few of its rewrites are equivalent queries.`));
  if (lora.samples && lora.samples.length) {
    children.push(P("Two held-out examples, verbatim:"));
    for (const s of lora.samples.slice(0, 2)) {
      children.push(P([I("Q: "), new TextRun(s.q)]));
      children.push(...codeBlock([s.pred]));
      children.push(spacer());
    }
  }
} else {
  children.push(P("LoRA results pending the final run; see results/text2sql_lora.json in the repository."));
}
children.push(P("A measurement lesson from this section: my first scorer executed the prediction after the starter's normalisation step, which lowercases the SQL for text comparison. Lowercasing turns 'E226' into 'e226' and 'INFO' into 'info', so correct queries returned no rows and execution accuracy read 0.42 against an exact match of 0.98. The two numbers could not both be true, which is what caught it. The executor now runs the raw prediction."));

// 9 Scorecard
children.push(H1("9. Results against the proposal"));
const loraExec = lora ? f3(lora.exec_accuracy) : "pending";
children.push(table(["Criterion (from the proposal)", "Target", "Result", "Met"],
  [["Lines loaded or quarantined with a reason", "100 %", "15,806,890 loaded, 0 quarantined, reconciled", "Yes"],
   ["OLAP queries on the full warehouse", "< 5 s each", `${D.olap_timings.map((t) => t.seconds + " s").join(", ")}`, "Yes"],
   ["Reproduce He et al. HDFS F1", "≈ 0.98", `${f3(clsRow("hdfs","block","LogisticRegression").f1)}–${f3(clsRow("hdfs","block","XGBoost").f1)}`, "Yes"],
   ["RF / GBT beats BGL decision tree and SVM", "F1 above both", `RF ${f2(clsRow("bgl","sliding_6h","RandomForest").f1)}, XGB ${f2(clsRow("bgl","sliding_6h","XGBoost").f1)} vs SVM ${f2(clsRow("bgl","sliding_6h","LinearSVM").f1)}, DT ${f2(clsRow("bgl","sliding_6h","DecisionTree").f1)}`, "Partly (beats SVM, not DT)"],
   ["Rules naming a BGL failure event", "≥ 3, support > 1 %, lift > 3", `${n0(D.rules.bgl_n)} rules; top lift 39.3`, "Yes"],
   ["Text-to-SQL execution accuracy, held-out", "≥ 0.80", loraExec, lora ? (lora.exec_accuracy >= 0.8 ? "Yes" : "No") : "pending"],
   ["Fine-tuned beats few-shot by a clear margin", "yes", lora ? `${f3(lora.exec_accuracy)} vs ${f3(wh["3-shot"].exec_accuracy)} exec. acc.` : "pending", lora ? "Yes" : "pending"],
   ["Receipts for every GPU run", "all", `${rec.n} receipts, ${rec.credited} credited, ${rec.gpu_hours} GPU-hours`, "Yes"]],
  [3600, 1800, 3200, 1200], { size: 17 }));
children.push(spacer());

// 10 Limitations
children.push(H1("10. Limitations and lessons learned"));
children.push(bullet([B("The text-to-SQL evaluation tests generalisation within templates, not to new question types. "), new TextRun("Held-out questions use unseen values and paraphrases of the 35 templates the model trained on. A fair next step is to hold out whole templates, and I expect a large drop; the current number says the model learned this schema, not SQL in general.")]));
children.push(bullet([B("BGL parsing uses Loghub-2.0's corrected event ids. "), new TextRun("My own Drain3 parse agrees with them 99.97 % of the time on a 500k-line sample, so the mining results would barely move, but the full-log templates are not mine.")]));
children.push(bullet([B("Linear SVM underperforms the paper. "), new TextRun("I did not tune C or feature weighting for it; the ensembles on TF-IDF features suggest weighting is the difference. The numbers are reported as measured.")]));
children.push(bullet([B("Single machine, single run of the ETL. "), new TextRun("Timings are from one WSL2 PostgreSQL 16 instance on a desktop; they show the shape of the cost (the fact insert dominates), not a benchmark.")]));
children.push(P("What I would tell someone starting the same project: parse once and cache by masked message, because the miner is the slow part and the distinct-message count is tiny; ANALYZE inside the loading transaction, because the planner cannot see rows it has no statistics for; derive long windows from short ones instead of range-joining the fact table; prune items before FP-Growth or it will take the machine down; and check that two metrics which must agree actually do."));

// 11 Reproducibility
children.push(H1("11. Reproducibility and compute"));
children.push(P("Environment: Ubuntu 24.04 under WSL2 on Windows, Python 3.12, PostgreSQL 16, PyTorch 2.11 + CUDA 12.8, transformers / peft, Drain3, scikit-learn, mlxtend, XGBoost. GPU: one NVIDIA GeForce RTX 5090 (32 GB). All GPU runs went through the course receipt recorder (cs7050_receipt.py); the receipts carry the GPU UUID, peak memory, wall time and the SHA-256 of the entry script, and are committed under receipts/."));
children.push(...codeBlock([
  "python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt",
  "sudo service postgresql start     # user logmart / db logmart",
  "# download HDFS_v1.zip (Zenodo 8196385) and BGL.zip (Loghub-2.0, Zenodo 8275861) into data/raw/",
  "./run_etl.sh        # parse, load, reconcile          (~8 min after parsing)",
  "./run_mining.sh     # OLAP + classification + rules + clustering   (~25 min, CPU)",
  "./run_text2sql.sh   # dataset, baselines, adapter ablation, LoRA  (~30 min, GPU)",
]));
children.push(spacer());
children.push(P("The repository README has the same steps with the exact file names, and every script writes its outputs under results/ as CSV or JSON, from which the tables and figures in this report are generated (report/collect.py, report/make_figures.py, report/build_report.js)."));

// References
children.push(H1("References"));
const refs = [
  "S. He, J. Zhu, P. He, M. R. Lyu. Experience Report: System Log Analysis for Anomaly Detection. ISSRE 2016.",
  "P. He, J. Zhu, Z. Zheng, M. R. Lyu. Drain: An Online Log Parsing Approach with Fixed Depth Tree. ICWS 2017.",
  "J. Zhu, S. He, P. He, J. Liu, M. R. Lyu. Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics. ISSRE 2023. Zenodo record 8196385.",
  "Z. Jiang, J. Liu, J. Huang, et al. A Large-scale Evaluation for Log Parsing Techniques: How Far Are We? (Loghub-2.0). ISSTA 2024. Zenodo record 8275861.",
  "W. Xu, L. Huang, A. Fox, D. Patterson, M. I. Jordan. Detecting Large-Scale System Problems by Mining Console Logs. SOSP 2009.",
  "E. J. Hu, Y. Shen, P. Wallis, et al. LoRA: Low-Rank Adaptation of Large Language Models. ICLR 2022.",
  "B. Hui, J. Yang, Z. Cui, et al. Qwen2.5-Coder Technical Report. arXiv:2409.12186, 2024.",
  "b-mc2. sql-create-context dataset. Hugging Face, 2023.",
  "R. Kimball, M. Ross. The Data Warehouse Toolkit, 3rd ed. Wiley, 2013.",
  "J. E. Jackson, G. S. Mudholkar. Control Procedures for Residuals Associated with Principal Component Analysis. Technometrics 21(3), 1979.",
];
refs.forEach((r) => children.push(numbered(r, "refs")));

// Appendix A receipts
children.push(new Paragraph({ children: [new PageBreak()] }));
children.push(H1("Appendix A. GPU run receipts"));
if (D.receipts.length) {
  children.push(P(`${rec.n} receipts recorded by cs7050_receipt.py on the local RTX 5090 (GPU UUID GPU-2c527eb7-d154-e902-48c8-2336e3bab1a2, netid mgul2). ${rec.credited} are credited (GPU used, ≥ 2 min, clean exit); the others are short smoke tests or a failed run kept as part of the honest history. Full JSON files are in receipts/ in the repository.`));
  children.push(table(["Started (UTC)", "Label", "Wall (min)", "Peak VRAM (GB)", "Status", "Credited"],
    D.receipts.map((r) => [r.started, r.label, String(r.wall_min), String(r.peak_gb), r.status, r.credited ? "yes" : "no"]),
    [1800, 3400, 1100, 1400, 1100, 1100], { size: 16 }));
} else {
  children.push(P("Receipts are committed under receipts/ in the repository (see README)."));
}

// Appendix B OLAP SQL
children.push(H1("Appendix B. Example OLAP queries"));
children.push(P("Q5, weekly failure trend with ROLLUP:"));
children.push(...codeBlock([
  "SELECT t.year, t.month, t.week, COUNT(*) AS lines, SUM(f.is_alert) AS alert_lines,",
  "       ROUND(100.0 * SUM(f.is_alert) / COUNT(*), 3) AS alert_pct,",
  "       GROUPING(t.year, t.month, t.week) AS grouping_level",
  "FROM dw.fact_log_event f JOIN dw.dim_time t USING (time_key)",
  "WHERE f.source = 'bgl'",
  "GROUP BY ROLLUP (t.year, t.month, t.week)",
  "ORDER BY t.year NULLS LAST, t.month NULLS LAST, t.week NULLS LAST;",
]));
children.push(spacer());
children.push(P("Q1, busiest failing node:"));
children.push(...codeBlock([
  "SELECT nc.node, COUNT(*) AS alert_lines, COUNT(DISTINCT f.time_key) AS hours_with_alerts,",
  "       MIN(f.ts) AS first_alert, MAX(f.ts) AS last_alert",
  "FROM dw.fact_log_event f JOIN dw.dim_node_component nc USING (node_comp_key)",
  "WHERE f.source = 'bgl' AND f.is_alert = 1",
  "GROUP BY nc.node ORDER BY alert_lines DESC LIMIT 10;",
]));
children.push(spacer());
children.push(P("The remaining queries are in sql/04_olap_queries.sql; mining/run_olap.py runs and times them and writes results/olap/."));

// ------------------------------------------------------------------ document
const doc = new Document({
  creator: "Mehmet Gul",
  title: "LogMart — CS 7050 Final Project Report",
  styles: {
    default: { document: { run: { font: "Arial", size: 22 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: "Arial", size: 30, bold: true, color: "111827" }, paragraph: { spacing: { before: 360, after: 140 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: "Arial", size: 25, bold: true, color: "1F2937" }, paragraph: { spacing: { before: 240, after: 100 }, keepNext: true, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: "Arial", size: 22, bold: true, color: "374151" }, paragraph: { spacing: { before: 160, after: 80 }, keepNext: true, outlineLevel: 2 } },
    ],
  },
  numbering: { config: [
    { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
    { reference: "numbers", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
    { reference: "refs", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "[%1]", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 540 } } } }] },
  ] },
  sections: [{
    properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1300, bottom: 1300, left: 1300, right: 1300 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
      children: [new TextRun({ text: "LogMart — CS 7050 Final Report — Mehmet Gul — page ", size: 16, color: "6B7280" }),
        new TextRun({ children: [PageNumber.CURRENT], size: 16, color: "6B7280" })] })] }) },
    children,
  }],
});

Packer.toBuffer(doc).then((buf) => {
  const out = path.join(__dirname, "LogMart_Final_Report.docx");
  fs.writeFileSync(out, buf);
  console.log("wrote", out, buf.length, "bytes");
});
