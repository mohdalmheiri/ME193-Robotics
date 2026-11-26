"""The desk pet (simulated on the laptop for now).

Listens for messages over MQTT, runs whitelisted skills on the LED matrix
(the fake one in the terminal for now), replies when done, and publishes its
status every 5 seconds.

Run from the project folder:
    python src/pet.py                  # Stage 1: typed commands only ("text: Hi")
    python src/pet.py --no-llm         # the same, said explicitly (demo backup)
    python src/pet.py --llm qwen       # plain English through Qwen2.5-0.5B
    python src/pet.py --llm gemma --threads 2 --quant Q4_0 --low 0.2 --high 0.5
    python src/pet.py --llm qwen --rules-first   # keyword rules first, model if none match
    python src/pet.py --rules-first              # keyword rules only, no model

With --llm, each message goes:
    message -> already a valid command? use it as is (no model needed)
            -> otherwise the model translates it ("thinking" in the status)
            -> very unsure? refuse as unknown; unsure? ask "Did you mean ...?"
            -> skills.run_command(): the same whitelist check as Stage 1

Threads (paho's network thread is the reason for the queue):
  - paho's background thread: talks to the broker, reconnects on its own, and
    drops each incoming command into the `commands` queue
  - the status thread: publishes the pet's status every STATUS_SECONDS
  - the main thread: takes commands out of the queue one at a time and plays
    them on the matrix (slow work stays off the network thread)

MQTT setup reused from MT1 - A Little Ping Pong/unoq_scoreboard/python/main.py
(subscribe in on_connect, reconnect_delay_set + connect_async + loop_start,
random client id). New here: websockets transport and a Last Will.
"""

import argparse
import json
import queue
import random
import threading
import time
from dataclasses import dataclass

import paho.mqtt.client as mqtt

import baseline
import settings
from faces import face_frame
from hardware import Matrix
from skills import UNKNOWN, is_command, refusal_actions, run_command

# --- MQTT settings ---
BROKER = "test.mosquitto.org"
PORT = 8080                 # test.mosquitto.org's plain (unencrypted) websockets port
WS_PATH = "/mqtt"           # websocket address path; paho's default, accepted by mosquitto
KEEPALIVE = 15              # seconds between "still here" pings; the broker fires the
                            # Last Will about 1.5 x this long after the pet goes silent
CMD_TOPIC = "ME193/q/mohammed/cmd"        # commands come in here
REPLY_TOPIC = "ME193/q/mohammed"          # replies go out here
STATUS_TOPIC = "ME193/q/mohammed/status"  # status goes out here (retained)
STATUS_SECONDS = 5

START_FACE = "happy"
YES_WORDS = {"yes", "y", "yeah", "yep", "sure", "ok", "okay", "do it"}   # answer "Did you mean...?"
NO_WORDS = {"no", "n", "nope", "nah", "cancel", "never mind", "nevermind", "stop"}

# --- Shared state, read by the status thread and changed by the main thread ---
# The lock makes sure the status thread never reads it halfway through a change.
# state is "idle", "thinking" (model running), "busy" (showing something) or "offline".
# understood_as is the command the model turned the last message into (None in Stage 1 mode).
# waiting_for is the command in an open "Did you mean ...?" question, or None.
state_lock = threading.Lock()
pet_state = {"state": "idle", "face": START_FACE, "last_command": None,
             "understood_as": None, "waiting_for": None}

commands = queue.Queue()    # thread-safe mailbox: paho thread puts, main thread gets


def status_json(state_override=None):
    """The status message, e.g. {"state": "idle", "face": "happy", "last_command": "text: Hi"}."""
    with state_lock:
        status = dict(pet_state)                 # a copy, so we can release the lock
    if state_override:
        status["state"] = state_override
    return json.dumps(status)


def set_state(**changes):
    """Change some fields of pet_state, e.g. set_state(state="busy")."""
    with state_lock:
        pet_state.update(changes)


# ---------------------------------------------------------------------------
# MQTT callbacks (these run on paho's background thread)
# ---------------------------------------------------------------------------
def on_connect(client, userdata, flags, reason_code, properties=None):
    # This also runs after every automatic reconnect, so subscribing here
    # brings the subscription back each time (the MT1 pattern).
    if reason_code.is_failure:
        print(f"MQTT: broker refused the connection ({reason_code}), retrying")
        return
    print(f"MQTT: connected to {BROKER}:{PORT} over websockets, listening on {CMD_TOPIC}")
    client.subscribe(CMD_TOPIC)
    # Replace the retained "offline" (if the last run crashed) right away
    client.publish(STATUS_TOPIC, status_json(), retain=True)


def on_disconnect(client, userdata, flags, reason_code, properties=None):
    if reason_code == 0:          # 0 = we disconnected on purpose (shutting down)
        print("MQTT: disconnected")
        return
    # Anything else is a dropped connection. paho's loop_start() thread
    # reconnects by itself (waiting 1 s, then longer, up to 30 s between
    # tries); nothing to do here but say so.
    print(f"MQTT: connection lost ({reason_code}), paho will keep trying to reconnect")


def on_message(client, userdata, msg):
    if msg.retain:
        # A retained command would be re-run on every reconnect; ignore those.
        print(f"MQTT: ignoring an old retained command: {msg.payload[:50]!r}")
        return
    text = msg.payload.decode("utf-8", errors="replace")   # bad bytes -> '?' instead of a crash
    commands.put(text)                                      # main thread takes it from here


def make_client():
    client_id = f"desk-pet-{random.randrange(16 ** 6):06x}"   # unique on the public broker
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=client_id,
                         transport="websockets")             # MQTT inside a websocket
    client.ws_set_options(path=WS_PATH)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    # Last Will: handed to the broker when we connect. If the pet vanishes
    # without a clean disconnect (crash, Wi-Fi gone, power cut), the broker
    # publishes it for us. Retained, so it replaces the retained status and
    # anyone who subscribes later also sees "offline".
    client.will_set(STATUS_TOPIC, json.dumps({"state": "offline"}), retain=True)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    return client


# ---------------------------------------------------------------------------
# Status thread
# ---------------------------------------------------------------------------
def status_loop(client, stop):
    # stop.wait(5) sleeps 5 s, but returns True early if stop is set (shutdown)
    while not stop.wait(STATUS_SECONDS):
        if client.is_connected():                # skip while reconnecting
            client.publish(STATUS_TOPIC, status_json(), retain=True)


# ---------------------------------------------------------------------------
# Main thread: run commands one at a time
# ---------------------------------------------------------------------------
def play(matrix, action):
    """Show an Action on the matrix, then settle on the pet's face."""
    for bits, seconds in action.frames:
        matrix.draw(bits)
        time.sleep(seconds)
    if action.new_mood is not None:
        set_state(face=action.new_mood)          # e.g. after "face: sleepy"
    with state_lock:
        face = pet_state["face"]
    matrix.draw(face_frame(face))                # back to (or on to) the pet's face


def play_all(matrix, actions):
    """Play several Actions in order (a multi-step command has one per step)."""
    for action in actions:
        play(matrix, action)


# ---------------------------------------------------------------------------
# The language-model step
# ---------------------------------------------------------------------------
def load_translator(args):
    """Load the model named by --llm, or return None for Stage 1 mode.

    If the model can't load (llama-cpp-python missing, model file missing),
    the pet says so loudly and carries on in Stage 1 mode instead of not
    starting: the live demo still works with typed commands.
    """
    if args.llm is None:
        print("Stage 1 mode (no language model): send commands like \"text: Hi\".")
        return None
    try:
        from llm import Translator        # imports llama_cpp, so only when it's needed
        print(f"Loading {args.llm} ({args.quant}, {args.threads} threads) ...")
        translator = Translator(args.llm, quant=args.quant, n_threads=args.threads)
        # Warm-up: the first call reads the whole prompt and is the slowest.
        # Do it now, so the first real message is quick.
        _, _, seconds = translator.translate("say hello")
        print(f"Model ready: loaded in {translator.load_seconds:.1f} s, warm-up {seconds:.1f} s.")
        return translator
    except Exception as e:
        print("!" * 70)
        print(f"Could not load the language model: {e!r}")
        print("Running in Stage 1 mode instead (typed commands only).")
        print("!" * 70)
        return None


@dataclass
class Decision:
    """What to do with one message.

    command:  the command to run through the whitelist, or None to run nothing
    reply:    what to say when nothing runs (None when a command runs)
    pending:  an open "Did you mean ...?" question, {"command", "expires"}, or None
    confused: show the confused face when nothing runs
    """
    command: str | None = None
    reply: str | None = None
    pending: dict | None = None
    confused: bool = True


def understand(message, translator, pending, args, client, now=None):
    """Decide what to do with one message (plain English or a command).

    `pending` is the open "Did you mean ...?" question, if any. Every path
    returns a new value for it, and it also expires after PENDING_SECONDS, so
    the pet can never get stuck waiting for an answer:
      - "yes" runs the suggested command
      - "no" drops it ("OK, I won't do that.")
      - any other message drops it and is handled as a new request
      - silence: it expires, and a later "yes" has nothing to confirm

    With --rules-first, the keyword rules (src/baseline.py) get the first try
    at plain English; the model is only asked when no rule matches.
    """
    now = time.monotonic() if now is None else now
    if translator is None:
        if args.rules_first and not is_command(message):
            rule = baseline.translate(message)
            if rule != UNKNOWN:
                print(f"   rules: {rule!r}")
                set_state(understood_as=rule)
                return Decision(command=rule)           # keyword rules, no model
        return Decision(command=message)                # Stage 1: run it as typed

    said = message.strip().lower().strip(".!")
    if pending and now > pending["expires"]:
        print(f"   the question about {pending['command']!r} expired")
        pending = None

    if said in YES_WORDS:
        if pending:
            print(f"   confirmed: {pending['command']!r}")
            return Decision(command=pending["command"])
        return Decision(reply="There's nothing to say yes to right now.")
    if said in NO_WORDS:
        if pending:
            return Decision(reply="OK, I won't do that.", confused=False)
        return Decision(reply="OK.", confused=False)
    if pending:
        print(f"   dropped the question about {pending['command']!r} (new message)")

    if is_command(message):
        set_state(understood_as=message)
        return Decision(command=message)                # already a valid command: no model needed

    if args.rules_first:
        rule = baseline.translate(message)
        if rule != UNKNOWN:                             # a rule matched: act on it, no model
            print(f"   rules: {rule!r}")
            set_state(understood_as=rule)
            return Decision(command=rule)

    # Let the model translate it. Publish "thinking" now, not in up to 5 s.
    set_state(state="thinking")
    client.publish(STATUS_TOPIC, status_json(), retain=True)
    try:
        command, probs, seconds = translator.translate(message)
    except Exception as e:                              # a model error must not kill the pet
        print(f"Model failed: {e!r}")
        return Decision(reply="Sorry, I couldn't think about that one. Please try again.")
    from llm import confidence                         # only needed with a model
    conf = confidence(probs, args.confidence)
    print(f"   model: {command!r}  confidence {conf:.2f} ({args.confidence})  ({seconds:.2f} s)")
    set_state(understood_as=command)

    if command.lower() == UNKNOWN:
        return Decision(command=UNKNOWN)                # the whitelist turns this into a refusal
    if conf < args.low:
        # Too unsure to even ask: treat it as "unknown" (confused face + polite refusal)
        print(f"   below {args.low}: treating it as unknown")
        return Decision(command=UNKNOWN)
    if conf < args.high and is_command(command):
        question = {"command": command, "expires": now + settings.PENDING_SECONDS}
        return Decision(reply=f'Did you mean "{command}"? Reply "yes" or "no".', pending=question)
    return Decision(command=command)                    # sure enough: act


def parse_args():
    parser = argparse.ArgumentParser(description="Run the desk pet.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--llm", choices=list(settings.MODELS),
                       help="understand plain English with this model")
    group.add_argument("--no-llm", dest="llm", action="store_const", const=None,
                       help="typed commands only, like Stage 1 (the default; the demo backup)")
    parser.add_argument("--threads", type=int, default=settings.N_THREADS,
                        help="CPU threads for the model (default: %(default)s)")
    parser.add_argument("--quant", default=settings.QUANT, choices=["Q4_K_M", "Q4_0"],
                        help="model file format (default: %(default)s)")
    parser.add_argument("--confidence", default=settings.CONFIDENCE_METHOD,
                        choices=["product", "min", "mean", "decision"],
                        help="how token probabilities become one confidence (default: %(default)s)")
    parser.add_argument("--low", type=float, default=settings.LOW_THRESHOLD,
                        help="below this confidence, refuse as unknown (default: %(default)s)")
    parser.add_argument("--high", type=float, default=settings.HIGH_THRESHOLD,
                        help="below this, ask 'Did you mean...?'; at or above, act (default: %(default)s)")
    parser.add_argument("--rules-first", action="store_true",
                        help="try the keyword rules first and ask the model only if none match "
                             "(with --no-llm: keyword rules only)")
    return parser.parse_args()


def main():
    args = parse_args()
    matrix = Matrix()
    matrix.draw(face_frame(START_FACE))
    translator = load_translator(args)   # None in Stage 1 mode
    pending = None                       # an open "Did you mean ...?" question

    client = make_client()
    # connect_async + loop_start: connect in the background and keep retrying
    # until the broker answers, so the pet starts even with no network yet
    client.connect_async(BROKER, PORT, keepalive=KEEPALIVE)
    client.loop_start()

    stop = threading.Event()
    threading.Thread(target=status_loop, args=(client, stop), daemon=True).start()

    print(f"Pet is running. Send messages to {CMD_TOPIC}. Ctrl+C to quit.")
    try:
        while True:
            try:
                message = commands.get(timeout=1)    # wait up to 1 s for a command
            except queue.Empty:
                # Nothing yet; loop so Ctrl+C works. Also forget an unanswered
                # "Did you mean ...?" once it's too old.
                if pending and time.monotonic() > pending["expires"]:
                    print(f"   the question about {pending['command']!r} expired")
                    pending = None
                    set_state(waiting_for=None)
                continue
            print(f"<- message: {message!r}")
            set_state(last_command=message[:100], understood_as=None)

            # Plain English -> command (or a question back), then the whitelist
            decision = understand(message, translator, pending, args, client)
            pending = decision.pending               # None unless we just asked a question
            set_state(state="busy", waiting_for=pending["command"] if pending else None)
            if decision.command is not None:
                actions, reply = run_command(decision.command)   # whitelist check + skills
            else:
                reply = decision.reply
                # confused face for a question or a failure; nothing for "no"
                actions = refusal_actions() if decision.confused else []
            try:
                play_all(matrix, actions)
            except Exception as e:                   # a hardware problem must not kill the pet
                print(f"Display failed: {e!r}")
                reply = "Sorry, something went wrong while I was doing that."
            set_state(state="idle")
            client.publish(REPLY_TOPIC, reply)
            print(f"-> reply: {reply!r}")
            # Also publish status right away, so it's never up to 5 s out of date
            client.publish(STATUS_TOPIC, status_json(), retain=True)
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        stop.set()                                   # end the status thread
        # A clean disconnect doesn't trigger the Last Will, so say "offline" ourselves.
        if client.is_connected():
            info = client.publish(STATUS_TOPIC, status_json("offline"), retain=True)
            info.wait_for_publish(timeout=2)
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
