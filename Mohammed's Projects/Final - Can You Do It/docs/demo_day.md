# Demo day checklist

**Rule: no deploys on demo day.** A deploy flashes the microcontroller, and about 1 in 6
flashes leaves it not starting (Known limitations in the README). Whatever is on the board
the night before is what gets demoed. Before that last night: calibration done
(`board_app/calibrate.py`), `WHEELS = True` deployed, the desk pet is the power-up app, and
one full run of this list.

**Demo version: tag `v5-demo`** (`v4-demo` plus a rule that answers "/status" on the cmd topic
with the status JSON, without the model). Deployed and checked on the board 2026-12-07.
**Fallback: `v4-demo`**: if v5 misbehaves before the freeze, `git checkout v4-demo`, run
`python board_app/deploy_pet.py`, then `git checkout main`.

## Bring

Board on the chassis, charged power bank and its cable, phone, laptop (backup controller),
a clear stretch of table or floor.

## Power-on order

1. **Phone hotspot OFF.** On campus the board joins the saved Tufts network by itself (it is
   saved on the board and set to connect automatically). Your phone hotspot is also saved,
   with a higher priority, so if it's on the board picks it instead. The
   laptop and phone can be on any campus network: everything meets at the public broker,
   so nothing needs the board's address.
2. **Wheels off the ground** (or the robot facing open space), then **plug in the power bank.**
3. **Wait for the wake-up** on the matrix (about 2 minutes): eyes opening, sleepy with
   half-open eyes while the model loads, then two blinks and the happy face.
4. **Open the controller page** and check the badges: "broker ✓" and green **"pet online"**.

## The controller page

- **On the laptop:** serve the page and open it in the browser: in `app/`, run `python -m http.server 8000`, then open `http://localhost:8000/controller.html`. Don't double-click `app/controller.html`: tested 2026-12-06, opened straight from the file it stays amber (never connects).
- **On the phone:** on the laptop, in `app/`: `python -m http.server 8000`; on the phone (same
  network as the laptop): `http://<laptop's address>:8000/controller.html` (the address:
  `ipconfig getifaddr en0`). Campus Wi-Fi may block phone-to-laptop connections: if the page
  doesn't load, use the laptop's browser instead.
- **Backup without the page:** `python tests/send_command.py "drive forward"` from the project folder.

## Commands to show

1. "do a backflip" → refused, and it says what it can do (the "?" face)
2. "drive forward" → drives 20 cm, then a little hop
3. "turn left" → turns 90°
4. "spin around" → spins, then dizzy (spinning eyes)
5. "what can you do?" → the friendly list of skills
6. "show me a smile" / "be sad" → the faces
7. "write HELLO on your face" → scrolls HELLO
8. "drive forward 3 s", then **STOP** right away → stops at once ("you said stop")
9. Pick it up or tilt it → "whoa"; shake it → dizzy
10. "how are you feeling?" → its mood
11. **Chat** (keyword rules, instant; text scrolls, then it ends on the face):
    "good morning pet" → MORNING! + happy; "I'm so stressed about my exam" → YOU GOT THIS +
    happy; "I got a 95 on my quiz!" → YAY! + happy, then a hop; "you're so cute" → THANKS! +
    happy; "I'm so tired" → REST UP, then sleepy, a yawn, sleepy.
    A command still wins: "hey, drive forward" just drives.

## Showing the language model (for the demo and the video)

Everything above is caught by the keyword rules (instant). These are NOT, so the model answers
on the board: the **thinking face** shows for about 3-4 s first. Checked on the board
2026-12-06; the model answers the same way every time (it always picks its most likely answer).

| Say | The model | What happens |
|---|---|---|
| **"type HELLO"** | `text: HELLO`, confidence 0.80 | acts: scrolls HELLO (about 4 s of thinking, with the ring turning and the eyes following it, then the text) |
| **"you look like you need a nap"**, then **"yes"** | `face: sleepy`, 0.49 | asks *"…The closest thing I can do is "face: sleepy". Want me to?"*; "yes" → sleepy face |
| **"yo put a smiley up"**, then **"yes"** | `face: happy`, 0.37 | asks *"…"face: happy". Want me to?"*; "yes" → happy face |

The "Want me to?" answers show the confidence check: below 0.5 the pet asks instead of acting,
and below 0.2 it refuses. **Avoid** "light up a grin" (the model scrolls "BRB" at 0.57, acting
on a wrong answer) and long two-part requests (the model's answers get unreliable).

## If something goes wrong

| What you see | What to do |
|---|---|
| Badge stays **"pet offline"** 3 minutes after power-on (matrix blank or frozen) | The microcontroller didn't start: **unplug the power bank for 5 s**, plug it back in, wait for the wake-up again. |
| **"no news"** (amber), or "pet offline" while the matrix shows a normal face | The board lost Wi-Fi (it reconnects by itself), or campus Wi-Fi isn't letting it through: **backup plan below**. |
| **"no broker"** on the page | The phone/laptop has no internet: check its Wi-Fi. The pet itself may still be fine. |
| The robot **keeps going** | Press **STOP** (or send "stop"). Any message with "stop" in it stops the wheels at once; every move also stops by itself at its time limit (`MAX_DRIVE_S` for drives, 6 s for turns). |
| **Board reset while driving** (the face vanishes) | If Linux or the app died, the sketch's watchdog stops the wheels within 0.3 s. What the motor driver does *during* a microcontroller reset hasn't been tested: if the wheels keep turning, pick the robot up and unplug the power bank. The pet starts again by itself as the power-up app (about 2 minutes). |
| Slow answers to odd sentences | Normal: the model takes about 3-7 s on the board (the thinking face shows meanwhile). Simple commands use the keyword rules and answer at once. |
| The model doesn't load at all | Simple commands still work; show those (drive, turn, spin, faces, text, stop). |

## Backup plan: campus Wi-Fi fails

Turn **your phone hotspot** on (it's saved on the board with a higher priority than the
saved Tufts network), then unplug the power bank for 5 s and plug it back in: the board
joins the hotspot as it starts (if the campus connection dropped completely, it may switch by
itself, but a board already on campus Wi-Fi doesn't move to the hotspot until it restarts). Put the laptop (and the phone page, if used) on the hotspot
too, or just use mobile data on the phone.

**Before demo day:** check once on campus that the board gets online on Tufts Wi-Fi (the
badge turns green "pet online"). Campus addresses change and are reused by classmates'
boards, so never open a board address there; the page doesn't need one.

**Desk check (2026-12-06):** "drive forward 30 cm" on the home desk went about 31 cm, so the
floor calibration (`CM_PER_S = 26.8`) holds on desks too.

Wheels in the air draw less current than on the floor: the power bank test with the wheels
on the floor (calibrate.py `power`) should be done before demo day.
