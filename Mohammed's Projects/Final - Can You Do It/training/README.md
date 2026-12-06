# LoRA fine-tune experiment (2026-12-06, not adopted)

A try at making the pet's Qwen2.5-0.5B stronger by fine-tuning it on examples generated
from the skill whitelist. It was **not adopted**: it looked much better on the dev sets but
scored lower than the current model on a blind set of everyday wishes (docs/lab_log.md,
docs/dev/README.md). The pet still uses the original `qwen2.5-0.5b-instruct-q4_k_m.gguf`.
Kept for future work.

## The pipeline (Apple-silicon Mac)

```
python3 -m venv .venv-train && .venv-train/bin/pip install -r requirements-train.txt
python tests/make_training_data.py                       # training/train.jsonl, valid.jsonl (+ leakage report)
.venv-train/bin/mlx_lm.lora --model Qwen/Qwen2.5-0.5B-Instruct --train --data training \
    --fine-tune-type lora --num-layers 16 --batch-size 8 --learning-rate 1e-4 --iters 600 \
    --mask-prompt --max-seq-length 1024 --seed 193 --adapter-path training/adapters_r1
.venv-train/bin/mlx_lm.fuse --model Qwen/Qwen2.5-0.5B-Instruct --adapter-path training/adapters_r1 \
    --save-path training/fused_r1 --dequantize
python <llama.cpp>/convert_hf_to_gguf.py training/fused_r1 --outtype f16 --outfile training/fused_r1/ft-f16.gguf
<llama.cpp>/build/bin/llama-quantize training/fused_r1/ft-f16.gguf training/fused_r1/ft-q4_k_m.gguf Q4_K_M
python training/tools/eval_gguf.py ft_r1 training/fused_r1/ft-q4_k_m.gguf   # dev sets, laptop
```

llama.cpp at commit `f5e6915c2` (the one llama-cpp-python 0.3.38 bundles, so the board can
read the file). About 25 min of training per round on an M1 Pro; merge, convert and
quantize take under a minute.

## Files

- `tests/make_training_data.py`: the generator (whitelist only) and the **leakage check**
  against every test/dev/prof/holdout row (unit-tested in tests/test_skills.py).
- `train_examples.csv`: round 1's 3,000 examples, readable, with each one's closest test/dev
  row and its closeness. `round2_batch_examples.csv`, `round2_wrong.csv`: the feedback round.
- `train_r1.log`, `train_r2.log`: the training runs (loss curves).
- `tools/`: `eval_gguf.py` (dev sets through the pet's own llm.py), `actions.py` (what the
  pet would *do*, in its real order: stop words, can't-do list, rules, model confidence),
  `feedback.py` (a new batch through a fine-tuned model, keep the wrong ones),
  `board_bench.py` (runs inside the board's app container, separate from the pet),
  `blind_run.py` (the one blind-set run, with its acceptance rules fixed before running).
- `results/`: every per-row output behind the tables.
- Not in git (`.gitignore`): `.venv-train/`, the base model, adapters and fused models
  (2.2 GB each), and the generated `.jsonl` files (rebuilt exactly from the seeds).
