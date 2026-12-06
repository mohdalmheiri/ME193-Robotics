"""What the pet would DO with each row in demo mode (rules first, then the model's confidence):
acts (rule, or model >= 0.5 and not unknown) / asks (0.2-0.5) / refuses (unknown or < 0.2).
A wrong action = it acts and the answer is wrong. A refusal is right when "unknown" was expected.
    python actions.py out_A.csv [out_B.csv ...]   (eval_gguf.py / bench outputs)"""
import csv, os, sys
PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(PROJECT, "tests"))
from evaluate import is_correct
sys.path.insert(0, os.path.join(PROJECT, "src"))
import baseline

def outcome(r):
    # The pet's real order (pet.understand): stop words, then the can't-do list, then the
    # keyword rules, then the model with its confidence
    if baseline.is_stop(r["message"]):
        return "acts", "stop", "rule"
    if baseline.is_cant_do(r["message"]):
        return "refuses", "unknown", "rule"
    if r["rules"] != "unknown":
        return "acts", r["rules"], "rule"
    conf, got = float(r["conf"]), r["model"]
    if got.lower() == "unknown" or conf < 0.2:
        return "refuses", "unknown", "model"
    if conf < 0.5:
        return "asks", got, "model"
    return "acts", got, "model"

def summary(path):
    rows = list(csv.DictReader(open(path)))
    s = {"right action": 0, "WRONG ACTION (rule)": 0, "WRONG ACTION (model)": 0, "asks": 0,
         "right refusal": 0, "wrong refusal": 0}
    wrong = []
    for r in rows:
        what, answer, source = outcome(r)
        ok = is_correct(answer, r["expected"])
        if what == "acts":
            if ok: s["right action"] += 1
            else: s[f"WRONG ACTION ({source})"] += 1; wrong.append((source, r["message"], answer, r["expected"], r["conf"]))
        elif what == "asks":
            s["asks"] += 1
        else:
            s["right refusal" if r["expected"].strip().lower() == "unknown" else "wrong refusal"] += 1
    return s, wrong, len(rows)

paths = sys.argv[1:]
results = [summary(p) for p in paths]
names = [p.split("/")[-1].replace(".csv", "").replace("out_", "").replace("test_", "") for p in paths]
print(f"{'':24}" + "".join(f"{n:>12}" for n in names))
for k in results[0][0]:
    print(f"{k:24}" + "".join(f"{r[0][k]:>12}" for r in results))
for n, (s, wrong, total) in zip(names, results):
    print(f"\n{n}: wrong actions ({len(wrong)} of {total} rows)")
    for source, m, a, e, c in wrong:
        print(f"   [{source}] {m!r}: did {a!r}, expected {e!r}" + (f" (conf {c})" if source == "model" else ""))

print("\nPET ACCURACY (right action + right refusal), per file:")
for n, (st, w, total) in zip(names, results):
    print(f"   {n:12} {st['right action'] + st['right refusal']} / {total}")
