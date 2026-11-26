"""All the pet's hardware, in one file: the LED matrix and the IMU.

Each part has a Fake version (works on the laptop today) and a Real version
(a placeholder until the UNO Q arrives). The rest of the code only uses the
names Matrix and IMU at the bottom of this file, so switching to the board
means filling in the Real classes and changing those two lines. Nothing else
needs to change.
"""

import sys
import time

from font import MATRIX_ROWS, MATRIX_COLS


# ---------------------------------------------------------------------------
# LED matrix
# ---------------------------------------------------------------------------
class FakeMatrix:
    """Prints the 8 x 13 matrix in the terminal: '█' = on, '·' = off.

    draw() takes the same 104-character '0'/'1' frame string as the real
    sketch, so the fake shows exactly what the board would show.
    """

    # Frames that arrive less than this many seconds apart are part of one
    # animation (a scroll), so they are redrawn in place instead of printed
    # one under another. Slower frames (a new command) get printed fresh.
    REDRAW_WINDOW = 0.5

    def __init__(self):
        self._last_draw = 0.0    # time.monotonic() of the previous draw

    def draw(self, bits):
        now = time.monotonic()   # a clock that only goes forward (not wall time)
        lines = []
        for r in range(MATRIX_ROWS):
            row = bits[r * MATRIX_COLS:(r + 1) * MATRIX_COLS]   # one row of the frame
            lines.append(" ".join("█" if b == "1" else "·" for b in row))
        border = "+" + "-" * (MATRIX_COLS * 2 + 1) + "+"
        picture = [border] + ["| " + line + " |" for line in lines] + [border]

        if now - self._last_draw < self.REDRAW_WINDOW:
            # ANSI escape code "ESC[nA": move the cursor up n lines, so this
            # frame is printed on top of the previous one (a moving picture).
            sys.stdout.write(f"\x1b[{len(picture)}A")
        sys.stdout.write("\n".join(picture) + "\n")
        sys.stdout.flush()       # show it now, not when Python's buffer fills
        self._last_draw = now


class RealMatrix:
    """PLACEHOLDER for the UNO Q's own LED matrix.

    Plan: reuse the HW4 sketch unchanged
    (HW4 - Door-to-door Service/ArduinoApps/mqtt-led-matrix/sketch/sketch.ino).
    It provides draw_frame(String bits) over the Bridge, which takes this same
    frame string. Then draw() is one line:

        from arduino.app_utils import Bridge
        Bridge.notify("draw_frame", bits)

    Not tested yet: in HW4 and MT1 the Python side ran inside App.run(); the
    pet's own main loop may need to move into App.run(user_loop=...) for the
    Bridge to work. Check this first when the board arrives.
    """

    def __init__(self):
        raise NotImplementedError("RealMatrix is a placeholder until the UNO Q arrives")

    def draw(self, bits):
        raise NotImplementedError


# ---------------------------------------------------------------------------
# IMU (not used by the pet yet; the tilt / shake skills come later)
# ---------------------------------------------------------------------------
class FakeIMU:
    """Pretends the pet is sitting still and flat on the desk."""

    def read(self):
        """One reading: acceleration in g, rotation speed in degrees/s."""
        # Flat and still: gravity (1 g) straight down the z axis, no rotation.
        return {"ax": 0.0, "ay": 0.0, "az": 1.0, "gx": 0.0, "gy": 0.0, "gz": 0.0}


class RealIMU:
    """PLACEHOLDER for an MPU-6050 on the UNO Q, using the HW6 code.

    (Assumed MPU-6050 because HW6 already has working code for it; if the pet
    gets a different IMU, change this class only.)

    Sketch side, from HW6 - Gait Identifier/unoq_app/sketch/sketch.ino:
      - probe() finds the sensor on Wire or Wire1 (address 0x68)
      - setup() wakes it and sets the ranges to +/-16 g and +/-2000 deg/s
      - loop() reads it at 100 Hz into a buffer, converting to g and deg/s
      - get_batch() hands Python every sample since the last call
        (registered with Bridge.provide_safe)
    Python side, from HW6 - Gait Identifier/unoq_app/python/main.py:
        batch = Bridge.call("get_batch")
        # flat list: [counter, ax, ay, az, gx, gy, gz, counter, ...]
    read() would return the newest sample from that batch.
    """

    def __init__(self):
        raise NotImplementedError("RealIMU is a placeholder until the UNO Q arrives")

    def read(self):
        raise NotImplementedError


# ---------------------------------------------------------------------------
# The two lines to change on the board: Matrix = RealMatrix, IMU = RealIMU
# ---------------------------------------------------------------------------
Matrix = FakeMatrix
IMU = FakeIMU
