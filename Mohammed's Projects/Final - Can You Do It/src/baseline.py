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
  - whole words only: no typo matching, no slang, no filler-word lists
An earlier version had rules copied from test rows ("yo", "plz", "on the led
matrix", typo matching for "sadd"); see docs/lab_log.md (2026-11-25).
"""

import re

from skills import MAX_STEPS, MAX_TEXT_CHARS, UNKNOWN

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
DRIVE_WORDS = ["drive", "go", "move", "roll", "back"]     # "back" for "back up"
FORWARD_WORDS = ["forward", "forwards", "ahead", "straight"]
BACKWARD_WORDS = ["backward", "backwards", "back", "reverse"]
NUMBER_WORDS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "twenty": 20}
UNIT_WORDS = {"cm": "cm", "centimeter": "cm", "centimeters": "cm", "centimetre": "cm",
              "centimetres": "cm", "ft": "ft", "foot": "ft", "feet": "ft", "in": "in",
              "inch": "in", "inches": "in", "s": "s", "sec": "s", "secs": "s",
              "second": "s", "seconds": "s", "degree": "deg", "degrees": "deg"}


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
CANT_DO_PHRASES = ["pick up", "pick it up"]                                                         # no arms
CANT_DO_REPLY = "I can't do that: I'm a little pet on two wheels, with no arms, legs or wings."


def is_cant_do(message):
    """True if the message asks for something a two-wheeled pet physically can't do."""
    text = message.lower()
    return any(w in CANT_DO_WORDS for w in _words(text)) or any(p in text for p in CANT_DO_PHRASES)


def is_stop(message):
    """True if the message contains a stop word anywhere (used for the stop flag too)."""
    return any(w in STOP_WORDS for w in _words(message))


def _amount(part):
    """(number, unit) from words like "6 inches", "two feet", "45 degrees"; else (None, None)."""
    tokens = re.findall(r"\d+(?:\.\d+)?|[a-z]+", part.lower())
    for i, tok in enumerate(tokens):
        number = float(tok) if tok[0].isdigit() else NUMBER_WORDS.get(tok)
        if number is None or tok == "a" and i + 1 < len(tokens) and tokens[i + 1] not in UNIT_WORDS:
            continue                                   # "a" only counts in "a foot"
        unit = UNIT_WORDS.get(tokens[i + 1]) if i + 1 < len(tokens) else None
        return f"{number:g}", unit
    return None, None


def _move_command(part):
    """spin / turn / drive if this part asks to move, else None."""
    words = _words(part)
    if any(w in SPIN_WORDS for w in words):
        return "spin"
    if any(w in TURN_WORDS for w in words) and ("left" in words or "right" in words):
        side = "left" if "left" in words else "right"
        number, unit = _amount(part)
        return f"turn: {side} {number}" if number and unit in (None, "deg") else f"turn: {side}"
    if any(w in DRIVE_WORDS for w in words):
        if any(w in FORWARD_WORDS for w in words):
            direction = "forward"
        elif any(w in BACKWARD_WORDS for w in words):
            direction = "backward"
        else:
            return None                                # "go to sleep" is not a drive
        number, unit = _amount(part)
        if number and unit in ("cm", "ft", "in", "s"):
            return f"drive: {direction} {number} {unit}"
        return f"drive: {direction}"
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
                   or _move_command(original)
                   or _report_command(original)
                   or _text_command(original)
                   or _keyword_command(original))
        # Skip a step that repeats the one before it ("pitch and roll" is one report)
        if command and (not commands or commands[-1] != command):
            commands.append(command)
    if not commands:
        return UNKNOWN
    return " ; ".join(commands[:MAX_STEPS])
