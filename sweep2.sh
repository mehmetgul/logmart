#!/bin/bash
set -e
MLP=q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj
run () { name=$1; shift; python 02_lora_finetune.py --netid mgul2 --output-dir out/$name --out results/$name.json "$@"; }
run mlp-lr5e-4          --target-modules $MLP --lr 5e-4
run mlp-3ep             --target-modules $MLP --epochs 3
run mlp-r32             --target-modules $MLP --rank 32 --alpha 64
run mlp-r32-lr5e-4-3ep  --target-modules $MLP --rank 32 --alpha 64 --lr 5e-4 --epochs 3
