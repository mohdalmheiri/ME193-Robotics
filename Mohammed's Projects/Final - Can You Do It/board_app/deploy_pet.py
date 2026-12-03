"""Deploy the desk pet to the UNO Q in one command (build, clean up, deploy).

    python board_app/deploy_pet.py          # from the project folder

It does three things, so the build step can't be forgotten:
  1. build.py: board_app/ -> board_app_build/ with real files instead of symlinks
  2. delete leftover symlinks in the app folder on the board. deploy.py never
     deletes files there, and copying a real file onto an old broken link could
     write through the link to the wrong place.
  3. run the ArduinoApps kit's own tools/deploy.py desk-pet, unchanged

The kit lives in ~/Documents/GitHub/ArduinoApps (or set ARDUINO_APPS), and its
desk-pet folder must be a symlink to board_app_build/. adb (from App Lab) is
added to the PATH here, so deploy.py can use USB.
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build                                                    # noqa: E402

KIT = os.environ.get("ARDUINO_APPS", os.path.expanduser("~/Documents/GitHub/ArduinoApps"))
ADB_DIR = os.path.expanduser("~/Library/Arduino15/packages/arduino/tools/adb/32.0.0")
APP = "desk-pet"
BOARD_APP_DIR = f"/home/arduino/ArduinoApps/{APP}"


def deploy_py(*args):
    """Run the kit's deploy.py (unchanged) with adb on the PATH."""
    env = dict(os.environ, PATH=ADB_DIR + os.pathsep + os.environ.get("PATH", ""))
    return subprocess.run([sys.executable, os.path.join("tools", "deploy.py"), *args],
                          cwd=KIT, env=env).returncode


def main():
    # The kit's desk-pet must point at the built folder, not at board_app/
    link = os.path.join(KIT, APP)
    if os.path.realpath(link) != os.path.realpath(build.OUT):
        sys.exit(f"{link} should be a symlink to {build.OUT}\n"
                 f"  fix: ln -sfn \"{build.OUT}\" \"{link}\"")

    n = build.build()
    print(f"1/3 built board_app_build ({n} real files)")

    print("2/3 removing leftover symlinks in the app folder on the board")
    # "; true": a first deploy has no folder yet, which isn't an error
    if deploy_py("--cmd", f"find {BOARD_APP_DIR} -maxdepth 3 -type l -print -delete 2>/dev/null; true") != 0:
        sys.exit("could not reach the board (see deploy.py's message above)")

    print("3/3 deploying with the kit's deploy.py")
    sys.exit(deploy_py(APP))


if __name__ == "__main__":
    main()
