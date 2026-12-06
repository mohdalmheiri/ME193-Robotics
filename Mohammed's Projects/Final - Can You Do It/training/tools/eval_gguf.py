"""Score a GGUF model on the dev sets on the laptop, through the pet's own llm.py
(same prompt, grammar, threads) and tests/evaluate.py's scoring. No repo file changes.
    python eval_gguf.py NAME FILE.gguf   -> prints a summary, writes training/results/out_NAME.csv"""
import csv, json, os, sys, time
PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the project folder
sys.path.insert(0, os.path.join(PROJECT, "src")); sys.path.insert(0, os.path.join(PROJECT, "tests"))
import settings
name, path = sys.argv[1], os.path.abspath(sys.argv[2])
settings.MODELS_DIR = os.path.dirname(path)
settings.MODELS[name] = {"repo": "local", "files": {"Q4_K_M": os.path.basename(path)}}
import baseline
from evaluate import is_correct
from llm import Translator, confidence
model = Translator(name, n_threads=4)
model.translate("say hello")
SETS = ["dev", "imu_dev", "drive_dev", "prof_dev"]
out = []
for s in SETS:
    for r in csv.DictReader(open(os.path.join(PROJECT, "tests", f"commands_{s}.csv"), newline="")):
        rules = baseline.translate(r["message"])
        got, probs, secs = model.translate(r["message"])
        demo = rules if rules != "unknown" else got
        out.append({"set": s, "message": r["message"], "expected": r["expected"], "rules": rules, "model": got,
                    "conf": round(confidence(probs, "product"), 3), "demo": demo,
                    "rules_ok": is_correct(rules, r["expected"]), "model_ok": is_correct(got, r["expected"]),
                    "demo_ok": is_correct(demo, r["expected"])})
demo = {}
for m in ["type HELLO", "yo put a smiley up", "you look like you need a nap"]:
    got, probs, secs = model.translate(m)
    demo[m] = [got, round(confidence(probs, "product"), 3), baseline.translate(m)]
os.makedirs(os.path.join(PROJECT, "training", "results"), exist_ok=True)
with open(os.path.join(PROJECT, "training", "results", f"out_{name}.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
print(json.dumps({"model": name, "by_set": {s: {k: sum(o[k + "_ok"] for o in out if o["set"] == s) for k in ("rules", "model", "demo")}
                  | {"rows": sum(o["set"] == s for o in out)} for s in SETS}, "demo_phrases": demo}))
