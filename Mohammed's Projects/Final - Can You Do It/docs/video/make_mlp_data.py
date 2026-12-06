"""Real MLP data for scene 5: the 4,864 hidden activations of " feet" in layer 8 (counting
from 0 = layer 9, the same layer as the attention head), in the pet's real prompt, plus the
model's exact size. Qwen2.5's MLP: 896 numbers -> 4,864 (gate * up, SiLU) -> 896.
    .venv-train/bin/python docs/video/make_mlp_data.py   -> docs/video/mlp_data.json"""
import json, os, sys
import numpy as np
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "src"))
from llm import build_messages
LAYER, MESSAGE, WORD = 8, "drive forward two feet", " feet"
NAME = "Qwen/Qwen2.5-0.5B-Instruct"
tok = AutoTokenizer.from_pretrained(NAME)
model = AutoModelForCausalLM.from_pretrained(NAME, dtype=torch.float32).eval()
prompt = tok.apply_chat_template(build_messages(MESSAGE), tokenize=False, add_generation_prompt=True)
enc = tok(prompt, return_tensors="pt", return_offsets_mapping=True); offs = enc.pop("offset_mapping")[0].tolist()
s = prompt.rfind(MESSAGE); pos = [i for i, (a, b) in enumerate(offs) if a >= s and b <= s + len(MESSAGE) and b > a][-1]
assert tok.decode(enc["input_ids"][0][pos]) == WORD
captured = {}
hook = model.model.layers[LAYER].mlp.down_proj.register_forward_hook(lambda m, inp, out: captured.update(h=inp[0][0, pos].numpy().copy()))
with torch.no_grad():
    model(**enc)
hook.remove()
h = captured["h"]
cfg = model.config
n_params = sum(p.numel() for p in model.parameters())
big = int((np.abs(h) > 0.1 * np.abs(h).max()).sum())
print(f"hidden size {cfg.hidden_size}, MLP size {cfg.intermediate_size}, layers {cfg.num_hidden_layers}, parameters {n_params:,}")
print(f"' feet', layer {LAYER}: {h.size} activations, max |a| {np.abs(h).max():.2f}, "
      f"{big} above 10% of the max ({big / h.size:.1%})")
json.dump({"layer": LAYER, "word": WORD, "activations": [round(float(x), 4) for x in h],
           "hidden": cfg.hidden_size, "mlp": cfg.intermediate_size, "layers": cfg.num_hidden_layers,
           "parameters": n_params, "strong": big},
          open(os.path.join(HERE, "mlp_data.json"), "w"))
