"""Real token + embedding data for scene 3 (Qwen2.5-0.5B-Instruct, full precision).

    .venv-train/bin/python docs/video/make_embedding_data.py

- how the message splits into tokens (with their ids)
- the first numbers of each token's 896-number input embedding
- word groups (numbers, units, directions, feelings): average cosine similarity inside a
  group vs across groups, and a 2D projection (PCA) for the scatter plot
Writes docs/video/embedding_data.json."""
import json, os
import numpy as np
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "Qwen/Qwen2.5-0.5B-Instruct"
tok = AutoTokenizer.from_pretrained(NAME)
emb = AutoModelForCausalLM.from_pretrained(NAME, torch_dtype=torch.float32).get_input_embeddings().weight.detach().numpy()
MESSAGE = "drive forward two feet"
ids = tok(MESSAGE)["input_ids"]
GROUPS = {"numbers": [" two", " three", " four", " five", " ten"],
          "units": [" feet", " inches", " meters", " seconds", " miles"],
          "directions": [" forward", " backward", " left", " right", " up"],
          "feelings": [" happy", " sad", " tired", " angry", " excited"]}
words, vecs, group_of = [], [], []
for g, ws in GROUPS.items():
    for w in ws:
        t = tok(w)["input_ids"]
        if len(t) != 1:
            print("skip (not one token):", repr(w), t); continue
        words.append(w.strip()); vecs.append(emb[t[0]]); group_of.append(g)
V = np.array(vecs); U = V / np.linalg.norm(V, axis=1, keepdims=True); S = U @ U.T
inside, across = [], []
for i in range(len(words)):
    for j in range(i + 1, len(words)):
        (inside if group_of[i] == group_of[j] else across).append(S[i, j])
print(f"average cosine similarity: inside a group {np.mean(inside):.3f}, across groups {np.mean(across):.3f}")
for g in GROUPS:
    idx = [i for i, x in enumerate(group_of) if x == g]
    ins = [S[i, j] for a, i in enumerate(idx) for j in idx[a + 1:]]
    out = [S[i, j] for i in idx for j in range(len(words)) if group_of[j] != g]
    print(f"   {g:10} inside {np.mean(ins):.3f}  vs others {np.mean(out):.3f}")
C = V - V.mean(0); _, sv, vt = np.linalg.svd(C, full_matrices=False); P = C @ vt[:2].T
explained = (sv[:2] ** 2).sum() / (sv ** 2).sum()
print(f"2D projection keeps {explained:.0%} of the variation of these {len(words)} words")
# nearest neighbour check: is each word's closest other word in its own group?
nn_ok = sum(group_of[int(np.argsort(-S[i])[1])] == group_of[i] for i in range(len(words)))
print(f"nearest neighbour in the same group: {nn_ok}/{len(words)}")
json.dump({"message": MESSAGE, "tokens": [tok.decode([i]) for i in ids], "ids": ids,
           "first_numbers": {tok.decode([i]): [round(float(x), 3) for x in emb[i][:6]] for i in ids},
           "dim": int(emb.shape[1]), "vocab": int(emb.shape[0]),
           "points": [{"word": w, "group": g, "x": float(p[0]), "y": float(p[1])} for w, g, p in zip(words, group_of, P)],
           "inside": float(np.mean(inside)), "across": float(np.mean(across)), "explained_2d": float(explained),
           "nearest_same_group": int(nn_ok)},
          open(os.path.join(HERE, "embedding_data.json"), "w"), indent=1)
print("tokens:", [tok.decode([i]) for i in ids], "ids:", ids)
