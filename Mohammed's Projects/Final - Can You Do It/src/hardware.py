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
    MAX_G = 16.0                                  # the sketch's ranges: +/-16 g ...
    MAX_DPS = 2000.0                              # ... and +/-2000 deg/s

    def __init__(self):
        check_axes(settings.IMU_AXES)             # refuse a setting no real mounting can give
        from arduino.app_utils import Bridge      # only exists on the board
        self.Bridge = Bridge
        self.dropped_batches = 0                  # shown in the status as imu_dropped
        self.dropped_readings = 0

    def read_batch(self):
        flat = list(self.Bridge.call("get_batch"))
        # A batch must hold whole readings (7 numbers each). On board day one
        # batch didn't: a counter value landed in a gyro slot (7119 deg/s) and
        # could fake a shake. Drop the whole batch: it can't be lined up again.
        if len(flat) % self.FIELDS:
            self.dropped_batches += 1
            self._log(f"dropped a batch of {len(flat)} numbers (not a multiple of {self.FIELDS})",
                      self.dropped_batches)
            return []
        readings = []
        for i in range(0, len(flat), self.FIELDS):
            r = tuple(flat[i + 1:i + self.FIELDS])                # skip the counter
            # Drop a reading the sensor can't physically produce
            if max(abs(v) for v in r[:3]) > self.MAX_G or max(abs(v) for v in r[3:]) > self.MAX_DPS:
                self.dropped_readings += 1
                self._log(f"dropped an impossible reading {[round(v, 2) for v in r]}",
                          self.dropped_readings)
                continue
            readings.append(remap_axes(r, settings.IMU_AXES))
        return readings

    @staticmethod
    def _log(text, count):
        """Print the first 5 drops, then every 50th, so a flood can't fill the log."""
        if count <= 5 or count % 50 == 0:
            print(f"IMU: {text} (total {count})")


def check_axes(axes):
    """Make sure IMU_AXES describes a real way of mounting the sensor.

    Each of x, y, z must be used once, and the result must be a rotation, not a
    mirror image: a turned sensor is still right-handed, so flipping one axis
    alone (e.g. ("x", "y", "-z")) can't happen. A mirror would make the gyro
    turn the opposite way to the accelerometer's tilt.
    """
    index = {"x": 0, "y": 1, "z": 2}
    names = [a.lstrip("+-") for a in axes]
    if len(axes) != 3 or sorted(names) != ["x", "y", "z"]:
        raise ValueError(f"IMU_AXES must use x, y and z once each, got {axes!r}")
    # Build the 3x3 matrix (one +1/-1 per row) and check its determinant is +1
    m = [[0] * 3 for _ in range(3)]
    for row, spec in enumerate(axes):
        m[row][index[spec.lstrip("+-")]] = -1 if spec.startswith("-") else 1
    det = (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
           - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
           + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    if det != 1:
        raise ValueError(f"IMU_AXES {axes!r} is a mirror image, not a rotation: "
                         "flip the sign of one more axis (or swap two axes)")


def remap_axes(reading, axes):
    """Turn a sensor reading into the robot's axes (x forward, y left, z up).

    reading: (ax, ay, az, gx, gy, gz) in the sensor's own axes.
    axes:    e.g. ("-y", "x", "z"): robot x = minus sensor y, robot y = sensor x, ...
    The same rearrangement applies to the accelerometer and the gyro.
    """
    index = {"x": 0, "y": 1, "z": 2}
    accel, gyro = reading[:3], reading[3:]
    out_a, out_g = [], []
    for spec in axes:
        sign = -1.0 if spec.startswith("-") else 1.0
        i = index[spec.lstrip("+-")]
        out_a.append(sign * accel[i])
        out_g.append(sign * gyro[i])
    return tuple(out_a + out_g)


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
    """The laptop's wheels: drive the SimRobot and say what's happening.

    set(a, b) gets the Maker Drive's channel powers (M1, M2), like the real
    sketch. The simulated robot is wired the way calibration found the real one
    (MOTORS_SWAPPED, LEFT/RIGHT_MOTOR_SIGN), so the settings cancel out here
    exactly as they do on the real robot, whatever was calibrated.
    """

    def __init__(self, sim):
        self.sim = sim

    def set(self, m1, m2):
        left, right = (m2, m1) if settings.MOTORS_SWAPPED else (m1, m2)   # which wheel is on which channel
        # the wiring flips a wheel exactly when its sign is -1 (the signs are +1/-1)
        self.sim.set(int(left * settings.LEFT_MOTOR_SIGN), int(right * settings.RIGHT_MOTOR_SIGN))

    def stop(self):
        self.sim.set(0, 0)

    def describe(self):
        return self.sim.describe()


def wait_for_sketch(seconds=60.0, tries_every=5.0):
    """Wait until the microcontroller sketch answers the Bridge (board only).

    Right after a deploy the sketch can take a while to start, and once (board
    night) it never answered at all. Instead of crashing on the first
    "draw_frame timed out", keep asking for up to `seconds`, then stop with a
    clear message. A hung microcontroller isn't fixed by waiting: unplugging
    the board for 5 s is.
    """
    import sys
    import time
    from arduino.app_utils import Bridge          # only exists on the board
    start = time.monotonic()
    while True:
        try:
            Bridge.call("safety_stats", timeout=tries_every)
            return time.monotonic() - start
        except Exception as e:
            waited = time.monotonic() - start
            if waited >= seconds:
                print(f"The microcontroller isn't answering after {waited:.0f} s ({e!r}). "
                      "Unplug the board's USB-C for 5 s, plug it back in, and start the app again.",
                      flush=True)
                sys.exit(1)
            print(f"Waiting for the sketch to answer ({waited:.0f} s so far)...", flush=True)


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
