# Board day: the first hours with the UNO Q

A checklist, in order. The biggest risk comes first: whether llama.cpp runs on
the board at all. Write every result (numbers, error messages) into
`lab_log.md` as you go.

Commands marked **laptop** run in `~/Documents/GitHub/ArduinoApps`; the kit's
`tools/deploy.py` finds the board over USB first, then Wi-Fi.

## Before the session (at home, on the laptop)

- [ ] `python -m unittest discover tests` passes, and the pet runs in simulation
      (`python src/pet.py --llm qwen --rules-first`).
- [ ] `models/qwen2.5-0.5b-instruct-q4_k_m.gguf` is downloaded. Also get the Q4_0
      file for step 5: `python src/download_models.py qwen --quant Q4_0`.
- [ ] Optional but recommended: build `llama-server` for the board now (step 4), so
      the fallback is ready if step 3 fails.

## 1. Connect and check it's your board (5 min)

- [ ] Plug in over USB. Let deploy.py find adb (it isn't on the PATH by default),
      **laptop**:
      `export PATH="$HOME/Library/Arduino15/packages/arduino/tools/adb/32.0.0:$PATH"`
- [ ] **laptop**: `python3 tools/deploy.py --cmd "hostname; uname -m; nproc; free -m; df -h /home; cat /etc/os-release | head -3"`
      - The hostname must be **your** board's: campus IPs get reused by classmates' boards.
      - Expect `aarch64` and 4 cores. Write down the free memory, the free disk space
        and the Debian version.
- [ ] Deploy the pet (rules mode, no model). The later steps need its container to
      be running. **laptop**: `python3 tools/deploy.py desk-pet`.
      The board runs one app at a time, so check that nobody else needs the
      board's current app first.
- [ ] The face appears on the matrix and blinks. From the laptop:
      `python tests/send_command.py "text: Hi"` → `I am done`.

## 2. Copy the model to the board (5 min)

The model goes in a hidden folder at the top of the app (`.models/`), which
deploy.py never copies or overwrites. Inside the container it's `/app/.models`.

- [ ] **laptop**: `python3 tools/deploy.py --cmd "mkdir -p ~/ArduinoApps/desk-pet/.models ~/ArduinoApps/desk-pet/.bin"`
- [ ] Copy over USB with adb (or `scp` to the board's address over Wi-Fi):
      `adb push "<project>/models/qwen2.5-0.5b-instruct-q4_k_m.gguf" /home/arduino/ArduinoApps/desk-pet/.models/`
- [ ] Check the container sees it:
      `python3 tools/deploy.py --cmd "docker exec desk-pet-main-1 ls -la /app/.models"`

## 3. Test llama-cpp-python: the prebuilt ARM version (10 min)

PyPI has no prebuilt llama-cpp-python, so a plain `pip install` would try to
compile it on the board. The project's own index has a prebuilt ARM Linux build.

- [ ] Install it into the running app's Python (temporary: it's gone at the next
      deploy, which is fine for a test), **laptop**:
      `python3 tools/deploy.py --cmd "docker exec desk-pet-main-1 /app/.cache/.venv/bin/pip install --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu llama-cpp-python==0.3.38"`
      - If pip starts **compiling** ("Building wheel for llama-cpp-python"), stop it
        (Ctrl+C). That means no prebuilt file matched. Go to step 4.
- [ ] Load the model and translate one message:
      `python3 tools/deploy.py --cmd "docker exec desk-pet-main-1 /app/.cache/.venv/bin/python -c \"import sys; sys.path.insert(0,'/app/python'); import settings; settings.MODELS_DIR='/app/.models'; import llm; t=llm.Translator('qwen', n_threads=2); print(t.translate('yo put a smiley up'))\""`
      - **"Illegal instruction"** (or exit code 132): the build uses instructions
        the Cortex-A53 doesn't have. Go to step 4.
      - It prints `('face: happy', {...}, <seconds>)`: **it works.** Write down the
        seconds. To make it permanent, add these two lines to
        `board_app/python/requirements.txt`, set `LLM = "qwen"` in
        `board_app/python/main.py`, and redeploy:
        ```
        --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
        llama-cpp-python==0.3.38
        ```
        One unknown: whether App Lab's installer accepts the `--extra-index-url`
        line. If the app then fails to start, remove both lines and use step 4.

## 4. Fallback: llama.cpp's own llama-server (20 min if not built in advance)

The same model, prompt and grammar through llama.cpp's server program (`ServerTranslator`
in `src/llm.py`, tested on the laptop: same answer as llama-cpp-python on 42 of 45
test rows).

- [ ] Build it for the board on the M1 laptop in an arm64 Linux container
      (needs Docker). Notes on the choices:
      - Use a release tag that's at least two weeks old, not the newest commit.
      - The Debian version in the image must be the board's or older (see step 1),
        or the program won't start (glibc too new).
      - `GGML_NATIVE=OFF` with `armv8-a` keeps it to instructions the Cortex-A53 has.
      - Static linking puts everything in one file.
      ```
      docker run --rm --platform linux/arm64 -v "$PWD":/out debian:bookworm bash -c "
        apt-get update && apt-get install -y build-essential cmake git &&
        git clone --depth 1 --branch <TAG> https://github.com/ggml-org/llama.cpp /src &&
        cmake -S /src -B /b -DGGML_NATIVE=OFF -DGGML_CPU_ARM_ARCH=armv8-a \
              -DBUILD_SHARED_LIBS=OFF -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release &&
        cmake --build /b --target llama-server -j &&
        cp /b/bin/llama-server /out/"
      ```
- [ ] `adb push llama-server /home/arduino/ArduinoApps/desk-pet/.bin/` and
      `python3 tools/deploy.py --cmd "chmod +x ~/ArduinoApps/desk-pet/.bin/llama-server"`
- [ ] Check it runs inside the container:
      `python3 tools/deploy.py --cmd "docker exec desk-pet-main-1 /app/.bin/llama-server --version"`
      - "not found" or "GLIBC_2.xx not found": the build image's Debian is newer than
        the board's. Rebuild with an older image.
      - "Illegal instruction": check the `armv8-a` flags.
- [ ] Set `LLM = "qwen"` and `USE_SERVER = True` in `board_app/python/main.py`, then
      redeploy. Its log should show "Model ready".

## 5. Speed and memory at 1, 2 and 4 threads (15 min)

`board_app/python/bench.py` runs the 30-row main test set once per thread count,
each in its own process. Laptop numbers are not board numbers: these are the
real ones.

- [ ] llama-cpp-python (if step 3 worked):
      `python3 tools/deploy.py --cmd "docker exec desk-pet-main-1 /app/.cache/.venv/bin/python /app/python/bench.py"`
- [ ] or llama-server (step 4): add `--server`. Then peak memory covers only the
      Python side, so also watch the server's memory with:
      `python3 tools/deploy.py --cmd "top -b -n 1 | head -15"`
- [ ] Repeat with `--quant Q4_0` (copy that model file too, as in step 2). Q4_0 is
      often faster on ARM.
- [ ] While it runs, check `top` for CPU use: MT2's first version used 389% of the 4 cores.
- [ ] Record for each run: load time, first call, average and slowest response,
      right answers (should match the laptop's 14/30 for Qwen), peak memory, and `free -m`.
- [ ] Pick the thread count and file format (`THREADS` in `main.py`, `QUANT` in
      `src/settings.py`). Rule of thumb: the fewest threads whose average is
      acceptable for a live demo, leaving cores for MQTT and the matrix.

## 6. Calibrate the motion sensor (10 min, after the model works)

(Do this before the wheels: the turns and the drive-straight controller need the
gyro's axis and sign right.)

- [ ] Still on the desk: `python tests/send_command.py --status` a few times and
      write down `shake_mg` (MT2's still box read up to 25 mg).
- [ ] Gentle taps, then real shaking: write down the `shake_mg` ranges and whether
      `dizzy` turns on. Set `SHAKE_MG` in `src/settings.py` between "tapped" and
      "shaken" (the HW6-based guess is 300 mg).
- [ ] Tilt the pet forward, then to one side, and send `report_imu` each time. Check
      that pitch and roll change on the right axis and with the right sign. If not,
      swap or negate them in `Orientation._gravity_angles` (`src/imu.py`): the
      sensor may be mounted differently from the HW6 wearable.
- [ ] Leave it still for a minute, then `report_imu` again: how far did "turned"
      (yaw) drift? Then `reset your direction` → 0°.
- [ ] **Try both ways of reading the sensor** (`IMU_READ_MODE` in `src/settings.py`,
      redeploy after each change):
      - `"step"` (the default): readings are fetched inside `step()`, on the main
        loop, the way HW6 used the Bridge. Expect: during a model call nothing
        is fetched, then the backlog (up to 20 s in the sketch's buffer) is
        processed at once, so dizziness can turn on a moment late.
      - `"thread"`: a background thread fetches them 10 times a second, even during
        a model call. Watch the app log (`arduino-app-cli app logs ...`) for Bridge
        errors or "IMU read failed", and check the face still updates.
      - Keep `"thread"` only if it runs cleanly for a few minutes with shaking and
        model calls; otherwise stay with `"step"`.

## 7. The wheels (45 min)

Wiring (power OFF while wiring):
- Maker Drive M1A → D9, M1B → D10 (left wheel, MT2's pins); M2A → D5, M2B → D6 (right
  wheel, the pins Luca's HW4 car used); Maker Drive GND → UNO Q GND.
- Motor power: start like MT2 (the Maker Drive's power from the board's 5 V). **If the
  board resets when both wheels start, power the Maker Drive's VB+/VB- straight from the
  power bank or hub instead, and keep the GND shared.**
- Photoresistor: 5 V (or 3.3 V) → photoresistor → A0 → resistor → GND (a voltage divider).

Steps:
- [ ] **Check the pins are PWM**, as MT2 did for D9/D10: read the board's pin table
      (Zephyr core variant file), or watch whether a wheel's speed changes between power
      100 and 200. Expect D5 and D6 to be PWM like D9/D10.
- [ ] Deploy (`python3 tools/deploy.py desk-pet`): the sketch now has `motors()`, the
      watchdog and `light()`. It's never been compiled (no compiler on the laptop), so
      **read the compile output** first.
- [ ] **Wheels up** (pet on a box, wheels in the air). One wheel at a time, from
      "Python in UNO Q container" (`python3 tools/deploy.py --python`):
      ```
      from arduino.app_utils import Bridge
      import time
      Bridge.call("motors", 150, 0); time.sleep(0.2); Bridge.call("motors", 150, 0); time.sleep(0.2)
      ```
      Each call must come within 300 ms or the watchdog stops it: that's the point.
      Check the left wheel turns **forwards**. Then `(0, 150)` for the right wheel.
      If a wheel turns backwards, flip `LEFT_MOTOR_SIGN` / `RIGHT_MOTOR_SIGN` in
      `src/settings.py` (or swap its two wires at the Maker Drive).
- [ ] **Both wheels** at `(150, 150)`, then `(255, 255)`: **watch the matrix and the
      app log for a board reset** (the face disappears or the sketch restarts). If it
      resets, change the motor power (see Wiring).
- [ ] **Watchdog test:** `Bridge.call("motors", 150, 150)` once and nothing else: the
      wheels must stop by themselves within about 0.3 s. Then, during a real drive,
      stop the app (`arduino-app-cli app stop ...`): the wheels must stop.
- [ ] **Light sensor:** `Bridge.call("light")` in room light, then with a hand over it.
      Set `DARK_LEVEL` between the two readings.
- [ ] On the floor, from the laptop: `python tests/send_command.py "turn left"`. If the
      pet turns right, or keeps turning until the 6 s timeout, flip `YAW_SIGN`.
- [ ] **cm per second:** `drive: forward 2 s`, measure how far it went (cm), divide by
      2, and set `CM_PER_S`. Repeat once. Floor and desk may differ: use the demo's surface.
- [ ] **Caps:** set `MAX_DRIVE_CM` (likely ~100 on the floor, less on a desk) and make
      sure `MAX_DRIVE_S` (3 s) isn't stopping it sooner: raise it to about
      MAX_DRIVE_CM / CM_PER_S + 0.5.
- [ ] **Turn accuracy:** `turn: left 90` three times; if it overshoots, raise
      `TURN_COAST_DEG`; if it stops short, lower it. Check `turn: right 45` and `spin`.
- [ ] **Drive straight (KP):** `drive: forward 2 s` and watch the reply/log ("off
      course"). Start at KP = 3:
      - still curves → raise KP (5, 8);
      - wiggles left-right → lower KP;
      - straight but always a few degrees off → that's normal for a P controller (a
        constant pull leaves a small steady error); fine for a demo.
- [ ] **Stop:** start `drive: forward 3 s` and send `stop` after 1 s: it must stop at
      once. Also try "please stop" (a stop word anywhere stops it).

## 8. Demo check

- [ ] `python src/pet.py`-style test from the laptop over MQTT: `text: Hi`, "yo put a
      smiley up", "how are you", a shake, `face: sad` while dizzy, then the professor's
      script: "do a backflip" (must refuse), "drive forward" (must drive 20 cm),
      "turn left", "spin around", "stop".
- [ ] Set it as the power-up app (as MT2 did):
      `python3 tools/deploy.py --cmd "arduino-app-cli properties set default /home/arduino/ArduinoApps/desk-pet"`
- [ ] Backup plan: if the model is too slow or broken, set `LLM = None`.
      Keyword rules + typed commands need no llama.cpp at all.
