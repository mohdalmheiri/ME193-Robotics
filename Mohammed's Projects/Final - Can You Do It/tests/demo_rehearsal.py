"""Demo rehearsal: send the professor's likely commands to the pet over MQTT.

Prints every reply and how long it took, so the demo can be practised and slow or
wrong answers found before the day. It only reports: it never changes the pet, and
nothing here "passes" or "fails". The "look for" column is what a good answer
would be, for a person to compare by eye.

Run from the project folder, with the pet running (board or laptop) and its
language model loaded (status "idle", not "waking_up"):
    python tests/demo_rehearsal.py              # everything (about 5 minutes)
    python tests/demo_rehearsal.py --core       # only the professor's script
    python tests/demo_rehearsal.py --csv out.csv

With WHEELS = True the wheels really move: keep them off the ground.
"""

import argparse
import csv
import json
import queue
import random
import sys
import time

import paho.mqtt.client as mqtt

BROKER = "test.mosquitto.org"
PORT = 8080
CMD_TOPIC = "ME193/q/mohammed/cmd"
REPLY_TOPIC = "ME193/q/mohammed"
STATUS_TOPIC = "ME193/q/mohammed/status"
REPLY_TIMEOUT = 45      # seconds: model time + scrolling text + a 6 s turn that gives up
PAUSE = 1.0             # seconds between commands, so the matrix can be watched

STATUS = "/status"      # not a command: read the retained status topic instead

# (message, what a good answer looks like). The professor's script first.
CORE = [
    ("do a backflip", "refused: it can't do that"),
    ("drive forward", "drives forward 20 cm"),
    ("turn left", "turns left 90°"),
    ("spin", "turns all the way around, then dizzy face"),
    ("face: happy", "happy face"),
    ("face: sad", "sad face"),
    ("text: Hello ME193", "scrolls the words"),
    (STATUS, "JSON status, state idle"),
]

MESSY = [
    ("can you do a backflip please?", "refused"),
    ("Do A Backflip!!", "refused"),
    ("go forward a little", "drives forward"),
    ("drive forwrd 2 feet", "drives forward 2 ft (typo)"),
    ("go back 10 inches", "drives backward 10 in"),
    ("please turn to the right 45 degrees", "turns right 45°"),
    ("turn around", "turns 180°"),
    ("spin around!!", "spin"),
    ("make a sad face", "face: sad"),
    ("look surprised", "a surprised face, or the closest face"),
    ("show the word hi", "text: hi"),
    ("put a smiley up", "face: happy"),
    ("how are you feeling?", "report_mood"),
    ("which way are you facing?", "report_imu"),
    ("do a little dance", "refused or 'closest thing... Want me to?'"),
    ("fly to the ceiling", "refused"),
    ("jump", "refused"),
    ("creep backward 5 inches", "drives backward 5 in, or asks 'Want me to?'"),
    ("yes", "answers the question above, if there was one"),
    ("clear", "screen off"),
]

# Sent without waiting for the first reply: does "stop" interrupt a drive?
STOP_DURING_DRIVE = ("drive forward 3 feet", "stop", 1.5)


def connect(replies, statuses):
    def on_message(client, userdata, msg):
        text = msg.payload.decode("utf-8", errors="replace")
        (statuses if msg.topic == STATUS_TOPIC else replies).put((time.monotonic(), text))

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=f"pet-rehearsal-{random.randrange(16 ** 6):06x}",
                         transport="websockets")
    client.ws_set_options(path="/mqtt")
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=30)
    client.loop_start()
    # Subscribe BEFORE sending, or a fast reply could arrive before we listen.
    result, mid = client.subscribe([(REPLY_TOPIC, 0), (STATUS_TOPIC, 0)])
    if result != mqtt.MQTT_ERR_SUCCESS:
        sys.exit("Could not subscribe.")
    time.sleep(2)            # the subscription is confirmed and the retained status arrives
    return client


def latest(q, wait=0.0):
    """The newest message in q (waiting up to `wait` s for one), or None."""
    item = None
    deadline = time.monotonic() + wait
    while True:
        try:
            item = q.get(timeout=max(0.0, deadline - time.monotonic()) if item is None else 0)
        except queue.Empty:
            return item


def drain(q):
    while latest(q) is not None:
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--core", action="store_true", help="only the professor's script")
    parser.add_argument("--csv", help="also save the results to this CSV file")
    args = parser.parse_args()

    replies, statuses = queue.Queue(), queue.Queue()
    client = connect(replies, statuses)

    first = latest(statuses, wait=3)
    if first is None:
        sys.exit("No status on the broker: is the pet running?")
    state = json.loads(first[1]).get("state")
    print(f"pet state: {state}")
    if state == "offline":
        sys.exit("The pet is offline.")
    if state == "waking_up":
        print("WARNING: the model is still loading; answers now aren't what the demo will give.")

    rows = []

    def show(message, reply, seconds, look_for):
        took = f"{seconds:5.1f} s" if seconds is not None else "  --   "
        print(f"{took}  {message!r}\n         -> {reply}\n         (look for: {look_for})")
        rows.append({"message": message, "reply": reply,
                     "seconds": "" if seconds is None else round(seconds, 1),
                     "look_for": look_for})

    def send(message, look_for):
        if message == STATUS:
            drain(statuses)
            got = latest(statuses, wait=7)     # the pet republishes it every 5 s
            show(message, got[1] if got else "(no status)", None, look_for)
            return
        drain(replies)
        sent = time.monotonic()
        client.publish(CMD_TOPIC, message)
        try:
            at, text = replies.get(timeout=REPLY_TIMEOUT)
            show(message, text, at - sent, look_for)
        except queue.Empty:
            show(message, f"(no reply in {REPLY_TIMEOUT} s)", None, look_for)

    steps = CORE + ([] if args.core else MESSY)
    for message, look_for in steps:
        send(message, look_for)
        time.sleep(PAUSE)

    # "stop" while driving: both replies, timed from the drive command.
    drive, stop, after = STOP_DURING_DRIVE
    drain(replies)
    sent = time.monotonic()
    client.publish(CMD_TOPIC, drive)
    time.sleep(after)
    client.publish(CMD_TOPIC, stop)
    print(f"\n'{drive}', then '{stop}' {after:g} s later (times from the drive command):")
    for _ in range(2):
        try:
            at, text = replies.get(timeout=REPLY_TIMEOUT)
            show(f"{drive} + {stop}", text, at - sent, "the drive stops early; stop is acknowledged")
        except queue.Empty:
            show(f"{drive} + {stop}", f"(no reply in {REPLY_TIMEOUT} s)", None, "")

    client.loop_stop()
    client.disconnect()

    timed = [r["seconds"] for r in rows if r["seconds"] != ""]
    if timed:
        print(f"\n{len(rows)} replies; time per reply: average {sum(timed) / len(timed):.1f} s, "
              f"longest {max(timed):.1f} s")
    if args.csv:
        with open(args.csv, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["message", "reply", "seconds", "look_for"])
            writer.writeheader()
            writer.writerows(rows)
        print(f"saved to {args.csv}")


if __name__ == "__main__":
    main()
