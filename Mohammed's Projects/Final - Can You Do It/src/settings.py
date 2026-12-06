"""Settings for the language-model step, in one place so they're easy to tune on the board.

Each of these can also be overridden from the command line:
    python src/pet.py --llm qwen --threads 2 --quant Q4_0 --confidence min --low 0.2 --high 0.5
    python tests/evaluate.py --threads 2 --quant Q4_0
"""

import os

# Folder for the big model files (ignored by git, see .gitignore)
MODELS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models")

# CPU threads llama.cpp may use. The UNO Q has 4 cores; MT2's first version
# used all 4 (389% CPU), so try 1, 2 and 4 on the board.
N_THREADS = 4

# 4-bit format of the model file: "Q4_K_M" (better quality) or "Q4_0" (simpler,
# often faster on ARM CPUs). Both are listed for each model below.
QUANT = "Q4_K_M"

# Confidence (0 to 1) is how sure the model was of the command it wrote,
# combined from its token probabilities by CONFIDENCE_METHOD ("product",
# "min" or "mean"; see llm.confidence). Then:
#   below LOW_THRESHOLD              -> treated as "unknown": confused face + polite refusal
#   LOW_THRESHOLD to HIGH_THRESHOLD  -> the pet asks "...Want me to?"
#   HIGH_THRESHOLD and above         -> the pet acts
# Compared in tests/evaluate.py (docs/confidence_methods.csv).
CONFIDENCE_METHOD = "product"
LOW_THRESHOLD = 0.2
HIGH_THRESHOLD = 0.5

# How long a "...Want me to?" question waits for "yes" before it's forgotten
PENDING_SECONDS = 30

# Working memory for one conversation, in tokens. The prompt is ~300-400
# tokens and an answer is under 40, so 1024 leaves room without wasting RAM.
N_CTX = 1024

MAX_ANSWER_TOKENS = 48      # two commands with long text fit in about 35 tokens

# The models to compare. Each comes from a Hugging Face repo that needs no login.
#   qwen:  Qwen2.5-0.5B-Instruct, official Qwen repo, Apache 2.0 license
#   gemma: Gemma 3 1B instruct, bartowski's copy of Google's model, Gemma Terms of Use
#          (Google's own GGUF repo needs a login + license click; same license either way)
MODELS = {
    "qwen": {
        "repo": "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
        "files": {"Q4_K_M": "qwen2.5-0.5b-instruct-q4_k_m.gguf",
                  "Q4_0": "qwen2.5-0.5b-instruct-q4_0.gguf"},
    },
    "gemma": {
        "repo": "bartowski/google_gemma-3-1b-it-GGUF",
        "files": {"Q4_K_M": "google_gemma-3-1b-it-Q4_K_M.gguf",
                  "Q4_0": "google_gemma-3-1b-it-Q4_0.gguf"},
    },
}


def model_path(name, quant=QUANT):
    """Where the GGUF file for model `name` in format `quant` lives on disk."""
    return os.path.join(MODELS_DIR, MODELS[name]["files"][quant])


def model_url(name, quant=QUANT):
    """Hugging Face's direct download address for that file."""
    repo = MODELS[name]["repo"]
    filename = MODELS[name]["files"][quant]
    return f"https://huggingface.co/{repo}/resolve/main/{filename}"


# ---------------------------------------------------------------------------
# Motion sensor (src/imu.py). Shake numbers measured on the HW6 recordings
# (biggest shake per 0.1 s): Standing median 14 mg, max 128 mg; Walking median
# 404 mg; Running median 1058 mg. RE-MEASURE ON THE REAL PET (docs/board_day.md):
# shaking a box by hand isn't the same as a sensor worn while running.
# ---------------------------------------------------------------------------
SHAKE_MG = 300.0            # a 0.1 s check counts as shaky above this (mg)
SHAKE_MIN_CHECKS = 5        # "shaking" = at least this many shaky checks in the last 10 (1 s)
DIZZY_RISE_PER_S = 0.5      # dizziness added per second of shaking (0 = calm, 1 = max)
DIZZY_HALF_LIFE_S = 10.0    # dizziness halves every this many seconds
DIZZY_ON = 0.5              # dizzy face from this level...
DIZZY_OFF = 0.15            # ...until it falls below this one (about 17 s after a short shake)
GYRO_WEIGHT = 0.98          # complementary filter: share of gyro vs gravity for pitch/roll
BIAS_SECONDS = 2.0          # gyro averaged this long at startup, while still
BIAS_MAX_GYRO_DPS = 20.0    # "still" during calibration: every gyro axis below this...
BIAS_MAX_ACCEL_ERROR_G = 0.25 # ...and total acceleration within this of 1 g. Was 0.1, but
                              # the real MPU-6050 reads 1.10-1.15 g at rest (board day,
                              # 2026-12-03), so it never counted as still and never calibrated.
IMU_POLL_SECONDS = 0.1      # new readings are fetched this often (like MT2)

# How the MPU-6050 sits on the robot (it's taped to the deck, so it may be turned).
# The robot's axes: x = forward, y = left, z = up. Each entry says which SENSOR
# axis points that way, with "-" if it points the opposite way. Applied to the
# accelerometer and the gyro together, for the real sensor only (RealIMU).
# Example: sensor's -y points forward, x points left, z up -> ("-y", "x", "z").
# With this frame, a left turn makes yaw positive, so YAW_SIGN stays 1.
# CALIBRATE each session (docs/board_day.md): flat, on its nose, on its side.
IMU_AXES = ('-x', '-y', 'z')
# Where the readings are fetched:
#   "step"    inside Pet.step(), on the main thread, between messages. This is how
#             HW6 used the Bridge (Bridge.call only from the main loop). While a
#             model call or a scroll is running nothing is fetched, but the sketch
#             buffers up to 20 s of readings, and they're all processed afterwards.
#   "thread"  a background thread, 10 times a second, even while a command runs.
#             Smoother, but calls the Bridge from a second thread: try it on the board.
IMU_READ_MODE = "step"

# Recordings the laptop's FakeIMU replays (real sensor data from HW6). The
# default "desk scenario": still, then a shake, then still again, looping.
HW6_RAW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                       "HW6 - Gait Identifier", "data", "raw")
REPLAY_SCENARIO = [         # (recording, start second, how many seconds)
    (os.path.join(HW6_RAW, "Mohammed_Standing_20261021_011929.csv"), 0, 30),
    (os.path.join(HW6_RAW, "Mohammed_Running_20261021_005452.csv"), 2, 6),
    (os.path.join(HW6_RAW, "Mohammed_Standing_20261021_021140.csv"), 0, 60),
]

# ---------------------------------------------------------------------------
# Personality (src/personality.py): simple timers
# ---------------------------------------------------------------------------
BLINK_MIN_S = 3.0           # time between blinks: random, between these two
BLINK_MAX_S = 7.0
BLINK_SECONDS = 0.15        # how long the eyes stay closed
SLEEPY_AFTER_S = 180.0      # sleepy face after this long with no messages
GREET_AFTER_S = 180.0       # a message after this long a silence makes the pet happy
COMMAND_HOLD_S = 3.0        # after a command, its result shows at least this long

# Animations (matrix only, never the wheels; approved on the board 2026-12-03).
# Each is a list of (frame, seconds); src/faces.py has the frames.
WAKE_UP_FRAMES = [("sleepy", 0.6), ("peek", 0.4), ("happy", 0.5), ("peek", 0.3)]   # at start-up
WAKE_PEEK_EVERY_S = 4.0     # while the model loads: half-open eyes every this many seconds...
WAKE_PEEK_S = 0.4           # ...for this long
READY_FRAMES = [("happy", 0.3), ("blink:happy", 0.15), ("happy", 0.3), ("blink:happy", 0.15)]  # model ready
GLANCE_MIN_S = 20.0         # idle: the eyes glance left or right every 20-40 s (random)...
GLANCE_MAX_S = 40.0
GLANCE_S = 0.6              # ...for this long
YAWN_FRAMES = [("yawn", 1.2), ("yawn_wide", 0.8), ("yawn", 0.4)]   # once, when it gets sleepy
DIZZY_SPIN_S = 0.15         # dizzy (while idle): the eyes' gap moves one step this often
THINKING_STEP_S = 0.12      # the thinking ring moves one step this often while the model runs
THINKING_MAX_S = 30.0       # safety: the thinking animation stops by itself after this long
SLEEPY_BEFORE_YAWN_S = 0.4  # a command that sets the sleepy face: the face first, then a yawn
FLOURISH_HOP_S = 0.15       # after a command that doesn't set a face: 2 hops up, this long each
TILT_REACT_DEG = 25.0       # "whoa" face when pitch or roll is this far from the resting angle...
TILT_CALM_DEG = 17.0        # ...until it's back within this
TILT_REST_TAU_S = 20.0      # the resting angle slowly follows the real one (for a sensor mounted at an angle)
TILT_MAX_S = 10.0           # tilted this long = it's resting like that now: accept it as the new rest
                            # before dizzy/sleepy/blinking take over again
STEP_SECONDS = 0.1          # the main loop checks for messages this often

# ---------------------------------------------------------------------------
# Fallback: llama.cpp's own llama-server program instead of llama-cpp-python
# (src/llm.py, ServerTranslator; used with --server). The program's path comes
# from the LLAMA_SERVER environment variable, or "llama-server" on the PATH.
# ---------------------------------------------------------------------------
LLAMA_SERVER = os.environ.get("LLAMA_SERVER", "llama-server")
SERVER_PORT = 8089
SERVER_START_TIMEOUT_S = 180   # loading a model on the board can take a while

# ---------------------------------------------------------------------------
# Wheels (src/motion.py). Added 2026-12-02 for the professor's "drive forward"
# demo. Everything marked CALIBRATE is measured on board day (docs/board_day.md).
# ---------------------------------------------------------------------------
# Safety caps: every move is limited, whatever was asked. A bigger request
# drives the cap, and the reply says so.
MAX_DRIVE_CM = 50           # longest drive (pick tomorrow: ~100 on the floor, less on a desk)
MAX_DRIVE_S = 2.4           # and never longer than this, whatever the distance
                            # (with CM_PER_S = 20, 3 s is 60 cm: raise both together)
MAX_TURN_DEG = 360          # largest turn (also what "spin" turns)
MAX_TURN_S = 6.0            # a turn gives up after this long (e.g. the gyro isn't working)
DEFAULT_DRIVE_CM = 20       # "drive forward" with no distance
DEFAULT_TURN_DEG = 90       # "turn left" with no angle

CM_PER_S = 26.8             # CALIBRATE: how far the pet drives in 1 s at DRIVE_SPEED
DRIVE_SPEED = 150           # motor power for driving, 0-255 (MT2's latch used 150)
TURN_SPEED = 130            # motor power for turning in place
TURN_SLOW_DEG = 45.0        # the last this many degrees before the stop point: at TURN_SLOW_SPEED
TURN_SLOW_SPEED = 100       # slower = less coasting; 90 still turned on the floor but hummed near a stall
KP = 4.5                    # CALIBRATE: driving straight, motor power added/taken per degree off course
TURN_COAST_DEG = 17.0       # CALIBRATE: stop turning this many degrees early (it coasts)
MOTOR_TICK_S = 0.05         # the motor loop: read the gyro, adjust, refresh the motors (20 Hz)
# The sketch stops the motors by itself if no motor command arrives for 300 ms
# (WATCHDOG_MS in board_app/sketch/sketch.ino), so MOTOR_TICK_S must stay well below that.

# Directions. CALIBRATE: flip a sign if that wheel runs backwards, or if a left
# turn makes yaw go negative.
LEFT_MOTOR_SIGN = 1
RIGHT_MOTOR_SIGN = -1
MOTORS_SWAPPED = False      # CALIBRATE: True if the LEFT motor is on the Maker Drive's M2 and the
                            # right one on M1 (instead of rewiring); the signs are per real wheel
YAW_SIGN = 1                # +1: turning left counts as positive degrees

WIGGLE_DEG = 20             # "wiggle": turn this far left, then right (keyword rules)
SPIN_DIZZY_S = 3.0          # after "spin": how long the dizzy face shows

# Light sensor (photoresistor on A0, read through a voltage divider: 0-1023)
DARK_LEVEL = 200            # CALIBRATE: below this the pet gets sleepy (dark)
LIGHT_POLL_S = 1.0          # read the light this often

# The laptop's simulated robot (src/hardware.py SimRobot): a pretend 2-wheel pet
SIM_MAX_CM_S = 34.0         # wheel speed at full power (255): gives ~20 cm/s at DRIVE_SPEED
SIM_TRACK_CM = 12.0         # distance between the two wheels
SIM_RIGHT_WEAKER = 0.08     # the right wheel is 8% weaker, so the pet curves without the P controller
SIM_LIGHT = 800             # pretend light reading (bright); --dark makes it 50
