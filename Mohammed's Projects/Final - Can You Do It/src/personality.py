"""The pet's personality: blinking, getting sleepy, and greeting you.

Simple timers, all settings in settings.py. This class only DECIDES what face
to show; it never waits or sleeps. pet.py asks it about 10 times a second
while no message is waiting, and draws only when the answer changes. A
message is always handled first, so the personality can never delay a command.

Which face shows (most important first):
  1. a command's result, for COMMAND_HOLD_S after the command
     (a new command always shows immediately, even if the pet is dizzy or sleepy)
  2. dizzy, while the motion sensor says the pet was shaken
  3. sleepy, after SLEEPY_AFTER_S with no messages, or while it's dark
     (the photoresistor reads below DARK_LEVEL)
  4. the face you last chose (or the greeting's happy face)
  ...and on top of 2-4, a blink every BLINK_MIN_S to BLINK_MAX_S seconds, for
  faces with open eyes.

All times are passed in (now), so tests can use a fake clock, and the random
generator can be given a fixed seed, so blinks happen at the same moments in
every test run.
"""

import random

import settings
from faces import BLINK


class Personality:
    def __init__(self, now, rng=None):
        self.rng = rng or random.Random()          # tests pass random.Random(seed)
        self.last_message = now                    # when the last message arrived
        self.hold_until = now                      # a command's result shows until then
        self.next_blink = now + self._blink_gap()
        self.blink_until = 0.0

    def _blink_gap(self):
        return self.rng.uniform(settings.BLINK_MIN_S, settings.BLINK_MAX_S)

    def on_message(self, now):
        """A message arrived. Returns True if it ends a long silence (time to greet)."""
        greet = now - self.last_message >= settings.GREET_AFTER_S
        self.last_message = now
        return greet

    def on_command_done(self, now):
        """A command finished: keep its result on screen for a moment."""
        self.hold_until = now + settings.COMMAND_HOLD_S
        self.next_blink = max(self.next_blink, self.hold_until + self._blink_gap())

    def is_sleepy(self, now):
        return now - self.last_message >= settings.SLEEPY_AFTER_S

    def face(self, chosen, dizzy, now, dark=False):
        """(face name, eyes closed?) to show right now.

        chosen: the face from the last command ("happy" if none); dizzy: from
        the motion sensor; dark: from the light sensor.
        """
        if now < self.hold_until:
            return chosen, False                   # a command's result: leave it alone
        if dizzy:
            face = "dizzy"
        elif self.is_sleepy(now) or dark:
            face = "sleepy"
        else:
            face = chosen
        # Blinking: start one when it's due, keep the eyes closed BLINK_SECONDS
        if now >= self.next_blink:
            self.blink_until = now + settings.BLINK_SECONDS
            self.next_blink = now + self._blink_gap()
        closed = now < self.blink_until and face in BLINK
        return face, closed
