"""All the pet's hardware, in one file: the LED matrix and the motion sensor (IMU).

Each part has a Fake version (the laptop) and a Real version (the UNO Q). The
rest of the code only uses whatever pet.py is given, so the laptop and the
board run exactly the same pet: only these classes differ.

The interfaces:
    matrix.draw(bits)        bits = 104 characters of '0'/'1', row by row (8 x 13)
    imu.read_batch()         every reading since the last call, as a list of
                             (ax, ay, az, gx, gy, gz): g and degrees per second
    motors.set(left, right)  wheel power -255..255 (negative = backwards); must be
                             repeated at least every 300 ms or the sketch stops them
    motors.stop()            both wheels off
    light.read()             the photoresistor, 0 (dark) .. 1023 (bright)

The Real versions talk to the sketch through Arduino's Bridge:
    Bridge.call("draw_frame", bits)   the matrix (HW4 / HW6 sketch)
    Bridge.call("get_batch")          the MPU-6050 readings (HW6 sketch)
    Bridge.call("motors", l, r)       the two wheels (Maker Drive, see board_app/sketch)
    Bridge.call("light")              the photoresistor on A0
"""

import csv
import math
import os
import sys
import time

import settings
from font import MATRIX_ROWS, MATRIX_COLS


# ---------------------------------------------------------------------------
# LED matrix
# ---------------------------------------------------------------------------
class _CountingStdout:
    """Wraps the terminal output and counts every write, from any thread.

    FakeMatrix uses the count to know whether anything else was printed since
    its last frame: if not, the new frame can be drawn over the old one.
    """

    def __init__(self, real):
        self.real = real
        self.writes = 0

    def write(self, text):
        if text:
            self.writes += 1
        return self.real.write(text)

    def flush(self):
        return self.real.flush()

    def __getattr__(self, name):          # everything else behaves like the real terminal
        return getattr(self.real, name)


class FakeMatrix:
    """Prints the 8 x 13 matrix in the terminal: '█' = on, '·' = off.

    draw() takes the same frame string as the real sketch, so the fake shows
    exactly what the board would show. A new frame is drawn over the previous
    one when nothing else was printed in between (scrolling, blinking), and
    printed fresh after a log line, so log lines are never overwritten.
    """

    def __init__(self):
        if not isinstance(sys.stdout, _CountingStdout):
            sys.stdout = _CountingStdout(sys.stdout)
        self._writes_after_last_frame = None    # the write count right after our last frame

    def draw(self, bits):
        lines = []
        for r in range(MATRIX_ROWS):
            row = bits[r * MATRIX_COLS:(r + 1) * MATRIX_COLS]     # one row of the frame
            lines.append(" ".join("█" if b == "1" else "·" for b in row))
        border = "+" + "-" * (MATRIX_COLS * 2 + 1) + "+"
        picture = [border] + ["| " + line + " |" for line in lines] + [border]

        out = sys.stdout
        if out.writes == self._writes_after_last_frame:
            # Nothing printed since our last frame: ANSI escape code "ESC[nA"
            # moves the cursor up n lines, so this frame covers the last one.
            out.write(f"\x1b[{len(picture)}A")
        out.write("\n".join(picture) + "\n")
        out.flush()                              # show it now, not when the buffer fills
        self._writes_after_last_frame = out.writes


class RealMatrix:
    """The UNO Q's own LED matrix, drawn by the sketch (board_app/sketch).

    The sketch is HW6's: draw_frame(String bits) is registered with
    Bridge.provide_safe, so Python calls it with Bridge.call, as HW6 did.
    """

    def __init__(self):
        from arduino.app_utils import Bridge     # only exists on the board
        self.Bridge = Bridge

    def draw(self, bits):
        self.Bridge.call("draw_frame", bits)


# ---------------------------------------------------------------------------
# Motion sensor (MPU-6050)
# ---------------------------------------------------------------------------
def load_recording(path, start_s=0.0, seconds=None):
    """Readings from one HW6/HW7 recording CSV (100 per second) as tuples."""
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    first = int(start_s * 100)
    last = None if seconds is None else first + int(seconds * 100)
    return [tuple(float(r[k]) for k in ("ax", "ay", "az", "gx", "gy", "gz"))
            for r in rows[first:last]]


class FakeIMU:
    """Replays real recordings (HW6/HW7) at real speed, looping.

    playlist: a list of (recording path, start second, seconds or None). Each
    read_batch() returns as many readings as real time says have passed since
    the last call (100 per second), like the sketch's buffer on the board.
    If no recording can be read, it pretends to lie still and flat.

    sim: a SimRobot (optional). While its wheels turn the robot, its turning
    speed is added to the replayed gyro's z axis, so the yaw-based turns and
    the drive-straight controller can be tested in simulation.
    clock: where the time comes from (tests pass a fake clock).
    """

    def __init__(self, playlist, sim=None, clock=time.monotonic):
        self.sim = sim
        self.clock = clock
        self.readings = []
        for path, start_s, seconds in playlist:
            if os.path.exists(path):
                self.readings += load_recording(path, start_s, seconds)
        if not self.readings:
            print("FakeIMU: no recordings found, pretending to lie still")
            self.readings = [(0.0, 0.0, 1.0, 0.0, 0.0, 0.0)] * 100
        self.position = 0                         # next reading to hand out
        self.handed_out = 0                       # total readings handed out so far
        self.start = None                         # clock time of the first call

    def read_batch(self):
        now = self.clock()
        if self.start is None:
            self.start = now
        due = int((now - self.start) * 100)       # readings that should exist by now
        turning = 0.0
        if self.sim is not None:
            self.sim.update(now)
            turning = self.sim.turn_rate_dps * settings.YAW_SIGN   # what the gyro would feel
        batch = []
        while self.handed_out < due:
            ax, ay, az, gx, gy, gz = self.readings[self.position]
            batch.append((ax, ay, az, gx, gy, gz + turning))
            self.position = (self.position + 1) % len(self.readings)   # loop forever
            self.handed_out += 1
        return batch


class RealIMU:
    """The MPU-6050, read by the sketch at 100 Hz (HW6's sketch, unchanged).

    The sketch buffers readings as a flat list of floats,
    [counter, ax, ay, az, gx, gy, gz, counter, ...], and get_batch() returns
    everything since the last call (HW6 - Gait Identifier/unoq_app).
    """

    FIELDS = 7                                    # counter + 6 values per reading

    def __init__(self):
        from arduino.app_utils import Bridge      # only exists on the board
        self.Bridge = Bridge

    def read_batch(self):
        flat = list(self.Bridge.call("get_batch"))
        return [tuple(flat[i + 1:i + self.FIELDS])           # skip the counter
                for i in range(0, len(flat) - self.FIELDS + 1, self.FIELDS)]


# ---------------------------------------------------------------------------
# Wheels: two TT motors through the Cytron Maker Drive
# ---------------------------------------------------------------------------
class SimRobot:
    """A pretend two-wheeled pet on the laptop: position (cm) and heading (degrees).

    Each wheel's speed is its power / 255 * SIM_MAX_CM_S, and the right wheel
    is SIM_RIGHT_WEAKER weaker (real motors are never exactly equal). Then the
    usual two-wheel rules: the pet moves at the average of the two speeds and
    turns at (right - left) / track width (radians per second).
    """

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.x = self.y = 0.0                   # cm; starts at 0, facing along +x
        self.heading = 0.0                      # degrees, left = positive
        self.left = self.right = 0               # current wheel power
        self.turn_rate_dps = 0.0                 # degrees per second right now
        self.last = clock()

    def update(self, now):
        dt = max(0.0, now - self.last)
        self.last = now
        v_left = self.left / 255 * settings.SIM_MAX_CM_S
        v_right = self.right / 255 * settings.SIM_MAX_CM_S * (1 - settings.SIM_RIGHT_WEAKER)
        speed = (v_left + v_right) / 2                                   # cm/s
        self.turn_rate_dps = math.degrees((v_right - v_left) / settings.SIM_TRACK_CM)
        self.heading += self.turn_rate_dps * dt
        self.x += speed * math.cos(math.radians(self.heading)) * dt
        self.y += speed * math.sin(math.radians(self.heading)) * dt

    def set(self, left, right):
        self.update(self.clock())                # finish the old speeds up to now
        self.left, self.right = left, right

    def describe(self):
        return f"x={self.x:.1f} cm, y={self.y:.1f} cm, heading {self.heading:.1f}°"


class FakeMotors:
    """The laptop's wheels: drive the SimRobot and say what's happening."""

    def __init__(self, sim):
        self.sim = sim

    def set(self, left, right):
        self.sim.set(int(left), int(right))

    def stop(self):
        self.sim.set(0, 0)

    def describe(self):
        return self.sim.describe()


class RealMotors:
    """The two TT motors through the Maker Drive (board_app/sketch/sketch.ino).

    Every set() also feeds the sketch's watchdog: if no motor command arrives
    for 300 ms, the microcontroller stops both wheels by itself.
    """

    def __init__(self):
        from arduino.app_utils import Bridge     # only exists on the board
        self.Bridge = Bridge

    def set(self, left, right):
        self.Bridge.call("motors", int(left), int(right))

    def stop(self):
        self.Bridge.call("motors", 0, 0)


# ---------------------------------------------------------------------------
# Light sensor (photoresistor)
# ---------------------------------------------------------------------------
class FakeLight:
    """A pretend light level: bright, or dark with --dark."""

    def __init__(self, level=settings.SIM_LIGHT):
        self.level = level

    def read(self):
        return self.level


class RealLight:
    """The photoresistor on A0, read by the sketch (analogRead: 0..1023)."""

    def __init__(self):
        from arduino.app_utils import Bridge     # only exists on the board
        self.Bridge = Bridge

    def read(self):
        return int(self.Bridge.call("light"))
