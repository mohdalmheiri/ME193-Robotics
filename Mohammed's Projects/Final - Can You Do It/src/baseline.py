"""A keyword-rules translator with no AI, to compare against the language models.

It does the same job as src/llm.py (plain English -> command string or
"unknown") using hand-written rules:
  1. split the message into parts at "and", "then" and commas
  2. for each part, in this order:
       - words in quotes -> text: <those words>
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


def _words(text):
    """The lowercase words in `text`, without punctuation."""
    return re.findall(r"[a-z]+", text.lower())


def _text_command(original):
    """A text command if this part asks to show words, else None."""
    quoted = re.search(r"[\"“](.+?)[\"”]", original)     # words in double quotes
    if quoted:
        words = quoted.group(1)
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
    commands = []
    # Split at commas, "and then", "then" and "and", keeping the original
    # capitals in each part (they matter for text)
    for original in re.split(r",|\band then\b|\bthen\b|\band\b", message, flags=re.IGNORECASE):
        original = original.strip()
        if not original:
            continue
        command = _text_command(original) or _keyword_command(original)
        if command:
            commands.append(command)
    if not commands:
        return UNKNOWN
    return " ; ".join(commands[:MAX_STEPS])
