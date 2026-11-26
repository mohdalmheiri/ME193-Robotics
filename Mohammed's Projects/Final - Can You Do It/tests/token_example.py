"""Save one answer token by token, raw and renormalized, for explaining confidence.

Run from the project folder:
    python tests/token_example.py                         # "look sad and say oops", both models
    python tests/token_example.py "yo put a smiley up" --models qwen

Writes docs/token_example.csv with one row per token the model wrote:
  raw_prob      the model's probability for that token over ALL tokens it knows
  model_wanted  the token the model liked best before the grammar (blank if it got it)
  allowed_prob  the probability among only the tokens the grammar allowed there
  decision      True for skill-name and face-name tokens (what "decision" confidence scores)
"""

import argparse
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import llm                       # noqa: E402

OUT = os.path.join(HERE, "..", "docs", "token_example.csv")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("message", nargs="?", default="look sad and say oops")
    parser.add_argument("--models", nargs="+", default=["qwen", "gemma"])
    args = parser.parse_args()

    rows = []
    for name in args.models:
        model = llm.Translator(name)
        text, info, _ = model.translate(args.message, every_token=True)
        print(f"\n{name}: {args.message!r} -> {text!r}")
        print(f"  {'token':<12} {'raw':>6} {'allowed':>8}  decision  model wanted")
        for i, piece in enumerate(info["pieces"]):
            wanted = info["top"][i] if info["top"][i] != piece else ""
            shown = piece if piece else "<end>"          # the end-of-answer token prints as nothing
            line = f"  {shown!r:<12} {info['raw'][i]:6.3f} {info['allowed'][i]:8.3f}  "
            line += f"{'yes' if info['is_decision'][i] else '':<8}"
            if wanted:
                line += f"  {wanted!r}"
            print(line)
            rows.append({"model": name, "message": args.message, "answer": text, "step": i + 1,
                         "token": shown, "raw_prob": round(info["raw"][i], 4),
                         "model_wanted": wanted, "allowed_prob": round(info["allowed"][i], 4),
                         "decision": info["is_decision"][i]})
        print("  confidence: " + ", ".join(f"{m} {llm.confidence(info, m):.3f}"
                                          for m in llm.CONFIDENCE_METHODS))

    with open(OUT, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nSaved {os.path.relpath(OUT)}")


if __name__ == "__main__":
    main()
