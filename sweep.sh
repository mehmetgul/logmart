#!/bin/bash
set -e
mkdir -p results out
run () {
  name=$1; shift
  python 02_lora_finetune.py --netid mgul2 --output-dir out/$name --out results/$name.json "$@"
}
run r8            --rank 8  --alpha 16
run r32           --rank 32 --alpha 64
run r16-mlp       --target-modules q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj
run r16-n500      --train-n 500
run r16-n1000     --train-n 1000
run r16-n2000     --train-n 2000
run r16-lr1e-4    --lr 1e-4
run r16-lr5e-4    --lr 5e-4
run r16-3ep       --epochs 3
