# Desk Pet (UNO Q app)

The board version of the desk pet. `python/main.py` builds the same `Pet` as the
laptop (`src/pet.py`) with the real LED matrix and MPU-6050 instead of the fake
ones. The other `.py` files in `python/` are symlinks to `../../src/`, and deploying
copies the real files, so the board runs exactly the code tested on the laptop.

- `sketch/sketch.ino` is HW6's Gait Recorder sketch, unchanged: `draw_frame` for the
  matrix (HW4's frame format) and `get_batch` for the MPU-6050 at 100 Hz.
- `python/requirements.txt`: paho-mqtt and numpy 2.5.1 (the version HW7's app ran here).
  llama-cpp-python is added only once it's proven to install (`../docs/board_day.md`).
- Big files go in hidden top-level folders, which deploy.py never copies:
  `.models/` (the GGUF file) and `.bin/` (llama-server, for the fallback).
  Inside the container they are `/app/.models` and `/app/.bin`.

Deploy with one command, from the project folder:

    python board_app/deploy_pet.py

That runs `build.py` (makes `../board_app_build/` with real files instead of the `src/`
symlinks: over USB, `adb push` copies symlinks as links, which arrive broken), removes
leftover links on the board, then the ArduinoApps kit's unchanged `tools/deploy.py desk-pet`.
The kit's `desk-pet` folder is a symlink to `board_app_build/`.

It starts in keyword-rules mode (no model). Settings are at the top of `python/main.py`.
The first-hour checklist is `../docs/board_day.md`.
