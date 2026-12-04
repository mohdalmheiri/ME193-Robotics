"""Score a test set against the LIVE pet over MQTT (on the board, in demo mode).

tests/evaluate.py scores the translators on the laptop; this sends each message
to the running pet instead, so it measures what the pet really does: stop
words, the can't-do list, keyword rules, the model AND its confidence check
(a low-confidence guess becomes a refusal), on the board's own CPU.

How a row is scored, from the pet's reply and its status (understood_as):
  expected "unknown"  right if the pet refused (the reply lists what it can do)
  expected a command  right if the pet acted (no refusal, no "Want me to?")
                      and understood_as matches (same rules as evaluate.py)
  "asked"             it asked "...Want me to?": counted as not right

Run from the project folder, with the pet running and its model loaded:
    python tests/mqtt_eval.py tests/commands_prof_dev.csv
    python tests/mqtt_eval.py tests/commands_prof_holdout.csv --csv results.csv
With WHEELS = True the wheels really move: keep them off the ground.
"""

import argparse
import csv
import json
import os
import queue
import random
import sys
import time

import paho.mqtt.client as mqtt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evaluate import is_correct          # noqa: E402  (same matching as the laptop runs)

BROKER, PORT = "test.mosquitto.org", 8080
CMD_TOPIC = "ME193/q/mohammed/cmd"
REPLY_TOPIC = "ME193/q/mohammed"
STATUS_TOPIC = "ME193/q/mohammed/status"
REPLY_TIMEOUT = 45
REFUSAL_MARK = "I can show text"          # every refusal ends with skills.CAN_DO
QUESTION_MARK = "Want me to?"


def verdict(expected, reply, understood):
    refused = REFUSAL_MARK in reply and not reply.startswith("Here's what I can do")
    if QUESTION_MARK in reply:
        return "asked"
    if expected.strip().lower() == "unknown":
        return "right" if refused else "wrong"
    if refused:
        return "wrong"
    return "right" if understood and is_correct(understood, expected) else "wrong"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("test_set", help="a CSV with message,expected,category")
    parser.add_argument("--csv", help="also save the results here")
    args = parser.parse_args()
    with open(args.test_set, newline="") as f:
        rows = list(csv.DictReader(f))

    replies, statuses = queue.Queue(), queue.Queue()

    def on_message(client, userdata, msg):
        text = msg.payload.decode("utf-8", errors="replace")
        (statuses if msg.topic == STATUS_TOPIC else replies).put((time.monotonic(), text))

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=f"pet-eval-{random.randrange(16 ** 6):06x}", transport="websockets")
    client.ws_set_options(path="/mqtt")
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=30)
    client.loop_start()
    client.subscribe([(REPLY_TOPIC, 0), (STATUS_TOPIC, 0)])
    time.sleep(2)
    try:
        state = json.loads(statuses.get(timeout=5)[1]).get("state")
    except queue.Empty:
        sys.exit("No status: is the pet running?")
    if state != "idle":
        sys.exit(f"The pet is {state!r}, not idle (model still loading, or offline).")

    results = []
    for row in rows:
        while not replies.empty():
            replies.get()
        sent = time.monotonic()
        client.publish(CMD_TOPIC, row["message"])
        try:
            at, reply = replies.get(timeout=REPLY_TIMEOUT)
        except queue.Empty:
            at, reply = None, f"(no reply in {REPLY_TIMEOUT} s)"
        # The pet publishes its status right after the reply. Skip the earlier
        # "thinking" status (published before the model answers, so its
        # understood_as is still empty): only a status back at idle counts.
        understood = None
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            try:
                status = json.loads(statuses.get(timeout=0.5)[1])
                if (status.get("last_command") == row["message"]
                        and status.get("state") not in ("thinking", "busy")):
                    understood = status.get("understood_as")
                    break
            except queue.Empty:
                pass
        v = verdict(row["expected"], reply, understood)
        seconds = round(at - sent, 1) if at else ""
        results.append({**row, "understood_as": understood, "reply": reply, "verdict": v, "seconds": seconds})
        print(f"{v.upper():5} {seconds:>5} s  {row['message']!r}\n"
              f"       expected {row['expected']!r}, understood {understood!r}\n       -> {reply}")
        time.sleep(1.0)

    client.loop_stop()
    client.disconnect()
    right = sum(r["verdict"] == "right" for r in results)
    asked = sum(r["verdict"] == "asked" for r in results)
    print(f"\n{right} / {len(results)} right ({asked} asked 'Want me to?'), "
          f"average {sum(r['seconds'] or 0 for r in results) / len(results):.1f} s a reply (board, via the broker)")
    if args.csv:
        with open(args.csv, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(results[0]))
            writer.writeheader()
            writer.writerows(results)
        print(f"saved to {args.csv}")


if __name__ == "__main__":
    main()
