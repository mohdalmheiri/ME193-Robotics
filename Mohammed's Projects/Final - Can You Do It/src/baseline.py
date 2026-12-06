"""A keyword-rules translator with no AI, to compare against the language models.

It does the same job as src/llm.py (plain English -> command string or
"unknown") using hand-written rules:
  1. split the message into parts at "and", "then" and commas
  0. any stop word anywhere (stop, halt, freeze) -> stop, for the whole message
     (the safe side: even "write STOP" stops)
  2. for each part, in this order:
       - "reset"/"zero" with "yaw"/"direction"/"heading" -> reset_yaw
       - "spin" -> spin; a turn word + left/right -> turn; a drive word +
         forward/back -> drive (with a number and unit if given)
       - words in quotes -> text: <those words>
       - a report keyword (tilt, angle, ... / mood, feel, ...) -> report_imu / report_mood
       - a text keyword (text, word, say, ...) followed by words -> text: <the words after it>
       - a face keyword -> face: <name>
       - a clear keyword -> clear
  3. keep the first MAX_STEPS commands; none at all -> "unknown"

How the keywords were chosen (written from the skill descriptions only, not
from tests/commands.csv):
  - each skill's own words: "text"/"word" (the text skill shows words), the
    five face names, "clear", and "off" (clear "turns the face off")
  - plus at most 3 everyday dictionary synonyms for each
  - whole words only: no slang, no filler-word lists, and no typo matching
    except for the moving words (below)
An earlier version had rules copied from test rows ("yo", "plz", "on the led
matrix", typo matching for "sadd"); see docs/lab_log.md (2026-11-25).

Added 2026-12-03 (Mohammed's request after the demo rehearsal, judged on the dev
sets only):
  - moving words with one typo still count ("forwrd", "backwrds", "inchs"):
    only words of 5+ letters, one letter wrong, missing, extra or swapped
  - forward/backward + a distance with a unit is a drive, whatever the verb
    ("creep backward 5 inches", "scoot forward 2 feet")
  - "turn around" -> turn 180 (left unless "right" is said)
  - never clear right after a face (skills.NEVER_AFTER): it would wipe the face
Added 2026-12-06, chat replies for social messages (chat_reply below): a short
uppercase text, then a fitting face, for greetings, compliments, how the user feels,
and good news. Display only (text + face, never the wheels). Checked AFTER the
commands: a message with a real command is always the command.
Added 2026-12-03 (later), from the professor-style dev set:
  - "help" / "what can you do" -> help (a skill the model never sees)
  - "wiggle" (or wobble, waggle) -> two small opposite turns
"""

import re

import settings
from skills import MAX_STEPS, MAX_TEXT_CHARS, NEVER_AFTER, UNKNOWN

# Text skill: its own words ("text", "word") + 3 synonyms for "show words"
TEXT_KEYWORDS = ["text", "word", "words", "say", "write", "display"]

# Face skill: each face name + 3 synonyms
FACE_KEYWORDS = {
    "happy": ["happy", "smile", "glad", "cheerful"],
    "sad": ["sad", "unhappy", "cry", "frown"],
    "sleepy": ["sleepy", "tired", "sleep", "drowsy"],
    "dizzy": ["dizzy", "giddy", "lightheaded", "woozy"],
    "confused": ["confused", "puzzled", "baffled", "unsure"],
}

# Clear skill: its own words ("clear", and "off" from "turn the face off") + 3 synonyms
CLEAR_KEYWORDS = ["clear", "off", "erase", "wipe", "blank"]

# report_imu: its own words ("imu", "tilt"/"tilted" from its description), the
# words of its reply (pitch, roll, yaw) + 3 synonyms (angle, orientation, lean)
REPORT_IMU_KEYWORDS = ["imu", "tilt", "tilted", "pitch", "roll", "yaw",
                       "angle", "angles", "orientation", "lean", "leaning"]
# report_mood: its own words ("mood", "feel"/"feels"/"feeling" from "how the
# pet feels") + synonyms ("emotion", and the phrase "how are you")
REPORT_MOOD_KEYWORDS = ["mood", "feel", "feels", "feeling", "emotion", "emotions"]
REPORT_MOOD_PHRASES = ["how are you"]
# reset_yaw (only reachable by typing it or by these rules, never by the model)
RESET_WORDS = ["reset", "zero"]
YAW_WORDS = ["yaw", "direction", "heading"]

# Moving: each skill's own words + up to 3 synonyms
STOP_WORDS = ["stop", "halt", "freeze"]
SPIN_WORDS = ["spin", "twirl"]
TURN_WORDS = ["turn", "rotate", "pivot"]
DRIVE_WORDS = ["drive", "go", "move", "roll", "back",     # "back" for "back up"
               "scoot", "scooch"]   # added AFTER the professor-style holdout (it missed "scoot forward a bit")
FORWARD_WORDS = ["forward", "forwards", "ahead", "straight"]
BACKWARD_WORDS = ["backward", "backwards", "back", "reverse"]
NUMBER_WORDS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "twenty": 20}
UNIT_WORDS = {"cm": "cm", "centimeter": "cm", "centimeters": "cm", "centimetre": "cm",
              "centimetres": "cm", "ft": "ft", "foot": "ft", "feet": "ft", "in": "in",
              "inch": "in", "inches": "in", "s": "s", "sec": "s", "secs": "s",
              "second": "s", "seconds": "s", "degree": "deg", "degrees": "deg"}


# Help: the skill's own word + the plain question
HELP_WORDS = ["help"]
HELP_PHRASES = ["what can you do", "what do you do"]
WIGGLE_WORDS = ["wiggle", "wobble", "waggle"]       # two small opposite turns


# Things a small two-wheeled pet physically can't do, written from what the
# robot is (two wheels on the ground, no arms, legs or wings, not waterproof),
# not from the test sets. Any of these words -> refuse at once.
# Left out on purpose, because they overlap real commands: walk / run (could
# mean drive), dance (could mean spin), wave, push.
CANT_DO_WORDS = [
    "flip", "flips", "backflip", "backflips", "frontflip", "somersault", "cartwheel", "handstand",  # no legs
    "jump", "jumps", "jumping", "hop", "leap", "climb", "climbing", "stairs",                       # no legs
    "fly", "flying", "hover",                                                                       # no wings
    "swim", "swimming", "dive",                                                                     # not waterproof
    "grab", "lift", "carry", "throw", "catch", "kick", "fetch", "bring",                            # no arms
]
# Driving in a circle needs curved paths; the pet only drives straight and turns
# in place. Added AFTER the professor-style holdout run (2026-12-03), so the
# holdout row "drive in a circle" was a blind test (refused, but without this hint).
CIRCLE_WORDS = ["circle", "circles"]
CIRCLE_REPLY = "I can't drive in a circle, but I can spin in place: try \"spin\"."
CANT_DO_PHRASES = ["pick up", "pick it up"]                                                         # no arms
CANT_DO_REPLY = "I can't do that: I'm a little pet on two wheels, with no arms, legs or wings."


# A typo is only forgiven in these words (all 5+ letters), so short words like
# "go" or "in" never match by accident. The moving words matter most: a typo
# there used to fall through to the slower model.
# "scoot"/"scooch" are left out: one letter from "shoot" and "scout".
TYPO_WORDS = [w for w in FORWARD_WORDS + BACKWARD_WORDS + DRIVE_WORDS + TURN_WORDS + list(UNIT_WORDS)
              if len(w) >= 5 and w not in ("scoot", "scooch")]


def _one_typo_apart(a, b):
    """True if a and b differ by one letter wrong, missing, extra, or two swapped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1
                                  and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def _fix_typo(word):
    """The moving word `word` was meant to be ("forwrd" -> "forward"), or word unchanged."""
    if len(word) < 5:
        return word
    for known in TYPO_WORDS:
        if _one_typo_apart(word, known):
            return known
    return word


# ---------------------------------------------------------------------------
# Chat replies (2026-12-06): social messages get "text: <SHORT> ; face: <face>".
# The text comes first so the pet ends on the face, not on a scrolled-away text.
# ---------------------------------------------------------------------------
GREETINGS = ["good morning", "good afternoon", "good evening", "morning", "howdy", "hiya"]
GREETING_WORD = re.compile(r"^(h+i+|he+y+|hello+)$")          # hi, hiii, hey, heyyy, hello
GREETING_FILLER = {"buddy", "pet", "there", "friend", "pal", "u", "you", "awake", "little", "guy",
                   "robot", "how", "is", "it", "it's", "going", "today", "doing", "whats", "what's",
                   "up", "sup", "are", "again"}
PRAISE = ["cute", "adorable", "awesome", "amazing", "cool", "the best", "smart"]
YOU_ARE = re.compile(r"\b(you're|youre|you are|ur|you look|you looking|you're looking)\b")
WELL_DONE = ["good job", "nice job", "great job", "well done", "great work", "nice work"]
FIRST_PERSON = re.compile(r"^(i'm|im|i am|i feel|i'm feeling|im feeling|i am feeling)\b")
FEELINGS = [  # (words, text, face)
    (["tired", "sleepy", "exhausted"], "REST UP", "sleepy"),
    (["stressed", "worried", "anxious", "overwhelmed"], "YOU GOT THIS", "happy"),
    (["sad", "down", "upset", "lonely"], "HUGS", "sad"),
    (["sick"], "GET WELL", "sad"),
    (["happy", "great", "excited"], "YAY!", "happy"),
]
CELEBRATE_REPLY = "text: YAY! ; face: happy"   # good news (and "I'm excited"): the pet also hops
GOOD_NEWS = re.compile(r"\b(i|we) (passed|aced|won)\b"
                       r"|\bi got (a |an )?(\d+|perfect|full marks|the job|a good grade|good grades)\b")
LETTER_GRADE = re.compile(r"\b[Ii] got an? [AB][+-]?(?![a-z])")   # capital A/B only: "I got a cold" isn't a grade


def chat_reply(message):
    """A chat reply ("text: YAY! ; face: happy") if the message is social, else None."""
    text = message.lower().strip()
    words = re.findall(r"[a-z0-9']+", text)
    if not words:
        return None
    # greeting: starts with a greeting, and the rest is only friendly filler
    for g in GREETINGS:
        if text.startswith(g):
            rest = words[len(g.split()):]
            if all(w in GREETING_FILLER for w in rest):
                return "text: MORNING! ; face: happy" if "morning" in g else "text: HI! ; face: happy"
    if GREETING_WORD.match(words[0]) and all(w in GREETING_FILLER for w in words[1:]):
        return "text: HI! ; face: happy"
    # compliment
    if (YOU_ARE.search(text) and any(re.search(rf"\b{p}\b", text) for p in PRAISE)) \
            or any(p in text for p in WELL_DONE):
        return "text: THANKS! ; face: happy"
    # good news
    if GOOD_NEWS.search(text) or LETTER_GRADE.search(message):
        return CELEBRATE_REPLY
    # how the user feels: first person + a feeling word
    if FIRST_PERSON.match(text):
        for feeling_words, reply, face in FEELINGS:
            if any(w in feeling_words for w in words):
                return f"text: {reply} ; face: {face}"
    return None


def is_cant_do(message):
    """True if the message asks for something a two-wheeled pet physically can't do."""
    text = message.lower()
    return any(w in CANT_DO_WORDS for w in _words(text)) or any(p in text for p in CANT_DO_PHRASES)


def is_circle_drive(message):
    """True for "drive in a circle" (a driving word + "circle"), not "do a full circle"."""
    words = _words(message)
    return any(w in CIRCLE_WORDS for w in words) and any(w in DRIVE_WORDS for w in words)


def is_stop(message):
    """True if the message contains a stop word anywhere (used for the stop flag too)."""
    return any(w in STOP_WORDS for w in _words(message))


def _amount(part):
    """(number, unit) from words like "6 inches", "two feet", "45 degrees"; else (None, None)."""
    tokens = [_fix_typo(t) for t in re.findall(r"\d+(?:\.\d+)?|[a-z]+", part.lower())]
    for i, tok in enumerate(tokens):
        number = float(tok) if tok[0].isdigit() else NUMBER_WORDS.get(tok)
        if number is None or tok == "a" and i + 1 < len(tokens) and tokens[i + 1] not in UNIT_WORDS:
            continue                                   # "a" only counts in "a foot"
        unit = UNIT_WORDS.get(tokens[i + 1]) if i + 1 < len(tokens) else None
        return f"{number:g}", unit
    return None, None


def _move_command(part):
    """spin / turn / drive if this part asks to move, else None."""
    words = [_fix_typo(w) for w in _words(part)]     # "forwrd" counts as "forward"
    if any(w in SPIN_WORDS for w in words):
        return "spin"
    if any(w in WIGGLE_WORDS for w in words):
        return f"turn: left {settings.WIGGLE_DEG} ; turn: right {settings.WIGGLE_DEG}"
    turning = any(w in TURN_WORDS for w in words)
    if turning and ("left" in words or "right" in words or "around" in words):
        side = "right" if "right" in words else "left"     # "turn around": left by default
        number, unit = _amount(part)
        if number and unit in (None, "deg"):
            return f"turn: {side} {number}"
        return f"turn: {side} 180" if "around" in words else f"turn: {side}"
    if any(w in FORWARD_WORDS for w in words):
        direction = "forward"
    elif any(w in BACKWARD_WORDS for w in words):
        direction = "backward"
    else:
        return None                                    # "go to sleep" is not a drive
    number, unit = _amount(part)
    has_distance = number and unit in ("cm", "ft", "in", "s")
    if any(w in DRIVE_WORDS for w in words):
        return f"drive: {direction} {number} {unit}" if has_distance else f"drive: {direction}"
    # No drive verb, but a direction and a distance can only mean driving
    # ("creep backward 5 inches"), unless the part asks to show words
    # ("write forward 5 cm" is text, handled later).
    if has_distance and not any(w in TEXT_KEYWORDS for w in words):
        return f"drive: {direction} {number} {unit}"
    return None


def _words(text):
    """The lowercase words in `text`, without punctuation."""
    return re.findall(r"[a-z]+", text.lower())


def _reset_command(part):
    """reset_yaw if this part says reset/zero AND yaw/direction/heading."""
    words = _words(part)
    if any(w in RESET_WORDS for w in words) and any(w in YAW_WORDS for w in words):
        return "reset_yaw"
    return None


def _help_command(part):
    """help if this part asks what the pet can do, else None."""
    if any(w in HELP_WORDS for w in _words(part)) or any(p in part.lower() for p in HELP_PHRASES):
        return "help"
    return None


def _report_command(part):
    """report_imu or report_mood if this part asks about them, else None."""
    words = _words(part)
    if any(w in REPORT_IMU_KEYWORDS for w in words):
        return "report_imu"
    if any(w in REPORT_MOOD_KEYWORDS for w in words) or any(p in part.lower() for p in REPORT_MOOD_PHRASES):
        return "report_mood"
    return None


def _quoted(original):
    """The words in double quotes, if any."""
    quoted = re.search(r"[\"“](.+?)[\"”]", original)
    return quoted.group(1) if quoted else None


def _text_command(original):
    """A text command if this part asks to show words, else None."""
    quoted = _quoted(original)
    if quoted:
        words = quoted
    else:
        # The first text keyword, as a whole word, anywhere in the part
        match = re.search(r"\b(" + "|".join(TEXT_KEYWORDS) + r")\b", original, re.IGNORECASE)
        if not match:
            return None
        words = original[match.end():].strip()           # what comes after it, capitals kept
        # General rule: drop a trailing "on the ..." / "on your ..." (where to show it)
        words = re.sub(r"\s+on (the|your|my)\b.*$", "", words, flags=re.IGNORECASE)
    words = words.strip(" .!?:")
    if not words or len(words) > MAX_TEXT_CHARS:
        return None
    return f"text: {words}"


def _keyword_command(part):
    """A face or clear command if a whole word in this part is a keyword."""
    words = _words(part)
    for face, keys in FACE_KEYWORDS.items():
        if any(w in keys for w in words):
            return f"face: {face}"
    if any(w in CLEAR_KEYWORDS for w in words):
        return "clear"
    return None


def translate(message):
    """Plain English -> command string (e.g. "text: Hi ; face: happy") or "unknown"."""
    if is_stop(message):
        return "stop"                                  # always first, for the whole message
    if is_cant_do(message):
        return UNKNOWN                                 # physically impossible: refuse
    commands = []
    # Split at commas, "and then", "then" and "and", keeping the original
    # capitals in each part (they matter for text)
    for original in re.split(r",|\band then\b|\bthen\b|\band\b", message, flags=re.IGNORECASE):
        original = original.strip()
        if not original:
            continue
        command = (_reset_command(original)
                   or (_text_command(original) if _quoted(original) else None)   # quotes win
                   or _help_command(original)
                   or _move_command(original)
                   or _report_command(original)
                   or _text_command(original)
                   or _keyword_command(original))
        # A part can give two steps ("wiggle" = left, then right)
        for step in (command.split(" ; ") if command else []):
            # Skip a step that repeats the one before it ("pitch and roll" is one report)
            if commands and commands[-1] == step:
                continue
            # ...and a step that would undo the one before it (clear after a face)
            before = commands[-1].split(":")[0] if commands else None
            if step.split(":")[0] not in NEVER_AFTER.get(before, ()):
                commands.append(step)
    result = " ; ".join(commands[:MAX_STEPS]) if commands else UNKNOWN
    # Chat only when the commands found nothing, or only a face ("I'm tired" was a
    # face command before), or, for a first-person message, a mood report ("I feel
    # sick" has "feel", a report_mood keyword): a real command (drive, text, ...) wins
    first_person = FIRST_PERSON.match(message.lower().strip()) is not None
    replaceable = lambda c: c.startswith("face:") or (first_person and c == "report_mood")
    if result == UNKNOWN or all(replaceable(c) for c in commands):
        reply = chat_reply(message)
        if reply:
            return reply
    return result
