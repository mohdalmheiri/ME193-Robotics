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
            -> very unsure? refuse as unknown; unsure? ask "...Want me to?"
            -> skills.run_command(): the same whitelist check as Stage 1

    python src/pet.py --llm qwen --server   # through llama-server (the board fallback)
    python src/pet.py --imu-replay "../HW6 - Gait Identifier/data/raw/<file>.csv"

The pet is one Pet object. Its step() method does one pass: handle a message
if one is waiting, otherwise let the personality decide the face (blink,
sleepy, dizzy). The laptop calls step() in a loop (main() below); the board's
App Lab app calls it through App.run(user_loop=pet.step) (board_app/).

Threads (paho's network thread is the reason for the queue):
  - paho's background thread: talks to the broker, reconnects on its own, and
    drops each incoming message into the `commands` queue
  - the status thread: publishes the pet's status every STATUS_SECONDS
  - the motion readings are fetched 10 times a second, either inside step()
    on the main thread (IMU_READ_MODE "step", the default, as HW6 used the
    Bridge) or by a background thread ("thread"); see settings.py
  - the main thread: Pet.step(), the only thread that draws on the matrix
On the laptop a model call takes about 0.2 s. On the board it may take
seconds, and the main loop waits for it: the "thinking" face and status show
first, but blinking pauses and new messages queue up until it's done.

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
from faces import face_frame, frame_for, THINKING_SPIN
from imu import ImuState, describe_orientation
from motion import Driver
from personality import Personality
from skills import CAN_DO, DONE_REPLY, HELP_REPLY, UNKNOWN, is_command, refusal_actions, run_command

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
YES_WORDS = {"yes", "y", "yeah", "yep", "sure", "ok", "okay", "do it", "yes please", "please do"}   # answer "...Want me to?"
NO_WORDS = {"no", "n", "nope", "nah", "cancel", "never mind", "nevermind"}   # not "stop": that stops the wheels

# --- Shared state, read by the status thread and changed by the main thread ---
# The lock makes sure the status thread never reads it halfway through a change.
# state is "idle", "thinking" (model running), "busy" (showing something) or "offline".
# understood_as is the command the model turned the last message into (None in Stage 1 mode).
# waiting_for is the command in an open "...Want me to?" question, or None.
# face is the face you last chose; showing is what's on the matrix right now
# (it differs when the pet is dizzy, sleepy or thinking); dizzy comes from the IMU.
state_lock = threading.Lock()
pet_state = {"state": "idle", "face": START_FACE, "showing": START_FACE, "dizzy": False, "shake_mg": 0,
             "light": None,
             "last_command": None, "understood_as": None, "waiting_for": None,
             # for the phone controller (app/controller.html): tilt in whole degrees,
             # and the matrix's pixels (104 '0'/'1', row by row) as last sent
             "pitch": None, "roll": None, "frame": None}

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


# The stop flag: when the last message containing a stop word arrived (clock
# seconds), or None. Set by paho's thread the moment the message arrives, so a
# move in progress (which blocks the main thread) sees it within 50 ms.
stop_requested_at = None


def on_message(client, userdata, msg):
    global stop_requested_at
    if msg.retain:
        # A retained command would be re-run on every reconnect; ignore those.
        print(f"MQTT: ignoring an old retained command: {msg.payload[:50]!r}")
        return
    text = msg.payload.decode("utf-8", errors="replace")   # bad bytes -> '?' instead of a crash
    arrived = time.monotonic()
    if baseline.is_stop(text):
        # ANY message with a stop word stops the wheels at once (the safe side:
        # even "write STOP"). No model, no queue: the motor loop checks this.
        stop_requested_at = arrived
        print(f"MQTT: stop word in {text[:40]!r}: stopping the wheels")
    commands.put((text, arrived))                           # main thread takes it from here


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
# The language-model step
# ---------------------------------------------------------------------------
def load_translator(args):
    """Load the model named by --llm, or return None for Stage 1 mode.

    If the model can't load (llama-cpp-python missing, model file missing),
    the pet says so loudly and carries on in Stage 1 mode instead of not
    starting: the live demo still works with typed commands.
    """
    if args.llm is None:
        if args.rules_first:
            print("Keyword rules only (no language model): plain English the rules know, or commands.")
        else:
            print("Stage 1 mode (no language model): send commands like \"text: Hi\".")
        return None
    try:
        from llm import ServerTranslator, Translator   # imports llama_cpp only when needed
        backend = ServerTranslator if args.server else Translator
        print(f"Loading {args.llm} ({args.quant}, {args.threads} threads, "
              f"{'llama-server' if args.server else 'llama-cpp-python'}) ...")
        start = time.perf_counter()
        translator = backend(args.llm, quant=args.quant, n_threads=args.threads)
        # The whole startup, including reading the fixed prompt start (the slow part:
        # ~35 s on the board at 4 threads). translator.load_seconds only times the file.
        ready = time.perf_counter() - start
        # Warm-up: one translation, so the first real message is as quick as the rest.
        _, _, seconds = translator.translate("say hello")
        print(f"Model ready in {ready:.1f} s (file {translator.load_seconds:.1f} s), warm-up {seconds:.1f} s.")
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
    pending:  an open "...Want me to?" question, {"command", "expires"}, or None
    confused: show the confused face when nothing runs
    """
    command: str | None = None
    reply: str | None = None
    pending: dict | None = None
    confused: bool = True


def understand(message, translator, pending, args, client, now=None, on_thinking=None, waking=False):
    """Decide what to do with one message (plain English or a command).

    `pending` is the open "...Want me to?" question, if any. Every path
    returns a new value for it, and it also expires after PENDING_SECONDS, so
    the pet can never get stuck waiting for an answer:
      - "yes" runs the suggested command
      - "no" drops it ("OK, I won't do that.")
      - any other message drops it and is handled as a new request
      - silence: it expires, and a later "yes" has nothing to confirm

    With --rules-first, the keyword rules (src/baseline.py) get the first try
    at plain English; the model is only asked when no rule matches.
    on_thinking: called just before the model runs (pet.py shows the thinking face).
    waking: the model is still loading. Keyword rules and typed commands work; a
    message that would need the model gets "I'm still waking up" instead.
    """
    now = time.monotonic() if now is None else now
    if baseline.is_stop(message):
        # "stop" always works the same way in every mode: keyword rules, no model.
        set_state(understood_as="stop")
        return Decision(command="stop")
    if message.strip().lower() == "/status":
        # A status request: reply with the same JSON as the status topic, no model.
        return Decision(reply=status_json(), confused=False)
    if baseline.is_cant_do(message):
        # Physically impossible for a two-wheeled pet ("do a backflip"): refuse at
        # once, in every mode, before the rules or the model can guess something close.
        set_state(understood_as=UNKNOWN)
        return Decision(reply=f"{baseline.CANT_DO_REPLY} {CAN_DO}")
    if baseline.is_circle_drive(message):
        # Curved driving isn't possible; suggest the closest thing (added after
        # the professor-style holdout run, 2026-12-03).
        set_state(understood_as=UNKNOWN)
        return Decision(reply=f"{baseline.CIRCLE_REPLY} {CAN_DO}")
    if translator is None:
        if args.rules_first and not is_command(message):
            rule = baseline.translate(message)
            if rule != UNKNOWN:
                print(f"   rules: {rule!r}")
                set_state(understood_as=rule)
                return Decision(command=rule)           # keyword rules, no model
        if waking and not is_command(message):
            # The model is still loading (about 70 s on the board): say so
            # instead of refusing something it will understand in a minute.
            return Decision(reply="I'm still waking up (my language model is loading). "
                                  "Simple commands work already; try that again in a minute.",
                            confused=False)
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

    # Let the model translate it. Show "thinking" first (on the board the
    # model can take seconds), and publish it now, not in up to 5 s.
    set_state(state="thinking")
    if on_thinking:
        on_thinking()
    client.publish(STATUS_TOPIC, status_json(), retain=True)
    try:
        command, probs, seconds = translator.translate(message)
    except Exception as e:                              # a model error must not kill the pet
        print(f"Model failed: {e!r}")
        return Decision(reply="Sorry, I couldn't think about that one. Please try again. "
                              'Simple commands like "drive forward" or "text: Hi" still work.')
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
        return Decision(reply=f"I'm not sure I can do that. The closest thing I can do is "
                              f'"{command}". Want me to?', pending=question)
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
                        help="below this, ask '...Want me to?'; at or above, act (default: %(default)s)")
    parser.add_argument("--rules-first", action="store_true",
                        help="try the keyword rules first and ask the model only if none match "
                             "(with --no-llm: keyword rules only)")
    parser.add_argument("--server", action="store_true",
                        help="run the model through llama-server (the board fallback)")
    parser.add_argument("--dark", action="store_true",
                        help="pretend the room is dark (the light sensor reads low)")
    parser.add_argument("--imu-replay", metavar="CSV",
                        help="replay this HW6/HW7 recording (default: the desk scenario in settings.py)")
    return parser.parse_args()


class Pet:
    """One desk pet. The same object runs on the laptop and on the board:
    only the matrix and IMU passed in differ (src/hardware.py)."""

    def __init__(self, args, matrix, imu_device, translator, rng=None, motors=None, light=None):
        self.args = args
        self.matrix = matrix
        self.imu_device = imu_device
        self.translator = translator                # None: no language model (yet)
        self.waking = False                         # True while the model loads in the background
        self.motors = motors                        # None: no wheels attached
        self.light = light                          # None: no light sensor
        self.light_level = None                     # last light reading (0 dark .. 1023 bright)
        self.last_light_read = 0.0
        self.imu_lock = threading.Lock()            # two fetches never overlap (motor loop + IMU thread)
        self.message_arrived = 0.0                  # when the message being handled arrived
        self.imu = ImuState()
        self.personality = Personality(time.monotonic(), rng)
        self.pending = None                         # an open "...Want me to?" question
        self.shown = None                           # (face, eyes closed) on the matrix now
        self.last_frame = None                      # the exact pixels sent last (only send changes)
        self.wheels_moving = False                  # True during a drive/turn: no idle animations
        self.was_waking = False                     # to notice the moment the model is ready
        self.think_stop = threading.Event()         # set: the thinking animation stops
        self.think_thread = None                    # draws the thinking frames while the model runs
        self.was_sleepy = False                     # sleepy just before the latest message
        self.client = None
        self.stop_event = threading.Event()
        self.last_imu_read = 0.0                    # for IMU_READ_MODE "step"
        self.imu_failed = False
        self.driver = Driver(motors, self.read_imu, self.imu, self.should_stop) if motors else None

    # --- starting and stopping ---------------------------------------------
    def start(self):
        self.draw(START_FACE)
        self.client = make_client()
        # connect_async + loop_start: connect in the background and keep retrying
        # until the broker answers, so the pet starts even with no network yet
        self.client.connect_async(BROKER, PORT, keepalive=KEEPALIVE)
        self.client.loop_start()
        threading.Thread(target=status_loop, args=(self.client, self.stop_event), daemon=True).start()
        if settings.IMU_READ_MODE == "thread":
            threading.Thread(target=self.imu_loop, daemon=True).start()
        # (otherwise "step": idle() fetches the readings, see poll_imu)
        print(f"Pet is running. Send messages to {CMD_TOPIC}. Ctrl+C to quit.")

    def load_model_in_background(self, args, loader=None):
        """Load the language model in a background thread (about 70 s on the board).

        Until it's ready the pet keeps answering: keyword rules and typed
        commands work, /status says "waking_up", and the matrix shows the
        sleepy face. Only one message is handled at a time on the main thread,
        so the model is never used while it's half-loaded: self.translator is
        only set once loading has finished.
        """
        loader = loader or load_translator
        if args.llm is None:
            loader(args)                            # prints which mode it's in; returns None
            return None
        self.waking = True
        self.was_waking = True
        set_state(state="waking_up")
        self.personality.start_wake_up(time.monotonic())   # eyes opening (matrix only)

        def work():
            translator = loader(args)               # None if it failed (the pet says why)
            self.translator = translator
            self.waking = False
            set_state(state="idle")
            if self.client is not None:
                self.client.publish(STATUS_TOPIC, status_json(), retain=True)

        thread = threading.Thread(target=work, name="model-loader", daemon=True)
        thread.start()
        return thread

    def stop(self):
        self.stop_event.set()                       # ends the status thread (and the IMU thread, if used)
        if hasattr(self.translator, "close"):
            self.translator.close()                 # stop llama-server, if one was started
        if self.client is None:
            return
        # A clean disconnect doesn't trigger the Last Will, so say "offline" ourselves.
        if self.client.is_connected():
            info = self.client.publish(STATUS_TOPIC, status_json("offline"), retain=True)
            info.wait_for_publish(timeout=2)
        self.client.disconnect()
        self.client.loop_stop()

    def imu_loop(self):
        """IMU_READ_MODE "thread": fetch new readings 10 times a second."""
        while not self.stop_event.wait(settings.IMU_POLL_SECONDS):
            self.read_imu()

    def poll_imu(self, now):
        """IMU_READ_MODE "step": fetch new readings from the main loop, at most
        every IMU_POLL_SECONDS (called from idle())."""
        if now - self.last_imu_read >= settings.IMU_POLL_SECONDS:
            self.last_imu_read = now
            self.read_imu()

    def read_imu(self):
        """Fetch every reading since the last time and process them. Called by
        step() or the IMU thread (IMU_READ_MODE), and by the motor loop ~20
        times a second during every move, in both modes. The lock makes sure
        two fetches never run at the same time."""
        try:
            with self.imu_lock:
                self.imu.feed(self.imu_device.read_batch())
            self.imu_failed = False
        except Exception as e:                      # a sensor problem must not kill the pet
            if not self.imu_failed:                 # say it once, not 10 times a second
                print(f"IMU read failed: {e!r}")
            self.imu_failed = True

    # --- drawing (main thread only) -----------------------------------------
    def draw(self, face, closed=False, force=False):
        """Show a face, unless it's already showing (saves redrawing every 0.1 s)."""
        self.draw_key(f"blink:{face}" if closed else face, force=force)

    def draw_key(self, key, force=False):
        """Show an animation frame (faces.frame_for), but only send it over the
        Bridge when the pixels actually change: frames share the Bridge with
        the motor refreshes, so idle drawing must stay rare."""
        frame = frame_for(key)
        face = key.rpartition(":")[2]
        if face.startswith("dizzy_spin_"):
            face = "dizzy"                          # /status shows the face, not the animation frame
        elif face.startswith("thinking_"):
            face = "thinking"
        self.shown = (face, key.startswith("blink:"))
        set_state(showing=face)
        if force or frame != self.last_frame:
            self.matrix.draw(frame)
            self.last_frame = frame
            set_state(frame=frame)

    def show_thinking(self):
        """The model is about to run (it blocks this thread for 3-8 s on the board), so a
        small thread animates the thinking face meanwhile. Only the matrix is touched:
        nothing else uses the Bridge during a model call (the main loop is waiting, and
        the wheels never move while the model runs). stop_thinking() ends it."""
        self.stop_thinking()
        self.think_stop.clear()
        self.draw_key(THINKING_SPIN[0])

        def animate():
            start, step = time.monotonic(), 0
            while not self.think_stop.wait(settings.THINKING_STEP_S):
                if time.monotonic() - start > settings.THINKING_MAX_S:
                    break                           # safety: never animate forever
                step += 1
                self.draw_key(THINKING_SPIN[step % len(THINKING_SPIN)])

        self.think_thread = threading.Thread(target=animate, name="thinking", daemon=True)
        self.think_thread.start()

    def stop_thinking(self):
        """End the thinking animation and wait for it, so nothing draws over the answer."""
        self.think_stop.set()
        if self.think_thread is not None:
            self.think_thread.join(timeout=1.0)
            self.think_thread = None

    def thinking_running(self):
        return self.think_thread is not None and self.think_thread.is_alive()

    # --- one pass of the main loop ------------------------------------------
    def step(self):
        """Handle one message if one arrives within STEP_SECONDS; otherwise
        let the personality update the face. Never waits longer than that
        when idle."""
        try:
            message, arrived = commands.get(timeout=settings.STEP_SECONDS)
        except queue.Empty:
            self.idle()
            return
        self.handle(message, arrived)

    def idle(self):
        now = time.monotonic()
        if settings.IMU_READ_MODE == "step":
            self.poll_imu(now)
        if self.pending and now > self.pending["expires"]:
            print(f"   the question about {self.pending['command']!r} expired")
            self.pending = None
            set_state(waiting_for=None)
        snap = self.imu.snapshot()
        with state_lock:
            chosen = pet_state["face"]
        set_state(dizzy=snap["dizzy"], shake_mg=round(snap["shake_mg"]))   # shake_mg: for calibrating
        if snap.get("calibrated"):
            set_state(pitch=round(snap["pitch"]), roll=round(snap["roll"]))
        if hasattr(self.imu_device, "dropped_batches"):                    # the real sensor only
            set_state(imu_dropped={"batches": self.imu_device.dropped_batches,
                                   "readings": self.imu_device.dropped_readings})
        dark = self.read_light(now)
        if self.was_waking and not self.waking:     # the model just finished loading
            self.was_waking = False
            self.personality.on_model_ready(now)    # two blinks, then happy
        if self.wheels_moving:
            return                                  # never draw while the wheels move
        # While the model loads, the pet looks sleepy ("waking up"), with
        # half-open eyes now and then; dizzy and a command's result still win.
        key = self.personality.frame(chosen, snap["dizzy"], now, dark=dark,
                                     waking=self.waking, snap=snap)
        self.draw_key(key)

    def read_light(self, now):
        """Read the photoresistor about once a second; True if it's dark."""
        if self.light is None:
            return False
        if now - self.last_light_read >= settings.LIGHT_POLL_S:
            self.last_light_read = now
            try:
                self.light_level = self.light.read()
                set_state(light=self.light_level)
            except Exception as e:                  # a sensor problem must not kill the pet
                print(f"Light read failed: {e!r}")
                self.light_level = None
        return self.light_level is not None and self.light_level < settings.DARK_LEVEL

    def handle(self, message, arrived=None):
        now = time.monotonic()
        self.message_arrived = now if arrived is None else arrived
        print(f"<- message: {message!r}")
        set_state(last_command=message[:100], understood_as=None)
        self.was_sleepy = self.personality.is_sleepy(now)
        if self.personality.on_message(now):
            # The first message after a long silence: happy at once (one
            # frame, no waiting), then the message is handled straight away.
            print("   (long silence over: happy to see you)")
            set_state(face="happy")
            self.draw("happy")

        # Plain English -> command (or a question back), then the whitelist
        try:
            decision = understand(message, self.translator, self.pending, self.args, self.client,
                                  on_thinking=self.show_thinking, waking=self.waking)
        finally:
            self.stop_thinking()                    # the model has answered (or failed)
        self.pending = decision.pending             # None unless we just asked a question
        set_state(state="busy", waiting_for=self.pending["command"] if self.pending else None)
        if decision.command is not None:
            actions, reply = run_command(decision.command)   # whitelist check + skills
        else:
            reply = decision.reply
            # confused face for a question or a failure; nothing for "no"
            actions = refusal_actions() if decision.confused else []
        try:
            reports = self.play_all(actions)
            if reports and reply == DONE_REPLY:
                reply = " ".join(reports) + " " + DONE_REPLY   # the report, then "I am done"
        except Exception as e:                      # a hardware problem must not kill the pet
            print(f"Display failed: {e!r}")
            reply = "Sorry, something went wrong while I was doing that."
        self.personality.on_command_done(time.monotonic())
        # Played by idle() AFTER the reply below is sent: they never delay it.
        with state_lock:
            face = pet_state["face"]
        if self.wants_flourish(decision, actions, reply):
            self.personality.start_flourish(face, time.monotonic())
        elif decision.command == baseline.CELEBRATE_REPLY and reply.endswith(DONE_REPLY):
            self.personality.start_flourish("happy", time.monotonic())    # good news: a hop
        elif face == "sleepy" and reply.endswith(DONE_REPLY) and any(a.new_mood == "sleepy" for a in actions):
            self.personality.start_yawn(time.monotonic())                  # a commanded sleepy face
        set_state(state="waking_up" if self.waking else "idle")
        self.client.publish(REPLY_TOPIC, reply)
        print(f"-> reply: {reply!r}")
        # Also publish status right away, so it's never up to 5 s out of date
        self.client.publish(STATUS_TOPIC, status_json(), retain=True)

    # --- playing a command ----------------------------------------------------
    @staticmethod
    def wants_flourish(decision, actions, reply):
        """The little hop after a command: only for commands that worked and
        don't show something themselves (not a face, text, clear, or a spin,
        which ends dizzy), e.g. drive, turn, report_mood."""
        if decision.command is None or not reply.endswith(DONE_REPLY):
            return False
        return all(not a.frames and a.new_mood is None and a.special != "spin" for a in actions)

    def play_all(self, actions):
        """Play the Actions in order; returns the report texts (report skills)."""
        reports = []
        for action in actions:
            for bits, seconds in action.frames:
                self.matrix.draw(bits)
                set_state(frame=bits)
                time.sleep(seconds)
            if action.new_mood is not None:
                set_state(face=action.new_mood)     # e.g. after "face: sleepy"
            if action.special:
                reports.append(self.special(action))
            with state_lock:
                face = pet_state["face"]
            # The command's result shows NOW, even if the pet is dizzy or
            # sleepy; the personality takes over again after COMMAND_HOLD_S.
            self.draw(face, force=True)
        return reports

    def special(self, action):
        """The skills that need live data or the wheels: they return the reply text."""
        name, p = action.special, action.params
        if name == "report_imu":
            return describe_orientation(self.imu.snapshot())
        if name == "report_mood":
            return self.mood_text()
        if name == "help":
            return HELP_REPLY
        if name == "reset_yaw":
            self.imu.reset_yaw()
            return "OK, this direction is 0° now."
        if name == "stop":
            if self.motors:
                self.motors.stop()                  # every move already ends stopped; this is extra
            return "Stopped."
        if name in ("drive", "turn", "spin") and self.driver is None:
            return ("I don't have wheels attached. I can still show text, make a face, "
                    "clear my face, or tell you my tilt or my mood.")
        if name == "drive":
            return self.do_drive(p)
        if name in ("turn", "spin"):
            return self.do_turn(p["degrees"], spin=(name == "spin"), capped=p.get("capped", False))
        raise ValueError(f"unknown special {name!r}")

    def should_stop(self):
        """Asked by the motor loop every tick: a reason to stop now, or None."""
        if stop_requested_at is not None and stop_requested_at >= self.message_arrived:
            return "you said stop"                  # only stops newer than this command count
        if self.client is not None and not self.client.is_connected():
            return "I'm not connected to MQTT"     # lost the connection (or never had it)
        return None

    def do_drive(self, p):
        word = "forward" if p["direction"] > 0 else "backward"
        print(f"   driving {word} for {p['seconds']:.1f} s (asked {p['asked']})")
        self.wheels_moving = True                   # idle() draws nothing until it's False
        try:
            driven, reason, _ = self.driver.drive(p["direction"], p["seconds"])
        finally:
            self.wheels_moving = False
        about = f"{driven:.1f} s (about {driven * settings.CM_PER_S:.0f} cm)"
        if reason:
            return f"I stopped early after {about}: {reason}."
        if p["capped"]:
            return (f"I only drive up to {settings.MAX_DRIVE_CM} cm or {settings.MAX_DRIVE_S:g} s "
                    f"at a time, so I drove {word} {about} instead of {p['asked']}.")
        return f"Drove {word} {p['asked']}."

    def do_turn(self, degrees, spin=False, capped=False):
        if not self.imu.snapshot()["calibrated"]:
            # Turns are measured by the gyro: without it, don't move at all
            return "My motion sensor is still calibrating: keep me still for a few seconds and ask again."
        side = "left" if degrees > 0 else "right"
        print(f"   turning {side} {abs(degrees):.0f}°")
        self.wheels_moving = True
        try:
            turned, reason = self.driver.turn(degrees)
        finally:
            self.wheels_moving = False
        if reason:
            return f"I stopped turning after {turned:.0f}°: {reason}."
        if spin:
            self.draw("dizzy", force=True)          # spinning makes it dizzy (the gyro alone wouldn't)
            time.sleep(settings.SPIN_DIZZY_S)
            return f"Whee! I spun around ({turned:.0f}°)."
        note = f" (I only turn up to {settings.MAX_TURN_DEG}° at a time.)" if capped else ""
        return f"Turned {side} {turned:.0f}°.{note}"

    def mood_text(self):
        """The report_mood reply."""
        if self.imu.snapshot()["dizzy"]:
            return "I'm dizzy: someone shook me!"
        with state_lock:
            face = pet_state["face"]
        feeling = {"blank": "quiet (my face is off)"}.get(face, face)
        if self.was_sleepy:
            return f"I was getting sleepy, but you woke me up! Now I'm feeling {feeling}."
        return f"I'm feeling {feeling}."


def main():
    from hardware import FakeIMU, FakeLight, FakeMatrix, FakeMotors, SimRobot   # simulated hardware
    args = parse_args()
    playlist = [(args.imu_replay, 0, None)] if args.imu_replay else settings.REPLAY_SCENARIO
    matrix = FakeMatrix()
    sim = SimRobot()                            # a pretend two-wheeled pet
    pet = Pet(args, matrix, FakeIMU(playlist, sim=sim), None,
              motors=FakeMotors(sim), light=FakeLight(50 if args.dark else settings.SIM_LIGHT))
    pet.start()                                 # MQTT, status and the face first...
    pet.load_model_in_background(args)          # ...then the model, without freezing the pet
    try:
        while True:
            pet.step()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        pet.stop()


if __name__ == "__main__":
    main()
