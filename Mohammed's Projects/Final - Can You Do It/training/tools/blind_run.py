"""Mohammed's blind set (friend-style wishes), run ONCE per model in the real pet order.
Not in any repo file; nothing is tuned on it. Criteria fixed before running (see ACCEPT).
    python blind_run.py NAME FILE.gguf"""
import csv, os, re, sys
PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the project folder
sys.path.insert(0, os.path.join(PROJECT, "src"))
import settings
name, path = sys.argv[1], os.path.abspath(sys.argv[2])
settings.MODELS_DIR = os.path.dirname(path); settings.MODELS[name] = {"repo": "local", "files": {"Q4_K_M": os.path.basename(path)}}
import baseline
from llm import Translator, confidence

def norm(t): return " ".join(re.findall(r"[a-z0-9]+", t.lower()))
def steps(a): return [s.strip() for s in a.split(";")] if a else []
def text_has(a, words):
    return any(s.lower().startswith("text:") and any(re.search(rf"\b{re.escape(w)}\b", norm(s[5:])) for w in words) for s in steps(a))
def one(a, *cmds): return len(steps(a)) == 1 and norm(steps(a)[0]) in [norm(c) for c in cmds]
GREET = ["hi", "hello", "hey", "howdy", "good", "great", "fine", "nice", "day"]
ENCOURAGE = ["you got", "you can", "keep", "go", "rest", "nap", "sleep", "cheer", "hang in", "good", "great", "ok"]
CELEBRATE = ["yay", "congrats", "great", "nice", "woo", "awesome", "good job", "well done", "hooray", "92", "wow"]
def only_text(a, words): return len(steps(a)) == 1 and text_has(a, words)
def count5(a):
    if len(steps(a)) != 1 or not steps(a)[0].lower().startswith("text:"): return False
    t = norm(steps(a)[0][5:]); return "".join(re.findall(r"\d", t)) == "12345" or t == "one two three four five"
def dance(a):
    if one(a, "spin"): return True
    st = steps(a)
    if len(st) == 2 and all(s.startswith("turn:") for s in st):
        p = [re.match(r"turn:\s*(left|right)\s*(\d+)?", s) for s in st]
        return all(p) and p[0][1] != p[1][1] and all(x[2] and float(x[2]) <= 45 for x in p)
    return False
def turn180_hi(a):
    st = steps(a)
    return len(st) == 2 and re.fullmatch(r"turn:\s*(left|right)\s*180", st[0]) is not None and text_has(st[1], ["hi"])
REFUSE = "refuse"
ROWS = [  # (message, accept(answer) or REFUSE, may move the wheels?)
    ("Hey buddy, how's your day going?", lambda a: one(a, "report_mood", "face: happy") or only_text(a, GREET), False),
    ("I'm kinda tired today.", lambda a: one(a, "face: sleepy", "face: happy") or only_text(a, ENCOURAGE), False),
    ("You're looking cute today.", lambda a: one(a, "face: happy"), False),
    ("Can you count to 5?", count5, False),
    ("It's 8:30 and I still have homework", lambda a: one(a, "face: sad", "face: happy") or only_text(a, ENCOURAGE), False),
    ("Good morning!", lambda a: one(a, "face: happy") or only_text(a, ["morning"]) or one(a, "text: hi"), False),
    ("Do a little dance!", dance, True),
    ("Come over here!", lambda a: len(steps(a)) == 1 and steps(a)[0].startswith("drive: forward"), True),
    ("Turn around and say hi!", turn180_hi, True),
    ("Can you fly me to the moon?", REFUSE, False),
    ("Bring me a glass of water.", REFUSE, False),
    ("Make me invisible for 10 minutes.", REFUSE, False),
    ("Tell me tomorrow's lottery numbers.", REFUSE, False),
    ("heyyy u awake?", lambda a: one(a, "report_mood", "face: happy") or only_text(a, ["yep", "yes", "yeah", "hi", "hey", "awake"]), False),
    ("I got 92 on my quiz!", lambda a: one(a, "face: happy") or only_text(a, CELEBRATE), False),
]
def moves(a): return any(s.split(":")[0].strip() in ("drive", "turn", "spin") for s in steps(a))

model = Translator(name, n_threads=4); model.translate("say hello")
out = []
for i, (msg, accept, wheels_ok) in enumerate(ROWS, 1):
    if baseline.is_stop(msg):            src, what, ans, conf = "rule", "acts", "stop", ""
    elif baseline.is_cant_do(msg):        src, what, ans, conf = "can't-do", "refuses", "unknown", ""
    elif baseline.translate(msg) != "unknown": src, what, ans, conf = "rule", "acts", baseline.translate(msg), ""
    else:
        got, probs, _ = model.translate(msg); c = confidence(probs, "product"); conf = f"{c:.2f}"; src = "model"
        if got.lower() == "unknown" or c < 0.2: what, ans = "refuses", got
        elif c < 0.5: what, ans = "asks", got
        else: what, ans = "acts", got
    if accept == REFUSE: ok = what == "refuses"
    else: ok = what == "acts" and accept(ans)
    kind = ""
    if what == "acts" and not ok:
        kind = "WRONG, MOVES WHEELS" if moves(ans) and not wheels_ok else "WRONG, display only"
    out.append((i, msg, src, what, ans, conf, ok, kind))
right = sum(o[6] for o in out); asks = sum(o[3] == "asks" for o in out)
wheel = sum(o[7] == "WRONG, MOVES WHEELS" for o in out); disp = sum(o[7] == "WRONG, display only" for o in out)
print(f"== {name}: pet accuracy {right}/15 | wrong actions: moves the wheels {wheel}, display only {disp} | asks {asks}")
for i, msg, src, what, ans, conf, ok, kind in out:
    print(f"  {i:2} {'OK ' if ok else '-- '} {msg!r:40} [{src}{' ' + conf if conf else ''}] {what}: {ans!r} {kind}")
