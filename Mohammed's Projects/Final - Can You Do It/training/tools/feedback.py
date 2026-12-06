"""Feedback round: run a NEW generated batch through a fine-tuned model, keep the wrong ones.
    python feedback.py MODEL.gguf BATCH_examples.csv TRAIN_examples.csv OUT_wrong.csv"""
import csv, os, sys
PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the project folder
sys.path.insert(0, os.path.join(PROJECT, "src")); sys.path.insert(0, os.path.join(PROJECT, "tests"))
import settings
path = os.path.abspath(sys.argv[1])
settings.MODELS_DIR = os.path.dirname(path); settings.MODELS["ft"] = {"repo": "local", "files": {"Q4_K_M": os.path.basename(path)}}
from evaluate import is_correct
from llm import Translator, confidence
seen = {r["message"] for r in csv.DictReader(open(sys.argv[3]))}          # never re-test training messages
batch = [r for r in csv.DictReader(open(sys.argv[2])) if r["message"] not in seen]
model = Translator("ft", n_threads=4); model.translate("say hello")
wrong = []
for r in batch:
    got, probs, _ = model.translate(r["message"])
    if not is_correct(got, r["answer"]):
        wrong.append({**r, "model_said": got, "conf": round(confidence(probs, "product"), 3)})
with open(sys.argv[4], "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(wrong[0]) if wrong else ["message"]); w.writeheader(); w.writerows(wrong)
print(f"{len(batch)} new messages tested, {len(wrong)} wrong ({100 * len(wrong) / len(batch):.1f}%)")
