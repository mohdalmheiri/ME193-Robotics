"""Make LoRA training data for the pet's language model, from the skill whitelist ONLY.

    python tests/make_training_data.py               # training/train.jsonl, valid.jsonl + a report
    python tests/make_training_data.py --seed 2 --out training/round2_candidates.jsonl --no-split

Every example is (a message a person might send, the right command), built from:
  - the whitelist in src/skills.py: the skills the model may use (MODEL_ARGUMENTS),
    their descriptions, the five faces (FACES), the units, MAX_STEPS, NEVER_AFTER
  - the robot itself: two wheels, no arms/legs/wings, no speaker or camera
    (for "unknown": things it can't do)
  - everyday wording written here for each skill (verbs, synonyms, fillers)
NEVER from tests/commands*.csv. To make sure, every message is compared with every
row of every test, dev, prof and holdout set (leakage_check below); one that is too
close is dropped, and the closest pairs that were kept are printed for checking.

Each example is stored as the exact chat the pet sends (llm.build_messages: the
system prompt, the few-shot examples, the message) plus the answer, so training
sees the same prompt the board uses. Typos are added to some messages by a
program, never inside the words to show or the numbers.
"""

import argparse
import csv
import difflib
import glob
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJECT, "src"))
from faces import FACES                                       # noqa: E402
from llm import build_messages                                # noqa: E402
from skills import MAX_STEPS, MODEL_ARGUMENTS, NEVER_AFTER, UNKNOWN, is_command   # noqa: E402

# Too close to a test/dev row: letter-by-letter similarity (difflib ratio) at or
# above this, or this share of the words in common (Jaccard). Chosen before looking
# at any result; short messages make Jaccard jumpy, so both must be checked.
MAX_CHAR_SIMILARITY = 0.75
MAX_WORD_OVERLAP = 0.5

# ---------------------------------------------------------------------------
# Wording, written from the skill descriptions (not from any test row)
# ---------------------------------------------------------------------------
OPENERS = ["", "", "", "please ", "can you ", "could you ", "hey, ", "ok ", "now ", "go on and ",
           "i'd like you to ", "pet, "]
CLOSERS = ["", "", "", " please", " for me", " now", " thanks", " ok?", "!", "."]

# text: "show up to 40 characters of text". The answer keeps the words exactly as typed:
# the matrix font only has capitals, and render_text uppercases every letter itself, so
# "pizza time" and "PIZZA TIME" look the same on the pet (and the evaluator ignores case).
TEXT_VERBS = ["show", "display", "put up", "print", "spell", "scroll", "write out", "put"]
TEXT_PLACES = ["", "", " on the screen", " on your display", " on the matrix", " on the lights"]
# (none of these appears in any test/dev message: checked by a script; MOON, GO TEAM, PLAY,
# ok, yes and 42 were removed for that reason, and ROBOT LIFE as too close to a test word;
# "nice", "COLD" and "COOL" were removed on 2026-12-06: the chat dev set uses those words)
WORDS = ["taco", "BANANA", "LOL", "STAR", "pizza time", "UNO Q", "FRIDAY", "ME193", "CAKE",
         "RAIN", "SUN", "TUFTS", "maple", "OUCH", "HOORAY", "NO WAY", "brb soon", "ZOOM", "dog",
         "CAT NAP", "HOT", "PEACE", "LATER", "snack", "GAME ON", "7 PM", "BAGEL"]

# face: "show a face: happy, sad, sleepy, dizzy, confused" (everyday words for each feeling)
FEELINGS = {
    # Words with two common meanings were dropped (Mohammed's review): content, down, blue,
    # upset, beat, dozy, giddy (usually excited), reeling, spun out, lost
    "happy": ["happy", "joyful", "cheery", "delighted", "pleased", "overjoyed", "jolly", "upbeat",
              "thrilled", "elated"],
    "sad": ["sad", "gloomy", "miserable", "heartbroken", "glum", "mopey", "sorrowful", "downcast",
            "tearful", "dejected"],
    "sleepy": ["sleepy", "drowsy", "exhausted", "worn out", "ready for bed", "half asleep", "yawny",
               "fatigued", "drained", "heavy-eyed"],
    "dizzy": ["dizzy", "woozy", "lightheaded", "wobbly", "off balance", "muddled from spinning",
              "seasick", "unsteady from spinning", "spinny"],
    "confused": ["confused", "puzzled", "baffled", "bewildered", "perplexed", "unsure",
                 "mixed up", "stumped", "clueless", "befuddled"],
}
FACE_FORMS = ["look {w}", "act {w}", "be {w}", "show me you're {w}", "make a {w} face",
              "put on a {w} face", "feel {w}", "pretend to be {w}", "go {w}", "a {w} face"]
FACE_EXPRESSIONS = {          # actions that mean a face (not just the feeling's name)
    "happy": ["smile", "grin wide", "light up with joy", "show your teeth in a smile"],
    "sad": ["frown", "sulk", "pout", "look like you might cry", "droop your face"],
    "sleepy": ["yawn", "close your eyes like you're tired"],
    "dizzy": ["look like the world is spinning", "act like you spun too fast", "look all woozy"],
    "confused": ["scratch your head", "look like you don't get it", "make a huh face"],
}

# clear: "turn the face off"
CLEAR_FORMS = ["turn your face off", "clear the screen", "blank the display", "lights off",
               "switch off your matrix", "go dark", "empty the screen", "turn off all the lights",
               "hide everything", "wipe the display", "clear it", "power down your face"]

# report_imu / report_mood
IMU_FORMS = ["what's your tilt", "are you level", "which way are you leaning",
             "what angle are you at", "are you sitting flat", "how much have you turned",
             "are you on a slope", "is your body straight", "are you leaning over", "which way is down",
             "are you lying flat", "are you upright", "how crooked are you", "check your balance"]
MOOD_FORMS = ["what's your mood", "how are you doing", "are you ok", "how's it going pet",
              "how are things", "what are you feeling", "are you in a good mood", "how's your day",
              "everything alright with you", "you doing well", "what kind of mood is that",
              "how's life on the desk", "feeling ok today"]

# drive: "drive straight; s = seconds; no number = 20 cm"
DRIVE_VERBS = ["drive", "go", "move", "roll", "travel", "advance", "scoot", "cruise", "zip"]   # not "head" (too close to a dev row)
FORWARD = ["forward", "forwards", "ahead", "straight ahead", "to the front"]
BACKWARD = ["backward", "backwards", "back", "in reverse", "to the rear"]
UNITS = {"cm": ["cm", "centimeters", "centimetres", "cms"], "in": ["inches", "inch", "in"],
         "ft": ["feet", "foot", "ft"], "s": ["seconds", "second", "secs", "s"]}
NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 10: "ten",
                12: "twelve", 15: "fifteen", 20: "twenty", 30: "thirty"}
REVERSE_PHRASES = ["back up", "reverse", "back off a bit"]

# turn: "turn in place by this many degrees; no number = 90"
TURN_VERBS = ["turn", "rotate", "pivot", "swivel", "twist", "face"]
SIDES = {"left": ["left", "to the left", "to your left", "leftward"],
         "right": ["right", "to the right", "to your right", "rightward"]}

# spin: "turn all the way around, then look dizzy"
SPIN_FORMS = ["spin", "spin around", "do a full spin", "twirl", "spin in a circle",
              "turn all the way around", "go round once", "whirl around", "do a pirouette"]

# stop: "stop moving"
STOP_FORMS = ["stop", "halt", "freeze", "stop moving", "hold it",
              "stop right there", "brake", "quit moving", "don't move anymore, stop"]

# (Phrases recognized from the test sets were removed by hand before the first run:
# "do a 360", "sing a song", "nod off", "look like you need bed", "fly to the ceiling";
# and after reviewing the closest pairs: "that's enough, stop", "are you happy right
# now", "how do you feel", "what mood are you in", "give me your pitch and roll",
# "report your orientation", "tell me how you're feeling" (close to test/dev rows).)
# unknown: what a two-wheeled pet with a small screen can't do (no arms, legs, wings,
# speaker, camera, internet apps), plus questions no skill answers
CANT = ["jump over the box", "climb the shelf", "swim in the sink",
        "pick up my keys", "throw the ball", "carry my phone", "bark like a dog",
        "play some music", "take a photo", "record a video", "call my mom", "send an email",
        "order a pizza", "make me a sandwich", "do my homework", "open the window", "turn on the tv",
        "water the plants", "walk up the stairs", "dance the tango", "juggle", "wave your hand",
        "kick the ball", "clap your hands", "nod your head", "tell me a joke", "what's the weather",
        "what is 12 plus 9", "who won the game last night", "translate hello to french",
        "set an alarm", "read me the news", "lock the door", "vacuum the floor", "feed the cat",
        "draw a picture of a horse", "say it out loud", "beep three times", "charge my phone",
        "buy concert tickets", "book a table", "search the web", "what time is it in tokyo",
        "brew some coffee", "fold the laundry", "write an essay", "do a cartwheel", "hover"]


# ---------------------------------------------------------------------------
# One example per call: (message, answer)
# ---------------------------------------------------------------------------
PLAIN = {"on": False}       # True while building the halves of a two-step message
LAST_CORE = {"text": ""}    # the phrase before fillers and typos (for the leakage check)


def _wrap(rng, core):
    if PLAIN["on"]:
        return core                                 # no filler inside a two-step message
    LAST_CORE["text"] = core
    # a filler at the start OR the end, never both ("now move back now")
    if rng.random() < 0.5:
        return (rng.choice(OPENERS) + core).strip()
    return (core + rng.choice(CLOSERS)).strip()


def _amount(rng, unit):
    """(number as said, number as the command writes it)."""
    n = rng.choice([2, 3, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50] if unit in ("cm", "in")
                   else [1, 2, 3, 4] if unit == "ft" else [1, 2, 3])
    said = NUMBER_WORDS[n] if n in NUMBER_WORDS and rng.random() < 0.3 else str(n)
    return said, str(n)


def ex_text(rng):
    word = rng.choice(WORDS)
    core = rng.choice([f"{rng.choice(TEXT_VERBS)} {word}{rng.choice(TEXT_PLACES)}",
                       f"{rng.choice(TEXT_VERBS)} the words {word}",
                       f"let me read {word} on your screen",
                       f"I want to see {word}{rng.choice(TEXT_PLACES)}"])
    return _wrap(rng, core), f"text: {word}"


def ex_face(rng):
    face = rng.choice(list(FACES))
    if rng.random() < 0.65:
        core = rng.choice(FACE_FORMS).format(w=rng.choice(FEELINGS[face]))
    else:
        core = rng.choice(FACE_EXPRESSIONS[face])
    return _wrap(rng, core), f"face: {face}"


QUESTION_OPENERS = ["", "", "hey, ", "pet, ", "ok "]   # "can you how are you" isn't English


def ex_simple(forms, answer, question=False):
    def make(rng):
        core = rng.choice(forms)
        if question and not PLAIN["on"]:
            LAST_CORE["text"] = core
            if rng.random() < 0.5:                  # a filler at one end only, like _wrap
                return (rng.choice(QUESTION_OPENERS) + core + "?").strip(), answer
            return (core + rng.choice(["", "?", " right now?"])).strip(), answer
        return _wrap(rng, core), answer
    return make


def ex_drive(rng):
    direction = rng.choice(["forward", "backward"])
    words = FORWARD if direction == "forward" else BACKWARD
    if direction == "backward" and rng.random() < 0.2:
        core, answer = rng.choice(REVERSE_PHRASES), "drive: backward"
    elif rng.random() < 0.3:                                    # no number: the default distance
        core, answer = f"{rng.choice(DRIVE_VERBS)} {rng.choice(words)}", f"drive: {direction}"
    else:
        unit = rng.choice(list(UNITS))
        said, n = _amount(rng, unit)
        how_far = f"{said} {rng.choice(UNITS[unit])}"
        core = rng.choice([f"{rng.choice(DRIVE_VERBS)} {rng.choice(words)} {how_far}",
                           f"{rng.choice(DRIVE_VERBS)} {how_far} {rng.choice(words)}",
                           f"{rng.choice(DRIVE_VERBS)} {rng.choice(words)} for {how_far}"])
        answer = f"drive: {direction} {n} {unit}"
    return _wrap(rng, core), answer


def ex_turn(rng):
    side = rng.choice(["left", "right"])
    verb, where = rng.choice(TURN_VERBS), rng.choice(SIDES[side])
    if rng.random() < 0.35:                                     # no number: 90
        return _wrap(rng, f"{verb} {where}"), f"turn: {side}"
    deg = rng.choice([10, 15, 20, 30, 45, 60, 90, 120, 135, 180, 270])
    unit = rng.choice(["degrees", "deg", "°", " degrees"]).strip()
    core = rng.choice([f"{verb} {where} {deg} {unit}", f"{verb} {deg} {unit} {where}",
                       f"{verb} {where} by {deg} {unit}"])
    return _wrap(rng, core), f"turn: {side} {deg}"


def ex_unknown(rng):
    return _wrap(rng, rng.choice(CANT)), UNKNOWN


def ex_two_steps(rng):
    """Two commands in one message, in the order asked (never a step NEVER_AFTER forbids)."""
    makers = [ex_text, ex_face, ex_drive, ex_turn, ex_simple(SPIN_FORMS, "spin"),
              ex_simple(MOOD_FORMS, "report_mood"), ex_simple(CLEAR_FORMS, "clear")]
    PLAIN["on"] = True
    try:
        while True:
            (m1, a1), (m2, a2) = rng.choice(makers)(rng), rng.choice(makers)(rng)
            first, second = a1.split(":")[0], a2.split(":")[0]
            if a1 != a2 and second not in NEVER_AFTER.get(first, ()):
                break
    finally:
        PLAIN["on"] = False
    joiner = rng.choice([" then ", " and then ", ", then ", " and after that "])
    return _wrap(rng, m1 + joiner + m2), f"{a1} ; {a2}"


GENERATORS = [  # (maker, how many per 100 examples)
    (ex_text, 13), (ex_face, 20), (ex_simple(CLEAR_FORMS, "clear"), 5),
    (ex_simple(IMU_FORMS, "report_imu", question=True), 5),
    (ex_simple(MOOD_FORMS, "report_mood", question=True), 5),
    (ex_drive, 14), (ex_turn, 10), (ex_simple(SPIN_FORMS, "spin"), 4),
    (ex_simple(STOP_FORMS, "stop"), 3), (ex_unknown, 14), (ex_two_steps, 7),
]


# ---------------------------------------------------------------------------
# Typos (a program, so nobody hand-picks them): one swapped, dropped or doubled
# letter in one ordinary word, never in the words to show or a number
# ---------------------------------------------------------------------------
def add_typo(rng, message, answer):
    protected = set(answer.lower().replace(";", " ").replace(":", " ").split())
    protected |= {"then", "after", "and"}           # the joining words keep their meaning
    words = message.split(" ")
    choices = [i for i, w in enumerate(words) if len(w) >= 4 and w.isalpha() and w.lower() not in protected]
    if not choices:
        return message
    i = rng.choice(choices)
    w, k = words[i], rng.randrange(1, len(words[i]) - 1)
    kind = rng.choice(["swap", "drop", "double"])
    if kind == "swap":
        w = w[:k] + w[k + 1] + w[k] + w[k + 2:]
    elif kind == "drop":
        w = w[:k] + w[k + 1:]
    else:
        w = w[:k] + w[k] + w[k:]
    words[i] = w
    return " ".join(words)


# ---------------------------------------------------------------------------
# The leakage check
# ---------------------------------------------------------------------------
def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def load_protected_rows():
    """Every message in every test, dev, prof and holdout CSV: training must stay away from these."""
    rows = []
    for path in sorted(glob.glob(os.path.join(HERE, "commands*.csv"))):
        with open(path, newline="") as f:
            rows += [(normalize(r["message"]), os.path.basename(path), r["message"]) for r in csv.DictReader(f)]
    return rows


def closeness(a, b):
    """(letter similarity 0..1, word overlap 0..1) of two normalized messages."""
    char = difflib.SequenceMatcher(None, a, b).ratio()
    wa, wb = set(a.split()), set(b.split())
    words = len(wa & wb) / len(wa | wb) if wa | wb else 0.0
    return char, words


def nearest(message, protected):
    """The protected row closest to `message`: (char, words, file, row)."""
    m = normalize(message)
    best = (0.0, 0.0, "", "")
    for norm, path, original in protected:
        char, words = closeness(m, norm)
        if max(char, words) > max(best[0], best[1]):
            best = (char, words, path, original)
    return best


def too_close(char, words):
    return char >= MAX_CHAR_SIMILARITY or words >= MAX_WORD_OVERLAP


# ---------------------------------------------------------------------------
def generate(n, seed, protected):
    rng = random.Random(seed)
    makers = [m for m, w in GENERATORS for _ in range(w)]
    kept, dropped, seen = [], [], set()
    while len(kept) < n:
        message, answer = rng.choice(makers)(rng)
        if rng.random() < 0.2:
            message = add_typo(rng, message, answer)
        if normalize(message) in seen:
            continue
        seen.add(normalize(message))
        # every answer must be something the pet would accept from the model
        assert answer == UNKNOWN or is_command(answer), answer
        assert answer == UNKNOWN or all(s.split(":")[0].strip() in MODEL_ARGUMENTS for s in answer.split(";"))
        assert answer.count(";") < MAX_STEPS
        # Compare both the finished message and the bare phrase (fillers and typos can
        # hide a near-copy), and keep the closer of the two
        full, bare = nearest(message, protected), nearest(LAST_CORE["text"], protected)
        char, words, path, row = max(full, bare, key=lambda t: max(t[0], t[1]))
        record = {"message": message, "answer": answer, "core": LAST_CORE["text"], "near": row, "near_file": path,
                  "char": round(char, 2), "words": round(words, 2)}
        (dropped if too_close(char, words) else kept).append(record)
    return kept, dropped


def to_chat(record):
    """The exact chat the pet sends, plus the right answer (mlx-lm "chat" format)."""
    return {"messages": build_messages(record["message"]) + [{"role": "assistant", "content": record["answer"]}]}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=193)
    parser.add_argument("--out", default=os.path.join(PROJECT, "training", "train.jsonl"))
    parser.add_argument("--no-split", action="store_true", help="write all examples to --out (no valid.jsonl)")
    args = parser.parse_args()

    protected = load_protected_rows()
    kept, dropped = generate(args.n, args.seed, protected)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    random.Random(args.seed).shuffle(kept)
    split = len(kept) if args.no_split else int(len(kept) * 0.9)
    with open(args.out, "w") as f:
        for r in kept[:split]:
            f.write(json.dumps(to_chat(r)) + "\n")
    if not args.no_split:
        with open(os.path.join(os.path.dirname(args.out), "valid.jsonl"), "w") as f:
            for r in kept[split:]:
                f.write(json.dumps(to_chat(r)) + "\n")
    with open(os.path.splitext(args.out)[0] + "_examples.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(kept[0]))
        w.writeheader()
        w.writerows(kept)

    print(f"{len(kept)} examples kept, {len(dropped)} dropped as too close to a test/dev row "
          f"(compared with {len(protected)} rows)")
    by = {}
    for r in kept:
        key = "two steps" if ";" in r["answer"] else r["answer"].split(":")[0]
        by[key] = by.get(key, 0) + 1
    print("by answer:", dict(sorted(by.items(), key=lambda kv: -kv[1])))


if __name__ == "__main__":
    main()
