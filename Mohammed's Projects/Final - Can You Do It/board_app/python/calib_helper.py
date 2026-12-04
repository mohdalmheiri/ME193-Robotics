"""Board-side helper for board_app/calibrate.py (runs inside the app container).

The pet never imports this file; calibrate.py runs it through the kit's
deploy.py --cmd, while the pet keeps running. It talks to the sketch directly
(Bridge.call), like the bench-test scripts of board night, and prints ONE line
of JSON so the laptop can read the result.

    python calib_helper.py read SECONDS         raw sensor averages (the sensor's OWN axes,
                                                before IMU_AXES): {"accel": [ax, ay, az], ...}
    python calib_helper.py wheel L R SECONDS    raw wheel powers (no direction settings),
                                                refreshed every 50 ms, then motors(0, 0)
    python calib_helper.py mark                 the sketch's latest reading number, the
                                                board's uptime and safety_stats, to spot a reset

The pet also empties the sensor buffer about 10 times a second, so "read" only
gets some of the readings; for an average over a few seconds that's plenty.
"""

import json
import sys
import time

from arduino.app_utils import Bridge

FIELDS = 7      # counter, ax, ay, az, gx, gy, gz per reading (sketch.ino)


def read(seconds):
    samples = []
    end = time.time() + seconds
    while time.time() < end:
        batch = list(Bridge.call("get_batch"))
        if len(batch) % FIELDS == 0:                       # skip a misaligned batch
            samples += [batch[i + 1:i + FIELDS] for i in range(0, len(batch), FIELDS)]
        time.sleep(0.02)
    if not samples:
        return {"error": "no sensor readings"}
    mean = [sum(s[k] for s in samples) / len(samples) for k in range(6)]
    return {"accel": [round(v, 3) for v in mean[:3]], "gyro": [round(v, 2) for v in mean[3:]],
            "samples": len(samples)}


def wheel(left, right, seconds):
    end = time.time() + seconds
    try:
        while time.time() < end:
            Bridge.call("motors", left, right)
            time.sleep(0.05)                               # like the motor loop: feeds the watchdog
    finally:
        Bridge.call("motors", 0, 0)
    return {"ran": [left, right, seconds]}


def mark():
    counter = None
    for _ in range(10):                                    # the pet empties the buffer too
        batch = list(Bridge.call("get_batch"))
        if len(batch) >= FIELDS and len(batch) % FIELDS == 0:
            counter = int(batch[-FIELDS])
            break
        time.sleep(0.05)
    with open("/proc/uptime") as f:                        # the board's (containers share its kernel)
        uptime = float(f.read().split()[0])
    return {"reading_number": counter, "uptime_s": uptime,
            "safety_stats": [int(x) for x in Bridge.call("safety_stats")]}


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "read":
        result = read(float(sys.argv[2]))
    elif what == "wheel":
        result = wheel(int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4]))
    elif what == "mark":
        result = mark()
    else:
        result = {"error": f"unknown command {what!r}"}
    print(json.dumps(result))
