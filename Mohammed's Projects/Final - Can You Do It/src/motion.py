"""Moving the pet: driving straight and turning, using the motion sensor.

Everything runs in one "motor loop" on the main thread, 20 times a second
(MOTOR_TICK_S): fetch fresh gyro readings, check whether to stop, work out
the two wheel powers, send them. Sending them every 50 ms also feeds the
sketch's watchdog, which stops the wheels by itself if no command arrives for
300 ms (a crash, a frozen Bridge, Linux going down).

While a move runs, nothing else does: no model call, no other message (they
wait in the queue). The one exception is "stop": paho's thread raises a flag
the moment a stop word arrives, and the loop checks it every tick.

DRIVING STRAIGHT: a proportional ("P") controller on yaw
  At the start, remember which way the pet points. Every tick, the error is
  how far it has turned away since (degrees; + = drifted left). Then:
      correction = KP * error
      left  = base + correction
      right = base - correction
  Drifted left -> the left wheel speeds up and the right slows down, which
  turns it back right. The correction is proportional to the error: a big
  drift gets a big push back, and as the pet straightens out the push fades
  to zero. KP too small: it still curves. KP too big: it wiggles. (The same
  formula works backwards too: what counts is right minus left.)

TURNING: by the gyro, not by timing
  The wheels turn opposite ways until the gyro says the pet has turned the
  asked angle minus TURN_COAST_DEG (it keeps coasting a little after the
  motors stop). Then the loop keeps reading for a moment, so the reply can
  say how far it really turned. A turn gives up after MAX_TURN_S.

Every move ends in a `finally` that stops the motors, whatever happened.
"""

import time

import settings


class Driver:
    """Runs one move at a time. Everything it needs is passed in, so tests
    can use a simulated robot and a fake clock."""

    def __init__(self, motors, read_imu, imu, should_stop,
                 clock=time.monotonic, sleep=time.sleep, log=print):
        self.motors = motors            # .set(left, right), .stop()
        self.read_imu = read_imu        # fetch new readings into `imu` (any IMU_READ_MODE)
        self.imu = imu                  # ImuState: .snapshot()["turned"]
        self.should_stop = should_stop  # returns a reason ("you said stop", ...) or None
        self.clock = clock
        self.sleep = sleep
        self.log = log

    def _set(self, left, right):
        """Send wheel powers, flipped by the direction settings and kept within -255..255.

        left/right are the real wheels. The sketch's motors(a, b) drives the Maker
        Drive's M1 with a and M2 with b; with MOTORS_SWAPPED the left wheel is on
        M2, so the two powers trade places on the way out."""
        left = max(-255, min(255, left * settings.LEFT_MOTOR_SIGN))
        right = max(-255, min(255, right * settings.RIGHT_MOTOR_SIGN))
        if settings.MOTORS_SWAPPED:
            self.motors.set(round(right), round(left))      # M1 = right wheel, M2 = left wheel
        else:
            self.motors.set(round(left), round(right))
        return left, right

    def _turned(self):
        return self.imu.snapshot()["turned"]

    def _progress(self, text):
        sim = getattr(self.motors, "describe", None)    # the simulated robot can say where it is
        self.log(f"   {text}" + (f" | sim: {sim()}" if sim else ""))

    def drive(self, direction, seconds):
        """Drive straight for `seconds` (direction +1 forward, -1 backward).

        Returns (seconds driven, reason it stopped early or None, final heading error)."""
        self.read_imu()
        target = self._turned()                         # the heading to keep
        start = self.clock()
        next_report = start
        reason, error = None, 0.0
        try:
            while True:
                elapsed = self.clock() - start
                if elapsed >= seconds:
                    break                               # done: it drove the whole time
                reason = self.should_stop()
                if reason:
                    break                               # stop word, lost connection, ...
                self.read_imu()                         # fresh gyro, ~20 times a second
                error = self._turned() - target         # + = drifted left
                correction = settings.KP * error
                base = direction * settings.DRIVE_SPEED
                left, right = self._set(base + correction, base - correction)
                if self.clock() >= next_report:         # say what's happening twice a second
                    self._progress(f"drive: L={left:.0f} R={right:.0f}, off course {error:+.1f}°")
                    next_report += 0.5
                self.sleep(settings.MOTOR_TICK_S)
        finally:
            self.motors.stop()                          # always, even after an error
        driven = min(self.clock() - start, seconds)
        self._progress(f"drive done: {driven:.1f} s")
        return driven, reason, error

    def turn(self, degrees):
        """Turn in place by `degrees` (+ = left). Returns (degrees turned, reason or None)."""
        sign = 1 if degrees > 0 else -1
        goal = max(0.5, abs(degrees) - settings.TURN_COAST_DEG)   # stop a little early
        self.read_imu()
        start_turned = self._turned()
        start = self.clock()
        next_report = start
        reason = None
        try:
            while True:
                self.read_imu()
                turned = (self._turned() - start_turned) * sign      # progress toward the goal
                if turned >= goal:
                    break
                if self.clock() - start >= settings.MAX_TURN_S:
                    reason = f"it took longer than {settings.MAX_TURN_S:g} s"
                    break
                reason = self.should_stop()
                if reason:
                    break
                # Near the stop point, slow down: a fast robot keeps turning (coasts)
                # after the motors stop, and more degrees pass between gyro checks
                power = settings.TURN_SLOW_SPEED if goal - turned < settings.TURN_SLOW_DEG else settings.TURN_SPEED
                # left turn: left wheel backwards, right wheel forwards
                left, right = self._set(-sign * power, sign * power)
                if self.clock() >= next_report:
                    self._progress(f"turn: L={left:.0f} R={right:.0f}, turned {turned:.0f}° of {abs(degrees):.0f}°")
                    next_report += 0.5
                self.sleep(settings.MOTOR_TICK_S)
        finally:
            self.motors.stop()
        # Motors are off; keep reading briefly to include the coasting
        settle_until = self.clock() + 0.3
        while self.clock() < settle_until:
            self.sleep(settings.MOTOR_TICK_S)
            self.read_imu()
        turned = (self._turned() - start_turned) * sign
        self._progress(f"turn done: {turned:.0f}°")
        return turned, reason
