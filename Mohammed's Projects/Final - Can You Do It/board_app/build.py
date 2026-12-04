"""Make board_app_build/: a copy of board_app/ with every symlink replaced by the real file.

Why: board_app/python/*.py are symlinks to ../../src/ (one copy of the code, the
same code that's tested on the laptop). Deploying over Wi-Fi uses scp, which
follows symlinks and copies the real files. Deploying over USB uses adb push,
which copies the symlinks themselves, and on the board they point at a src/
folder that doesn't exist ("No module named 'settings'"). The built folder has
only real files, so both ways work.

The desk-pet folder in the ArduinoApps kit is a symlink to board_app_build/.
Don't run this by hand before deploying: use deploy_pet.py, which builds first.

    python board_app/build.py          # just build (e.g. to look at the result)
"""

import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))               # board_app/
OUT = os.path.join(os.path.dirname(HERE), "board_app_build")   # next to it, ignored by git

# Laptop-only files that don't belong on the board
SKIP = {"build.py", "deploy_pet.py", "calibrate.py", "__pycache__"}   # laptop-only tools


def build(out=OUT):
    """Copy board_app/ to `out`, following symlinks. Returns the number of files."""
    if os.path.exists(out):
        shutil.rmtree(out)                                       # start clean every time
    shutil.copytree(HERE, out, symlinks=False,                   # symlinks=False: copy the real files
                    ignore=lambda folder, names: [n for n in names if n in SKIP or n.endswith(".pyc")])
    count = 0
    for folder, _, files in os.walk(out):
        for name in files:
            path = os.path.join(folder, name)
            if os.path.islink(path):                             # never ship a link
                sys.exit(f"build: {path} is still a symlink")
            count += 1
    return count


if __name__ == "__main__":
    n = build()
    print(f"Built {os.path.relpath(OUT)} ({n} real files, no symlinks)")
