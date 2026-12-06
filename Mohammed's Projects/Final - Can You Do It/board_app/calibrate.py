"""Guided calibration after the chassis is assembled (laptop side, run it yourself).

    python board_app/calibrate.py directions   which wheel is on M1/M2 and which way it turns
                                               -> MOTORS_SWAPPED, LEFT/RIGHT_MOTOR_SIGN
    python board_app/calibrate.py axes         sensor on the deck -> IMU_AXES
    python board_app/calibrate.py distance     3 timed drives + a ruler -> CM_PER_S
    python board_app/calibrate.py turns        90 and 180 on the floor -> TURN_COAST_DEG, KP
    python board_app/calibrate.py power        power bank test with the wheels on the floor

Run from the project folder, in your own terminal: it speaks each cue (macOS
"say"), asks you questions, and waits for your answers. The pet must be running
on the board with WHEELS = True. Nothing is written to src/settings.py until you
see the old and new line and type "y"; then it offers to redeploy, so the next
step uses the new value. Results are printed for the lab log.

How it reaches the board: board_app/python/calib_helper.py (deployed with the app,
never imported by it) through the ArduinoApps kit's deploy.py --cmd (USB or
Wi-Fi), and the pet's real commands ("drive: forward 2 s") over MQTT.
"""

import json
import os
import random
import re
import statistics
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
SETTINGS = os.path.join(PROJECT, "src", "settings.py")
MAIN = os.path.join(HERE, "python", "main.py")
sys.path.insert(0, os.path.join(PROJECT, "src"))
import hardware                                                  # noqa: E402  (check_axes)

KIT = os.environ.get("ARDUINO_APPS", os.path.expanduser("~/Documents/GitHub/ArduinoApps"))
ADB_DIR = os.path.expanduser("~/Library/Arduino15/packages/arduino/tools/adb/32.0.0")
HELPER = "docker exec desk-pet-main-1 /app/.cache/.venv/bin/python /app/python/calib_helper.py"
BROKER, PORT = "test.mosquitto.org", 8080
CMD_TOPIC, REPLY_TOPIC = "ME193/q/mohammed/cmd", "ME193/q/mohammed"


# ---------------------------------------------------------------------------
# The decisions (plain functions, unit-tested in tests/test_skills.py)
# ---------------------------------------------------------------------------
AXES = "xyz"


def dominant_axis(accel, min_g=0.7, max_other_g=0.4):
    """("x"/"y"/"z", +1/-1) of the sensor axis that gravity is on, e.g. (0.02, -0.98, 0.1)
    -> ("y", -1). Raises ValueError if the robot wasn't held still in a clear pose."""
    big = max(range(3), key=lambda i: abs(accel[i]))
    others = [abs(accel[i]) for i in range(3) if i != big]
    if abs(accel[big]) < min_g or max(others) > max_other_g:
        raise ValueError(f"no clear 'down' in {accel} g: hold the pose still and square")
    return AXES[big], (1 if accel[big] > 0 else -1)


def solve_axes(flat, nose_down, right_side_down):
    """IMU_AXES from three poses (mean accelerometer readings, in g, sensor axes).

    At rest the accelerometer reads +1 g along whatever points UP:
      flat on the floor     -> robot z (up) is the axis reading +1 g
      on its nose           -> robot x (forward) points DOWN: the axis reading -1 g
      on its right side     -> robot y (left) points UP: the axis reading +1 g
    """
    def spec(axis, sign):
        return axis if sign > 0 else "-" + axis
    z_axis, z_sign = dominant_axis(flat)
    x_axis, x_sign = dominant_axis(nose_down)
    y_axis, y_sign = dominant_axis(right_side_down)
    axes = (spec(x_axis, -x_sign), spec(y_axis, y_sign), spec(z_axis, z_sign))
    hardware.check_axes(axes)            # each axis once, and a rotation (not a mirror)
    return axes


def directions_from_answers(m1_wheel, m1_forward, m2_wheel, m2_forward):
    """(LEFT_MOTOR_SIGN, RIGHT_MOTOR_SIGN, MOTORS_SWAPPED) from what each channel did.

    m1_wheel/m2_wheel: "left" or "right", the wheel that moved when only M1 (or M2)
    got +120. m1_forward/m2_forward: True if that wheel turned the robot's forward way.
    """
    if {m1_wheel, m2_wheel} != {"left", "right"}:
        raise ValueError(f"M1 moved the {m1_wheel} wheel and M2 the {m2_wheel} one: "
                         "each channel must move a different wheel")
    swapped = m1_wheel == "right"
    sign = {m1_wheel: 1 if m1_forward else -1, m2_wheel: 1 if m2_forward else -1}
    return sign["left"], sign["right"], swapped


def channel_powers(left, right, swapped):
    """(M1, M2) powers for real-wheel powers, as motion._set sends them."""
    return (right, left) if swapped else (left, right)


def cm_per_s(distances_cm, seconds):
    """Average distance / drive time, rounded to 0.1 cm/s."""
    return round(statistics.mean(distances_cm) / seconds, 1)


def max_drive_s(max_drive_cm, speed_cm_s):
    """board_day.md: MAX_DRIVE_S about MAX_DRIVE_CM / CM_PER_S + 0.5 (the distance cap rules)."""
    return round(max_drive_cm / speed_cm_s + 0.5, 1)


def new_turn_coast(old_coast, targets, real_angles):
    """It turned too far (real > target) -> stop earlier (more coast); too short -> less.
    Uses the average error, kept between 0 and 30 degrees."""
    error = statistics.mean(r - t for r, t in zip(real_angles, targets))
    return round(min(30.0, max(0.0, old_coast + error)), 1)


def new_kp(old_kp, answer):
    """Driving straight: "curved" -> 1.5x, "wiggled" -> /1.5, "straight" -> unchanged."""
    if answer == "curved":
        return round(old_kp * 1.5, 1)
    if answer == "wiggled":
        return round(old_kp / 1.5, 1)
    return old_kp


def replace_setting(text, name, value):
    """settings.py text with `NAME = ...` set to `value` (a Python literal as text),
    keeping the line's comment. Returns (new text, old line, new line)."""
    # [ \t] (not \s): spaces within the line only, so the comment of the NEXT line
    # can never be taken for this one's
    pattern = re.compile(rf"^({re.escape(name)}[ \t]*=[ \t]*)(.+?)([ \t]+#.*)?$", re.MULTILINE)
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        raise ValueError(f"expected one line '{name} = ...' in settings.py, found {len(matches)}")
    m = matches[0]
    comment = m.group(3) or ""
    head = m.group(1) + value
    if comment:                                       # keep the comment where it was, if it fits
        width = len(m.group(1) + m.group(2))
        head = head.ljust(width) if len(head) < width else head
    new_line = head + comment
    return text[:m.start()] + new_line + text[m.end():], m.group(0), new_line


# ---------------------------------------------------------------------------
# Talking to Mohammed, the board and the pet
# ---------------------------------------------------------------------------
def say(text):
    print(f"\n>>> {text}")
    try:
        subprocess.run(["say", text], check=False)
    except FileNotFoundError:
        pass                                          # not on a Mac: the printed cue is enough


def ask(question, choices):
    """Ask until one of `choices` is typed."""
    while True:
        answer = input(f"{question} [{'/'.join(choices)}]: ").strip().lower()
        if answer in choices:
            return answer


def ask_number(question):
    while True:
        try:
            return float(input(f"{question}: ").strip())
        except ValueError:
            print("Please type a number.")


def board(command):
    """Run the helper on the board (USB or Wi-Fi via the kit's deploy.py); its JSON answer."""
    env = dict(os.environ, PATH=ADB_DIR + os.pathsep + os.environ.get("PATH", ""))
    out = subprocess.run([sys.executable, os.path.join("tools", "deploy.py"), "--cmd",
                          f"{HELPER} {command}"], cwd=KIT, env=env,
                         capture_output=True, text=True, timeout=120).stdout
    for line in out.splitlines():
        if line.startswith("{"):
            return json.loads(line)
    raise RuntimeError(f"no answer from the board helper:\n{out}")


class PetLink:
    """One MQTT connection to the pet: send a message, wait for its reply."""

    def __init__(self):
        import paho.mqtt.client as mqtt
        self.replies, self.got = [], threading.Event()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, transport="websockets",
                                  client_id=f"pet-calibrate-{random.randrange(16 ** 6):06x}")
        self.client.ws_set_options(path="/mqtt")
        self.client.on_message = self._on_message
        self.client.connect(BROKER, PORT, keepalive=30)
        self.client.loop_start()
        self.client.subscribe(REPLY_TOPIC)

    def _on_message(self, client, userdata, msg):
        self.replies.append(msg.payload.decode("utf-8", errors="replace"))
        self.got.set()

    def send(self, message, timeout=40):
        self.got.clear()
        self.replies.clear()
        self.client.publish(CMD_TOPIC, message)
        if not self.got.wait(timeout):
            raise RuntimeError(f"no reply to {message!r} in {timeout} s: is the pet running?")
        print(f"   pet: {self.replies[-1]}")
        return self.replies[-1]


def read_setting(name):
    with open(SETTINGS) as f:
        m = re.search(rf"^{re.escape(name)}[ \t]*=[ \t]*(.+?)([ \t]+#.*)?$", f.read(), re.MULTILINE)
    return eval(m.group(1), {})                       # our own settings file: plain literals


def save_settings(changes):
    """Show old -> new for each setting; write settings.py only after "y"."""
    with open(SETTINGS) as f:
        text = f.read()
    print("\nProposed changes to src/settings.py:")
    for name, value in changes.items():
        text, old, new = replace_setting(text, name, value)
        print(f"  - {old}\n  + {new}")
    if ask("Save these to src/settings.py?", ["y", "n"]) != "y":
        print("Not saved.")
        return False
    with open(SETTINGS, "w") as f:
        f.write(text)
    print("Saved.")
    if ask("Redeploy now so the board uses them (about 2 minutes)?", ["y", "n"]) == "y":
        subprocess.run([sys.executable, os.path.join(HERE, "deploy_pet.py")], cwd=PROJECT)
        input("Wait until the matrix shows the happy face again, then press Enter.")
    return True


def check_wheels_on():
    with open(MAIN) as f:
        if not re.search(r"^WHEELS = True", f.read(), re.MULTILINE):
            sys.exit("WHEELS is False in board_app/python/main.py: set it to True and redeploy first.")


# ---------------------------------------------------------------------------
# The steps
# ---------------------------------------------------------------------------
def step_directions():
    check_wheels_on()
    say("Wheel directions. Put the robot on a box so both wheels are in the air.")
    input("Press Enter when the wheels are off the ground.")
    seen = {}
    for channel, m1, m2 in (("M1", 120, 0), ("M2", 0, 120)):
        while True:
            say(f"Channel {channel}. Watch which wheel moves. In 3. 2. 1.")
            board(f"wheel {m1} {m2} 2")
            wheel = ask("Which wheel moved?", ["left", "right", "again"])
            if wheel == "again":
                continue
            forward = ask(f"Would the {wheel} wheel have rolled the robot FORWARD?", ["y", "n"]) == "y"
            seen[channel] = (wheel, forward)
            break
    try:
        left, right, swapped = directions_from_answers(*seen["M1"], *seen["M2"])
    except ValueError as e:
        print(f"{e}\nRun this step again.")
        return
    say("Both wheels with these settings. In 3. 2. 1.")
    m1, m2 = channel_powers(120 * left, 120 * right, swapped)
    board(f"wheel {m1} {m2} 2")
    if ask("Did both wheels turn the 'forward' way?", ["y", "n"]) != "y":
        print("Directions don't agree: run this step again.")
        return
    print(f"\nLab log: M1 -> {seen['M1']}, M2 -> {seen['M2']} -> MOTORS_SWAPPED = {swapped}, "
          f"LEFT_MOTOR_SIGN = {left}, RIGHT_MOTOR_SIGN = {right}")
    save_settings({"MOTORS_SWAPPED": str(swapped), "LEFT_MOTOR_SIGN": str(left),
                   "RIGHT_MOTOR_SIGN": str(right)})


def step_axes():
    say("Sensor axes. The sensor must be taped on the deck.")
    poses = [("flat", "Put the robot flat on the floor, wheels down."),
             ("nose", "Stand the robot on its nose: front pointing straight down."),
             ("side", "Lay the robot on its right side: left side pointing up.")]
    readings = {}
    for key, cue in poses:
        say(cue + " Hold it still.")
        input("Press Enter when it's still, then keep holding for 3 seconds.")
        r = board("read 3")
        if "error" in r:
            sys.exit(f"Board helper: {r['error']}")
        readings[key] = r["accel"]
        print(f"   {key}: accel {r['accel']} g ({r['samples']} readings)")
    try:
        axes = solve_axes(readings["flat"], readings["nose"], readings["side"])
    except ValueError as e:
        print(f"Can't work out the axes: {e}\nRun this step again, holding each pose square.")
        return
    print(f"\nLab log: poses {readings} -> IMU_AXES = {axes}")
    if not save_settings({"IMU_AXES": repr(axes)}):
        return
    pet = PetLink()
    say("Check. Put the robot flat on the floor.")
    input("Press Enter when it's flat.")
    pet.send("reset_yaw")
    print("Pitch and roll should both be near 0:")
    pet.send("report_imu")
    say("Now turn the robot about 90 degrees LEFT by hand, slowly, on the floor.")
    input("Press Enter when it's turned.")
    print("'turned' should be near +90 (a left turn is positive):")
    pet.send("report_imu")


def step_distance(runs=3, seconds=2):
    check_wheels_on()
    pet = PetLink()
    say("Distance. Clear about one meter in front of the robot, on the demo surface.")
    distances = []
    for i in range(1, runs + 1):
        input(f"Run {i} of {runs}: put the robot at the start mark, then press Enter.")
        say(f"Run {i}. Driving forward {seconds} seconds. 3. 2. 1.")
        reply = pet.send(f"drive: forward {seconds} s")
        if "stopped early" in reply or "only drive up to" in reply:
            print("That run didn't drive the full time (see the reply): it won't count.")
            continue
        distances.append(ask_number("How far did it drive, in cm (measure the same point on the robot)"))
    if not distances:
        print("No complete runs.")
        return
    speed = cm_per_s(distances, seconds)
    max_cm = read_setting("MAX_DRIVE_CM")
    print(f"\nLab log: {seconds} s drives: {distances} cm -> CM_PER_S = {speed}"
          f" (MAX_DRIVE_CM {max_cm} -> MAX_DRIVE_S {max_drive_s(max_cm, speed)})")
    save_settings({"CM_PER_S": str(speed), "MAX_DRIVE_S": str(max_drive_s(max_cm, speed))})


def step_turns():
    check_wheels_on()
    pet = PetLink()
    say("Turns, on the floor. Put a mark on the floor that lines up with the robot's front.")
    targets, real = [], []
    for target in (90, 180):
        input(f"Line the robot up with the mark, then press Enter for a {target} degree left turn.")
        say(f"Turning left {target}. 3. 2. 1.")
        pet.send(f"turn: left {target}")
        real.append(ask_number(f"How many degrees did it REALLY turn (by eye or protractor)"))
        targets.append(target)
    old = read_setting("TURN_COAST_DEG")
    coast = new_turn_coast(old, targets, real)
    print(f"\nLab log: asked {targets}, real {real} -> TURN_COAST_DEG {old} -> {coast}")
    changes = {"TURN_COAST_DEG": str(coast)} if coast != old else {}
    say("Driving straight. Line the robot up, then watch whether it curves.")
    input("Press Enter to drive forward 2 seconds.")
    pet.send("drive: forward 2 s")
    answer = ask("Did it go straight, curve, or wiggle side to side?", ["straight", "curved", "wiggled"])
    old_kp = read_setting("KP")
    kp = new_kp(old_kp, answer)
    print(f"Lab log: driving straight: {answer} -> KP {old_kp} -> {kp}")
    if kp != old_kp:
        changes["KP"] = str(kp)
    if changes:
        save_settings(changes)
    else:
        print("Nothing to change.")


def step_power():
    check_wheels_on()
    pet = PetLink()
    say("Power bank test with the wheels on the floor. Unplug the laptop USB and use the power bank.")
    input("Press Enter when the pet shows its happy face again on the power bank.")
    moves = ["drive: forward 2 s", "drive: backward 2 s", "turn: left 180", "spin"]
    for move in moves:
        before = board("mark")
        say(f"Watch the matrix. {move}. 3. 2. 1.")
        pet.send(move)
        after = board("mark")
        report(move, before, after)
    if ask("Optional stall test: hold the robot still while the wheels push at 180 for 1 second. Do it?",
           ["y", "n"]) == "y":
        input("Hold the robot firmly (wheels on the floor), then press Enter.")
        before = board("mark")
        say("Stall test. Hold it. 3. 2. 1.")
        board("wheel 180 180 1")
        report("stall at 180", before, board("mark"))


def report(name, before, after):
    """A smaller reading number means the sketch restarted; a smaller uptime, Linux."""
    print(f"Lab log: {name}: {reset_verdict(before, after)}, "
          f"matrix steady: {ask('Did the matrix face stay steady (no blank, no flicker)?', ['y', 'n'])}")


def reset_verdict(before, after):
    """'no reset', 'SKETCH RESET' or 'BOARD REBOOTED', from two mark results."""
    if after["uptime_s"] < before["uptime_s"]:
        return "BOARD REBOOTED"
    b, a = before["reading_number"], after["reading_number"]
    if a is not None and b is not None and a < b:
        return "SKETCH RESET"
    return (f"no reset (uptime {before['uptime_s']:.0f} -> {after['uptime_s']:.0f} s, "
            f"readings {b} -> {a})")


STEPS = {"directions": step_directions, "axes": step_axes, "distance": step_distance,
         "turns": step_turns, "power": step_power}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in STEPS:
        sys.exit(__doc__)
    STEPS[sys.argv[1]]()
