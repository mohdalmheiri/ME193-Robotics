"""The pet's skills and the whitelist that guards them.

A command is a short message such as "text: Hi" (skill name, a colon, then
the skill's argument). Up to MAX_STEPS commands can be joined with ";", for
example "text: Hi ; face: happy", and they run in order. The pet can only
ever run the skills listed in SKILLS. Anything else gets a polite refusal and
the confused face, never an error.

The language model (src/llm.py) turns plain English into one of these command
strings, or "unknown". Its output goes through run_command() just like a
typed command, so even a confused model can only run whitelisted skills.

The skills don't touch the hardware themselves. Each one returns an Action
(what to show), and pet.py plays it on the matrix. That keeps this file
testable on any laptop without a matrix.
"""

import re
from dataclasses import dataclass, field

import settings
from faces import FACES, face_frame
from font import FONT, text_frames

MAX_MESSAGE_CHARS = 100     # longer messages are refused before parsing
MAX_TEXT_CHARS = 40         # longest text the "text" skill will scroll
MAX_STEPS = 2               # most commands allowed in one message
STEP_SEPARATOR = ";"        # joins steps: "text: Hi ; face: happy"
TEXT_HOLD_SECONDS = 2.0     # how long short text stays before the face returns
CONFUSED_SECONDS = 2.0      # how long the confused face shows on a refusal

DONE_REPLY = "I am done"
UNKNOWN = "unknown"         # what the model answers when no skill fits

# Characters the "text" skill accepts: everything the font can draw, plus
# lowercase (drawn as capitals). Not ";" (it separates steps) and not '"'.
TEXT_CHARS = sorted(set("".join(FONT)) | set("abcdefghijklmnopqrstuvwxyz"))


@dataclass
class Action:
    """What the pet should do for one command.

    frames:   (frame, seconds) pairs to play now, in order.
    new_mood: the face to keep showing afterwards ("blank" = all off).
              None means "go back to whatever face was showing before".
    special:  something only pet.py can do, because it needs the live sensor,
              mood or motors: "report_imu", "report_mood", "reset_yaw",
              "help", "drive", "turn", "spin" or "stop". The skill itself stays a pure
              function (easy to test); pet.py does the live part.
    params:   the numbers for a special, worked out here (e.g. how long to drive).
    """
    frames: list = field(default_factory=list)
    new_mood: str | None = None
    special: str | None = None
    params: dict = field(default_factory=dict)


class Refusal(Exception):
    """Raised for a command the pet won't run; the message is the polite reply."""


# ---------------------------------------------------------------------------
# The skills: each takes the argument string and returns an Action
# ---------------------------------------------------------------------------
def skill_text(argument):
    """text: <words>  shows the words, then goes back to the current face."""
    if not argument:
        raise Refusal('What should I say? Try "text: Hi".')
    if len(argument) > MAX_TEXT_CHARS:
        raise Refusal(f"That's too long for my face. Please keep text under {MAX_TEXT_CHARS} characters.")
    return Action(frames=text_frames(argument, hold=TEXT_HOLD_SECONDS))


def skill_face(argument):
    """face: <name>  changes the pet's face and keeps it."""
    name = argument.lower()
    if name not in FACES:
        raise Refusal(f"I don't know that face. I can be: {', '.join(FACES)}.")
    return Action(new_mood=name)


def skill_clear(argument):
    """clear  turns every pixel off."""
    return Action(new_mood="blank")


def skill_report_imu(argument):
    """report_imu  replies with the pet's tilt (pitch, roll) and turn (yaw)."""
    return Action(special="report_imu")


def skill_report_mood(argument):
    """report_mood  replies with how the pet feels."""
    return Action(special="report_mood")


def skill_help(argument):
    """help  replies with what the pet can do (for "what can you do?")."""
    return Action(special="help")


def skill_reset_yaw(argument):
    """reset_yaw  makes the pet's current direction the new "0 degrees"."""
    return Action(special="reset_yaw")


# ---------------------------------------------------------------------------
# Moving (the wheels). The model only WRITES the number and unit ("2 ft");
# Python does every conversion and applies the safety caps here.
# ---------------------------------------------------------------------------
CM_PER_UNIT = {"cm": 1.0, "ft": 30.48, "in": 2.54}     # "s" (seconds) is handled apart
DRIVE_RE = re.compile(r"^(forward|backward)(?:\s+(\d+(?:\.\d+)?)\s*(cm|ft|in|s))?$")
TURN_RE = re.compile(r"^(left|right)(?:\s+(\d+(?:\.\d+)?))?$")


def _number(text):
    """ "2.0" -> "2", "2.5" -> "2.5" (for readable replies and fair comparisons)."""
    return f"{float(text):g}"


def plan_drive(argument):
    """drive: <forward|backward> [<number> <cm|ft|in|s>]  ->  the drive's numbers.

    Distance becomes a driving time (cm / CM_PER_S, the measured speed), because
    the motors have no encoders. Then both caps apply: MAX_DRIVE_CM and
    MAX_DRIVE_S. A bigger request drives the cap, and the reply says so.
    """
    m = DRIVE_RE.match(argument.lower())
    if not m:
        raise Refusal('I drive like this: "drive: forward 20 cm" (units: cm, ft, in, s).')
    direction, number, unit = m.groups()
    if number is None:                                  # "drive: forward" = the default distance
        number, unit = str(settings.DEFAULT_DRIVE_CM), "cm"
    amount = float(number)
    if amount <= 0:
        raise Refusal("That's not a distance I can drive. "
                      'I drive like this: "drive: forward 20 cm" (units: cm, ft, in, s).')
    if unit == "s":
        seconds, asked_cm = amount, amount * settings.CM_PER_S
    else:
        asked_cm = amount * CM_PER_UNIT[unit]
        seconds = asked_cm / settings.CM_PER_S
    max_seconds = min(settings.MAX_DRIVE_S, settings.MAX_DRIVE_CM / settings.CM_PER_S)
    capped = seconds > max_seconds
    seconds = min(seconds, max_seconds)
    return {"direction": 1 if direction == "forward" else -1, "seconds": seconds,
            "asked": f"{_number(number)} {unit}", "capped": capped}


def plan_turn(argument):
    """turn: <left|right> [<degrees>]  ->  signed degrees (left = positive), capped."""
    m = TURN_RE.match(argument.lower())
    if not m:
        raise Refusal('I turn like this: "turn: left 90".')
    direction, number = m.groups()
    degrees = float(number) if number is not None else float(settings.DEFAULT_TURN_DEG)
    if degrees <= 0:
        raise Refusal("That's not an angle I can turn. I turn like this: \"turn: left 90\".")
    capped = degrees > settings.MAX_TURN_DEG
    degrees = min(degrees, settings.MAX_TURN_DEG)
    return {"degrees": degrees if direction == "left" else -degrees, "capped": capped}


def skill_drive(argument):
    """drive: forward 20 cm / backward 2 ft / forward 3 s  drives straight."""
    return Action(special="drive", params=plan_drive(argument))


def skill_turn(argument):
    """turn: left 90 / right  turns in place (stopped by the gyro, not by timing)."""
    return Action(special="turn", params=plan_turn(argument))


def skill_spin(argument):
    """spin  turns all the way around, then looks dizzy."""
    return Action(special="spin", params={"degrees": float(settings.MAX_TURN_DEG)})


def skill_stop(argument):
    """stop  stops the wheels (they also stop by themselves after every move)."""
    return Action(special="stop")


def canonical_step(step):
    """One step in a standard form, so equal commands compare equal:
    "turn: left" == "turn: left 90", "drive: forward" == "drive: forward 20 cm",
    "drive: forward 2.0 ft" == "drive: forward 2 ft". Other steps are unchanged."""
    name, argument = parse_command(step)
    if name == "drive":
        m = DRIVE_RE.match(argument.lower())
        if m:
            direction, number, unit = m.groups()
            if number is None:
                number, unit = str(settings.DEFAULT_DRIVE_CM), "cm"
            return f"drive: {direction} {_number(number)} {unit}"
    if name == "turn":
        m = TURN_RE.match(argument.lower())
        if m:
            direction, number = m.groups()
            return f"turn: {direction} {_number(number or settings.DEFAULT_TURN_DEG)}"
    return step.strip()


# THE WHITELIST: skill name -> function. Nothing outside this dict can run.
SKILLS = {
    "text": skill_text,
    "face": skill_face,
    "clear": skill_clear,
    "report_imu": skill_report_imu,
    "report_mood": skill_report_mood,
    "reset_yaw": skill_reset_yaw,
    "help": skill_help,
    "drive": skill_drive,
    "turn": skill_turn,
    "spin": skill_spin,
    "stop": skill_stop,
}


class Pattern:
    """An argument with a fixed shape, for the grammar (gbnf) and the prompt (usage).
    "num" in gbnf is a number like 2, 45 or 2.5 (defined in llm.build_grammar)."""

    def __init__(self, gbnf, usage):
        self.gbnf = gbnf
        self.usage = usage


# What argument each skill takes. The model's grammar and prompt are built
# from this (src/llm.py), so adding a skill or a face updates them too.
#   "words"   free text made of TEXT_CHARS, up to MAX_TEXT_CHARS long
#   a list    exactly one of these words
#   a Pattern a fixed shape (direction, number, unit)
#   None      no argument
ARGUMENTS = {
    "text": "words",
    "face": list(FACES),
    "clear": None,
    "report_imu": None,
    "report_mood": None,
    "reset_yaw": None,
    "help": None,
    "drive": Pattern('("forward" | "backward") (" " num " " ("cm" | "ft" | "in" | "s"))?',
                     "<forward|backward> [<number> <cm|ft|in|s>]"),
    "turn": Pattern('("left" | "right") (" " num)?', "<left|right> [<degrees>]"),
    "spin": None,
    "stop": None,
}
assert set(ARGUMENTS) == set(SKILLS), "every skill needs an ARGUMENTS entry"

# One line per skill for the model's prompt (the first three are worded
# exactly as before the IMU skills were added)
DESCRIPTIONS = {
    "text": f"show up to {MAX_TEXT_CHARS} characters of text",
    "face": f"show a face: {', '.join(FACES)}",
    "clear": "turn the face off",
    "report_imu": "report how the pet is tilted and turned",
    "report_mood": "say how the pet feels",
    "reset_yaw": "make the current direction 0 degrees",
    "help": "list what the pet can do",
    "drive": f"drive straight; s = seconds; no number = {settings.DEFAULT_DRIVE_CM} cm",
    "turn": f"turn in place by this many degrees; no number = {settings.DEFAULT_TURN_DEG}",
    "spin": "turn all the way around, then look dizzy",
    "stop": "stop moving",
}
assert set(DESCRIPTIONS) == set(SKILLS), "every skill needs a description"

# Skills the language model may NOT choose (not in its grammar or prompt).
# reset_yaw is only reachable by typing it or through the keyword rules: a
# misunderstood message should never silently reset the pet's direction.
# help is reached through the keyword rules ("what can you do?") or by typing
# it; keeping it out of the model leaves the prompt and grammar unchanged.
HIDDEN_FROM_MODEL = {"reset_yaw", "help"}
MODEL_ARGUMENTS = {k: v for k, v in ARGUMENTS.items() if k not in HIDDEN_FROM_MODEL}

# Steps that must never come right after another step in one command, because
# they would undo it: "face: sad ; clear" shows the face and wipes it at once.
# The model's grammar (llm.build_grammar) and the keyword rules
# (baseline.translate) both follow this. A command typed exactly is still run
# as typed: that's the user's own choice.
NEVER_AFTER = {"face": {"clear"}}

# What the pet says it can do, used in refusals
CAN_DO = (f"I can show text, make a face ({', '.join(FACES)}), clear my face, "
          "tell you my tilt or my mood, drive, turn, spin or stop.")
# The help skill's reply: the same list, friendly, without "Sorry"
HELP_REPLY = ("Here's what I can do: " + CAN_DO.removeprefix("I can ")
              + ' Try "drive forward" or "text: Hi".')


# ---------------------------------------------------------------------------
# Parsing and running a command
# ---------------------------------------------------------------------------
def parse_command(message):
    """Split "name: argument" into ("name", "argument").

    The name is lowercased so "TEXT: Hi" works too. The argument keeps its
    case. A message with no colon (like "clear") has an empty argument.
    """
    name, _, argument = message.partition(":")   # split at the FIRST colon only
    return name.strip().lower(), argument.strip()


def split_steps(message):
    """ "text: Hi ; face: happy"  ->  ["text: Hi", "face: happy"] """
    return [step.strip() for step in message.split(STEP_SEPARATOR)]


def plan(message):
    """Check a whole message and build its Actions, without running anything.

    Every step is checked first, so if the second half is bad, the first
    half doesn't run either. Raises Refusal with a polite reply if anything
    is wrong.
    """
    message = message.strip()
    if not message:
        raise Refusal('I got an empty message. Try "text: Hi".')
    if len(message) > MAX_MESSAGE_CHARS:
        raise Refusal("That message is too long for me.")
    if message.lower() == UNKNOWN:                # the model's "no skill fits" answer
        raise Refusal(f"Sorry, I can't do that. {CAN_DO}")

    steps = split_steps(message)
    if len(steps) > MAX_STEPS:
        raise Refusal(f"I can only do {MAX_STEPS} things at a time.")

    actions = []
    for step in steps:
        name, argument = parse_command(step)
        skill = SKILLS.get(name)                  # None if it's not on the whitelist
        if skill is None:
            shown = name[:20]                     # don't echo back a huge name
            raise Refusal(f'Sorry, I can\'t do "{shown}". {CAN_DO}')
        actions.append(skill(argument))           # a bad argument raises Refusal here
    return actions


def is_command(message):
    """True if `message` is already a valid command (then the model isn't needed)."""
    try:
        plan(message)
        return True
    except Refusal:
        return False
    except Exception:
        return False


def refusal_actions():
    """The confused face for a moment, then the pet's normal face."""
    return [Action(frames=[(face_frame("confused"), CONFUSED_SECONDS)])]


def run_command(message):
    """Check one incoming message against the whitelist and plan it.

    Returns (list of Actions to play in order, reply text). Never raises:
    anything that goes wrong becomes a refusal, so one bad message can't
    crash the pet.
    """
    try:
        return plan(message), DONE_REPLY
    except Refusal as r:                          # not allowed, or a bad argument
        return refusal_actions(), str(r)
    except Exception as e:                        # a bug in a skill: report it, don't crash
        print(f"Command {message!r} failed: {e!r}")
        return refusal_actions(), "Sorry, something went wrong while I was doing that."
