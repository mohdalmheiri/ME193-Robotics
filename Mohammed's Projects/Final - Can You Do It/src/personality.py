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

Animations (2026-12-03), through frame() on top of face(): a wake-up at start,
half-open eyes while the model loads, two blinks when it's ready, glances left
or right, a yawn before sleepy, a small hop after a command, and a "whoa" face
when tilted. An animation is just a list of (frame, seconds) and a start time:
frame() works out which frame is due NOW and returns it, so nothing ever
waits. A new message cancels any animation (on_message). This class has no
access to the motors at all.
"""

import random

import settings
from faces import BLINK, DIZZY_SPIN, GLANCE_FACES


class Personality:
    def __init__(self, now, rng=None):
        self.rng = rng or random.Random()          # tests pass random.Random(seed)
        self.last_message = now                    # when the last message arrived
        self.hold_until = now                      # a command's result shows until then
        self.next_blink = now + self._blink_gap()
        self.blink_until = 0.0
        self.anim = None                           # (frames, start time) of a one-off animation
        self.anim_is_flourish = False              # the hop after a command (allowed during the hold)
        self.next_glance = now + self._glance_gap()
        self.glance = None                         # ("glance_left" or "glance_right", until)
        self.yawned = False                        # the yawn plays once per sleepy spell
        self.rest = None                           # resting (pitch, roll), for the tilt reaction
        self.tilted_since = None                   # when the current tilt started
        self.last_frame_time = now

    def _glance_gap(self):
        return self.rng.uniform(settings.GLANCE_MIN_S, settings.GLANCE_MAX_S)

    # --- one-off animations ---------------------------------------------------
    def play(self, frames, now, flourish=False):
        """Start a one-off animation: a list of (frame key, seconds)."""
        self.anim = (list(frames), now)
        self.anim_is_flourish = flourish

    def _anim_frame(self, now):
        """The frame of the one-off animation due now, or None when it's over."""
        if self.anim is None:
            return None
        frames, start = self.anim
        t = now - start
        for key, seconds in frames:
            if t < seconds:
                return key
            t -= seconds
        self.anim = None                           # finished
        return None

    def start_wake_up(self, now):
        self.play(settings.WAKE_UP_FRAMES, now)

    def on_model_ready(self, now):
        self.play(settings.READY_FRAMES, now)

    def start_flourish(self, face, now):
        """Two small hops of `face` (after a command that doesn't set a face)."""
        hop = settings.FLOURISH_HOP_S
        self.play([(f"bounce:{face}", hop), (face, hop), (f"bounce:{face}", hop), (face, hop)],
                  now, flourish=True)

    def start_yawn(self, now):
        """After a command leaves the pet sleepy: the sleepy face first (the command's
        result shows at once), then a yawn, then sleepy again."""
        self.play([("sleepy", settings.SLEEPY_BEFORE_YAWN_S)] + list(settings.YAWN_FRAMES) + [("sleepy", 0.1)],
                  now, flourish=True)

    # --- tilt ---------------------------------------------------------------
    def is_tilted(self, snap, now):
        """True while pitch or roll is far from the resting angle ("whoa").

        The resting angle slowly follows the real one, so a sensor mounted at
        an angle (19° on the table tonight) isn't "tilted"; after TILT_MAX_S
        tilted, the pet accepts its new position as the rest.
        """
        dt = max(0.0, now - self.last_frame_time)
        self.last_frame_time = now
        if not snap or not snap.get("calibrated"):
            return False
        angles = (snap["pitch"], snap["roll"])
        if self.rest is None:
            self.rest = angles
            return False
        away = max(abs(a - r) for a, r in zip(angles, self.rest))
        if self.tilted_since is None:
            if away > settings.TILT_REACT_DEG:
                self.tilted_since = now
            else:                                  # calm: follow slowly
                k = min(1.0, dt / settings.TILT_REST_TAU_S)
                self.rest = tuple(r + (a - r) * k for a, r in zip(angles, self.rest))
                return False
        if away < settings.TILT_CALM_DEG or now - self.tilted_since >= settings.TILT_MAX_S:
            if away >= settings.TILT_CALM_DEG:
                self.rest = angles                 # it stays like that: the new rest
            self.tilted_since = None
            return False
        return True

    def _blink_gap(self):
        return self.rng.uniform(settings.BLINK_MIN_S, settings.BLINK_MAX_S)

    def on_message(self, now):
        """A message arrived. Returns True if it ends a long silence (time to greet).
        Any animation stops at once: the message comes first."""
        greet = now - self.last_message >= settings.GREET_AFTER_S
        self.last_message = now
        self.anim = None
        self.glance = None
        self.yawned = False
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

    def frame(self, chosen, dizzy, now, dark=False, waking=False, snap=None):
        """The frame key to show right now (see faces.frame_for), e.g. "happy",
        "blink:happy", "glance_left:happy", "bounce:sad", "yawn", "whoa".

        Most important first: a command's result (with the hop, if one was
        started), tilted ("whoa": what's happening right now), dizzy (spinning
        eyes; it shows after a tilt if the dizziness hasn't faded), a one-off animation (wake-up, ready,
        yawn), sleepy (with the yawn first, or half-open eyes while the model
        loads), then the chosen face with glances and blinks.
        """
        tilted = self.is_tilted(snap, now)
        face, closed = self.face(chosen, dizzy, now, dark=dark or waking)
        if now < self.hold_until:                  # a command's result
            key = self._anim_frame(now) if self.anim_is_flourish else None
            return key or face
        if tilted:
            return "whoa"
        if face == "dizzy":
            return DIZZY_SPIN[int(now / settings.DIZZY_SPIN_S) % len(DIZZY_SPIN)]
        key = self._anim_frame(now)
        if key:
            return key
        if face == "sleepy":
            if self.is_sleepy(now) and not dark and not waking and not self.yawned:
                self.yawned = True                 # once per sleepy spell
                self.play(settings.YAWN_FRAMES, now)
                return self._anim_frame(now)
            if waking and now % settings.WAKE_PEEK_EVERY_S < settings.WAKE_PEEK_S:
                return "peek"                      # half-open eyes while the model loads
            return "sleepy"
        if face in GLANCE_FACES and not closed:
            if self.glance is None and now >= self.next_glance:
                side = self.rng.choice(["glance_left", "glance_right"])
                self.glance = (side, now + settings.GLANCE_S)
                self.next_glance = now + self._glance_gap()
            if self.glance is not None:
                if now < self.glance[1]:
                    return f"{self.glance[0]}:{face}"
                self.glance = None
        return f"blink:{face}" if closed else face
