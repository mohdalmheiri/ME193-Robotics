# Can You Do It (Final)

A desk pet on an Arduino UNO Q: the LED matrix is its face, an IMU lets it feel being tilted or shaken, and you talk to it over MQTT. A small language model running on the board itself (offline, within the board's 4 GB) turns plain-English messages like "yo put a smiley up" into calls to a fixed set of skills, and the pet politely refuses anything outside that set. The board hasn't arrived yet, so everything so far runs on the laptop with a simulated LED matrix printed in the terminal: **Stage 1** is the MQTT pet with typed commands, and **Stage 3** adds the local language model and a test set that compares two models with a no-AI baseline.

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
| two of these joined by ` ; ` | runs both in order, e.g. `text: Hi ; face: happy`. Both are checked first, so one bad half stops both. | `I am done` |
| `unknown`, or anything else | shows the confused face for 2 s | e.g. `Sorry, I can't do that. I can show text, make a face (happy, sad, sleepy, dizzy, confused) or clear my face.` |

Skill names are case-insensitive (`TEXT: Hi` works). Everything after the first colon is the argument.

**The language model (with `--llm qwen` or `--llm gemma`)**
- **llama.cpp** runs a small model on the CPU, through the Python package **llama-cpp-python**. The model is a **4-bit GGUF** file: its weights are rounded to 16 levels each, which makes it about 4 times smaller than normal, so it fits a small board.
- **Prompt:** a short list of the commands plus 7 examples ("few-shot"), all built from the whitelist. Temperature 0, so the same message always gets the same answer.
- **Grammar:** a GBNF grammar, also **generated from the whitelist**, forbids every token that would break the command format. The model can only write a valid command, two of them, or `unknown`. It can still choose the *wrong* valid command.
- **Shortcut:** a message that's already a valid command (`face: dizzy`) skips the model.
- **Confidence:** the model's probability for each token it wrote, combined into one number (see "Confidence" below). Then:

| Confidence | What the pet does |
|---|---|
| below `LOW_THRESHOLD` (0.2) | treats it as `unknown`: confused face + polite refusal |
| between 0.2 and `HIGH_THRESHOLD` (0.5) | replies `Did you mean "face: happy"? Reply "yes" or "no".` |
| 0.5 or more | acts, then replies `I am done` |

- **After "Did you mean…?":** "yes" runs the command and "no" drops it. Any other message drops it and is handled as a new request. If nobody answers, the question expires after 30 s. The pet keeps listening the whole time and never waits.
- **If the model can't load** (llama-cpp-python missing, model file missing), the pet says so loudly and runs in Stage 1 mode instead, so the demo still works.
- **Rules first (`--rules-first`):** the no-AI keyword rules (`src/baseline.py`) try first, and the model is only asked when no rule matches. Without a model (`--no-llm --rules-first`), the pet understands keyword phrasings only. Both are backups for the live demo.

**Hardware swap in one file**
- All hardware is in `src/hardware.py`: a `FakeMatrix` and `FakeIMU` for today, and `RealMatrix` and `RealIMU` placeholders for the board. `RealIMU` points at the MPU-6050 code from HW6.
- The fake matrix takes the **same** 104-character `0`/`1` frame string as the `draw_frame()` sketch from HW4 and MT1, so what you see in the terminal is what the board will show.

**Threads and connection**
- paho's background thread talks to the broker and puts each message in a queue. The main thread takes them out one at a time (model, then matrix), so slow work never blocks the network. A status thread publishes the pet's state every 5 s.
- Auto-reconnect: paho's `loop_start()` reconnects by itself, and `on_connect` subscribes again each time.
- Last Will: the pet leaves a retained `{"state": "offline"}` message with the broker. If the pet crashes or loses Wi-Fi, the broker publishes it about 20 s later, replacing the retained status.

### MQTT topics

Broker `test.mosquitto.org`, **websockets on port 8080** (path `/mqtt`).

| Topic | Direction | Example | Retained |
|---|---|---|---|
| `ME193/q/mohammed/cmd` | you → pet | `text: Hi`, `yo put a smiley up`, `yes` | no (retained commands are ignored) |
| `ME193/q/mohammed` | pet → you | `I am done`, a refusal, or `Did you mean ...?` | no |
| `ME193/q/mohammed/status` | pet → you | `{"state": "thinking", "face": "happy", "last_command": "yo put a smiley up", "understood_as": null, "waiting_for": null}` | yes |

`state` is `idle`, `thinking` (the model is running), `busy` (showing something) or `offline`. `understood_as` is what the model made of the last message, and `waiting_for` is the command in an open "Did you mean…?" question. Status goes out every 5 s, when thinking starts, and right after each message.

Diagrams of the message flow are in [docs/architecture.md](docs/architecture.md).

## Hardware

- **Now:** just the laptop (an M1 Pro MacBook). The LED matrix is simulated in the terminal.
- **Final:** an Arduino UNO Q (4 GB, four Cortex-A53 cores), using its built-in 8 x 13 LED matrix as the face.
- **IMU:** an MPU-6050 on I2C, using the code from HW6 - Gait Identifier and MT2 (not wired yet).

## Files

```
Final - Can You Do It/
├── README.md
├── CLAUDE.md                  rules for Claude Code sessions on this project
├── requirements.txt
├── .gitignore                 keeps models/ out of git
├── models/                    the GGUF files (downloaded, not in git)
├── src/
│   ├── pet.py                 run this: MQTT, the model step, status
│   ├── skills.py              the whitelist, multi-step commands, refusals
│   ├── llm.py                 grammar + prompt from the whitelist, the model, confidence
│   ├── baseline.py            keyword rules with no AI, for comparison
│   ├── settings.py            threads, 4-bit format, confidence method and thresholds
│   ├── download_models.py     downloads the GGUF files into models/
│   ├── hardware.py            fake + real LED matrix and IMU (the file to swap)
│   ├── font.py                3x5 font, text → frames
│   └── faces.py               the five faces
├── tests/
│   ├── commands.csv           main test set: 30 messages and their right commands
│   ├── commands_hard.csv      hard test set: 15 messages without the obvious keywords
│   ├── commands_dev.csv       dev set: 17 messages for judging prompt changes (never the test sets)
│   ├── evaluate.py            compares rules, Qwen and Gemma on both sets
│   ├── token_example.py       one answer token by token (for explaining confidence)
│   ├── test_skills.py         offline unit tests
│   └── send_command.py        sends a message over MQTT, prints the reply
└── docs/
    ├── architecture.md        message-flow diagrams
    ├── board_notes.md         research: getting llama.cpp onto the UNO Q
    ├── lab_log.md             dated log of the build
    ├── model_comparison.csv   results: one row per method, test set and run
    ├── model_predictions.csv  every answer, with its confidence by each method
    ├── confidence_methods.csv how well each confidence method separates right from wrong
    ├── confidence_thresholds.csv  what each single threshold would do
    ├── token_example.csv      "look sad and say oops", token by token
    ├── run1/  run2/           earlier runs' results, for before/after (run 3 is in docs/)
    └── dev/                   the dev-set prompt experiments
```

| File | What it does |
|---|---|
| `src/pet.py` | Websockets MQTT, the message queue, `understand()` (shortcut, model, thresholds, "Did you mean…?"), replies and status, the Last Will. Flags: `--llm`, `--no-llm`, `--threads`, `--quant`, `--confidence`, `--low`, `--high`. |
| `src/skills.py` | `SKILLS` (the whitelist), `ARGUMENTS` (what each skill takes, used to build the grammar), `plan()` / `run_command()`. Skills return an `Action` instead of touching hardware, so they're testable anywhere. |
| `src/llm.py` | `build_grammar()`, `SYSTEM_PROMPT` and `EXAMPLES`, the `Translator` (loads the model, translates, records token probabilities) and `confidence()`. |
| `src/baseline.py` | The no-AI comparison: each skill's own words plus up to 3 dictionary synonyms, whole words only. |
| `src/settings.py` | Everything to tune on the board, in one place. |
| `tests/evaluate.py` | Runs each method in its own process (so its memory is its own), 3 timing runs, and saves the four results files in `docs/`. |
| `tests/test_skills.py` | 43 tests: parsing, the whitelist, multi-step, faces, the grammar (checked by llama.cpp itself), the baseline, the confidence methods, the "Did you mean…?" flow and rules-first. No network or model needed. |

## Setup and run

From the repo root, using the shared `.venv`. llama-cpp-python has no prebuilt version on PyPI, so pip compiles it (a few minutes; needs the Xcode command-line tools). The flags build it CPU-only, like the board:

```
source .venv/bin/activate
cd "Mohammed's Projects/Final - Can You Do It"
CMAKE_ARGS="-DGGML_METAL=OFF -DGGML_BLAS=OFF" pip install -r requirements.txt
python src/download_models.py          # Qwen (0.5 GB) + Gemma (0.8 GB) into models/
python -m unittest discover tests -v
```

Start the pet:

```
python src/pet.py                      # Stage 1: typed commands only (the demo backup)
python src/pet.py --no-llm             # the same, said explicitly
python src/pet.py --llm qwen           # plain English through Qwen2.5-0.5B
python src/pet.py --llm qwen --rules-first   # keyword rules first, Qwen when none match
python src/pet.py --rules-first        # keyword rules only, no model
```

Compare the methods, and print one answer token by token:

```
python tests/evaluate.py               # rules, qwen, gemma, rules+qwen; both test sets; 3 runs
python tests/evaluate.py --sets dev --out docs/dev/my_change   # judge a prompt change
python tests/token_example.py          # "look sad and say oops", both models
```

### Talking to the pet

1. Leave `pet.py --llm qwen` running and open a second terminal in the same folder (with the venv active).
2. `python tests/send_command.py "you look like you need a nap"`: the pet's terminal shows the model's answer and confidence, then the sleepy face, and you get `I am done`.
3. `python tests/send_command.py "write bye then go to sleep"`: Qwen is unsure (confidence about 0.29, and it dropped the second step), so the reply is `Did you mean "text: BYE"? Reply "yes" or "no".` Send `yes` to run it, or `no` to drop it. Something it's very unsure of, like "make me a sandwich" (0.08), is refused straight away.
4. `python tests/send_command.py "face: dizzy"`: a typed command skips the model.
5. `python tests/send_command.py --status` shows `understood_as` and `waiting_for`.

### From a web MQTT client

Browsers block plain `ws://` from https pages, so in the browser use the broker's **encrypted** websockets port. It's the same broker, so messages still reach the pet on 8080.

1. Open a web MQTT client (for example the HiveMQ websocket client or MQTTX web).
2. Connect with host `test.mosquitto.org`, port **8081**, **SSL/TLS on**, path `/mqtt`, and any unique client ID.
3. Subscribe to `ME193/q/mohammed` (replies) and `ME193/q/mohammed/status` (status).
4. Publish `write Hi on the LED matrix and then tell me over MQTT that it is done` to `ME193/q/mohammed/cmd`, and watch the status go `thinking` → `busy` → `idle`.
5. To see the Last Will, stop the pet with Ctrl+\\ (a hard quit). About 20 s later the status turns into `{"state": "offline"}`.

## Tuning and notes

All the language-model settings are in `src/settings.py`, and each has a matching command-line flag:

| Setting | Value | Meaning |
|---|---|---|
| `N_THREADS` (`--threads`) | 4 | CPU threads for the model. Test 1, 2 and 4 on the board (MT2's first version used all 4 cores, 389% CPU). |
| `QUANT` (`--quant`) | `Q4_K_M` | 4-bit format. `Q4_0` is simpler and often faster on ARM: try both on the board. |
| `CONFIDENCE_METHOD` (`--confidence`) | `product` | how token probabilities become one number (see below) |
| `LOW_THRESHOLD` / `HIGH_THRESHOLD` (`--low`, `--high`) | 0.2 / 0.5 | refuse below low, ask between, act above |
| `PENDING_SECONDS` | 30 | how long a "Did you mean…?" question stays open |
| `N_CTX` | 1024 | the model's working memory in tokens (the prompt is about 234) |

Stage 1 constants (status every 5 s, 40-character text limit, 2 s holds) are at the top of `pet.py` and `skills.py`.

### Model comparison (laptop, CPU only, 4 threads)

**Laptop timings are not board timings.** The UNO Q's Cortex-A53 cores will be several times slower; re-run `tests/evaluate.py` on the board.

| Method | Main set (30) | Hard set (15) | Refused out-of-domain (main / hard) | Avg time | Peak memory |
|---|---|---|---|---|---|
| Keyword rules (no AI) | 90.0% | 20.0% | 100% / 100% | <1 ms | 34 MB |
| Qwen2.5-0.5B (Q4_K_M) | 46.7% | 26.7% | 40% / 0% | 0.20 s | 908 MB |
| Gemma 3 1B (Q4_K_M) | 26.7% | 20.0% | 20% / 33% | 0.38 s | 1693 MB |
| Rules first, then Qwen | 86.7% | 26.7% | 40% / 0% | (see below) | 880 MB |

- **Runs:** these are run 3. Run 1 had a bug that made answers depend on the previous message, and fixing it changed 7 of 135 answers (run 2). Run 3 added the rules-first method and gave Qwen and Gemma exactly the same answers as run 2. Earlier runs are kept in `docs/run1/` and `docs/run2/`.
- **Timing:** the times are from run 2. During run 3 another program kept the laptop's load average at 44-85, so run 3's times aren't comparable. Rules-first is faster than Qwen alone whenever a rule matches (no model call).
- **Rules first on the main set, with the confidence thresholds:** it acted right on 80% of rows, **wrongly on 0%**, asked on 10%, and correctly refused 10%. It loses the rules' perfect refusals, because Qwen answers out-of-domain messages with a command when no rule matches (the thresholds then ask or refuse instead).

- **The main set is easy for keywords:** most rows contain the obvious word. The hard set (added after seeing the baseline score; see the lab log) removes those words, and the rules drop to 20%.
- **Both models often pick a wrong valid command.** Qwen's most common mistakes: `face: sleepy` for clear requests, reversing the order of two steps, and stopping after one step. Gemma answers `face: confused` to 12 of 30 main-set messages, even "clear the screen", though asked directly it says that sentence means "Blank screen". Checks ruled out the grammar, the prompt template and the prompt layout (lab log, 2026-11-26).
- **Out-of-domain:** neither model says `unknown` reliably (Qwen 0 of 3 on the hard set, Gemma 1 of 3). The confidence thresholds catch most of these: with Qwen, 1 of 45 answers was acted on wrongly.
- **The grammar can hide a mistake:** with no grammar, Qwen wrote `face: hello` for "show the word hello on your face". The grammar can't allow that, so it forced the nearest valid face, `face: happy`.
- **Prompt changes were judged on a separate dev set** (`tests/commands_dev.csv`, results in `docs/dev/`). Neither change tried helped: rewording `clear`'s description, and telling the model the pet reports back by itself. The second one moved Qwen from 8 to 4 of 17 dev rows and Gemma from 4 to 8: these small models are very sensitive to prompt wording.
- Every wrong answer is in `docs/model_predictions.csv`.

### Confidence

Each token the model writes has a probability. Four ways to combine them were compared (`docs/confidence_methods.csv`):

| Method | What it scores | Separation, Qwen (both sets) | Separation, both models |
|---|---|---|---|
| `product` | all tokens multiplied: the chance of the whole answer | 0.873 | 0.729 |
| `min` | the least sure token | 0.838 | 0.720 |
| `mean` | the average token | 0.924 | 0.744 |
| `decision` | only skill-name and face-name tokens, renormalized over the tokens the grammar allowed | 0.769 | 0.595 |

*Separation* is the chance that a right answer has higher confidence than a wrong one (1.0 = perfect, 0.5 = a coin flip). It's based on 86 answers, only 2 of which are correct two-step answers, so differences under about 0.05 are noise.

- **`product` is the default.** With the thresholds chosen before testing (0.2 / 0.5), Qwen acted on a wrong answer **1 time in 45**, asked 9 times, and refused 3 right answers.
- **`mean` separates best for Qwen,** but its values bunch up high (wrong answers average 0.72), so 0.2 / 0.5 never hold anything back: 27 of 45 answers were acted on wrongly. It would need thresholds around 0.75 / 0.9, chosen on a fresh test set.
- **`product` does punish two-step answers:** Qwen's correct "look sad and say oops" scored 0.007. The cause isn't length, though. It's one token where the model wanted to skip the `text:` label and the grammar forced it (`docs/token_example.csv`: raw 0.008, among allowed tokens 0.49).
- **`decision` removes that penalty but separates worst.** The skipped "formatting slips" turn out to be a warning sign: when the model wants to write something outside the format, it has often misunderstood the message.

### Known limitations

- **The language model alone loses refusals.** The keyword rules refuse every out-of-domain message (100%), but Qwen on its own answers most of them with some command: it refused 40% on the main set and 0% on the hard set, and so does rules-first, whenever no rule matches. Only the confidence thresholds turn those into questions or refusals.
- **Tiny models are sensitive to one sentence of prompt.** On the dev set, adding one instruction and one example ("the pet reports back by itself") moved Qwen from 8 to 4 of 17 rows and Gemma from 4 to 8 (`docs/dev/`). Any prompt change needs re-checking on the dev set before it's trusted.
- **The keyword rules can be fooled by traps.** "flash GOOD NIGHT and then nod off" contains "off", a `clear` keyword, so the rules answer `clear`, and in rules-first mode they win with full confidence before the model is ever asked. Whole-word matching also misses slang and typos ("go nite nite", "sadd").
- **Uppercase-only font:** capitals, digits and `. , ! ? : ' / - _` only. Lowercase is shown in capitals, and other characters become a blank space.
- **Public broker:** test.mosquitto.org has no passwords, so anyone who knows the topic can send the pet messages. The whitelist is what keeps them harmless.
- **Prompt reuse:** the fixed start of the prompt (instructions + examples) is read once at load, and every message starts from exactly that saved point, so an answer never depends on the message before it. An answer can still differ slightly from reading the whole prompt in one go, because llama.cpp's arithmetic depends on how the tokens are split into batches.
- **Messages queue up:** while the pet is thinking or showing something, new messages wait their turn.
- **Python 3.10 or newer** is needed.

### Not checked yet

- **Running llama.cpp on the UNO Q: the biggest risk.** See [docs/board_notes.md](docs/board_notes.md). The fallback is calling llama.cpp's own program instead of the Python package.
- Board speed for 1, 2 and 4 threads, and Q4_K_M vs Q4_0.
- A browser client on port 8081.

### Licenses

- **Qwen2.5-0.5B-Instruct:** Apache 2.0.
- **Gemma 3 1B:** the Gemma Terms of Use (including Google's prohibited-use policy). Downloaded from bartowski's copy, which needs no login; the license is the same.
- Model files are not in this repo; `src/download_models.py` fetches them.

The dated build history is in [docs/lab_log.md](docs/lab_log.md).
