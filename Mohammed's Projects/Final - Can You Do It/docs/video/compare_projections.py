"""Compare 2D projections of the 20 real word embeddings for scene 3 (no projection is given
the groups). Scores: 2D nearest neighbour in the same group (out of 20), and the smallest gap
between the units and the feelings (a positive gap = the two groups don't mix).
    .venv-train/bin/python docs/video/compare_projections.py   -> docs/video/projections.json"""
import json, os
import numpy as np
import torch
from sklearn.manifold import MDS, TSNE
from transformers import AutoModelForCausalLM, AutoTokenizer
HERE = os.path.dirname(os.path.abspath(__file__))
D = json.load(open(os.path.join(HERE, "embedding_data.json")))
NAME = "Qwen/Qwen2.5-0.5B-Instruct"
tok = AutoTokenizer.from_pretrained(NAME)
emb = AutoModelForCausalLM.from_pretrained(NAME, dtype=torch.float32).get_input_embeddings().weight.detach().numpy()
words = [p["word"] for p in D["points"]]; groups = [p["group"] for p in D["points"]]
V = np.array([emb[tok(" " + w)["input_ids"][0]] for w in words])
U = V / np.linalg.norm(V, axis=1, keepdims=True)
def pca(X):
    C = X - X.mean(0); _, _, vt = np.linalg.svd(C, full_matrices=False); return C @ vt[:2].T
cos_dist = np.clip(1 - U @ U.T, 0, None)
methods = {
    "PCA (raw, current)": pca(V),
    "PCA (normalised)": pca(U),
    "MDS (cosine)": MDS(n_components=2, dissimilarity="precomputed", random_state=193, n_init=8,
                        normalized_stress="auto").fit_transform(cos_dist),
    "t-SNE (cosine, seed 193)": TSNE(n_components=2, metric="cosine", perplexity=5, random_state=193,
                                     init="random").fit_transform(V),
}
def score(P):
    P = (P - P.mean(0)) / P.std(0)
    d = np.linalg.norm(P[:, None] - P[None], axis=2); np.fill_diagonal(d, np.inf)
    nn = sum(groups[int(np.argmin(d[i]))] == groups[i] for i in range(len(words)))
    u = [i for i, g in enumerate(groups) if g == "units"]; f = [i for i, g in enumerate(groups) if g == "feelings"]
    gap = min(d[i, j] for i in u for j in f)
    spread = np.mean([np.mean([d[i, j] for j in range(len(words)) if groups[j] == groups[i] and j != i]) for i in range(len(words))])
    return nn, gap, spread, P
out = {}
for name, P in methods.items():
    nn, gap, spread, Pn = score(P)
    out[name] = {"nn_same_group_2d": int(nn), "units_feelings_gap": float(gap), "within_group_spread": float(spread),
                 "points": [{"word": w, "group": g, "x": float(x), "y": float(y)} for w, g, (x, y) in zip(words, groups, Pn)]}
    print(f"{name:26} 2D nearest neighbour same group: {nn:2}/20   units-feelings gap: {gap:.2f}   spread inside groups: {spread:.2f}")
json.dump(out, open(os.path.join(HERE, "projections.json"), "w"), indent=1)
