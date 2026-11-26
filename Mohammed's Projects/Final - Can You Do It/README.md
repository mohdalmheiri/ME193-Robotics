# Can You Do It (Final)

A desk pet on an Arduino UNO Q: the LED matrix is its face, an MPU-6050 motion sensor lets it feel being tilted or shaken, and you talk to it over MQTT. A small language model running on the board itself (offline, within the board's 4 GB) turns plain-English messages like "yo put a smiley up" into calls to a fixed set of skills, and the pet politely refuses anything outside that set. The board hasn't arrived yet, so the whole pet runs in simulation on the laptop: a terminal stands in for the LED matrix, and real motion-sensor recordings from HW6 are replayed in place of the sensor. A board-ready App Lab app and a first-hour checklist are waiting for the board.

## How it works

**The interesting part: a whitelist that the language model can't get around**
- The pet can only run skills listed in one dictionary, `SKILLS` in `src/skills.py`.
- Every message is checked against that dictionary before anything runs. Unknown skills, bad arguments, empty or huge messages, and even Python code all get a polite reply and the **confused** face, never a crash.
- The language model's only job is to turn English into a command string like `face: happy`, or `unknown`. That string goes through the **same** check, so even a wrong or tricked model can't run anything outside the list. The safety doesn't depend on the model behaving.

**Commands**

| Command | What the pet does | Reply |
|---|---|---|
| `text: <words>` | shows the words (held 2 s if they fit, scrolled once if not), then goes back to its face | `I am done` |
| `face: <name>` | changes its face to happy, sad, sleepy, dizzy or confused, and keeps it | `I am done` |
| `clear` | turns all pixels off | `I am done` |
| `report_imu` | reports its tilt and turn | `Pitch 3°, roll -1°, turned 12° since start (that last one drifts slowly). I am done` |
| `report_mood` | reports how it feels | `I'm dizzy: someone shook me! I am done` |
| `reset_yaw` | makes the current direction 0° (typed or keyword rules only, never chosen by the model) | `OK, this direction is 0° now. I am done` |
| two of these joined by ` ; ` | runs both in order. Both are checked first, so one bad half stops both. | the reports (if any), then `I am done` |
| `unknown`, or anything else | shows the confused face for 2 s | a polite refusal listing what it can do |

Skill names are case-insensitive (`TEXT: Hi` works). Everything after the first colon is the argument.

**The language model (with `--llm qwen` or `--llm gemma`)**
- **llama.cpp** runs a small model on the CPU, through the Python package **llama-cpp-python**. The model is a **4-bit GGUF** file (weights rounded to 16 levels, about 4 times smaller), so it fits a small board.
- **Prompt:** a short list of the commands plus 9 examples ("few-shot"), all built from the whitelist. Temperature 0, so the same message always gets the same answer.
- **Grammar:** a GBNF grammar, also **generated from the whitelist**, forbids every token that would break the command format. The model can only write valid commands or `unknown`, though it can still choose the *wrong* valid command. `reset_yaw` is left out of the grammar on purpose: a misunderstood message should never silently reset the pet's direction.
- **Shortcut:** a message that's already a valid command (`face: dizzy`) skips the model.
- **Confidence:** the model's probability for each token it wrote, multiplied together (see "Confidence" below). Then:

| Confidence | What the pet does |
|---|---|
| below `LOW_THRESHOLD` (0.2) | treats it as `unknown`: confused face + polite refusal |
| 0.2 to `HIGH_THRESHOLD` (0.5) | replies `Did you mean "face: happy"? Reply "yes" or "no".` ("yes" runs it, "no" or any other message drops it, and it expires after 30 s) |
| 0.5 or more | acts |

- **Rules first (`--rules-first`):** the no-AI keyword rules (`src/baseline.py`) try first, and the model is only asked when no rule matches. This is the demo mode. Without a model, `--rules-first` alone is the backup.
- **Fallback for the board (`--server`):** the same model, prompt and grammar through llama.cpp's own `llama-server` program, in case the Python package won't install on the board. On the laptop it gave the same answer as llama-cpp-python on 42 of 45 test rows. Before each message it trims the server's cache back to the fixed start of the prompt, so the same message always gets the same answer, whatever came before.

**The motion sensor (`src/imu.py`)**
- **Readings:** 100 a second, (ax, ay, az) in g and (gx, gy, gz) in °/s. On the laptop, `FakeIMU` replays real HW6 recordings at real speed (by default: standing still, a short run as the "shake", then still again). On the board, `RealIMU` gets them from HW6's sketch.
- **Shake (MT2's formula):** how far the acceleration is from its own recent average, in mg. It's about 0 when still and jumps when shaken. The biggest value in each 0.1 s is kept. On the HW6 recordings: standing peaked at 128 mg, while running had a median of 1,058 mg.
- **Shaking:** above 300 mg in at least 5 of the last 10 checks (1 s), so a single tap doesn't count.
- **Dizzy:** a dizziness level rises while shaking and halves every 10 s. The dizzy face turns on at 0.5 and off below 0.15 (two marks, so it doesn't flicker). After a short shake, the pet calms down in about 20–30 s.
- **Orientation:** pitch and roll come from the direction of gravity, smoothed with the gyro (a complementary filter: 98% gyro, 2% gravity). Yaw can only add up the gyro's turning, because the MPU-6050 has no compass, so it means "turned since start" and drifts. At startup the gyro is averaged for 2 s while still, and that offset (bias) is subtracted. `reset_yaw` sets yaw back to 0.

**Personality (`src/personality.py`, settings in `settings.py`)**

| Face | When |
|---|---|
| a command's result | immediately, for at least 3 s, **even if the pet is dizzy or sleepy** |
| dizzy | while the motion sensor says it was shaken |
| sleepy | after 3 minutes with no messages |
| the face you chose | otherwise. The first message after 3+ minutes of silence turns it happy at once, and the message still runs straight away. |
| + blinking | every 3–7 s (random) for faces with open eyes, eyes closed for 0.15 s |

The personality only *decides* which face to show; it never waits. The main loop asks it about 10 times a second while no message is waiting, and a message is always handled first.

**One pet, two homes**
- `src/pet.py` is one `Pet` object whose `step()` does one pass: handle a message if one is waiting, otherwise update the face.
- **Laptop:** `main()` calls `step()` in a loop with `FakeMatrix` and `FakeIMU`.
- **Board:** `board_app/python/main.py` passes `step` to App Lab's `App.run(user_loop=...)`, with `RealMatrix` and `RealIMU`.
- **Shared code:** the board app's other Python files are symlinks to `src/`, so the board runs exactly the tested code.
- **Threads:** paho's network thread queues the messages and a status thread publishes every 5 s. Motion readings are fetched 10 times a second, inside `step()` by default, or by a background thread (`IMU_READ_MODE`). Only the main thread draws.

**Staying connected:** paho reconnects by itself and subscribes again in `on_connect`. A retained Last Will (`{"state": "offline"}`) replaces the status if the pet crashes or loses Wi-Fi.

### MQTT topics

Broker `test.mosquitto.org`, **websockets on port 8080** (path `/mqtt`).

| Topic | Direction | Example | Retained |
|---|---|---|---|
| `ME193/q/mohammed/cmd` | you → pet | `text: Hi`, `yo put a smiley up`, `how are you`, `yes` | no (retained commands are ignored) |
| `ME193/q/mohammed` | pet → you | `I am done`, a report, a refusal, or `Did you mean ...?` | no |
| `ME193/q/mohammed/status` | pet → you | `{"state": "idle", "face": "sad", "showing": "dizzy", "dizzy": true, "shake_mg": 14, "last_command": "face: sad", "understood_as": null, "waiting_for": null}` | yes |

- **`state`** is `idle`, `thinking` (the model is running), `busy` or `offline`.
- **`face`** is the face you chose; **`showing`** is what's on the matrix right now (dizzy, sleepy, thinking…).
- **`shake_mg`** is the latest shake peak, for calibrating.

Status goes out every 5 s, when thinking starts, and after each message. Diagrams: [docs/architecture.md](docs/architecture.md).

## Hardware

- **Now:** just the laptop (an M1 Pro MacBook). The matrix is simulated in the terminal, and the sensor is replayed from HW6 recordings (a sensor worn on the body, so their angles aren't a desk pet's).
- **Final:** an Arduino UNO Q (4 GB, four Cortex-A53 cores) with its built-in 8 x 13 LED matrix, and an MPU-6050 on I2C, as in HW6 and MT2. The sketch is HW6's (`board_app/sketch/sketch.ino`).

## Files

```
Final - Can You Do It/
├── README.md, CLAUDE.md, requirements.txt, .gitignore
├── models/                     the GGUF files (downloaded, not in git)
├── src/
│   ├── pet.py                  run this: the Pet (MQTT, model step, faces, reports)
│   ├── skills.py               the whitelist, descriptions, multi-step commands, refusals
│   ├── llm.py                  grammar + prompt from the whitelist, Translator, ServerTranslator, confidence
│   ├── baseline.py             keyword rules with no AI
│   ├── imu.py                  shake, dizziness, orientation
│   ├── personality.py          blinking, sleepy, greeting
│   ├── hardware.py             FakeMatrix / RealMatrix, FakeIMU (replay) / RealIMU
│   ├── settings.py             every setting to tune: model, confidence, sensor, personality
│   ├── download_models.py      downloads the GGUF files
│   ├── faces.py, font.py       the faces (plus blink and thinking frames) and the 3x5 font
├── board_app/                  the App Lab app for the UNO Q
│   ├── app.yaml, README.md
│   ├── python/main.py          the Pet with the real hardware; python/*.py link to src/
│   ├── python/bench.py         speed / memory at 1, 2, 4 threads, on the board
│   ├── python/requirements.txt paho-mqtt, numpy 2.5.1 (llama-cpp-python after board day)
│   └── sketch/                 HW6's sketch: matrix + MPU-6050
├── tests/
│   ├── commands.csv, commands_hard.csv, commands_imu.csv   test sets (30, 15, 10 rows)
│   ├── commands_dev.csv, commands_imu_dev.csv              dev sets, for prompt changes only
│   ├── evaluate.py             compares the methods; --server, --sets, --out
│   ├── test_skills.py          59 offline unit tests
│   ├── token_example.py        one answer token by token
│   └── send_command.py         sends a message over MQTT, prints the reply
└── docs/
    ├── board_day.md            the first hour with the board, step by step
    ├── board_notes.md          research: getting llama.cpp onto the UNO Q
    ├── lab_log.md              dated log of the build
    ├── architecture.md         message-flow diagrams
    ├── model_comparison.csv, model_predictions.csv, confidence_*.csv   run 4
    ├── token_example.csv       "look sad and say oops" token by token (run 2/3 prompt, for the video)
    ├── run1/ run2/ run3/       earlier runs, for before/after
    └── dev/                    the dev-set experiments
```

| File | What it does |
|---|---|
| `src/pet.py` | The `Pet`: `step()`, `understand()` (shortcut, rules, model, thresholds, "Did you mean…?"), the thinking face, reports, status, Last Will. Flags: `--llm`, `--no-llm`, `--rules-first`, `--server`, `--threads`, `--quant`, `--confidence`, `--low`, `--high`, `--imu-replay`. |
| `src/skills.py` | `SKILLS`, `ARGUMENTS`, `DESCRIPTIONS`, `HIDDEN_FROM_MODEL`. Skills return an `Action`; report skills set `special`, and `pet.py` fills in the live numbers. |
| `src/llm.py` | `build_grammar()`, `SYSTEM_PROMPT`, `EXAMPLES`, `Translator` (llama-cpp-python), `ServerTranslator` (llama-server), `confidence()`. |
| `src/imu.py` | `ImuState`: shaking and dizziness (counted in readings, so replays are repeatable), and `Orientation` with the startup gyro calibration. |
| `src/hardware.py` | The only code that differs between laptop and board. |
| `board_app/python/main.py` | The board's settings (model on/off, llama-server or not, threads) and `App.run(user_loop=pet.step)`. |

## Setup and run

From the repo root, using the shared `.venv`. llama-cpp-python compiles during install (a few minutes; the flags build it CPU-only, like the board):

```
source .venv/bin/activate
cd "Mohammed's Projects/Final - Can You Do It"
CMAKE_ARGS="-DGGML_METAL=OFF -DGGML_BLAS=OFF" pip install -r requirements.txt
python src/download_models.py          # Qwen (0.5 GB) + Gemma (0.8 GB) into models/
python -m unittest discover tests -v
```

Start the pet (it replays the HW6 "desk scenario": still, a shake at about 30 s, then still):

```
python src/pet.py --llm qwen --rules-first   # the demo mode
python src/pet.py --rules-first              # backup: keyword rules only, no model
python src/pet.py                            # Stage 1: typed commands only
python src/pet.py --llm qwen --rules-first --imu-replay "../HW7 - How Many Steps/data/raw/Mohammed_Fidget_T01.csv"
```

Compare the methods:

```
python tests/evaluate.py                     # rules, qwen, gemma, rules+qwen on main, hard, imu; 3 runs
python tests/evaluate.py --sets dev imu_dev --out docs/dev/my_change   # judge a prompt change
LLAMA_SERVER=/path/to/llama-server python tests/evaluate.py --models qwen --server   # the fallback
```

### Talking to the pet

In a second terminal (venv active, same folder):
1. `python tests/send_command.py "what's your pitch?"` → the tilt report, then `I am done`.
2. Wait until about 35 s after starting (the replayed shake): the face turns dizzy by itself. `python tests/send_command.py "how are you"` → `I'm dizzy: someone shook me! I am done`.
3. `python tests/send_command.py "face: sad"` while dizzy: sad shows **immediately**, and dizzy comes back after 3 s if the pet is still dizzy.
4. `python tests/send_command.py "reset your direction"` → yaw back to 0.
5. `python tests/send_command.py --status` → `showing`, `dizzy`, `shake_mg`, `understood_as`, `waiting_for`.

From a web MQTT client: host `test.mosquitto.org`, port **8081 with SSL/TLS on** (browsers block plain `ws://` from https pages; it's the same broker), path `/mqtt`. Subscribe to `ME193/q/mohammed` and `ME193/q/mohammed/status`, and publish to `ME193/q/mohammed/cmd`.

### On the board

Follow [docs/board_day.md](docs/board_day.md). In short, from `~/Documents/GitHub/ArduinoApps` (its `desk-pet` folder is a symlink to `board_app/`, like MT2's `safe-app`):

```
python3 tools/deploy.py desk-pet
```

It starts with keyword rules only. The model is switched on in `board_app/python/main.py` once llama.cpp is proven to run on the board.

## Tuning and notes

Everything to tune is in `src/settings.py`:

| Setting | Value | Meaning |
|---|---|---|
| `N_THREADS` (`--threads`; board: `THREADS` in `main.py`) | 4 (board: 2) | model CPU threads: measure 1, 2, 4 on the board (MT2's first version used 389% CPU) |
| `QUANT` (`--quant`) | `Q4_K_M` | 4-bit format; try `Q4_0` on the board (often faster on ARM) |
| `CONFIDENCE_METHOD`, `LOW_THRESHOLD`, `HIGH_THRESHOLD` | product, 0.2, 0.5 | refuse below low, ask between, act above |
| `SHAKE_MG`, `SHAKE_MIN_CHECKS` | 300 mg, 5 of 10 | what counts as shaking: **re-measure on the real pet** |
| `DIZZY_RISE_PER_S`, `DIZZY_HALF_LIFE_S`, `DIZZY_ON`, `DIZZY_OFF` | 0.5, 10 s, 0.5, 0.15 | how fast the pet gets dizzy and calms down |
| `BIAS_SECONDS`, `GYRO_WEIGHT` | 2 s, 0.98 | gyro calibration time; gyro vs gravity for pitch/roll |
| `IMU_READ_MODE` | `"step"` | fetch readings inside `step()` on the main loop (as HW6 used the Bridge) or `"thread"` (a background thread); try both on the board |
| `BLINK_MIN_S`–`BLINK_MAX_S`, `SLEEPY_AFTER_S`, `GREET_AFTER_S`, `COMMAND_HOLD_S` | 3–7 s, 180 s, 180 s, 3 s | personality timers |

### Model comparison (run 4, laptop, CPU only, 4 threads)

**Laptop timings are not board timings.** The board's numbers will come from `board_app/python/bench.py` (board day, step 5).

| Method | Main (30) | Hard (15) | IMU (10) | Refused out-of-domain (main / hard) | Avg time (main) | Peak memory |
|---|---|---|---|---|---|---|
| Keyword rules | 90.0% | 20.0% | 80.0% | 100% / 100% | <1 ms | 34 MB |
| Qwen2.5-0.5B | 46.7% | 46.7% | 10.0% | 80% / 100% | 0.17 s | 1005 MB |
| Gemma 3 1B | 40.0% | 33.3% | 10.0% | 80% / 67% | 0.30 s | 1671 MB |
| **Rules first, then Qwen** | **93.3%** | **46.7%** | **80.0%** | 80% / 100% | 0.03 s | 886 MB |

- **What run 4 changed:** the IMU skills were added, and the two examples were kept after the dev-set check. Run 3's files are in `docs/run3/`. The laptop's load average was 4–7 during the run (normal), apart from a short overlap with a board-app smoke test.
- **The models now say `unknown` far more:** on main + hard, Qwen did so 20 times (2 in run 3) and Gemma 15 times (2). That is most of the gain in refusals and in hard-set accuracy, but it also turned some right answers into refusals ("act dizzy").
- **The models barely use the new skills:** 1 of 10 IMU rows right for each (the out-of-domain one). The keyword rules get 8 of 10, which is why rules-first is the demo mode.
- **"say" pulled toward `report_imu`:** "look sad and say oops" → `face: sad ; report_imu`. The skill's description started with "say how the pet is tilted". **After run 4**, it was reworded to "report how the pet is tilted and turned", which improved the dev sets (17 → 20 rows right; `docs/dev/`). The test sets weren't rescored: the board's speed run will be run 5. The dev sets didn't contain this exact mistake, so whether it's fixed on the test rows is still open.
- **Rules first, all 55 rows, with the thresholds:** it acted right on 31, **wrongly on 3**, asked 4 times, and refused 1 right answer. The 3 wrong actions:
  - the "nod off" trap → `clear`
  - "are you happy or sad right now?" → `face: happy` (rules, full confidence)
  - "act like you just got great news" → `text: BRB` (confidence exactly 0.50)
- Earlier findings still hold: Gemma's habit of answering `face: confused`, "the grammar can disguise a mistake" (`face: hello` → `face: happy`), and one prompt sentence moving these tiny models by several rows. Details in the lab log.

### Confidence

Four ways to turn token probabilities into one number were compared (`docs/confidence_methods.csv`). *Separation* is the chance that a right answer has higher confidence than a wrong one (1.0 = perfect, 0.5 = a coin flip):

| Method | Run 3, Qwen | Run 4, Qwen |
|---|---|---|
| `product` (all tokens multiplied) | 0.873 | 0.798 |
| `min` (the least sure token) | 0.838 | 0.719 |
| `mean` (the average token) | 0.924 | 0.814 |
| `decision` (skill and face tokens, renormalized over what the grammar allowed) | 0.769 | 0.607 |

`product` stays the default. `mean` separates slightly better, but its values bunch up high, so it would need different thresholds chosen on fresh data. Run 4 has only 28 Qwen commands to score (it says `unknown` more), so the differences are noisy. llama-server reports probabilities from *before* the grammar filter, the same as `product`/`min`/`mean` here, so the fallback can use the same thresholds.

### Known limitations

- **On the board, a model call blocks the main loop.** On the laptop it takes about 0.2 s; on the board it may take seconds. The thinking face and status show first, but blinking pauses and new messages wait in the queue until the model is done. The "never delays a command" promise only covers the personality, not the model. With `IMU_READ_MODE = "step"` (the default), the motion readings aren't fetched during a model call either. The sketch buffers them, and they're processed right after, so dizziness can start a moment late.
- **Keyword traps fire at full confidence.** In rules-first mode the rules answer before the model is asked, and a rule's answer counts as certain, so the thresholds can't catch it: "flash GOOD NIGHT and then nod off" → `clear` ("off"), and "are you happy or sad right now?" → `face: happy`. Whole-word rules also miss slang and typos ("go nite nite", "sadd").
- **The models rarely use the motion skills.** In run 4 each model got only 1 of 10 IMU rows right (the out-of-domain one). With no example in the prompt they never chose them, and with one example each they barely do. The keyword rules carry `report_imu` and `report_mood`.
- **The models answer `unknown` much more since run 4** (on main + hard: Qwen 2 → 20 times, Gemma 2 → 15). That made refusals of out-of-domain messages much better, but it also throws away answers that were right before ("act dizzy" → `unknown`).
- **Tiny models are sensitive to one sentence of prompt.** Every prompt change needs re-checking on the dev sets.
- **Yaw drifts:** the MPU-6050 has no compass. Even after the 2 s calibration, yaw slowly wanders, and it starts at 0 wherever the pet was at startup.
- **The shake threshold comes from a body-worn sensor** (HW6) and must be re-measured on the pet.
- **Replayed angles aren't desk angles:** the HW6 sensor was worn on the body, so a replay reports, e.g., roll -99°.
- **Uppercase-only font, public broker** (anyone who knows the topic can send messages; the whitelist keeps them harmless), **messages queue up** while the pet is busy, **Python 3.10+**.

### Not checked yet

- **llama.cpp on the UNO Q: the biggest risk.** The prebuilt ARM wheel may crash on the Cortex-A53, and the llama-server fallback must be built for the board ([docs/board_day.md](docs/board_day.md), [docs/board_notes.md](docs/board_notes.md)).
- Board speed and memory at 1, 2, 4 threads; Q4_K_M vs Q4_0.
- The real sensor's axes and signs (the pet may mount it differently from the HW6 wearable).
- Whether App Lab accepts `--extra-index-url` in `requirements.txt`.

### Licenses

- **Qwen2.5-0.5B-Instruct:** Apache 2.0.
- **Gemma 3 1B:** the Gemma Terms of Use (including Google's prohibited-use policy), from bartowski's copy (no login needed; same license).
- **llama.cpp** (used through llama-cpp-python and llama-server): MIT.
- Model files are not in this repo; `src/download_models.py` fetches them.

The dated build history is in [docs/lab_log.md](docs/lab_log.md).
