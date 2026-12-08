# Can You Do It (Final)

A desk pet on an Arduino UNO Q with wheels. The LED matrix is its face, an MPU-6050 motion sensor lets it feel being tilted, shaken or turned, two small motors let it drive and turn, and you talk to it over MQTT. A small language model running on the board itself (Qwen2.5-0.5B, offline, within the board's 4 GB) turns plain-English messages like "yo put a smiley up" or "drive forward" into calls to a fixed set of skills, and the pet politely refuses anything outside that set ("do a backflip"). It runs on the 3D-printed, calibrated robot from a power bank; the same code also runs as a simulation on the laptop (a terminal stands in for the LED matrix, HW6 motion recordings are replayed, and a simulated two-wheeled robot stands in for the motors). The demo version is the git tag `v5-demo`.

## How it works

**The interesting part: a whitelist that the language model can't get around**
- The pet can only run skills listed in one dictionary, `SKILLS` in `src/skills.py`.
- Every message is checked against that dictionary before anything runs. Unknown skills, bad arguments, empty or huge messages, and even Python code all get a polite reply and the **confused** face, never a crash.
- The language model's only job is to turn English into a command string like `drive: forward 2 ft`, or `unknown`. That string goes through the **same** check, so even a wrong or tricked model can't run anything outside the list.

**Commands**

| Command | What the pet does | Reply (before `I am done`) |
|---|---|---|
| `text: <words>` | shows the words (held 2 s, or scrolled once) | |
| `face: <name>` | happy, sad, sleepy, dizzy or confused, and keeps it | |
| `clear` | turns all pixels off | |
| `report_imu` / `report_mood` | reports its tilt and turn / how it feels | `Pitch 3°, roll -1°, turned 12° since start…` / `I'm dizzy: someone shook me!` |
| `reset_yaw` | makes the current direction 0° (typed or keyword rules only) | `OK, this direction is 0° now.` |
| `drive: forward 20 cm` | drives straight; units `cm`, `ft`, `in` or `s`; no number = 20 cm | `Drove forward 20 cm.` |
| `turn: left 90` | turns in place; no number = 90° | `Turned left 86°.` |
| `spin` | turns 360°, then shows the dizzy face | `Whee! I spun around (360°).` |
| `stop` | stops the wheels | `Stopped.` |
| two of these joined by ` ; ` | runs both in order (both checked first) | the reports, then `I am done` |
| `unknown`, or anything else | the confused face for 2 s | a polite refusal listing what it can do |

**The language model** (`--llm qwen`)
- **llama.cpp** runs a small 4-bit GGUF model on the CPU, through **llama-cpp-python**.
- **Prompt and grammar, both generated from the whitelist:** a short command list plus 9 examples, and a GBNF grammar that only allows valid commands or `unknown`. For moving, the model only *writes* the number and unit (`2 ft`); Python converts it. `reset_yaw` is left out of the grammar on purpose.
- **Confidence** (every token's probability, multiplied): below 0.2 → refuse as `unknown`; 0.2–0.5 → `I'm not sure I can do that. The closest thing I can do is "…". Want me to?` ("yes" runs it; "no" or any other message drops it; it expires after 30 s); above 0.5 → act.
- **Order for every message:**
  1. a stop word → `stop`
  2. something a two-wheeled pet physically can't do → refuse (below)
  3. an exact command → run it
  4. the keyword rules (with `--rules-first`)
  5. the model
- **Demo mode** (the assignment runs commands through an LLM on the UNO Q): `--llm qwen --rules-first`. **Backup:** `--rules-first` alone (keyword rules only, no llama.cpp needed).
- **"Can't do" list (`CANT_DO_WORDS` in `src/baseline.py`):**
  - **What's on it:** flip, backflip, jump, hop, climb, fly, swim, grab, lift, carry, throw, catch, kick, fetch, "pick up"…, written from what the robot *is* (two wheels, no arms, legs or wings, not waterproof), not from the test sets.
  - **What happens:** the confused face, then `I can't do that: I'm a little pet on two wheels, with no arms, legs or wings. I can show text, …` It never reaches the model, so "do a backflip" can't turn into "spin".
  - **Left out because they overlap real commands:** walk, run, dance, wave, push.
- **Board fallback (`--server`):** the same model, prompt and grammar through llama.cpp's own `llama-server` program, in case the Python package won't install on the board.

**Moving** (`src/motion.py`)
- **Distance, by timing:** the motors have no encoders. So `2 ft` becomes 61 cm, then a driving time of cm ÷ `CM_PER_S` (the measured speed).
- **Turns, by the gyro:** the wheels turn opposite ways until the gyro says the pet has turned the asked angle (minus a few degrees for coasting). Motor timing isn't used. A turn gives up after 6 s.
- **Driving straight (a P controller on yaw):** at the start, the pet remembers which way it points. 20 times a second it measures how far it has drifted (the error, in degrees), and slows one wheel and speeds up the other by `KP × error`. A big drift gets a big push back, and as it straightens out the push fades to zero. A pure P controller leaves a small steady error when one wheel is always weaker (the simulation shows about 2–3°), which is fine for a demo.
- **The motor loop** runs 20 times a second: read the gyro (in both `IMU_READ_MODE` settings), check whether to stop, set the wheel powers, and resend them. While it runs, nothing else does: no model call, and other messages wait in the queue. The only exception is "stop".
- **Simulation:** `SimRobot` is a pretend two-wheeled pet with a slightly weaker right wheel. `FakeMotors` drive it, and `FakeIMU` adds its turning to the replayed gyro, so the turn and drive-straight code really runs. The log shows the simulated position and heading, e.g. `drive: L=144 R=156, off course -2.0° | sim: x=19.5 cm, y=-0.6 cm, heading -2.8°`.

**Safety**
- **Every move is capped:** a drive is at most `MAX_DRIVE_CM` (50 cm) and `MAX_DRIVE_S` (2.4 s); a turn is at most 360°. A bigger request drives the cap, and the reply says so: `I only drive up to 50 cm or 2.4 s at a time, so I drove forward 1.9 s (about 50 cm) instead of 2 s.`
- **"stop" always works, instantly, without the model:**
  - **Instantly:** paho's network thread checks every incoming message for a stop word ("stop", "halt", "freeze"), and raises a stop flag the moment one arrives. The motor loop checks the flag every 50 ms, even though the main thread is busy driving.
  - **Without the model:** "stop" is also caught first, by the keyword rules, in every mode.
  - **Any message containing a stop word stops the wheels,** even "write STOP" (it becomes `stop`, not text). That's the safe side.
  - **No surprises:** only a stop newer than the running command counts, so a stop sent while idle can't cancel a later drive.
- **The motors also stop on:** a lost MQTT connection (checked every tick), any error (every move ends in a `finally` that sends stop), and each move's time limit.
- **Watchdog in the sketch:** Python resends the motor command every 50 ms. If the microcontroller hears nothing for **300 ms**, it stops both wheels by itself, even if Python, the Bridge or Linux crashes.
- **No moving without the gyro:** a turn is refused while the gyro is still calibrating.

**The motion sensor, personality and light**
- **Shaking → dizzy:** MT2's shake measure, over 300 mg for most of a second. The dizziness level halves every 10 s, with separate on and off marks so the face doesn't flicker.
- **Orientation:** pitch and roll come from gravity plus the gyro. Yaw is gyro only (no compass), calibrated for 2 s at startup, plus a separate turn counter that doesn't wrap at ±180° (for turns).
- **Chat replies** (2026-12-06): social messages get a short uppercase text, then a fitting face, from the keyword rules: greetings ("good morning pet" → MORNING!, "hey u awake?" → HI!), compliments (→ THANKS!), how you feel ("I'm tired" → REST UP + sleepy, "I'm stressed" → YOU GOT THIS + happy, "I'm sad" → HUGS + sad, "I feel sick" → GET WELL + sad) and good news ("I passed", "I got a 95" → YAY!). It's built only from the text and face skills, so it's display only and can never move the wheels. A real command always wins ("hey, drive forward" drives), "stop" still comes first, and the text comes before the face so the pet ends on the face. Good news (YAY!) adds a little hop, and any command that leaves the pet sleepy shows the sleepy face first, then a yawn. Checked on `tests/commands_chat_dev.csv` (27/28) with no existing row changing.
- **Personality:** a command's result always shows first (at least 3 s, even when dizzy or sleepy). Then: "whoa" while tilted > dizzy (spinning eyes) > sleepy (after 3 minutes without messages, **or in the dark**: the photoresistor below `DARK_LEVEL`) > the chosen face. Blinking every 3–7 s, a happy greeting after a long silence, and a **thinking animation** while the model runs (a small ring turns in the corner and the eyes follow it, drawn by a short-lived thread, since the model call blocks the main loop for 3-8 s), small animations: eyes opening at start, glances left/right, a yawn before sleepy, a hop after a command. **Matrix only, never the wheels:** an animation is a list of frames the personality picks from without ever waiting, a message always comes first and cancels it, frames are only sent when the pixels change, and nothing animates while the wheels move (unit tests check all of this).
- **One pet, two homes:** `src/pet.py` is one `Pet` whose `step()` handles a message or updates the face. The laptop loops over it with the fake hardware. The board app (`board_app/`) passes it to `App.run(user_loop=pet.step)` with the real hardware; its Python files are symlinks to `src/`.

### MQTT topics

Broker `test.mosquitto.org`, **websockets on port 8080** (path `/mqtt`).

| Topic | Direction | Example | Retained |
|---|---|---|---|
| `ME193/q/mohammed/cmd` | you → pet | `drive forward`, `turn left`, `stop`, `how are you`, `yes`, `/status` | no (retained commands are ignored) |
| `ME193/q/mohammed` | pet → you | `Drove forward 20 cm. I am done`, a refusal, or `… Want me to?` | no |
| `ME193/q/mohammed/status` | pet → you | `{"state": "idle", "face": "happy", "showing": "happy", "dizzy": false, "shake_mg": 14, "light": 800, "last_command": "spin around", "understood_as": "spin", "waiting_for": null}` | yes |

`state` is `idle`, `thinking` (the model is running), `busy` or `offline`. A retained Last Will (`{"state": "offline"}`) replaces the status if the pet crashes or loses Wi-Fi.

**`/status` on the cmd topic** (added in `v5-demo`): answered by a rule right after the stop words, before the keyword rules and the model, so it also works while the model is still loading. The reply is the same JSON as the status topic, in about 0.3 s on the board. Without the rule, the model got "/status" and the pet refused it.

## Hardware

- **UNO Q** (4 GB, four Cortex-A53 cores) with its built-in 8 x 13 LED matrix, powered by a power bank plugged straight into the UNO Q's USB-C port (the laptop's USB-C for deploys).
- **Chassis:** 3D printed (see CAD below). The UNO Q stands upright on a ledge in the base, held by printed spacer ribs behind it (a **6.5 mm gap**, with the ribs clear of its two back connectors) and a screwed-down clip over its top edge. Nothing is taped or glued to the board.
- **Motion sensor:** an MPU-6050 on I2C, **taped flat in a seat on the rear motor strap**, pins forward. `IMU_AXES` in `settings.py` says which sensor axis points forward, left and up (`('-x', '-y', 'z')` for this mount, measured from three poses); the code refuses a mirror-image setting.
- **Wheels:** two TT motors with wheels (no encoders) through a **Cytron Maker Drive**, one channel per wheel. The pins were chosen so no wires sit above the LED matrix:

| Maker Drive | UNO Q | Role |
|---|---|---|
| M1A (left wheel) | D10 (PWM, `~10`) | speed |
| M1B (left wheel) | D12 | direction |
| M2A (right wheel) | D11 (PWM, `~11`) | speed |
| M2B (right wheel) | D13 | direction |
| power, GND | UNO Q 5 V, GND | the Maker Drive runs from the board's 5 V |

- **Sign-magnitude drive:** one PWM pin sets the speed and one pin sets the direction. The Maker Drive's truth table:

| A, B | low, low | high, low | low, high | high, high |
|---|---|---|---|---|
| Motor does | brake | forward | backward | brake |

  Forward (direction LOW): the "on" part of each PWM pulse drives forward, so duty = speed. Backward (direction HIGH): the "on" part is a *brake* (high/high) and only the "off" part drives backward, so the sketch inverts the duty: **duty = 255 − speed**. With direction HIGH, duty 0 would mean *full speed backwards*. That's why every stop, including the watchdog's, sets **direction LOW and duty 0** together (low/low = brake). Python still just sends power from −255 to 255; only the sketch knows about this.
- **Power:** two motors starting together could pull the board's 5 V down and reset it. Tested with both wheels on the floor from the power bank (2026-12-05): no resets of Linux or the microcontroller.
- **Light sensor:** a photoresistor + resistor as a voltage divider from **3.3 V** to A0 (the microcontroller's analog inputs read up to 3.3 V). Not fitted on the final robot, so it's off in `board_app/python/main.py` (`LIGHT_SENSOR = False`): an unconnected A0 can read "dark".
- **On the laptop:** all of this is simulated (`FakeMatrix`, `FakeIMU` replaying HW6, `SimRobot` + `FakeMotors`, `FakeLight`; `--dark` for darkness).
- **Wiring diagram:** [cad/wiring_diagram.png](cad/wiring_diagram.png) (every jumper, with a checklist and the order to plug things in).

### CAD

A round "mochi" shell on a two-wheeled base, modeled in code with CadQuery
([cad/desk_pet_cad.py](cad/desk_pet_cad.py): every size is a named setting at the top, so a
part that prints a little off is fixed by changing one number and re-running it). Onshape
copy: [desk pet CAD](https://cad.onshape.com/documents/df543c4cc40f28ff95f799e9).
Printed in **PLA**. The screws are M3: **3.0 mm** holes where a screw threads into the
plastic, 3.4 mm where it passes through. The assembly drawing
[cad/drawing_ME193-DP-001.png](cad/drawing_ME193-DP-001.png) (ME193-DP-001, rev A, scale 1:2)
shows the outside: the shell is 144 mm across and 113 mm tall (without the antennas).

| Part (`cad/print_files/`) | What it is |
|---|---|
| `base.stl` | the round plate: motor cradles, the stand that holds the UNO Q upright behind the face (ledge, spacer ribs clear of its back connectors, side finger), deck pillars, shell screw holes, wire holes |
| `deck.stl` | the shelf above the motors: power bank cradle and the Maker Drive slot, with velcro strap slots |
| `clamp.stl` | two straps that screw down over both motors (print one file); the rear strap carries the MPU-6050 seat |
| `board_clip.stl` | screws onto the stand's top beam; a 1 mm lip hooks over the UNO Q's top edge |
| `shell.stl` | the body: face window, wheel arches, a side hatch for the power bank's button, a USB-C opening for the power cable |
| `visor.stl` | the curved black face panel around the window (two pegs, a little glue) |
| `antenna.stl` | print 2: ball-tipped antennas that press into the top of the shell |
| `skid_front.stl`, `skid_rear.stl` | ball skids under the plate; the front one touches the floor, the rear sits 2 mm up and only catches the robot if it tips back |

The base prints flat with no supports; the shell and visor print standing up, as oriented
in the files; the skids print flat end down. To regenerate the parts: `pip install cadquery`,
then `python cad/desk_pet_cad.py` (writes STEP and STL files to `cad/out/`, not in git).

## Files

```
Final - Can You Do It/
├── README.md, requirements.txt, .gitignore
├── cad/                        desk_pet_cad.py (the parts, in CadQuery), print_files/ (9 STLs),
│                               wiring_diagram.png, drawing_ME193-DP-001.png (assembly drawing)
├── models/                     the GGUF files (downloaded, not in git)
├── src/
│   ├── pet.py                  run this: the Pet (MQTT, model step, faces, moves, stop flag)
│   ├── skills.py               the whitelist, drive/turn conversions and caps, refusals
│   ├── motion.py               the motor loop: drive straight (P controller), turn by gyro
│   ├── llm.py                  grammar + prompt from the whitelist, Translator, ServerTranslator
│   ├── baseline.py             keyword rules with no AI
│   ├── imu.py                  shake, dizziness, orientation, the turn counter
│   ├── personality.py          blinking, sleepy (idle or dark), greeting, animations, tilt
│   ├── hardware.py             fake + real matrix, IMU, motors, light; the simulated robot
│   ├── settings.py             every setting to tune (model, sensor, wheels, personality)
│   ├── download_models.py, faces.py, font.py
├── board_app/                  the App Lab app (python/*.py link to src/; sketch: matrix,
│                               MPU-6050, Maker Drive + watchdog, light); deploy_pet.py,
│                               calibrate.py (guided calibration, laptop side)
├── app/controller.html         phone controller: buttons, STOP, replies, live status, face preview
├── training/                   LoRA fine-tune experiment (not adopted): tools, results, how to rerun
├── tests/
│   ├── commands.csv, commands_hard.csv          runs 1-4 test sets (unchanged)
│   ├── commands_v2.csv, commands_hard_v2.csv    run 5+: one row changed for driving
│   ├── commands_imu.csv, commands_drive.csv     the motion skills (10 and 12 rows)
│   ├── commands_dev.csv, commands_imu_dev.csv, commands_drive_dev.csv   for prompt changes only
│   ├── commands_chat_dev.csv                    the chat replies (dev only)
│   ├── evaluate.py, test_skills.py (149 unit tests), token_example.py, send_command.py,
│   │   demo_rehearsal.py (the demo's commands, timed), compare_board.py (board vs laptop answers),
│   │   mqtt_eval.py (scores a set against the live pet), commands_prof_dev.csv / commands_prof_holdout.csv
└── docs/
    ├── board_day.md            the first hours with the hardware, step by step
    ├── demo_day.md             the one-page demo checklist (no deploys on demo day)
    ├── lab_log.md, board_notes.md, architecture.md
    ├── model_*.csv, confidence_*.csv   run 5;   run1/ … run4/   earlier runs;   dev/   dev experiments
    ├── prof_sets/              the professor-style dev and holdout runs
    ├── video/                  the explainer video: Manim scenes, voice fitting, music, system-video editor
    └── token_example.csv       "look sad and say oops", token by token (for the video)
```

## Setup and run

```
source .venv/bin/activate
cd "Mohammed's Projects/Final - Can You Do It"
CMAKE_ARGS="-DGGML_METAL=OFF -DGGML_BLAS=OFF" pip install -r requirements.txt
python src/download_models.py          # Qwen (0.5 GB) + Gemma (0.8 GB) into models/
python -m unittest discover tests -v
python src/pet.py --llm qwen --rules-first   # the demo mode (simulated wheels, replayed sensor)
python src/pet.py --rules-first              # backup: keyword rules only
python tests/evaluate.py                     # rules, qwen, gemma, rules+qwen on main_v2, hard_v2, imu, drive
```
 Before the demo, `python tests/demo_rehearsal.py` sends the professor's likely commands and messy phrasings and prints each reply with its time.
In a second terminal: `python tests/send_command.py "drive forward two feet"` (capped, and the reply says so), then "turn left", "spin around", "do a backflip", "how are you". To test "stop", send `"move forward for 3 seconds"` and, within a second, `"stop"`. From a web MQTT client use port **8081 with SSL** (browsers block plain `ws://`).

**Phone controller:** open `app/controller.html` in a phone browser (serve it from the laptop with `python -m http.server 8000` in `app/`, then `http://<laptop's address>:8000/controller.html` on the same Wi-Fi). It connects to the broker on 8081 (websockets with TLS, which browsers need), sends the same plain-text messages as `tests/send_command.py`, and shows the replies, the live status (the badge turns red "pet offline" from the pet's Last Will) and a preview of the matrix from the status's `frame`. The big red STOP sends "stop".

**On the board:** first-time setup of a new board is in [docs/board_day.md](docs/board_day.md) (llama.cpp, then each wheel, the watchdog and the calibration). Deploy with **one command**, from the project folder: `python board_app/deploy_pet.py`. It builds `board_app_build/` (real files instead of the `src/` symlinks), removes leftover links on the board, then runs the ArduinoApps kit's own `deploy.py desk-pet`. The kit's `desk-pet` folder is a symlink to `board_app_build/`. Never deploy `board_app/` directly: over USB, the links arrive broken.

**Demo version:** tag `v5-demo` (fallback `v4-demo`): `git checkout v5-demo`, then `python board_app/deploy_pet.py`. The demo checklist is [docs/demo_day.md](docs/demo_day.md).

## Tuning and notes

All settings are in `src/settings.py`. The ones marked CALIBRATE there were measured on the assembled robot (`board_app/calibrate.py`, 2026-12-05):

| Setting | Value | Meaning |
|---|---|---|
| `MAX_DRIVE_CM`, `MAX_DRIVE_S`, `MAX_TURN_DEG` | 50 cm, 2.4 s, 360° | the caps (raise `MAX_DRIVE_S` with `MAX_DRIVE_CM`: at 26.8 cm/s, 2.4 s is about 64 cm) |
| `CM_PER_S`, `DRIVE_SPEED`, `TURN_SPEED` | 26.8, 150, 130 | measured speed on the floor (2026-12-05); motor powers (0–255) |
| `KP`, `TURN_COAST_DEG` | 4.5, 17° | drive-straight gain; stop turns this early (calibrated 2026-12-05) |
| `LEFT_MOTOR_SIGN`, `RIGHT_MOTOR_SIGN`, `YAW_SIGN` | +1, −1, +1 | flip if a wheel runs backwards or a left turn counts negative |
| `DARK_LEVEL` | 200 | light reading (0–1023) below which the pet gets sleepy |
| `SHAKE_MG`, `IMU_READ_MODE`, thresholds, threads, `QUANT` | 300 mg, `"step"`, 0.2/0.5, 4, Q4_K_M | as before (see the comments in settings.py) |

### Results (run 5, laptop, CPU only; laptop timings are not board timings)

Driving is a **spec change** (the professor asked for it), so run 5 uses **v2** copies of the main and hard sets. They differ from the originals in exactly one row: "drive forward two feet" is now `drive: forward 2 ft` instead of `unknown`. Runs 1–4 are kept in `docs/run1/` … `docs/run4/`.

| Method | Main v2 (30) | Hard v2 (15) | IMU (10) | Drive (12) | Avg time (main) | Peak memory |
|---|---|---|---|---|---|---|
| Keyword rules | 90.0% | 20.0% | 80.0% | 100%* | <1 ms | 34 MB |
| Qwen2.5-0.5B | 46.7% | 26.7% | 40.0% | 33.3% | 0.18 s | 1011 MB |
| Gemma 3 1B | 33.3% | 33.3% | 10.0% | 8.3% | 0.28 s | 1816 MB |
| **Rules first, then Qwen** | **93.3%** | 26.7% | **80.0%** | **91.7%** | 0.03 s | 943 MB |

\* The driving rules were written after the drive test rows had been listed in the plan, so 100% is optimistic. The drive dev set was written afterwards, with words the rules don't target.

- **Dev round for the wheels:** the new skills with no extra examples (A) vs with one drive and one turn example (B) tied, 22 vs 22 rows right (Qwen + Gemma on three dev sets), so B wasn't kept. With B, Gemma began answering unrelated messages with the drive example ("open the garage door" → `drive: forward 30 cm`). Details in `docs/dev/README.md`.
- **Rules first, all 67 rows, with the thresholds:** 41 acted right, **3 acted wrong** (the "nod off" trap, "are you happy or sad right now?", and "act like you just got great news" → `text: BRB`), 5 asked, 0 right answers refused.
- **After run 5, the "can't do" list and the new "ask" wording** were checked on the drive and dev sets only (`docs/dev/cant_do_check/`; the other sets weren't rescored; the board run is run 6).
  - **One answer changed:** "do a backflip" in the demo mode, `spin` → refused.
  - **The professor's script now works in the demo mode,** live over MQTT too: "do a backflip" is refused, and "drive forward" drives 20 cm.
  - **No dev row** contains a "can't do" word.
- **The models alone still struggle with the motion skills:**
  - **Qwen:** often copies the example `text: BRB` for drive requests, and answered "do a backflip" with `spin`.
  - **Gemma:** answers faces.
  - Rules-first carries the moving.
- Confidence: `product` stays the default (comparison in `docs/confidence_methods.csv` and the lab log).

### Results on the UNO Q: stronger models tried (2026-12-06, not adopted)

| Model | Seconds per answer | Memory | Blind set (15): right / asked / wrong / refused |
|---|---|---|---|
| **Qwen2.5-0.5B (kept)** | 3.5 s | 718 MB | 7 / 4 / 0 / 4 |
| Qwen2.5-0.5B + LoRA, round 2 | 3.0 s | 633 MB | 6 / 3 / 1 / 5 |
| Qwen2.5-1.5B | 6.4 s | 1,392 MB | not run |

Refused is calculated as 15 − right − asked − wrong. The base model was kept because the adoption rule, set before the blind run, needed round 2 to beat it with no wrong wheel action. Details in `training/` and the lab log.

### Known limitations

- **The "can't do" list refuses any message with one of its words,** even "flip your face to happy" or "show the word FLY". That's on the refusing side, like the stop words on the stopping side. Before the list, "do a backflip" reached Qwen in the demo mode and came back as "Did you mean spin?" (run 5).
- **Qwen's suggestions can be silly:** it copies its prompt examples (for "creep backward 5 inches" it offered `text: BRB`, before the keyword rules learned that a direction plus a distance is a drive). The pet asks instead of acting, but it looks odd in a demo.
- **Two demo-rehearsal phrasings still miss** (2026-12-03, left as they are): "which way are you facing?" is refused as unknown (no rule for `report_imu` phrased that way, and the model doesn't get it), and "put a smiley up" asks "…`face: happy`. Want me to?" instead of acting (the model's confidence is in the middle band).
- **The professor-style holdout scored 14/15 on the board** (the checker printed 13/15; one row was mis-scored by a checker bug and corrected from the board log, no re-run). The miss, "scoot forward a bit", was fixed afterwards ("scoot"/"scooch" are drive words now), as was the spin hint for "drive in a circle", so both are untested by a blind set.
- **The microcontroller sometimes doesn't start after a flash** (about 3 of 17 deploys on board night, 2026-12-03): the app then waits 60 s for the sketch and exits with "unplug the board". A second deploy doesn't fix it; unplugging the board for 5 s does. Cause unknown. Ruled out so far: tonight's sketch changes (it also happened with the older sketch), a failed upload (the deploy logs of good and bad flashes are identical), and the sensor bus held low by the MPU-6050 (an I2C bus recovery at boot was added and the failures continued; it runs after `Bridge.begin()`, and after a failed flash the `arduino-router` log shows nothing at all from the microcontroller, while every good start shows its usual burst of 37 messages). So the microcontroller most likely never starts running after those flashes. Hence the rule in [docs/demo_day.md](docs/demo_day.md): no deploys on demo day.
- **When unsure, the model copies its text example.** "can you look a little gloomy", "pout for me" and "give me a big grin" fail (wrong face, `text: pout`, `text: BRB`), and **"light up a grin" acts on a wrong answer** (`text: BRB` at 0.57): avoid it in the demo. Swapping the example (`BRB` → `LUNCH` or `NOODLE`) only changed which word got copied, and broke other dev rows, so the prompt was left as it was (2026-12-06, docs/dev/README.md). The faces' keyword lists are full (3 synonyms each), so gloomy/pout/grin can't be keyword rules either.
- **Any message with a stop word stops the wheels and becomes `stop`,** even "write STOP" or "don't stop" (by design, the safe side).
- **Keyword traps fire at full confidence** ("nod off" → `clear`, "are you happy or sad right now?" → `face: happy`), and the rules miss slang and typos (one typo is forgiven only in the moving words, like "forwrd").
- **The models rarely use the motion skills, and answer `unknown` much more since run 4:** that's better refusals, but some right answers are lost.
- **Tiny models are sensitive to one sentence of prompt;** every prompt change is judged on the dev sets.
- **On the board, a model call blocks the main loop for seconds:** the thinking face shows first, but messages wait (except the stop flag, which only matters during a move). The personality never delays a command.
- **Distance is by timing,** so it changes with the battery, the surface and the load. `CM_PER_S` must be measured on the demo surface. Commands are compared as written: `24 in` is not the same answer as `2 ft`.
- **Yaw drifts** (no compass), the shake threshold comes from a body-worn sensor, and replayed angles aren't desk angles.
- `commands_hard.csv` (and its v2 copy) has Windows line endings from an earlier edit. It's harmless, and left unchanged as a test set.

### Not checked yet

- **Bridge calls from a second thread** (`IMU_READ_MODE = "thread"`).
- **The light sensor** (`LIGHT_SENSOR = False` until the photoresistor is wired).

### Next steps

- **Turn overshoot** (`TURN_COAST_DEG = 17` covers it for the demo: by eye a 90° turn lands
  about 95°, a 180° about 185°). Measured on the board (2026-12-05), most of the "coast" is
  delay, not momentum: the turn loop checks the gyro only about every **90 ms** (a 50 ms
  pause + a 27.5 ms `get_batch` + the motor command); a gyro reading is **10-25 ms** old when
  Python sees it; the stop command takes **7 ms** usually but **54 ms** one time in ten; and
  near the end of a turn the robot still spins at roughly **150-200 °/s** (the slow zone at
  power 100 barely slows it). That is 70-130 ms from passing the stop point to the brake,
  about 10-20°, and the delay jitter explains the run-to-run spread (15-28° of "coast" over
  six turns). Three fixes, in order:
  1. **Measure exactly:** log the angle and the gyro's turning speed at the moment the stop
     command goes out, to separate delay from real coasting.
  2. **Stop ahead of the delay:** stop when *turned + turning speed × `TURN_LATENCY_S`*
     reaches the stop point (a new setting, about 0.1 s, from step 1), so fast turns stop
     earlier and slow ones later; `TURN_COAST_DEG` then covers only the real momentum.
  3. **Check more often near the end:** a shorter pause in the last part of a turn (e.g.
     20 ms instead of 50), cutting the "between two checks" delay (idle drawing is paused
     during turns, so the extra Bridge traffic doesn't compete with anything).

- **Chat and feelings, beyond the keyword rules.** Since 2026-12-06 the keyword rules answer
  greetings, compliments, how you feel and good news with a short text and a face ("Chat
  replies" above). Anything social they don't recognise still goes to the model, which has no
  right answer for it. A fine-tuned model trained on generated commands made this worse (6 of
  15 on a blind set, vs 7: it learned to refuse anything that isn't a clear command;
  `training/`). Next: a **reply skill** the model can choose, and **training data from several
  people**, with a blind set nobody tunes on.

The dated build history is in [docs/lab_log.md](docs/lab_log.md).

## Licenses

Qwen2.5-0.5B-Instruct: Apache 2.0. Gemma 3 1B: the Gemma Terms of Use (from bartowski's copy; same license). llama.cpp: MIT. Model files are not in this repo; `src/download_models.py` fetches them.
