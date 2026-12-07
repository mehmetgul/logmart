#!/usr/bin/env python
"""
Text-to-SQL over the LogMart warehouse: prompting baseline and LoRA fine-tune, scored with the
course starter metrics (exact match, token F1, clause agreement) PLUS execution accuracy on
PostgreSQL (predicted and gold queries are run and their result sets compared).

    # zero-shot and 3-shot with the base model
    python text2sql/run_warehouse.py baseline --netid mgul2
    # LoRA with the best sql-create-context configuration (rank 32, attn+MLP, lr 5e-4, 3 epochs)
    python text2sql/run_warehouse.py lora --netid mgul2
    # ablation: the adapter trained on sql-create-context, no warehouse training
    python text2sql/run_warehouse.py adapter --netid mgul2 --adapter out/mlp-r32-lr5e-4-3ep/adapter

Reuses common.py (metrics, prompt format) and cs7050_receipt.py from the starter code.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
from common import DEFAULT_MODEL, PROMPT, _FENCE, normalize_sql, report, score  # noqa: E402
from cs7050_receipt import record_run  # noqa: E402
from schema import SYSTEM  # noqa: E402

common.SYSTEM = SYSTEM          # PostgreSQL instead of SQLite in the system prompt
from common import build_messages  # noqa: E402

DSN = os.environ.get("LOGMART_DSN", "postgresql://logmart:logmart@localhost:5432/logmart")
DATA = ROOT / "data" / "text2sql"


# --------------------------------------------------------------------------- data
def load_jsonl(p: Path):
    from datasets import load_dataset
    return load_dataset("json", data_files=str(p), split="train")


def few_shot_prefix(train_ds, k=3):
    """Schema is identical for every example, so the shots carry only question + SQL."""
    shots = []
    for ex in train_ds.select(range(k)):
        shots += [{"role": "user", "content": f"Question: {ex['question']}\n\nSQL:"},
                  {"role": "assistant", "content": ex["answer"]}]
    return shots


def clean_sql(text: str) -> str:
    """What we EXECUTE: fences stripped, first statement only, original case kept.
    (normalize_sql lowercases, which breaks string literals like 'E226' or 'INFO'.)"""
    t = _FENCE.sub("", text or "").split("\n\n")[0].strip().rstrip(";").strip()
    return t


# --------------------------------------------------------------------------- execution accuracy
class Executor:
    def __init__(self):
        import psycopg2
        self.conn = psycopg2.connect(DSN)
        self.conn.autocommit = True
        self.cur = self.conn.cursor()
        self.cur.execute("SET search_path TO dw, public; SET statement_timeout = '30s'")

    def run(self, sql):
        try:
            self.cur.execute(sql)
            rows = self.cur.fetchall()
            return sorted(tuple(self._norm(v) for v in r) for r in rows), None
        except Exception as e:  # syntax error, missing column, timeout...
            return None, type(e).__name__

    @staticmethod
    def _norm(v):
        if isinstance(v, (float, Decimal)):
            return round(float(v), 6)
        return str(v)

    def accuracy(self, preds, golds):
        ok = err = 0
        for p, g in zip(preds, golds):
            rp, ep = self.run(p)
            rg, _ = self.run(g)
            if ep:
                err += 1
            elif rp == rg:
                ok += 1
        n = max(len(preds), 1)
        return {"exec_accuracy": ok / n, "exec_error_rate": err / n}


# --------------------------------------------------------------------------- model helpers
def load_model(model_id, adapter=None):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(model_id, padding_side="left")
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=torch.bfloat16, device_map="cuda")
    if adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter)
    return model, tok


def generate(model, tok, eval_ds, batch_size, prefix=(), max_new_tokens=192):
    import torch
    model.eval()
    tok.padding_side = "left"
    preds = []
    for start in range(0, len(eval_ds), batch_size):
        chunk = eval_ds.select(range(start, min(start + batch_size, len(eval_ds))))
        batch = []
        for ex in chunk:
            msgs = build_messages(ex)
            batch.append([msgs[0]] + list(prefix) + msgs[1:])
        texts = [tok.apply_chat_template(m, tokenize=False, add_generation_prompt=True) for m in batch]
        enc = tok(texts, return_tensors="pt", padding=True, truncation=True, max_length=1536).to(model.device)
        with torch.no_grad():
            out = model.generate(**enc, max_new_tokens=max_new_tokens, do_sample=False,
                                 pad_token_id=tok.pad_token_id)
        preds += [clean_sql(t) for t in tok.batch_decode(out[:, enc["input_ids"].shape[1]:],
                                                         skip_special_tokens=True)]
        print(f"  eval {len(preds)}/{len(eval_ds)}", end="\r", flush=True)
    return preds


def evaluate(label, model, tok, eval_ds, batch_size, prefix=()):
    t0 = time.time()
    preds = generate(model, tok, eval_ds, batch_size, prefix)
    golds = list(eval_ds["answer"])
    m = score(preds, golds)                       # text metrics normalise (lowercase) internally
    m.update(Executor().accuracy(preds, golds))    # execution uses the raw prediction
    m["eval_seconds"] = round(time.time() - t0, 1)
    report(label, m)
    print(f"  execution accuracy {m['exec_accuracy']:.3f}   (query errors {m['exec_error_rate']:.3f})")
    # per-template breakdown
    per = {}
    for ex, p, g in zip(eval_ds, preds, golds):
        d = per.setdefault(ex["template_id"], {"n": 0, "exact": 0})
        d["n"] += 1
        d["exact"] += int(normalize_sql(p) == normalize_sql(g))
    m["per_template_exact"] = {k: round(v["exact"] / v["n"], 3) for k, v in sorted(per.items())}
    m["samples"] = [{"q": ex["question"], "pred": p, "gold": g}
                    for ex, p, g in list(zip(eval_ds, preds, golds))[:15]]
    return m


# --------------------------------------------------------------------------- modes
def mode_baseline(args):
    train_ds, eval_ds = load_jsonl(DATA / "train.jsonl"), load_jsonl(DATA / "eval.jsonl")
    model, tok = load_model(args.model)
    res = {"zero-shot": evaluate("zero-shot", model, tok, eval_ds, args.batch_size)}
    res[f"{args.shots}-shot"] = evaluate(f"{args.shots}-shot", model, tok, eval_ds, args.batch_size,
                                        few_shot_prefix(train_ds, args.shots))
    return res


def mode_adapter(args):
    eval_ds = load_jsonl(DATA / "eval.jsonl")
    model, tok = load_model(args.model, args.adapter)
    return {"sql-create-context adapter, zero-shot": evaluate("sqlcc-adapter", model, tok, eval_ds, args.batch_size)}


def mode_lora(args):
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import (DataCollatorForLanguageModeling, Trainer, TrainingArguments)
    train_ds, eval_ds = load_jsonl(DATA / "train.jsonl"), load_jsonl(DATA / "eval.jsonl")
    if args.train_n:
        train_ds = train_ds.select(range(min(args.train_n, len(train_ds))))
    model, tok = load_model(args.model)
    tok.padding_side = "right"
    model.config.use_cache = False
    lora = LoraConfig(r=args.rank, lora_alpha=args.alpha, lora_dropout=0.05, bias="none",
                      task_type="CAUSAL_LM", target_modules=args.target_modules.split(","))
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    def to_text(ex):
        msgs = build_messages(ex) + [{"role": "assistant", "content": ex["answer"]}]
        return {"text": tok.apply_chat_template(msgs, tokenize=False)}

    tokenized = (train_ds.map(to_text)
                 .map(lambda b: tok(b["text"], truncation=True, max_length=1024), batched=True,
                      remove_columns=train_ds.column_names + ["text"]))
    trainer = Trainer(
        model=model,
        args=TrainingArguments(output_dir=args.output_dir, num_train_epochs=args.epochs,
                               per_device_train_batch_size=args.batch_size, gradient_accumulation_steps=args.grad_accum,
                               learning_rate=args.lr, lr_scheduler_type="cosine", warmup_steps=0.03, bf16=True,
                               logging_steps=10, save_strategy="no", report_to="none"),
        train_dataset=tokenized,
        data_collator=DataCollatorForLanguageModeling(tok, mlm=False),
    )
    t0 = time.time()
    result = trainer.train()
    train_secs = time.time() - t0
    model.save_pretrained(Path(args.output_dir) / "adapter")
    tok.save_pretrained(Path(args.output_dir) / "adapter")
    res = {"lora": evaluate(f"LoRA r{args.rank}", model, tok, eval_ds, args.batch_size)}
    res["lora"].update({"train_loss": result.training_loss, "train_seconds": round(train_secs, 1),
                        "train_n": len(train_ds),
                        "trainable_params": sum(p.numel() for p in model.parameters() if p.requires_grad),
                        "peak_vram_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2),
                        "log_history": trainer.state.log_history})
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["baseline", "lora", "adapter"])
    ap.add_argument("--netid", required=True)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--adapter", default="out/mlp-r32-lr5e-4-3ep/adapter")
    ap.add_argument("--shots", type=int, default=3)
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--grad-accum", type=int, default=4)
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--alpha", type=int, default=64)
    ap.add_argument("--target-modules", default="q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj")
    ap.add_argument("--lr", type=float, default=5e-4)
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--train-n", type=int, default=0)
    ap.add_argument("--output-dir", default="out/warehouse-lora")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    label = {"baseline": "t2sql-wh-baseline", "lora": f"t2sql-wh-lora-r{args.rank}", "adapter": "t2sql-wh-sqlcc-adapter"}[args.mode]
    out = Path(args.out or f"results/text2sql_{args.mode}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    with record_run(label, netid=args.netid, notes=f"{args.model} mode={args.mode}"):
        res = {"baseline": mode_baseline, "lora": mode_lora, "adapter": mode_adapter}[args.mode](args)
    res["config"] = vars(args)
    out.write_text(json.dumps(res, indent=2, default=str))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
