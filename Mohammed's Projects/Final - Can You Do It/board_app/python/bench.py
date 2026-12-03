"""Speed / memory / accuracy of the language model on the board, for 1, 2, 4 threads.

Run inside the app's container while the pet app is running (docs/board_day.md):
    docker exec desk-pet-main-1 /app/.cache/.venv/bin/python /app/python/bench.py
    docker exec desk-pet-main-1 /app/.cache/.venv/bin/python /app/python/bench.py --server --quant Q4_0

Each thread count runs in its own process, so its peak memory is its own.
commands_v2.csv is a symlink to tests/commands_v2.csv (the main test set, v2).
Every answer is also saved to /app/bench_answers_<threads>t.csv, to compare with
the laptop's run 5 (tests/compare_board.py).
"""

import argparse
import csv
import json
import os
import resource
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import settings                                   # noqa: E402

settings.MODELS_DIR = "/app/.models"              # same places as main.py
settings.LLAMA_SERVER = "/app/.bin/llama-server"


def normalize(command):
    """The same comparison as tests/evaluate.py: lowercase, single spaces, no end punctuation."""
    steps = []
    for step in command.split(";"):
        name, _, arg = step.partition(":")
        steps.append((name.strip().lower(), " ".join(arg.split()).lower().strip(" .!?'\"")))
    return steps


def one(threads, quant, server):
    """Run the main test set once with this many threads; print one JSON line."""
    from llm import ServerTranslator, Translator, confidence
    rows = list(csv.DictReader(open(os.path.join(HERE, "commands_v2.csv"), newline="")))
    start = time.perf_counter()
    model = (ServerTranslator if server else Translator)("qwen", quant=quant, n_threads=threads)
    ready_s = time.perf_counter() - start        # the whole startup, incl. reading the fixed prompt
    # (model.load_seconds only times loading the file, not reading the prompt: on the
    #  board that was 1.9 s of a ~65 s startup, so ready_s is the number that matters)
    first = model.translate("say hello to the class")[2]      # the first call, timed apart
    times, right, answers = [], 0, []
    for r in rows:
        got, probs, seconds = model.translate(r["message"])
        times.append(seconds)
        ok = normalize(got) == normalize(r["expected"])
        right += ok
        answers.append({"message": r["message"], "expected": r["expected"], "got": got,
                        "correct": ok, "conf_product": round(confidence(probs, "product"), 3),
                        "seconds": round(seconds, 3)})
    # Save every answer (outside python/, so a redeploy doesn't touch it)
    out = f"/app/bench_answers_{threads}t{'_server' if server else ''}.csv"
    try:
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(answers[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(answers)
    except OSError:
        out = "(not saved: /app isn't writable here)"
    if hasattr(model, "close"):
        model.close()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1000      # Linux: kB -> MB
    print(json.dumps({"threads": threads, "quant": quant, "server": server,
                      "ready_s": round(ready_s, 1), "file_load_s": round(model.load_seconds, 1),
                      "first_call_s": round(first, 2),
                      "avg_s": round(sum(times) / len(times), 2), "max_s": round(max(times), 2),
                      "right": right, "rows": len(rows),
                      "peak_mb_python": round(peak), "answers_saved_to": out}))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--threads", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--quant", default=settings.QUANT, choices=["Q4_K_M", "Q4_0"])
    parser.add_argument("--server", action="store_true", help="use llama-server (the fallback)")
    parser.add_argument("--one", type=int, help=argparse.SUPPRESS)         # internal
    args = parser.parse_args()
    if args.one:
        one(args.one, args.quant, args.server)
        return
    print("Laptop numbers are not board numbers; these ARE board numbers.")
    print("With --server, peak memory is the Python side only: check `top` for llama-server.")
    for t in args.threads:
        cmd = [sys.executable, __file__, "--one", str(t), "--quant", args.quant] + (["--server"] if args.server else [])
        start = time.perf_counter()
        out = subprocess.run(cmd, capture_output=True, text=True)
        line = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else out.stderr[-500:]
        print(f"{t} thread(s), {time.perf_counter() - start:.0f} s in total: {line}")


if __name__ == "__main__":
    main()
