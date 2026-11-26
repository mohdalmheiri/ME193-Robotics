"""All the pet's hardware, in one file: the LED matrix and the motion sensor (IMU).

Each part has a Fake version (the laptop) and a Real version (the UNO Q). The
rest of the code only uses whatever pet.py is given, so the laptop and the
board run exactly the same pet: only these classes differ.

The interfaces:
    matrix.draw(bits)        bits = 104 characters of '0'/'1', row by row (8 x 13)
    imu.read_batch()         every reading since the last call, as a list of
                             (ax, ay, az, gx, gy, gz): g and degrees per second

The Real versions talk to the sketch through Arduino's Bridge, with exactly
the calls HW6's Gait Recorder used:
    Bridge.call("draw_frame", bits)   the matrix (HW4 / HW6 sketch)
    Bridge.call("get_batch")          the MPU-6050 readings (HW6 sketch)
"""

import csv
import os
import sys
import time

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
    """

    def __init__(self, playlist):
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
        now = time.monotonic()
        if self.start is None:
            self.start = now
        due = int((now - self.start) * 100)       # readings that should exist by now
        batch = []
        while self.handed_out < due:
            batch.append(self.readings[self.position])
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
