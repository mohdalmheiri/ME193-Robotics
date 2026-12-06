"""Compare the translators (keyword rules, Qwen, Gemma) on the test sets.

Test sets, always reported separately (see TEST_SETS below):
  main  tests/commands.csv       30 rows; most contain the obvious keyword
  hard  tests/commands_hard.csv  15 rows; clear meaning, obvious keywords missing

Run from the project folder:
    python tests/evaluate.py                                  # all three, both sets, 3 timing runs
    python tests/evaluate.py --models qwen --threads 2        # one model, 2 CPU threads
    python tests/evaluate.py --sets hard --quant Q4_0 --runs 1

For each translator and test set it measures:
  - accuracy: % of rows where the command matches the expected one
  - refusal accuracy: % of the out-of-domain rows answered "unknown"
  - average response time (s), over all rows in a run
  - peak memory (MB) of the whole Python process (one per translator)
  - for the models: load time, first-call time, and three confidence methods
    (product / min / mean of the raw token probabilities, and "decision":
    grammar-renormalized skill and face choices; see llm.confidence)

Results go to docs/:
  model_comparison.csv      one row per translator per test set per run (for charts)
  model_predictions.csv     every answer from run 1, with its confidence
  confidence_thresholds.csv per method: what each single threshold would do
  confidence_methods.csv    per method: how well confidence separates right from
                            wrong answers, and what the low/high thresholds would do

LAPTOP TIMINGS ARE NOT BOARD TIMINGS. The board's 4 slow Cortex-A53 cores
will be several times slower; re-run this on the UNO Q for real numbers.
"""

import argparse
import csv
import json
import os
import platform
import re
import resource
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJECT, "src"))    # so we can import the pet's code

import settings                                      # noqa: E402
from llm import CONFIDENCE_METHODS, confidence       # noqa: E402
from skills import STEP_SEPARATOR, UNKNOWN, canonical_step   # noqa: E402

TEST_SETS = {
    "main": os.path.join(HERE, "commands.csv"),
    "hard": os.path.join(HERE, "commands_hard.csv"),
    # Development set: prompt changes are judged on this set ONLY, so the main
    # and hard sets stay a fair test. Not run unless asked for (--sets dev).
    "dev": os.path.join(HERE, "commands_dev.csv"),
    # The IMU skills (added 2026-11-26), kept apart from the earlier sets
    "imu": os.path.join(HERE, "commands_imu.csv"),
    "imu_dev": os.path.join(HERE, "commands_imu_dev.csv"),     # judging prompt changes only
    # The wheels (2026-12-02, a spec change): v2 copies of main/hard with expected
    # answers updated only where driving makes a row in-domain, plus drive sets
    "main_v2": os.path.join(HERE, "commands_v2.csv"),
    "hard_v2": os.path.join(HERE, "commands_hard_v2.csv"),
    "drive": os.path.join(HERE, "commands_drive.csv"),
    "drive_dev": os.path.join(HERE, "commands_drive_dev.csv"),  # judging prompt changes only
    # Professor-style commands written by Mohammed without looking at the rules
    # (2026-12-03): prof_dev for fixing, prof_holdout run ONCE at the very end
    "prof_dev": os.path.join(HERE, "commands_prof_dev.csv"),
    "prof_holdout": os.path.join(HERE, "commands_prof_holdout.csv"),
    # Chat replies for social messages (2026-12-06), written fresh for this feature
    "chat_dev": os.path.join(HERE, "commands_chat_dev.csv"),
}
DEFAULT_SETS = ["main_v2", "hard_v2", "imu", "drive"]          # run 5 onwards (runs 1-4: main, hard[, imu])
DOCS = os.path.join(PROJECT, "docs")
WARMUP_MESSAGE = "say hello to the class"            # not in either test set
THRESHOLDS = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


def load_rows(test_set):
    with open(TEST_SETS[test_set], newline="") as f:
        return list(csv.DictReader(f))               # [{"message", "expected", "category"}, ...]


def normalize(command):
    """Make two commands comparable: lowercase, single spaces, no end punctuation.

    "text: Hi!" and "TEXT:  hi" both become [("text", "hi")]. Case doesn't matter
    because the matrix font only has capitals anyway.
    """
    steps = []
    for step in command.split(";"):
        step = canonical_step(step)        # "turn: left" -> "turn: left 90", "2.0 ft" -> "2 ft"
        name, _, arg = step.partition(":")
        arg = " ".join(arg.split()).lower().strip(" .!?'\"")
        steps.append((name.strip().lower(), arg))
    return steps


def is_correct(got, expected):
    """True if `got` matches `expected`. Two extras, for rows with more than one
    right answer (prof_dev "wiggle"):
      "a | b"      either a or b is right
      "left <=45"  any number up to 45 is right (a number must be written)"""
    for option in expected.split("|"):
        want, have = normalize(option), normalize(got)
        if len(want) == len(have) and all(_step_matches(h, w) for h, w in zip(have, want)):
            return True
    return False


def _step_matches(have, want):
    """One normalized step: (name, arg) against (name, arg that may contain "<=N")."""
    if have[0] != want[0]:
        return False
    limit = re.fullmatch(r"(.*?)\s*<=\s*([\d.]+)", want[1])
    if not limit:
        return have[1] == want[1]
    words, number = have[1].rpartition(" ")[0], have[1].rpartition(" ")[2]
    try:
        return words == limit.group(1).strip() and float(number) <= float(limit.group(2))
    except ValueError:
        return False


def peak_memory_mb():
    """Most memory this process has ever used (resident set), in MB."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes, Linux reports kilobytes
    return peak / 1e6 if sys.platform == "darwin" else peak / 1e3


# ---------------------------------------------------------------------------
# Worker: runs ONE translator in its own process (so its memory is its own)
# ---------------------------------------------------------------------------
def worker(name, quant, threads, runs, test_sets, server=False):
    import baseline
    if name == "rules":
        translate = lambda m: (baseline.translate(m), None)   # rules have no token probabilities
        load_s = first_call_s = 0.0
    else:
        from llm import ServerTranslator, Translator
        rules_first = name.startswith("rules+")              # e.g. "rules+qwen"
        backend = ServerTranslator if server else Translator  # --server: llama-server instead
        model = backend(name.removeprefix("rules+"), quant=quant, n_threads=threads)
        load_s = model.load_seconds
        first_call_s = model.translate(WARMUP_MESSAGE)[2]
        model_only = lambda m: model.translate(m)[:2]         # (command, token probabilities)
        if rules_first:
            def translate(m):
                # The same order as the pet (pet.understand): stop and "can't do" first
                if baseline.is_stop(m):
                    return "stop", {"raw": [1.0], "decision": [1.0]}
                if baseline.is_cant_do(m):
                    return UNKNOWN, {"raw": [1.0], "decision": [1.0]}
                rule = baseline.translate(m)
                if rule != UNKNOWN:
                    # A rule matched: the pet acts on it, so count it as certain
                    return rule, {"raw": [1.0], "decision": [1.0]}
                return model_only(m)
        else:
            translate = model_only

    results = {"sets": {}}
    for test_set in test_sets:
        rows = load_rows(test_set)
        mine = {"runs": [], "predictions": []}
        for run in range(1, runs + 1):
            times, answers = [], []
            for row in rows:
                start = time.perf_counter()
                got, probs = translate(row["message"])
                times.append(time.perf_counter() - start)
                answers.append((got, probs))
            if run == 1:
                for row, (got, probs) in zip(rows, answers):
                    mine["predictions"].append({**row, "got": got, "probs": probs,
                                                "correct": is_correct(got, row["expected"])})
            mine["runs"].append({"run": run, "times": times, "answers": [a[0] for a in answers]})
        results["sets"][test_set] = mine
    if name != "rules" and hasattr(model, "close"):
        model.close()                                # stop llama-server, if one was started
    results.update(load_s=load_s, first_call_s=first_call_s, peak_mb=peak_memory_mb())
    print(json.dumps(results))                   # the parent reads this last line


def run_worker(name, args):
    """Start a fresh Python process for one translator and read its results."""
    cmd = [sys.executable, os.path.abspath(__file__), "--worker", name,
           "--quant", args.quant, "--threads", str(args.threads), "--runs", str(args.runs),
           "--sets", *args.sets] + (["--server"] if args.server else [])
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit(f"{name} failed:\n{out.stderr[-2000:]}")
    return json.loads(out.stdout.strip().splitlines()[-1])


# ---------------------------------------------------------------------------
# Scoring and saving
# ---------------------------------------------------------------------------
def score(rows, answers):
    """(accuracy %, refusal accuracy % on the out-of-domain rows)."""
    correct = [is_correct(a, r["expected"]) for a, r in zip(answers, rows)]
    ood = [a.strip().lower() == UNKNOWN for a, r in zip(answers, rows) if r["expected"] == UNKNOWN]
    return 100 * sum(correct) / len(rows), 100 * sum(ood) / max(len(ood), 1)


def is_unknown(answer):
    return answer.strip().lower() == UNKNOWN


def threshold_rows(name, test_set, predictions, method):
    """What a single threshold would do, for one confidence method.

    Answers of "unknown" are always a refusal, so a threshold only matters
    for real commands: confidence >= threshold -> act, below -> held back
    (asked or refused).
    """
    out = []
    n = len(predictions)
    for t in THRESHOLDS:
        acted_right = acted_wrong = held_right = held_wrong = 0
        for p in predictions:
            if is_unknown(p["got"]):
                continue
            if confidence(p["probs"], method) >= t:
                acted_right += p["correct"]
                acted_wrong += not p["correct"]
            else:
                held_right += p["correct"]           # would have been right: an unneeded hold-back
                held_wrong += not p["correct"]       # a mistake caught
        out.append({"model": name, "test_set": test_set, "method": method, "threshold": t,
                    "acted_correct_pct": round(100 * acted_right / n, 1),
                    "acted_wrong_pct": round(100 * acted_wrong / n, 1),
                    "held_back_but_was_right_pct": round(100 * held_right / n, 1),
                    "held_back_and_caught_mistake_pct": round(100 * held_wrong / n, 1)})
    return out


def separation(right, wrong):
    """How well a confidence number separates right answers from wrong ones.

    The chance that a randomly picked right answer has HIGHER confidence than
    a randomly picked wrong one (ties count half). 1.0 = perfect separation,
    0.5 = no better than a coin flip. (Called "AUC" in statistics.)
    """
    if not right or not wrong:
        return None
    wins = sum((r > w) + 0.5 * (r == w) for r in right for w in wrong)
    return wins / (len(right) * len(wrong))


def method_rows(name, test_set, predictions, low, high):
    """Compare product / min / mean for one model and test set."""
    out = []
    commands = [p for p in predictions if not is_unknown(p["got"])]   # thresholds only see these
    n = len(predictions)
    for method in CONFIDENCE_METHODS:
        conf = lambda p: confidence(p["probs"], method)
        right = [conf(p) for p in commands if p["correct"]]
        wrong = [conf(p) for p in commands if not p["correct"]]
        right_1 = [conf(p) for p in commands if p["correct"] and STEP_SEPARATOR not in p["got"]]
        right_2 = [conf(p) for p in commands if p["correct"] and STEP_SEPARATOR in p["got"]]
        # The pet's two thresholds: < low -> refuse, low..high -> ask, >= high -> act.
        # A refusal is only a loss if the model's answer was a right command;
        # refusing a wrong answer (or a right "unknown") is a win.
        acted_right = acted_wrong = asked = refused_lost = refused_saved = 0
        for p in predictions:
            if is_unknown(p["got"]) or conf(p) < low:
                if p["correct"] and not is_unknown(p["got"]):
                    refused_lost += 1                # threw away a right command
                else:
                    refused_saved += 1               # a right "unknown", or a wrong answer stopped
            elif conf(p) < high:
                asked += 1
            else:
                acted_right += p["correct"]
                acted_wrong += not p["correct"]
        avg = lambda xs: round(sum(xs) / len(xs), 3) if xs else ""
        sep = separation(right, wrong)
        out.append({"model": name, "test_set": test_set, "method": method,
                    "separation_auc": "" if sep is None else round(sep, 3),
                    "mean_conf_right_1step": avg(right_1), "mean_conf_right_2step": avg(right_2),
                    "mean_conf_wrong": avg(wrong),
                    "low": low, "high": high,
                    "acted_right_pct": round(100 * acted_right / n, 1),
                    "acted_wrong_pct": round(100 * acted_wrong / n, 1),
                    "asked_pct": round(100 * asked / n, 1),
                    "refused_right_answer_pct": round(100 * refused_lost / n, 1),
                    "refused_other_pct": round(100 * refused_saved / n, 1)})
    return out


def write_csv(path, rows):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description="Compare the translators on the test sets.")
    parser.add_argument("--models", nargs="+", default=["rules", "qwen", "gemma", "rules+qwen"],
                        choices=["rules", *settings.MODELS, *[f"rules+{m}" for m in settings.MODELS]],
                        help="rules+qwen = keyword rules first, Qwen when no rule matches")
    parser.add_argument("--sets", nargs="+", default=DEFAULT_SETS, choices=list(TEST_SETS))
    parser.add_argument("--quant", default=settings.QUANT, choices=["Q4_K_M", "Q4_0"])
    parser.add_argument("--threads", type=int, default=settings.N_THREADS)
    parser.add_argument("--runs", type=int, default=3, help="timing runs over each set")
    parser.add_argument("--low", type=float, default=settings.LOW_THRESHOLD)
    parser.add_argument("--high", type=float, default=settings.HIGH_THRESHOLD)
    parser.add_argument("--out", default=DOCS, help="folder for the results files (default: docs/)")
    parser.add_argument("--server", action="store_true",
                        help="run the models through llama-server (the board fallback) "
                             "instead of llama-cpp-python. Peak memory then misses the server process.")
    parser.add_argument("--worker", help=argparse.SUPPRESS)   # internal: run one translator
    args = parser.parse_args()

    if args.worker:
        worker(args.worker, args.quant, args.threads, args.runs, args.sets, args.server)
        return

    machine = f"{platform.machine()} {platform.system()}"
    comparison, predictions, thresholds, methods = [], [], [], []
    for name in args.models:
        print(f"Running {name} ...", flush=True)
        res = run_worker(name, args)
        is_llm = name != "rules"
        for test_set in args.sets:
            rows = load_rows(test_set)
            mine = res["sets"][test_set]
            for r in mine["runs"]:
                acc, refusal = score(rows, r["answers"])
                comparison.append({
                    "model": name,
                    "test_set": test_set,
                    "quant": args.quant if is_llm else "",
                    "threads": args.threads if is_llm else "",
                    "run": r["run"],
                    "rows": len(rows),
                    "accuracy_pct": round(acc, 1),
                    "refusal_accuracy_pct": round(refusal, 1),
                    "avg_response_s": round(sum(r["times"]) / len(r["times"]), 4),
                    "peak_memory_mb": round(res["peak_mb"]),
                    "load_s": round(res["load_s"], 2),
                    "first_call_s": round(res["first_call_s"], 2),
                    "machine": machine,
                })
            # Temperature 0 should give the same answers every run; say so if not
            if any(r["answers"] != mine["runs"][0]["answers"] for r in mine["runs"]):
                print(f"  NOTE: {name}'s answers on the {test_set} set changed between runs")
            for p in mine["predictions"]:
                row = {"model": name, "test_set": test_set, "category": p["category"],
                       "message": p["message"], "expected": p["expected"],
                       "got": p["got"], "correct": p["correct"],
                       "n_tokens": len(p["probs"]["raw"]) if p["probs"] else ""}
                for method in CONFIDENCE_METHODS:
                    row[f"conf_{method}"] = round(confidence(p["probs"], method), 3) if p["probs"] else ""
                predictions.append(row)
            if is_llm:
                for method in CONFIDENCE_METHODS:
                    thresholds += threshold_rows(name, test_set, mine["predictions"], method)
                methods += method_rows(name, test_set, mine["predictions"], args.low, args.high)

    os.makedirs(args.out, exist_ok=True)
    write_csv(os.path.join(args.out, "model_comparison.csv"), comparison)
    write_csv(os.path.join(args.out, "model_predictions.csv"), predictions)
    if thresholds:
        write_csv(os.path.join(args.out, "confidence_thresholds.csv"), thresholds)
        write_csv(os.path.join(args.out, "confidence_methods.csv"), methods)

    # --- Summary tables, one per test set (averaged over runs) ---
    print(f"\n{args.runs} run(s), machine: {machine}")
    print("LAPTOP TIMINGS ARE NOT BOARD TIMINGS: re-measure speed on the UNO Q.")
    for test_set in args.sets:
        print(f"\n{test_set} set ({len(load_rows(test_set))} rows)")
        header = (f"{'model':<11} {'accuracy':>9} {'refusal':>8} {'avg time':>9} "
                  f"{'first':>7} {'load':>6} {'peak mem':>9}")
        print(header)
        print("-" * len(header))
        for name in args.models:
            mine = [c for c in comparison if c["model"] == name and c["test_set"] == test_set]
            avg_time = sum(c["avg_response_s"] for c in mine) / len(mine)
            c = mine[0]
            print(f"{name:<11} {c['accuracy_pct']:>8.1f}% {c['refusal_accuracy_pct']:>7.1f}% "
                  f"{avg_time:>8.3f}s {c['first_call_s']:>6.2f}s {c['load_s']:>5.2f}s "
                  f"{c['peak_memory_mb']:>6} MB")

    # --- Every wrong answer ---
    print("\nWrong answers (run 1):")
    for test_set in args.sets:
        for name in args.models:
            wrong = [p for p in predictions
                     if p["model"] == name and p["test_set"] == test_set and not p["correct"]]
            print(f"\n  {name}, {test_set} set: {len(wrong)} wrong")
            for p in wrong:
                conf = (f"  (product {p['conf_product']}, min {p['conf_min']}, mean {p['conf_mean']})"
                        if p["conf_product"] != "" else "")
                print(f"    [{p['category']}] {p['message']!r}\n"
                      f"        expected {p['expected']!r}, got {p['got']!r}{conf}")

    if methods:
        print(f"\nConfidence methods (separation: 1.0 = right answers always more confident than wrong, 0.5 = coin flip)")
        print(f"Outcomes use low={args.low}, high={args.high}, as % of all rows: "
              "acted right / acted WRONG / asked / refused a right answer / refused (right unknown or wrong answer)")
        for m in methods:
            print(f"  {m['model']:<11} {m['test_set']:<5} {m['method']:<8} separation {str(m['separation_auc']):>5}  "
                  f"conf right 1-step {str(m['mean_conf_right_1step']):>5}, 2-step {str(m['mean_conf_right_2step']):>5}, "
                  f"wrong {str(m['mean_conf_wrong']):>5} | {m['acted_right_pct']:5.1f} / {m['acted_wrong_pct']:5.1f} / "
                  f"{m['asked_pct']:5.1f} / {m['refused_right_answer_pct']:5.1f} / {m['refused_other_pct']:5.1f}")
    print(f"\nSaved the results files in {os.path.relpath(args.out)}/")


if __name__ == "__main__":
    main()
