# CLAUDE.md: Can You Do It (Final)

Instructions for Claude Code sessions working on this project.

## Project

A desk pet on an Arduino UNO Q (ME193-3, Tufts CEEO). The LED matrix is its
face, an IMU senses tilt and shake, and commands arrive over MQTT. A small
on-device LLM will later turn plain English into skill calls. Built in stages.
Stage 1 is a laptop simulator with no model.

## Where to work

- Work only inside `Mohammed's Projects/Final - Can You Do It/`. The one exception is this project's row and setup line in `Mohammed's Projects/README.md`.
- Use the shared `.venv` at the repo root. New packages go in this project's `requirements.txt`, pinned, with a comment saying what uses them.
- Keep the folder layout: `src/` (pet code), `tests/` (test commands and unit tests), `docs/` (diagrams, notes, `lab_log.md`).

## Final system constraints (respect these in every stage)

- Runs on the UNO Q: 4 GB of memory, on-device and offline (the LLM must too). MQTT still needs Wi-Fi.
- Safety: the pet only runs skills from the fixed whitelist (`SKILLS` in `src/skills.py`). Anything else gets a polite refusal plus the confused face, never a crash. LLM output must go through the same `run_command()` check, and must never bypass it.
- MQTT over websockets: `test.mosquitto.org`, port 8080, path `/mqtt`.
  - Listen on `ME193/q/mohammed/cmd`
  - Reply on `ME193/q/mohammed` (`I am done` on success)
  - Status on `ME193/q/mohammed/status` (retained JSON; the retained Last Will is `{"state": "offline"}`)
- All hardware code stays in `src/hardware.py` (a Fake and a Real version of each part). The laptop (`src/pet.py` main) and the board (`board_app/python/main.py`) build the same `Pet` with different hardware classes; `board_app/python/*.py` are symlinks to `src/`, so never copy code into the board app. Deploy only with `python board_app/deploy_pet.py` (builds `board_app_build/` with real files, then runs the kit's deploy.py): over USB, `adb push` copies symlinks as links. Never modify the ArduinoApps kit's `deploy.py`.
- The personality must never delay a command, and a command's result always shows immediately (even when dizzy or sleepy). On the board a model call blocks the main loop for seconds: never claim otherwise.
- `reset_yaw` (and anything else in `HIDDEN_FROM_MODEL`) must stay out of the model's grammar and prompt.
- Wheels safety (never weaken): every move capped (`MAX_DRIVE_CM`, `MAX_DRIVE_S`, `MAX_TURN_DEG`); any message with a stop word stops the wheels at once (paho-thread flag) and "stop" is caught by the keyword rules first in every mode; motors stop on MQTT loss, any error and each move's time limit; the sketch's 300 ms watchdog; no model call while the motors run. The model only writes numbers and units; Python converts.

## Language model (Stage 3 onward)

- The model's only job is plain English → a command string (up to 2 joined by ` ; `) or `unknown`. Its output always goes through `skills.run_command()`.
- The GBNF grammar and the prompt's skill list are **generated from `ARGUMENTS` in `src/skills.py`**. Never hand-edit a grammar; change the whitelist instead.
- Tunable settings live in `src/settings.py` (threads, Q4_K_M vs Q4_0, confidence method and thresholds), and `pet.py` and `tests/evaluate.py` take matching flags.
- The final is a live demo: `python src/pet.py --no-llm` (Stage 1 behavior) must always keep working as the backup, and must not need llama-cpp-python installed.
- Model files go in `models/` (ignored by git), downloaded with `src/download_models.py`.
- Laptop timings are not board timings. Always say so next to speed numbers.
- The few-shot examples in `src/llm.py` must never copy rows of the test or dev sets (a unit test checks this), nor paraphrase them.
- Prompt changes are judged on the dev sets (`tests/commands_dev.csv`, `commands_imu_dev.csv`, `commands_drive_dev.csv`) only, with the keep/drop rule decided before running. The main and hard sets are scored once per run, and earlier runs' files are kept in `docs/runN/` for before/after.
- The demo mode is `--llm qwen --rules-first` (the assignment needs the LLM on the UNO Q); `--rules-first` alone (and `--no-llm`) are the backups.
- The "can't do" list (`CANT_DO_WORDS` in `src/baseline.py`) is written from the robot's abilities (two wheels, no arms/legs/wings), never tuned to test rows; it's checked right after stop words, before rules and model.

## README and repo rules

- The README sections, in order: title `# Can You Do It (Final)`, then a paragraph on the overall goal (nothing comes before it), How it works, Hardware, Files, Setup and run, Tuning and notes, then Credits only if code comes from a classmate or teammate.
- The README explains what's interesting about the project (the whitelist, the one-file hardware swap), not only the files.
- **Never put answers to the assignment's reflection questions anywhere in the repo** (they go on Notion). Factual technical notes and results are fine. When unsure, ask.
- Add a dated entry to `docs/lab_log.md` for each work session.
- Keep the project's row in `Mohammed's Projects/README.md` current.

## How to work with Mohammed

- Before writing code, explain the plan in plain language and why it fits. Wait for his OK before building.
- Explain any method or library at a high level before using it.
- Comment the code clearly. He must be able to explain every line.
- Tell him how to test it himself, step by step, including sending a message from a web MQTT client and seeing the reply.
- Say directly if something might not work or you're unsure.
- Don't commit or push. He reviews and commits himself.

- Spec changes get v2 copies of the test sets (only rows the change makes in-domain are edited, each listed in the lab log); older runs and test files stay as history.
