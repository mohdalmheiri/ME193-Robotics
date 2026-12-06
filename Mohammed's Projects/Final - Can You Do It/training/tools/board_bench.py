"""Side benchmark inside the app container (the running pet isn't changed).
Loads one model in THIS process with the pet's own llm.py (same prompt, grammar,
threads) and scores the dev sets in rules / model / demo mode like tests/evaluate.py.
    python bench_dev.py qwen | qwen15"""
import csv, json, os, resource, sys, time
sys.path.insert(0, "/app/python"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings
settings.MODELS_DIR = "/app/.models"
settings.MODELS["qwen15"] = {"repo": "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
                             "files": {"Q4_K_M": "qwen2.5-1.5b-instruct-q4_k_m.gguf"}}
import baseline
from evaluate import is_correct                      # the same scoring as the laptop tables
from llm import Translator, confidence
name = sys.argv[1]
if len(sys.argv) > 2:                                 # a local file: python bench_dev.py NAME FILE.gguf
    settings.MODELS[name] = {"repo": "local", "files": {"Q4_K_M": sys.argv[2]}}
HERE = os.path.dirname(os.path.abspath(__file__))
SETS = ["dev", "imu_dev", "drive_dev", "prof_dev"]
t = time.perf_counter(); model = Translator(name, n_threads=4); ready = time.perf_counter() - t
model.translate("say hello")                          # warm-up, like the pet
out, times = [], []
for s in SETS:
    for r in csv.DictReader(open(os.path.join(HERE, f"commands_{s}.csv"), newline="")):
        rules = baseline.translate(r["message"])
        got, probs, secs = model.translate(r["message"])
        times.append(secs)
        demo = rules if rules != "unknown" else got
        out.append({"set": s, "message": r["message"], "expected": r["expected"], "rules": rules, "model": got,
                    "conf": round(confidence(probs, "product"), 3), "seconds": round(secs, 2), "demo": demo,
                    "rules_ok": is_correct(rules, r["expected"]), "model_ok": is_correct(got, r["expected"]),
                    "demo_ok": is_correct(demo, r["expected"])})
demo_phrases = {}
for m in ["type HELLO", "yo put a smiley up", "you look like you need a nap"]:
    got, probs, secs = model.translate(m)
    demo_phrases[m] = [got, round(confidence(probs, "product"), 3), round(secs, 2), baseline.translate(m)]
with open(os.path.join(HERE, f"out_{name}.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
summary = {"model": name, "ready_s": round(ready, 1), "avg_s": round(sum(times) / len(times), 2),
           "max_s": round(max(times), 2), "peak_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
           "by_set": {s: {k: sum(o[k + "_ok"] for o in out if o["set"] == s) for k in ("rules", "model", "demo")}
                      | {"rows": sum(o["set"] == s for o in out)} for s in SETS},
           "demo_phrases": demo_phrases}
print(json.dumps(summary))
json.dump(summary, open(os.path.join(HERE, f"summary_{name}.json"), "w"))
