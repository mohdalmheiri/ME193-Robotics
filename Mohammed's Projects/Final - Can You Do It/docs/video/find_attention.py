"""Find attention heads in Qwen2.5-0.5B-Instruct (full precision, the same model family as the
pet's 4-bit file) where one word of the message clearly attends to another.
    .venv-train/bin/python docs/video/find_attention.py ["message"]
Uses the pet's real prompt (llm.build_messages). For each (from -> to) word pair, and each of
the 24 x 14 heads, it takes the attention from the LAST token of the "from" word to the tokens
of the "to" word, renormalized over the message's tokens only (most heads also send a lot of
attention to the start of the prompt, an "attention sink"; that part is reported too). A pair
only counts when the "to" word is that head's top target among the message's other words.
Writes docs/video/attention_data.json."""
import json, os, sys
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "src"))
from llm import build_messages
MESSAGE = sys.argv[1] if len(sys.argv) > 1 else "drive forward two feet"
NAME = "Qwen/Qwen2.5-0.5B-Instruct"
tok = AutoTokenizer.from_pretrained(NAME)
model = AutoModelForCausalLM.from_pretrained(NAME, attn_implementation="eager", torch_dtype=torch.float32)
model.eval()
prompt = tok.apply_chat_template(build_messages(MESSAGE), tokenize=False, add_generation_prompt=True)
enc = tok(prompt, return_tensors="pt", return_offsets_mapping=True)
offsets = enc.pop("offset_mapping")[0].tolist()
start = prompt.rfind(MESSAGE)                      # the message's place in the prompt (the last copy)
msg_tokens = [i for i, (a, b) in enumerate(offsets) if a >= start and b <= start + len(MESSAGE) and b > a]
words, word_tokens = MESSAGE.split(), {}
pos = start
for w in words:                                    # map each word to its token positions
    a = prompt.index(w, pos); b = a + len(w); pos = b
    word_tokens[w] = [i for i in msg_tokens if offsets[i][0] < b and offsets[i][1] > a]
with torch.no_grad():
    att = model(**enc, output_attentions=True).attentions      # 24 x [1, heads, seq, seq]
results = []
for frm in words:
    q = word_tokens[frm][-1]
    for to in words:
        if to == frm or words.index(to) > words.index(frm):
            continue                               # causal: a word only sees earlier words
        best = None
        for L, a in enumerate(att):
            for H in range(a.shape[1]):
                row = a[0, H, q]
                msg_part = row[msg_tokens].sum().item()
                per_word = {w: row[word_tokens[w]].sum().item() for w in words if words.index(w) < words.index(frm)}
                if not per_word: continue
                share = per_word[to] / max(msg_part, 1e-9)
                top_word = max(per_word, key=per_word.get)
                if top_word == to and (best is None or share > best["share_of_message"]):
                    best = {"from": frm, "to": to, "layer": L, "head": H, "share_of_message": share,
                            "raw_weight": per_word[to], "message_total": msg_part,
                            "row_over_message": {w: v / max(msg_part, 1e-9) for w, v in per_word.items()}}
        if best: results.append(best)
results.sort(key=lambda r: -r["share_of_message"])
print(f"message {MESSAGE!r}: {len(msg_tokens)} message tokens in a {enc['input_ids'].shape[1]}-token prompt")
print("tokens:", [tok.decode(enc['input_ids'][0][i]) for i in msg_tokens])
for r in results:
    print(f"  {r['from']:>8} -> {r['to']:<8} layer {r['layer']:2} head {r['head']:2}: {r['share_of_message']:.0%} of the attention it gives the message's words "
          f"(raw {r['raw_weight']:.3f}; the message gets {r['message_total']:.3f} of this head's attention)")
json.dump({"message": MESSAGE, "model": NAME, "tokens": [tok.decode(enc['input_ids'][0][i]) for i in msg_tokens],
           "pairs": results}, open(os.path.join(HERE, "attention_data.json"), "w"), indent=1)
