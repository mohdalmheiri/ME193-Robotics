"""Desk Pet on the UNO Q: the same Pet as the laptop, with the real hardware.

The other .py files in this folder are symlinks to ../../src/, so the board runs
the same code that was tested on the laptop. Only this file is board-specific.
The board gets real copies: deploy with one command, from the project folder,
    python board_app/deploy_pet.py
which builds board_app_build/ (symlinks replaced by real files) and then runs the
ArduinoApps kit's deploy.py. Over USB, adb push would copy the links themselves.
"""

import types

from arduino.app_utils import App

import settings
from hardware import RealIMU, RealLight, RealMatrix, RealMotors, wait_for_sketch
from pet import Pet

# ---- Board settings: edit here ---------------------------------------------
# Start without a language model (keyword rules + typed commands). Turn the
# model on only after docs/board_day.md shows llama.cpp works on this board.
LLM = "qwen"               # llama.cpp works on this board (2026-12-03); None = rules only
USE_SERVER = False         # True: llama.cpp's llama-server program (the fallback)
THREADS = 4                # measured 2026-12-03: 1 thread 7.1 s a command (ready in ~125 s),
                           # 2 threads 4.5 s (~65 s), 4 threads 3.2 s (~35 s); same answers.
                           # Nothing else needs the CPU during a model call. 2 if it's sluggish.
WHEELS = False             # True once the motors and the Maker Drive are wired. While False,
                           # drive/turn/spin reply "I don't have wheels attached" (honest).
LIGHT_SENSOR = False       # True once the photoresistor is on A0. While False, A0 isn't read:
                           # an unconnected pin "floats" and could read as dark (sleepy face).

# Big files live in hidden folders at the top of the app folder: deploy.py
# never copies or overwrites hidden top-level folders, and inside the app's
# container the app folder is /app. Copy them to the board once by hand.
settings.MODELS_DIR = "/app/.models"               # qwen2.5-0.5b-instruct-q4_k_m.gguf
settings.LLAMA_SERVER = "/app/.bin/llama-server"   # only for USE_SERVER

args = types.SimpleNamespace(
    llm=LLM, server=USE_SERVER, rules_first=True, threads=THREADS,
    quant=settings.QUANT, confidence=settings.CONFIDENCE_METHOD,
    low=settings.LOW_THRESHOLD, high=settings.HIGH_THRESHOLD, imu_replay=None, dark=False)

# First make sure the microcontroller sketch answers (after a deploy it can be
# slow to start); this exits with a clear message if it never does.
waited = wait_for_sketch()
print(f"Sketch answered after {waited:.1f} s.", flush=True)

# The pet starts first (MQTT, status, face), then the model loads in the
# background (about 70 s here): meanwhile keyword rules and typed commands
# work, /status says "waking_up", and the matrix shows the sleepy face.
pet = Pet(args, RealMatrix(), RealIMU(), None,
          motors=RealMotors() if WHEELS else None,
          light=RealLight() if LIGHT_SENSOR else None)
pet.start()
pet.load_model_in_background(args)

# App Lab calls pet.step() over and over: one message, or one personality
# update, per call. (App.run handles stopping the app.)
App.run(user_loop=pet.step)
