"""What the pet makes of its motion sensor: shaking, dizziness and orientation.

Input: raw MPU-6050 readings, 100 per second, each (ax, ay, az, gx, gy, gz):
acceleration in g (1 g = gravity) and rotation speed in degrees per second.
They come from hardware.py: replayed recordings on the laptop (FakeIMU), the
real sensor on the board (RealIMU). Everything here is the same in both cases.

Time is counted in readings, not with the clock (100 readings = 1 second), so
replaying a recording always gives exactly the same result: easy to test.

1. SHAKE (the idea and the formula from MT2's tamper alarm, sketch.ino)
   For each reading: how far the acceleration is from its own recent average,
   in mg (thousandths of g). The average follows the readings slowly (weight
   0.01 per reading, about 1 s to catch up), so a still pet reads about 0 and
   a shake jumps far away from the average. Every 0.1 s the biggest value is
   kept (MT2 did the same), so a short jolt isn't missed.
2. SHAKING: the 0.1 s peak is above SHAKE_MG in at least SHAKE_MIN_CHECKS of
   the last 10 checks (1 s). Needing most of a second ignores a single tap.
3. DIZZINESS: a level that rises while shaking and halves every
   DIZZY_HALF_LIFE_S seconds. Dizzy turns on at DIZZY_ON and off again only
   below DIZZY_OFF (two marks, so the face doesn't flicker at one boundary).
4. ORIENTATION
   - pitch and roll (tilt): from the direction of gravity, blended with the
     gyro (a "complementary filter": the gyro is smooth but drifts, gravity
     is steady but jumpy when shaken; 98% gyro + 2% gravity each reading).
   - yaw (turn on the desk): the MPU-6050 has no compass, so yaw can only add
     up the gyro's rotation speed: it's "turned since start" and drifts.
   - At startup the gyro is averaged for BIAS_SECONDS while the pet is still,
     and that average (the sensor's own offset, its "bias") is subtracted
     from every later reading. If the pet moves during that time, the
     calibration starts again.
"""

import math
import threading
from collections import deque

import settings

SAMPLE_HZ = 100                     # readings per second (the sketch reads at 100 Hz)
DT = 1.0 / SAMPLE_HZ                # seconds between readings
CHECK_EVERY = SAMPLE_HZ // 10       # one shake check per 0.1 s = 10 readings
AVG_WEIGHT = 0.01                   # MT2's recent-average weight (about 1 s to settle)


class Orientation:
    """Pitch, roll and yaw in degrees, with startup gyro calibration."""

    def __init__(self):
        self.pitch = self.roll = self.yaw = 0.0
        self.turned = 0.0                        # total turning since start, never wrapped
                                                 # (a 360° spin reads 360, not 0): for turns
        self.calibrated = False
        self.bias = (0.0, 0.0, 0.0)              # the gyro's own offset, deg/s
        self._sum = [0.0, 0.0, 0.0]              # gyro totals while calibrating
        self._count = 0

    @staticmethod
    def _gravity_angles(ax, ay, az):
        """Pitch and roll (degrees) from which way gravity points."""
        pitch = math.degrees(math.atan2(-ax, math.sqrt(ay * ay + az * az)))
        roll = math.degrees(math.atan2(ay, az))
        return pitch, roll

    def update(self, ax, ay, az, gx, gy, gz):
        if not self.calibrated:
            # Still enough? Gravity alone (about 1 g) and hardly any rotation.
            magnitude = math.sqrt(ax * ax + ay * ay + az * az)
            still = (abs(magnitude - 1.0) < settings.BIAS_MAX_ACCEL_ERROR_G
                     and max(abs(gx), abs(gy), abs(gz)) < settings.BIAS_MAX_GYRO_DPS)
            if not still:
                self._sum, self._count = [0.0, 0.0, 0.0], 0     # moved: start again
                return
            self._sum = [s + g for s, g in zip(self._sum, (gx, gy, gz))]
            self._count += 1
            if self._count >= settings.BIAS_SECONDS * SAMPLE_HZ:
                self.bias = tuple(s / self._count for s in self._sum)
                self.pitch, self.roll = self._gravity_angles(ax, ay, az)
                self.calibrated = True
            return

        gx, gy, gz = gx - self.bias[0], gy - self.bias[1], gz - self.bias[2]
        g_pitch, g_roll = self._gravity_angles(ax, ay, az)
        w = settings.GYRO_WEIGHT
        # roll turns about the x axis, pitch about the y axis
        self.roll = w * (self.roll + gx * DT) + (1 - w) * g_roll
        self.pitch = w * (self.pitch + gy * DT) + (1 - w) * g_pitch
        turn = settings.YAW_SIGN * gz * DT       # YAW_SIGN: so that turning left counts positive
        self.turned += turn
        self.yaw += turn
        self.yaw = (self.yaw + 180.0) % 360.0 - 180.0   # keep it between -180 and 180

    def reset_yaw(self):
        self.yaw = 0.0


class ImuState:
    """Everything the pet knows about its motion. Fed with readings (feed,
    from the main loop or the IMU thread), read by the main thread (snapshot);
    the lock keeps the two apart when a thread is used."""

    def __init__(self):
        self.lock = threading.Lock()
        self.orientation = Orientation()
        self._avg = None                         # MT2's recent-average acceleration
        self._peak = 0.0                         # biggest shake in this 0.1 s, mg
        self._n = 0                              # readings so far
        self._checks = deque(maxlen=10)          # last 1 s: was each 0.1 s peak above SHAKE_MG?
        self.last_peak_mg = 0.0
        self.shaking = False
        self.dizziness = 0.0                     # 0 = calm, 1 = as dizzy as it gets
        self.dizzy = False

    def feed(self, readings):
        """Process a batch of (ax, ay, az, gx, gy, gz) readings, in order."""
        with self.lock:
            for ax, ay, az, gx, gy, gz in readings:
                self._one(ax, ay, az, gx, gy, gz)

    def _one(self, ax, ay, az, gx, gy, gz):
        self.orientation.update(ax, ay, az, gx, gy, gz)

        # Shake: distance from the recent average (MT2's formula), in mg
        a = (ax, ay, az)
        if self._avg is None:
            self._avg = list(a)                  # first reading: start the average here
        shake = 1000.0 * math.sqrt(sum((a[i] - self._avg[i]) ** 2 for i in range(3)))
        for i in range(3):
            self._avg[i] += AVG_WEIGHT * (a[i] - self._avg[i])
        self._peak = max(self._peak, shake)
        self._n += 1

        if self._n % CHECK_EVERY == 0:           # every 0.1 s
            self.last_peak_mg = self._peak
            self._checks.append(self._peak > settings.SHAKE_MG)
            self._peak = 0.0
            self.shaking = sum(self._checks) >= settings.SHAKE_MIN_CHECKS
            # Dizziness rises while shaking and halves every DIZZY_HALF_LIFE_S
            if self.shaking:
                self.dizziness = min(1.0, self.dizziness + settings.DIZZY_RISE_PER_S * 0.1)
            self.dizziness *= 0.5 ** (0.1 / settings.DIZZY_HALF_LIFE_S)
            if self.dizziness >= settings.DIZZY_ON:
                self.dizzy = True
            elif self.dizziness <= settings.DIZZY_OFF:
                self.dizzy = False

    def snapshot(self):
        """A consistent copy of the numbers, for the main thread."""
        with self.lock:
            o = self.orientation
            return {"calibrated": o.calibrated, "pitch": o.pitch, "roll": o.roll, "yaw": o.yaw,
                    "turned": o.turned,
                    "shaking": self.shaking, "dizzy": self.dizzy, "dizziness": self.dizziness,
                    "shake_mg": self.last_peak_mg}

    def reset_yaw(self):
        with self.lock:
            self.orientation.reset_yaw()


def describe_orientation(snap):
    """The report_imu reply, e.g. "Pitch 3°, roll -1°, turned 12° since start." """
    if not snap["calibrated"]:
        return "My motion sensor is still calibrating: keep me still for a few seconds."
    return (f"Pitch {snap['pitch']:.0f}°, roll {snap['roll']:.0f}°, "
            f"turned {snap['yaw']:.0f}° since start (that last one drifts slowly).")
