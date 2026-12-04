# Board day: the first hours with the UNO Q

Two parts:
- **A. Tonight (no chassis, no motors):** deploy, MQTT, faces, llama.cpp, the test set, and
  the motion sensor if it's wired.
- **B. Tomorrow (with the chassis and motors):** the wheels, calibration, and the demo check.

Do one step at a time, and write every result (numbers, error messages) into `lab_log.md`
as you go. Each step says **what you should see**.

Where the commands run:
- **ArduinoApps:** in `~/Documents/GitHub/ArduinoApps` (the deploy kit; its
  `desk-pet` folder is a symlink to this project's `board_app_build/`).
- **Deploying is always one command, from the project folder:**
  `python board_app/deploy_pet.py`. It builds `board_app_build/` (real files instead of the
  `src/` symlinks), deletes leftover links on the board, then runs the kit's own
  `deploy.py desk-pet`. Never run `deploy.py desk-pet` on its own: over USB, `adb push`
  copies the symlinks as links, and the app fails with "No module named 'settings'".
- **project:** in this project's folder, with the venv active (`source ../../.venv/bin/activate`).

`tools/deploy.py` finds the board over USB first, then Wi-Fi. First, in every new
terminal, let it find adb:

    export PATH="$HOME/Library/Arduino15/packages/arduino/tools/adb/32.0.0:$PATH"

Board facts (checked 2026-12-03): hostname `Mohammed`, aarch64, 4 cores, 3.7 GB memory
(3.0 GB free), 2.7 GB free disk, Wi-Fi up. Your MT2 `safe-app` was the running app
(and stays the power-up app unless step B8 changes it).

---

# A. Tonight: no motors

Settings in `board_app/python/main.py` for tonight (already set):
- `WHEELS = False`: drive/turn/spin reply "I don't have wheels attached".
- `LIGHT_SENSOR = False`: A0 isn't read (an unconnected pin can read "dark").
- `LLM = None`: rules only, until step A3 shows llama.cpp works.

## A1. Deploy, MQTT, retained status, Last Will (15 min)

- [ ] **ArduinoApps:** `python3 tools/deploy.py --cmd "hostname"` → **see:** `Mohammed`.
      (Campus IPs get reused by classmates' boards, so always check.)
- [ ] **project:** `python board_app/deploy_pet.py`
      → **see:** it stops `safe-app`, copies the files, **compiles the sketch**, and starts.
      This is the first compile of the new sketch (sign-magnitude motors, the
      watchdog, `light()`): if it fails, copy the compiler error into the lab log and stop here.
      The last log lines should include `MQTT: connected to test.mosquitto.org:8080 over websockets`.
- [ ] Look at the matrix → **see:** the happy face, blinking every 3-7 s.
- [ ] **project:** `python tests/send_command.py "text: Hi"` → **see:** `HI` on the matrix,
      then the reply `I am done`.
- [ ] **project:** `python tests/send_command.py --status`, wait 6 s, run it again
      → **see:** a JSON status both times (`"state": "idle"`, `"face": "happy"`, ...). It
      arrives at once, even though you only subscribe *after* it was sent: that's the
      **retained** message.
- [ ] **project:** `python tests/send_command.py "drive forward"` → **see:**
      `I don't have wheels attached. I am done` (no motors tonight).
- [ ] **Last Will.** Kill the app's container hard (no clean shutdown), **ArduinoApps:**
      `python3 tools/deploy.py --cmd "docker kill desk-pet-main-1"`
      → wait about 25 s, then **project:** `python tests/send_command.py --status`
      → **see:** `{"state": "offline"}`. The broker published the Last Will because the pet
      stopped answering its pings.
      (If App Lab restarts the container by itself, you may see `idle` come back soon
      after, which is fine. Write down which happened.)
- [ ] Start it again if needed, **ArduinoApps:**
      `python3 tools/deploy.py --cmd "arduino-app-cli app start /home/arduino/ArduinoApps/desk-pet"`
      → **see:** `--status` back to `idle`.
- [ ] App log any time, **ArduinoApps:**
      `python3 tools/deploy.py --cmd "arduino-app-cli app logs /home/arduino/ArduinoApps/desk-pet --tail 30"`

## A2. Every face on the matrix (5 min)

- [ ] **project:** send each of these and look at the matrix:
      ```
      for m in "face: happy" "face: sad" "face: sleepy" "face: dizzy" "face: confused" "clear" "text: HI" "text: HELLO THERE FRIEND"; do
        python tests/send_command.py "$m"; sleep 3; done
      ```
      → **see:** each face (the same drawings as `src/faces.py`), `clear` turns every
      pixel off, `HI` stays still for 2 s, the long text scrolls once, and then the
      chosen face comes back. Every reply is `I am done`.
- [ ] `python tests/send_command.py "dance"` → **see:** the confused face for 2 s and a polite refusal.
- [ ] `python tests/send_command.py "do a backflip"` → **see:** the confused face, and
      "I can't do that: I'm a little pet on two wheels…".
- [ ] Blinking: watch happy, sad or confused for 10 s → **see:** the eyes close for an
      instant every 3-7 s. Sleepy and dizzy don't blink.
- [ ] The **thinking** face only shows while the model runs: you'll see it in A5.

## A3. llama.cpp on the board: load the model and time one command (20-40 min)

**A3a. Copy the model** (the hidden `.models/` folder, which deploy.py never copies or
overwrites; inside the container it's `/app/.models`):
- [ ] **ArduinoApps:** `python3 tools/deploy.py --cmd "mkdir -p ~/ArduinoApps/desk-pet/.models ~/ArduinoApps/desk-pet/.bin"`
- [ ] **project:** `adb push models/qwen2.5-0.5b-instruct-q4_k_m.gguf /home/arduino/ArduinoApps/desk-pet/.models/`
      → **see:** about 491 MB transferred.
- [ ] **ArduinoApps:** `python3 tools/deploy.py --cmd "docker exec desk-pet-main-1 ls -la /app/.models"`
      → **see:** the .gguf file.

**A3b. The prebuilt llama-cpp-python** (PyPI only has source code, which would compile
on the board; the project's own index has a prebuilt ARM build):
- [ ] Install it into the running app (temporary, gone at the next deploy), **ArduinoApps:**
      `python3 tools/deploy.py --cmd "docker exec desk-pet-main-1 /app/.cache/.venv/bin/pip install --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu llama-cpp-python==0.3.38"`
      → **see:** it downloads a `...manylinux...aarch64.whl` and installs it.
      If it says **"Building wheel for llama-cpp-python"**, no prebuilt file matched:
      Ctrl+C and go to A3c.
- [ ] Load the model and time one command, **ArduinoApps:**
      `python3 tools/deploy.py --cmd "docker exec desk-pet-main-1 /app/.cache/.venv/bin/python -c \"import sys,time; sys.path.insert(0,'/app/python'); import settings; settings.MODELS_DIR='/app/.models'; import llm; s=time.time(); t=llm.Translator('qwen', n_threads=2); print('load', round(time.time()-s,1), 's'); r=t.translate('yo put a smiley up'); print(r[0], round(r[2],2), 's')\""`
      → **see:** `load … s`, then `face: happy <seconds>`.
      - **Write down both times.** The laptop: load 0.6 s, about 0.2 s a command.
        Expect the board to be several times slower.
      - **"Illegal instruction"** (exit code 132): the prebuilt build uses instructions
        the Cortex-A53 doesn't have. Go to A3c.

**A3c. Only if A3b failed: the llama-server fallback.**
- [ ] It needs a build for the board, made on the Mac in an arm64 Linux container (needs
      Docker). Choices that matter:
      - a release tag at least two weeks old
      - a Debian image no newer than the board's
      - `armv8-a` so it runs on the A53
      - static linking, so it's one file
      ```
      docker run --rm --platform linux/arm64 -v "$PWD":/out debian:bookworm bash -c "
        apt-get update && apt-get install -y build-essential cmake git &&
        git clone --depth 1 --branch <TAG> https://github.com/ggml-org/llama.cpp /src &&
        cmake -S /src -B /b -DGGML_NATIVE=OFF -DGGML_CPU_ARM_ARCH=armv8-a \
              -DBUILD_SHARED_LIBS=OFF -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release &&
        cmake --build /b --target llama-server -j &&
        cp /b/bin/llama-server /out/"
      ```
- [ ] `adb push llama-server /home/arduino/ArduinoApps/desk-pet/.bin/`, then **ArduinoApps:**
      `python3 tools/deploy.py --cmd "chmod +x ~/ArduinoApps/desk-pet/.bin/llama-server; docker exec desk-pet-main-1 /app/.bin/llama-server --version"`
      → **see:** a version line. "GLIBC_2.xx not found" = the image is too new; "Illegal
      instruction" = check the armv8-a flags.
- [ ] If it's too late tonight to build it, note it: the pet still runs with `LLM = None`.

## A4. The command test set on the board vs the laptop (20 min)

`board_app/python/bench.py` runs the 30-row main test set (v2) with Qwen alone, once per
thread count, each in its own process. It saves every answer on the board. The pet keeps
running with `LLM = None`, so the benchmark has the CPU to itself.

- [ ] **ArduinoApps** (add `--server` if you used A3c):
      `python3 tools/deploy.py --cmd "docker exec desk-pet-main-1 /app/.cache/.venv/bin/python /app/python/bench.py --threads 1 2 4"`
      → **see:** one line per thread count, with load time, first call, average and
      slowest time, `right` (of 30), peak memory, and where the answers were saved.
- [ ] In a second terminal while it runs, **ArduinoApps:**
      `python3 tools/deploy.py --cmd "top -b -n 1 | head -12; free -m"` → write down CPU %
      (MT2's first version used 389%) and free memory.
- [ ] Copy the 2-thread answers to the laptop and compare, **project:**
      ```
      adb pull /home/arduino/ArduinoApps/desk-pet/bench_answers_2t.csv /tmp/
      python tests/compare_board.py /tmp/bench_answers_2t.csv
      ```
      → **see:** "Same answer on N of 30 rows", the board's and the laptop's right
      answers (laptop: **14 of 30**), and every row that differs. A few close calls may
      differ: ARM arithmetic isn't bit-for-bit the laptop's.
- [ ] Optional: `--quant Q4_0` (push that model file too). It's often faster on ARM.
- [ ] Pick `THREADS` (in `main.py`): the fewest threads with an acceptable time,
      leaving cores for MQTT and the matrix. This is **run 6** (the board run): put the
      numbers in the lab log.

**A4b. Turn the model on in the pet:**
- [ ] If A3b worked, add these two lines to `board_app/python/requirements.txt`. (Unknown:
      whether App Lab accepts the first line. If the app then fails to start, remove both
      and use A3c.)
      ```
      --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
      llama-cpp-python==0.3.38
      ```
- [ ] Set `LLM = "qwen"` (plus `USE_SERVER = True` after A3c) and `THREADS` in
      `board_app/python/main.py`, then **project:** `python board_app/deploy_pet.py`
      → **see:** in the log, `Model ready: loaded in … s, warm-up … s`.
- [ ] **project:** `python tests/send_command.py "creep backward 5 inches"` (a message the
      keyword rules didn't know on 2026-12-03, so the model ran; since then the rules know
      it: use "do a little dance" to see the model run) → **see:** the **thinking** face on the
      matrix while the model works, and in the app log the model's answer, confidence and seconds.
- [ ] The professor's script, **project:** "do a backflip" → refused (without the model),
      "drive forward" → `I don't have wheels attached` tonight (the rules understood it).

## A5. Only if the MPU-6050 is wired: shake, dizzy, yaw (20 min). Otherwise: tomorrow

**Tonight (2026-12-03) the sensor is loose on the table** (VCC → 3.3 V, GND, SDA, SCL), not
on the robot. So:
- **skip the `IMU_AXES` steps** (flat / tail / side): there's no robot to define forward
  yet. Keep the default `("x", "y", "z")`, and redo them tomorrow once it's taped on the deck.
- **Lay the sensor board flat, chip side up.** Then the sensor's z points up, and turning
  the board left (counter-clockwise, seen from above) should make `turned` go **positive**.
- **Do the shake / dizzy and yaw-by-hand steps** by moving the sensor board itself.

The sensor will be taped to the deck, so (tomorrow) first work out how it's turned
(`IMU_AXES` in `src/settings.py`; robot axes: **x forward, y left, z up**).

- [ ] Open Python inside the running app, **ArduinoApps:** `python3 tools/deploy.py --python`, then:
      ```
      from arduino.app_utils import Bridge
      def raw():
          b = []
          while not b:                       # the pet empties the buffer 10x a second
              b = list(Bridge.call("get_batch"))
          return [round(v, 2) for v in b[1:4]]   # ax, ay, az of the newest batch (in g)
      raw()
      ```
- [ ] Robot **flat** on the table: `raw()` → the axis near **+1** points up (robot z);
      near **-1** means that axis points down (write it as "-").
- [ ] Robot **on its tail, nose straight up**: the axis near +1 is robot **x** (forward).
- [ ] Robot **on its right side** (right side down): the axis near +1 is robot **y** (left).
- [ ] Write them in order (forward, left, up), e.g. `IMU_AXES = ("-y", "x", "z")`, and redeploy.
      If the pet won't start because the setting "is a mirror image", one reading was
      misread: check again.
- [ ] Leave it **still for 3 s** (the gyro calibrates at startup), then **project:**
      `python tests/send_command.py "report_imu"` → **see:** pitch and roll near 0 when flat.
- [ ] `python tests/send_command.py "reset your direction"`, turn the robot **90° left by
      hand** on the table, `report_imu` → **see:** `turned` about **+90°**. Turning right
      should give about −90°. If the sign is wrong, the `IMU_AXES` up-axis sign is wrong.
- [ ] Still: `--status` a few times → **see:** `shake_mg` low (MT2's still box read ≤ 25 mg).
- [ ] Tap the desk, then **shake it hard for 2 s** → **see:** `shake_mg` jumps, and after
      about 1 s of shaking the face turns **dizzy** by itself (`"dizzy": true`), then calms
      down 20-30 s later. Set `SHAKE_MG` between "tap" and "shake" if needed (guess: 300 mg).
- [ ] Optional: `IMU_READ_MODE = "thread"` instead of `"step"`, redeploy, and watch the log
      for Bridge errors or "IMU read failed". Keep `"thread"` only if it runs cleanly.

---

# B. Tomorrow: the chassis and the wheels

## B6. Wiring (power OFF while wiring)

- Maker Drive **M1A ← D10** (PWM), **M1B ← D12** (direction): left wheel.
- Maker Drive **M2A ← D11** (PWM), **M2B ← D13** (direction): right wheel.
- Maker Drive power from the **UNO Q 5 V and GND** pins.
- Photoresistor: 3.3 V → photoresistor → A0 → resistor → GND (a voltage divider).
- The board on its tape pads with the 6.5 mm gap; the MPU-6050 taped on the deck.
- Set `WHEELS = True` (and `LIGHT_SENSOR = True` once the photoresistor is in) in
  `board_app/python/main.py`, then redeploy.

## B7. The wheels (45 min)

### Guided calibration (`board_app/calibrate.py`, prepared 2026-12-03)

Run each step yourself in a terminal from the project folder (it speaks cues, asks
questions, and waits for your answers). Needs `WHEELS = True` in `board_app/python/main.py`
and a redeploy first. Each step shows the old and new `src/settings.py` line and saves only
after you type `y`, then offers to redeploy. Copy its "Lab log:" lines into the lab log.

1. **`python board_app/calibrate.py directions`** (robot on a box, wheels up): each wheel spins
   alone at +120 for 2 s; answer "would it roll the robot forward?" → `LEFT_MOTOR_SIGN`,
   `RIGHT_MOTOR_SIGN`; then both together to confirm.
2. **`python board_app/calibrate.py axes`** (sensor taped on the deck): hold the robot flat,
   on its nose, and on its right side, 3 s each → `IMU_AXES` (it refuses a mirror image or a
   sloppy pose). After the redeploy it checks: flat → pitch and roll near 0, a 90° left turn
   by hand → "turned" near +90.
3. **`python board_app/calibrate.py distance`** (about 1 m of the demo surface): three
   "drive: forward 2 s" runs, you type the cm each time → `CM_PER_S` (average) and
   `MAX_DRIVE_S` (= `MAX_DRIVE_CM` / `CM_PER_S` + 0.5). Choose `MAX_DRIVE_CM` (about 100 on
   the floor) in settings.py before this step.
4. **`python board_app/calibrate.py turns`** (on the floor, a mark lined up with the front):
   "turn: left 90" and "turn: left 180", you type the real angle → `TURN_COAST_DEG` (overshoot
   → stop earlier). Then a 2 s drive: straight / curved / wiggled → `KP` (×1.5 or ÷1.5).
5. **`python board_app/calibrate.py power`** (on the power bank, wheels on the floor): drive
   forward and back, turn 180, spin; each checked for a reset (board uptime, the sketch's
   reading number) and you report the matrix. Optional stall test: hold the robot while the
   wheels push at 180 for 1 s (a stalled motor draws the most current).

The manual checklist below is the fallback if the script can't reach the board.


The sketch drives each wheel "sign-magnitude": the direction pin LOW for forward (duty =
speed); HIGH for backward, with the duty inverted (255 − speed), because with the
direction pin HIGH the Maker Drive brakes during the "on" part of each pulse. Every stop
sets direction LOW and duty 0.

**Done on 2026-12-03 night, motors loose on the table** (not mounted, so forward vs
backward wasn't decided; lab log): each wheel turns both ways at ±100 at the same speed, the
wrong wheel never moves, `motors(0, 0)` brakes at once, the watchdog stops a wheel when the
sender is killed with `kill -9`, both at +100 and +180 cause no reset on laptop USB (Linux
uptime and the matrix face unchanged), and opposite directions at ±130 work. **Still to do
once mounted:** which way is forward (the signs), the reset check on the floor (more current),
and stopping the app during a real drive.

**Sketch safety (2026-12-03 night):** the motor watchdog now also runs outside `loop()` (a
Zephyr timer + the system work queue), with a lock around the wheel pins, and the sensor is
read in one burst with failed reads skipped. `Bridge.call("safety_stats")` returns
[watchdog-job stops, loop() backup stops, failed sensor reads]. **`ENABLE_TEST_HOOKS` in
`board_app/sketch/sketch.ino` must stay `false` in every normal build.** It only adds
`test_freeze_loop`, which blocks `loop()` on purpose to test the watchdog. Check after a deploy:
`Bridge.call("test_freeze_loop", 100)` must fail with "method test_freeze_loop not available".

- [ ] **Wheels up** (robot on a box). One wheel at a time, from **ArduinoApps:**
      `python3 tools/deploy.py --python`:
      ```
      from arduino.app_utils import Bridge
      import time
      for i in range(5): Bridge.call("motors", 150, 0); time.sleep(0.2)
      ```
      → **see:** the left wheel turns **forwards** for 1 s, then stops by itself (the
      watchdog). Then `(-150, 0)`: backwards at the **same** speed (if backwards is
      much faster or slower, the duty inversion is wrong: check D12). Then `(0, 150)` and
      `(0, -150)` for the right wheel. If a wheel turns the wrong way, flip
      `LEFT_MOTOR_SIGN` / `RIGHT_MOTOR_SIGN` in `src/settings.py` (or swap its motor wires).
      If D13 drives an onboard LED, it lights when the right wheel goes backwards: harmless.
- [ ] **Both wheels:** `(150, 150)`, then `(255, 255)` → **watch the matrix and the log for
      a board reset** (the face vanishes or the sketch restarts). Both motors run from the
      board's 5 V now. If it resets, give the Maker Drive its own power (keep GND shared).
- [ ] **Watchdog:** `Bridge.call("motors", 150, 150)` once, nothing else → **see:** both
      wheels stop by themselves within about 0.3 s. Then during a real drive, stop the app
      (`arduino-app-cli app stop …`) → the wheels must stop.
- [ ] **Light sensor:** `Bridge.call("light")` in room light, then covered by a hand. Set
      `DARK_LEVEL` between the two.
- [ ] On the floor, **project:** `python tests/send_command.py "turn left"` → it must turn
      **left** and stop near 90°. If it turns right or spins until the 6 s timeout, check
      `IMU_AXES` (A5).
- [ ] **cm per second:** `drive: forward 2 s`, measure the distance, divide by 2 → `CM_PER_S`.
      Use the demo's surface. Then set `MAX_DRIVE_CM` (~100 on the floor, less on a desk)
      and raise `MAX_DRIVE_S` to about MAX_DRIVE_CM / CM_PER_S + 0.5.
- [ ] **Turns:** `turn: left 90` three times. Overshoots → raise `TURN_COAST_DEG`; stops
      short → lower it. Then `turn: right 45` and `spin`.
- [ ] **Drive straight (KP):** `drive: forward 2 s`, watch "off course" in the log. It still
      curves → raise KP (5, 8); it wiggles → lower KP; a few degrees of steady offset is
      normal for a P controller.
- [ ] **Stop:** `drive: forward 3 s`, then `stop` after 1 s → it stops at once. Also try
      "please stop".

## B8. Demo check

- [ ] Over MQTT: `text: Hi`, "yo put a smiley up", "how are you", a shake, `face: sad`
      while dizzy, then the professor's script: "do a backflip" (refused), "drive forward"
      (drives 20 cm), "turn left", "spin around", "stop".
- [ ] Make it the power-up app (as MT2 did), **ArduinoApps:**
      `python3 tools/deploy.py --cmd "arduino-app-cli properties set default /home/arduino/ArduinoApps/desk-pet"`
- [ ] Backup: if the model is too slow or broken, set `LLM = None` (keyword rules only).
