"""Token-by-token data for the transformer video, from the pet's REAL model and prompt.

    python docs/video/make_token_data.py                     # the default messages
    python docs/video/make_token_data.py "smile then say HI"

For each message it runs the pet's own llm.Translator (same prompt, few-shot examples,
grammar, greedy choice) and saves, at every answer step:
  - the top 10 tokens by the model's raw probability (over all 151,936 tokens), with their raw
    scores (logits) and the min/median/max score of the whole vocabulary
  - which of those the grammar crosses out (not allowed at that point)
  - the top 10 among the ALLOWED tokens, renormalized (what the pet really picks from)
Writes docs/video/token_data.json. A laptop tool: it doesn't change the pet's code.
"""

import ctypes
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(PROJECT, "src"))
import llm                                                   # noqa: E402
from llm import build_messages                               # noqa: E402

MESSAGES = ["look sad and say oops", "frown and write NOPE", "smile then show HI",
            "look sleepy and say ZZZ"]
TOP = 10


def softmax(x):
    x = np.asarray(x, dtype=np.float64)
    e = np.exp(x - x.max())
    return e / e.sum()


def steps_for(model, message):
    lc, vocab = model._llama_cpp, model.llm._model.vocab
    tokens = model._prompt_tokens(message)
    shadow = lc.llama_sampler_init_grammar(vocab, model.grammar_text.encode(), b"root")
    model.llm.n_tokens = min(model.llm.n_tokens, model.prefix_len)
    piece = lambda t: model.llm.detokenize([int(t)]).decode("utf-8", errors="replace")
    steps, answer = [], []
    try:
        for token in model.llm.generate(tokens, temp=0.0, grammar=model.grammar):
            logits = np.ctypeslib.as_array(model.llm._ctx.get_logits_ith(-1), shape=(model.n_vocab,)).copy()
            raw = softmax(logits)
            # which tokens the grammar allows here (forbidden ones get -inf)
            model._candidates.copy_logits(logits)
            lc.llama_sampler_apply(shadow, ctypes.byref(model._candidates.candidates))
            data = model._candidates.candidates_data
            n = model._candidates.candidates.size
            ids = np.asarray(data.id[:n]); scores = np.asarray(data.logit[:n], dtype=np.float64)
            allowed_ids = set(int(i) for i, s in zip(ids, scores) if np.isfinite(s))
            masked = np.where([i in allowed_ids for i in range(model.n_vocab)], logits, -np.inf)
            allowed = softmax(masked)
            top_raw = np.argsort(-raw)[:TOP]
            top_allowed = np.argsort(-allowed)[:TOP]
            steps.append({
                "so_far": model.llm.detokenize(answer).decode("utf-8", errors="replace"),
                "chosen": piece(token), "chosen_raw": float(raw[token]), "chosen_allowed": float(allowed[token]),
                "raw_top": [{"token": piece(t), "p": float(raw[t]), "logit": float(logits[t]), "allowed": int(t) in allowed_ids}
                            for t in top_raw],
                # the raw scores (logits) of all 151,936 tokens, summarized: what softmax turns into chances
                "logit_max": float(logits.max()), "logit_min": float(logits.min()),
                "logit_median": float(np.median(logits)),
                "allowed_top": [{"token": piece(t), "p": float(allowed[t])} for t in top_allowed if allowed[t] > 0],
                "n_allowed": len(allowed_ids),
                "favourite_crossed_out": int(top_raw[0]) not in allowed_ids,
            })
            if lc.llama_vocab_is_eog(vocab, token):
                break
            lc.llama_sampler_accept(shadow, token)
            answer.append(token)
    finally:
        lc.llama_sampler_free(shadow)
    return model.llm.detokenize(answer).decode("utf-8", errors="replace").strip(), steps


def main():
    messages = sys.argv[1:] or MESSAGES
    model = llm.Translator("qwen")
    out = {"model": "qwen2.5-0.5b-instruct-q4_k_m", "vocab_size": model.n_vocab,
           "prompt_example": build_messages("look sad and say oops"), "messages": []}
    for m in messages:
        answer, steps = steps_for(model, m)
        crossed = [i + 1 for i, s in enumerate(steps) if s["favourite_crossed_out"]]
        conf = float(np.prod([s["chosen_raw"] for s in steps]))
        out["messages"].append({"message": m, "answer": answer, "steps": steps, "crossed_out_steps": crossed,
                                "confidence_product_raw": conf})
        print(f"\n{m!r} -> {answer!r}   (grammar crossed out the favourite at step(s): {crossed or 'none'})")
        for i, s in enumerate(steps, 1):
            fav = s["raw_top"][0]
            flag = f"  <- favourite {fav['token']!r} ({fav['p']:.1%}) CROSSED OUT" if s["favourite_crossed_out"] else ""
            print(f"   {i}. {s['chosen']!r:10} raw {s['chosen_raw']:.2%}  allowed {s['chosen_allowed']:.2%}  "
                  f"({s['n_allowed']} tokens allowed){flag}")
    json.dump(out, open(os.path.join(HERE, "token_data.json"), "w"), indent=1)
    print("\nsaved docs/video/token_data.json")


if __name__ == "__main__":
    main()
