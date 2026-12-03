"""Compare the board's answers (board_app/python/bench.py) with the laptop's run 5.

On the laptop, after copying the board's answers file over USB:
    adb pull /home/arduino/ArduinoApps/desk-pet/bench_answers_2t.csv /tmp/
    python tests/compare_board.py /tmp/bench_answers_2t.csv

The laptop's answers come from docs/model_predictions.csv (run 5, model "qwen",
test set "main_v2"): the same model, prompt and grammar, so the answers should
match. A few close calls can differ, because the arithmetic on the board's ARM
cores isn't bit-for-bit the same as on the laptop.
"""

import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LAPTOP = os.path.join(HERE, "..", "docs", "model_predictions.csv")


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python tests/compare_board.py <bench_answers_Nt.csv from the board>")
    board = {r["message"]: r for r in csv.DictReader(open(sys.argv[1], newline=""))}
    laptop = {r["message"]: r for r in csv.DictReader(open(LAPTOP, newline=""))
              if r["model"] == "qwen" and r["test_set"] == "main_v2"}
    same = [m for m in board if m in laptop and board[m]["got"] == laptop[m]["got"]]
    print(f"Same answer on {len(same)} of {len(board)} rows.")
    print(f"Right: board {sum(r['correct'] == 'True' for r in board.values())}, "
          f"laptop {sum(r['correct'] == 'True' for r in laptop.values())} (of {len(laptop)}).")
    for m, b in board.items():
        if m in laptop and b["got"] != laptop[m]["got"]:
            print(f"  {m!r}\n      board  {b['got']!r} (confidence {b['conf_product']})"
                  f"\n      laptop {laptop[m]['got']!r} (confidence {laptop[m]['conf_product']})")
    missing = [m for m in board if m not in laptop]
    if missing:
        print("Rows not in the laptop's run 5:", missing)


if __name__ == "__main__":
    main()
