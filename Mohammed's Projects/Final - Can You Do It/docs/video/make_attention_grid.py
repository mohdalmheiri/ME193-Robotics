"""The full attention pattern of one head (layer 8, head 7, counting from 0) over the message
"drive forward two feet", in the pet's real prompt (Qwen2.5-0.5B-Instruct, full precision).
Each row: where one word's attention goes, as a share of ALL its attention: the 4 message
words, plus "before the message" (everything earlier in the prompt). Rows add up to 100%.
    .venv-train/bin/python docs/video/make_attention_grid.py   -> docs/video/attention_grid.json"""
import json, os, sys
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "src"))
from llm import build_messages
LAYER, HEAD, MESSAGE = 8, 7, "drive forward two feet"
NAME = "Qwen/Qwen2.5-0.5B-Instruct"
tok = AutoTokenizer.from_pretrained(NAME)
model = AutoModelForCausalLM.from_pretrained(NAME, attn_implementation="eager", dtype=torch.float32).eval()
prompt = tok.apply_chat_template(build_messages(MESSAGE), tokenize=False, add_generation_prompt=True)
enc = tok(prompt, return_tensors="pt", return_offsets_mapping=True); offs = enc.pop("offset_mapping")[0].tolist()
s = prompt.rfind(MESSAGE)
idx = [i for i, (a, b) in enumerate(offs) if a >= s and b <= s + len(MESSAGE) and b > a]
words = [tok.decode(enc["input_ids"][0][i]) for i in idx]
with torch.no_grad():
    att = model(**enc, output_attentions=True).attentions[LAYER][0, HEAD]
rows = []
for r, q in enumerate(idx):
    row = att[q]
    to_words = [float(row[idx[c]]) if c <= r else 0.0 for c in range(len(idx))]
    before = float(row[: idx[0]].sum())
    rows.append({"word": words[r], "before_message": before, "to_words": to_words})
    print(f"{words[r]!r:10} before {before:5.1%}  " + "  ".join(f"{w.strip()} {v:5.1%}" for w, v in zip(words, to_words)))
prev_token = tok.decode(enc["input_ids"][0][idx[0] - 1])
print("the token just before 'drive' is", repr(prev_token))
json.dump({"layer": LAYER, "head": HEAD, "message": MESSAGE, "words": words, "rows": rows,
           "token_before_message": prev_token, "heads_per_layer": 14, "layers": 24},
          open(os.path.join(HERE, "attention_grid.json"), "w"), indent=1)
