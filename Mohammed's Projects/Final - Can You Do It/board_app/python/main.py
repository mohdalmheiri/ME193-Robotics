"""Desk Pet on the UNO Q: the same Pet as the laptop, with the real hardware.

The other .py files in this folder are symlinks to ../../src/, and deploying
copies the real files (scp follows symlinks), so the board always runs the
same code that was tested on the laptop. Only this file is board-specific.

Deploy from the ArduinoApps kit (its desk-pet folder is a symlink to board_app/):
    python3 tools/deploy.py desk-pet
"""

import types

from arduino.app_utils import App

import settings
from hardware import RealIMU, RealLight, RealMatrix, RealMotors
from pet import Pet, load_translator

# ---- Board settings: edit here ---------------------------------------------
# Start without a language model (keyword rules + typed commands). Turn the
# model on only after docs/board_day.md shows llama.cpp works on this board.
LLM = None                 # None, or "qwen" once llama.cpp works here
USE_SERVER = False         # True: llama.cpp's llama-server program (the fallback)
THREADS = 2                # model CPU threads: measure 1, 2 and 4 (board_day.md, step 5)

# Big files live in hidden folders at the top of the app folder: deploy.py
# never copies or overwrites hidden top-level folders, and inside the app's
# container the app folder is /app. Copy them to the board once by hand.
settings.MODELS_DIR = "/app/.models"               # qwen2.5-0.5b-instruct-q4_k_m.gguf
settings.LLAMA_SERVER = "/app/.bin/llama-server"   # only for USE_SERVER

args = types.SimpleNamespace(
    llm=LLM, server=USE_SERVER, rules_first=True, threads=THREADS,
    quant=settings.QUANT, confidence=settings.CONFIDENCE_METHOD,
    low=settings.LOW_THRESHOLD, high=settings.HIGH_THRESHOLD, imu_replay=None, dark=False)

translator = load_translator(args)       # None without a model (or if loading fails)
pet = Pet(args, RealMatrix(), RealIMU(), translator, motors=RealMotors(), light=RealLight())
pet.start()

# App Lab calls pet.step() over and over: one message, or one personality
# update, per call. (App.run handles stopping the app.)
App.run(user_loop=pet.step)
