"""The 1-minute system video (no voice): Mohammed's robot clips, edited in code.

    ~/miniforge3/envs/manim/bin/python docs/video/system_edit.py --preview    # 854x480, 30 fps
    ~/miniforge3/envs/manim/bin/python docs/video/system_edit.py              # 1920x1080, 60 fps
    ~/miniforge3/envs/manim/bin/python docs/video/system_edit.py --preview --stills 5.2 18.7   # check frames
    ~/miniforge3/envs/manim/bin/python docs/video/system_edit.py --preview --only 9   # one shot

Rule: everything shown about the robot is real. The footage is only trimmed, sped up (every
speed-up is labelled with its factor), frozen (a real frame held), zoomed and colour-matched.
The overlays show only real messages, replies, model outputs and confidence numbers:
  - messages and replies: the send log of the filming session (2026-12-06, tests/send_command.py),
    matched to each clip by its recording time
  - model outputs and confidence: the pet's own app log on the board
    ("type HELLO" -> text: HELLO 0.80, model 3.6-3.9 s; "yo put a smiley up" -> face: happy 0.37)
Shot lengths are whole beats of the music (72 BPM), so every cut lands on a beat.
The clips (docs/video/system_clips/) and the output (docs/video/renders/) are not in git.
"""
import argparse
import os
import subprocess
import sys

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(PROJECT, "src"))
sys.path.insert(0, HERE)
import make_music                                         # noqa: E402  (the original music)
from faces import frame_for                               # noqa: E402  (the pet's real LED frames)

CLIPS = os.path.join(HERE, "system_clips")
FFMPEG = os.path.expanduser("~/miniforge3/envs/manim/bin/ffmpeg")
BEAT = 60 / 72
MUSIC_DB = -5.0                 # the track's level in this video (it peaks at 80% before this)
SERIF = "/System/Library/Fonts/Supplemental/Times New Roman.ttf"   # like the explainer's captions
MONO = "/System/Library/Fonts/Menlo.ttc"
NAVY, GRID, LED_ON, LED_OFF = (10, 26, 47), (58, 110, 165), (61, 165, 255), (28, 38, 54)
YELLOW, WHITE, ACCENT = (255, 255, 0), (255, 255, 255), (88, 196, 221)
FACE = (1065, 770)              # the LED face in the close-up framing (shots 1, 4, 6, 8, 11), source pixels
DESK = (40, 960, 400, 1060)     # a patch of white desk, for matching the colour between clips

# --------------------------------------------------------------------------------------------
# The edit. Pieces: ("clip", file, start s, end s, speed[, label]) or ("hold", file, at s, seconds).
# zoom: (time in the shot, zoom, centre x, centre y) keyframes, eased in between.
# chips / replies / info: (text, clip time it appears) -> shown once the footage reaches that moment.
# --------------------------------------------------------------------------------------------
SHOTS = [
    dict(name="1 wake-up", beats=7, pieces=[
            ("clip", "shot01", 2.6, 4.1, 1.0),                                 # plugging in the battery
            ("clip", "shot01", 58.0, 94.0, 16.0, "×16  (the model loads)"),     # sleepy face while it loads
            ("clip", "shot01", 96.92, 99.0, 1.0)],                             # the real wake-up blink -> happy
         zoom=[(0, 1.0, 960, 540), (3.75, 1.0, 960, 540), (5.6, 2.1, *FACE)],
         caption=("Meet my desk pet", 3.9)),
    dict(name="2 title card", beats=4, card="mqtt", dissolve=0.25),
    dict(name="2b how it works", beats=11, card="flow"),
    dict(name="3 drive", beats=4, pieces=[("clip", "shot03", 10.8, 14.133, 1.0)], dissolve=0.25),
    dict(name="4 backflip", beats=5, pieces=[
            ("clip", "shot04", 1.9, 4.2, 1.0), ("hold", "shot04", 4.2, 0.7), ("clip", "shot04", 4.2, 5.37, 1.0)],
         zoom=[(0, 1.0, 960, 540), (1.0, 1.0, 960, 540), (2.0, 2.3, *FACE)],
         caption=("It knows what it can't do", 2.3),
         chips=[("do a backflip", 2.0)],
         replies=[("I can't do that: I'm a little pet on two wheels, with no arms, legs or wings.", 3.3)]),
    dict(name="5 thinking -> HELLO", beats=7, pieces=[
            ("clip", "shot05", 10.2, 14.1, 1.5, "×1.5"), ("clip", "shot05", 14.35, 17.58, 1.0)],
         zoom=[(0, 1.25, 925, 820), (2.5, 1.25, 925, 820), (3.1, 2.2, 925, 820)],
         caption=("A small language model thinks on the robot", 0.6),
         info=[("message", "type HELLO", 10.0), ("model", "text: HELLO", 13.9),
               ("confidence", "0.80", 13.9), ("on the robot", "≈ 4 s", 13.9)]),
    dict(name="6 smiley -> asks -> yes", beats=9, split=True, pieces=[("clip", "shot06", 3.8, 15.8, 1.6, "×1.6")],
         caption=("Unsure? It asks first", 0.4),
         chat=[("you", "yo put a smiley up", 4.0),
               ("note", "the model thinks on the robot …", 4.5),
               ("model", "face: happy  ·  confidence 0.37  (below 0.5: ask first)", 7.5),
               ("pet", "I'm not sure I can do that. The closest thing I can do is \"face: happy\". Want me to?", 7.6),
               ("you", "yes", 14.0),
               ("pet", "I am done", 15.0)]),
    dict(name="7 spin", beats=3, pieces=[("clip", "shot07", 8.4, 12.15, 1.5, "×1.5")], chips=[("spin", 8.0)]),
    dict(name="8 good morning", beats=5, pieces=[("clip", "shot08", 4.6, 8.767, 1.0)],
         zoom=[(0, 1.0, 960, 540), (0.3, 1.0, 960, 540), (1.3, 2.3, *FACE)],
         caption=("It chats back", 1.0), chips=[("good morning", 4.0)]),
    dict(name="9 tilt -> whoa -> dizzy", beats=6, pieces=[
            ("clip", "shot09", 3.6, 9.0, 1.8, "×1.8"),                         # tilted: the whoa face (from 4.0 s)
            ("clip", "shot09", 12.6, 14.1, 1.0), ("hold", "shot09", 14.1, 0.5)],  # set down: the dizzy face
         zoom=[(0, 1.0, 960, 540), (3.0, 1.0, 960, 540), (3.9, 1.9, 1100, 895)],
         # each caption only while its face is on screen (checked frame by frame against faces.py)
         captions=[("Pick it up: whoa!", 0.22, 3.0), ("Shake it: dizzy", 3.0, 5.0)]),
    dict(name="10 drive + stop", beats=5, pieces=[("clip", "shot10", 7.5, 11.667, 1.0)],
         caption=("Stop always wins", 1.6),
         chips=[("drive forward 2 s", 8.0), ("stop", 9.0)],
         replies=[("I stopped early after 1.1 s (about 29 cm): you said stop.", 10.0)],
         done=10.0),                                       # the same logged reply ends "I am done"
    dict(name="11 glances + yawn", beats=4, pieces=[
            ("clip", "shot11", 16.3, 89.6, 50.0, "×50"),                       # left alone (glances included)
            ("clip", "shot11", 89.6, 91.47, 1.0)],                             # the yawn
         zoom=[(0, 1.6, *FACE), (1.47, 1.6, *FACE), (2.2, 2.4, *FACE)]),
    dict(name="12 end card", beats=4, card="end", dissolve=0.25),
]


# --------------------------------------------------------------------------------------------
# Reading the clips
# --------------------------------------------------------------------------------------------
class Reader:
    """Frames of one clip, asked for at increasing times (decodes forward from a seek)."""

    def __init__(self, name, start):
        self.c = av.open(os.path.join(CLIPS, f"{name}.mov"))
        self.v = self.c.streams.video[0]
        self.v.thread_type = "AUTO"
        self.c.seek(int(max(0.0, start - 1.0) / self.v.time_base), stream=self.v)
        self.frames = self.c.decode(self.v)
        self.cur = self.peek = None
        self.arr, self.arr_of = None, None

    def at(self, t):
        while True:
            if self.peek is None:
                try:
                    self.peek = next(self.frames)
                except StopIteration:
                    break
            if float(self.peek.pts * self.v.time_base) <= t + 1e-6 or self.cur is None:
                self.cur, self.peek = self.peek, None
            else:
                break
        if self.arr_of is not self.cur:
            self.arr, self.arr_of = self.cur.to_ndarray(format="rgb24"), self.cur
        return self.arr


def colour_gain(name, t):
    """Per-channel gains that make the white desk neutral (same brightness), from one frame."""
    patch = Reader(name, t).at(t)[DESK[1]:DESK[3], DESK[0]:DESK[2]].reshape(-1, 3).astype(float)
    mean = patch.mean(axis=0)
    return np.clip(mean.mean() / mean, 0.85, 1.15)


# --------------------------------------------------------------------------------------------
# Drawing (blueprint style, like the explainer)
# --------------------------------------------------------------------------------------------
class Draw:
    def __init__(self, w, h):
        self.w, self.h, self.s = w, h, w / 1920
        self.fonts = {}
        self.bg = self.blueprint(w, h)

    def font(self, kind, size):
        key = (kind, round(size * self.s))
        if key not in self.fonts:
            self.fonts[key] = ImageFont.truetype(SERIF if kind == "serif" else MONO, max(8, key[1]))
        return self.fonts[key]

    def blueprint(self, w, h, step=67.5, alpha=255):
        """The explainer's background: navy with faint grid lines (every 4th a little brighter)."""
        img = Image.new("RGBA", (w, h), NAVY + (alpha,))
        d = ImageDraw.Draw(img)
        st = step * w / 1920
        for k, (pos, size, vertical) in enumerate([(w / 2, w, True), (h / 2, h, False)]):
            n = int(size / st / 2) + 2
            for i in range(-n, n + 1):
                p = pos + i * st
                a = int(255 * (0.32 if i % 4 == 0 else 0.18))
                col = tuple(int(NAVY[c] + (GRID[c] - NAVY[c]) * a / 255) for c in range(3)) + (alpha,)
                if vertical:
                    d.line([(p, 0), (p, h)], fill=col, width=max(1, round(w / 1920)))
                else:
                    d.line([(0, p), (w, p)], fill=col, width=max(1, round(w / 1920)))
        return img

    def panel(self, layer, box, alpha=225, outline=LED_ON):
        """A rounded blueprint panel (navy + grid, thin blue outline) drawn onto an RGBA layer."""
        x0, y0, x1, y1 = [int(v) for v in box]
        w, h = max(1, x1 - x0), max(1, y1 - y0)
        grid = self.blueprint(w, h, step=34, alpha=alpha)
        mask = Image.new("L", (w, h), 0)
        r = int(14 * self.s)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255)
        layer.paste(grid, (x0, y0), mask)
        ImageDraw.Draw(layer).rounded_rectangle([x0, y0, x1, y1], r, outline=outline + (255,),
                                                width=max(1, round(2 * self.s)))

    def text_size(self, text, font):
        b = font.getbbox(text)
        return b[2] - b[0], b[3] - b[1]

    def wrap(self, text, font, width):
        lines, line = [], ""
        for word in text.split():
            trial = (line + " " + word).strip()
            if self.text_size(trial, font)[0] > width and line:
                lines.append(line); line = word
            else:
                line = trial
        return lines + [line] if line else lines


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def zoom_at(keys, t):
    if not keys:
        return 1.0, 960, 540
    if t <= keys[0][0]:
        return keys[0][1:]
    for (t0, *a), (t1, *b) in zip(keys, keys[1:]):
        if t <= t1:
            k = ease((t - t0) / max(1e-6, t1 - t0))
            return tuple(x + (y - x) * k for x, y in zip(a, b))
    return keys[-1][1:]


def zoomed(frame, z, cx, cy, w, h, resample):
    """Crop the source frame around (cx, cy) by zoom z, keep inside the frame, resize to w x h."""
    H, W = frame.shape[:2]
    cw, ch = W / z, H / z
    x0 = min(max(0, cx - cw / 2), W - cw)
    y0 = min(max(0, cy - ch / 2), H - ch)
    return Image.fromarray(frame).resize((w, h), resample, box=(x0, y0, x0 + cw, y0 + ch))


# --------------------------------------------------------------------------------------------
# Overlays
# --------------------------------------------------------------------------------------------
def caption(dr, layer, text, age):
    if age < 0:
        return
    k = ease(age / 0.3)
    f = dr.font("serif", 50)
    tw, th = dr.text_size(text, f)
    pad = 26 * dr.s
    x0 = 70 * dr.s - (1 - k) * 30 * dr.s
    y1 = dr.h - 70 * dr.s
    box = (x0, y1 - th - 2 * pad, x0 + tw + 2 * pad, y1)
    tmp = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    dr.panel(tmp, box)
    ImageDraw.Draw(tmp).text((box[0] + pad, box[1] + pad - f.getbbox(text)[1]), text, font=f, fill=WHITE)
    if k < 1:
        tmp.putalpha(tmp.getchannel("A").point(lambda a: int(a * k)))
    layer.alpha_composite(tmp)


def badge(dr, layer, text):
    f = dr.font("mono", 30)
    tw, th = dr.text_size(text, f)
    pad = 14 * dr.s
    x1, y0 = dr.w - 50 * dr.s, 50 * dr.s
    box = (x1 - tw - 2 * pad, y0, x1, y0 + th + 2 * pad)
    dr.panel(layer, box, outline=YELLOW)
    ImageDraw.Draw(layer).text((box[0] + pad, box[1] + pad - f.getbbox(text)[1]), text, font=f, fill=YELLOW)


def chips_and_replies(dr, layer, shot, src_t):
    """Top-left: the messages sent ("→ message"), then the pet's reply, each from the moment it happened."""
    y = 50 * dr.s
    f = dr.font("mono", 28)
    for text, at in shot.get("chips", []):
        if src_t >= at:
            label = f"→ {text}"
            tw, th = dr.text_size(label, f)
            pad = 12 * dr.s
            box = (50 * dr.s, y, 50 * dr.s + tw + 2 * pad, y + th + 2 * pad)
            dr.panel(layer, box, outline=ACCENT)
            ImageDraw.Draw(layer).text((box[0] + pad, box[1] + pad - f.getbbox(label)[1]), label, font=f, fill=ACCENT)
            y = box[3] + 10 * dr.s
    fr = dr.font("mono", 26)
    for text, at in shot.get("replies", []):
        if src_t >= at:
            lines = dr.wrap(f"pet: {text}", fr, 760 * dr.s)
            lh = dr.text_size("Ag", fr)[1] + 10 * dr.s
            pad = 16 * dr.s
            box = (50 * dr.s, y, 50 * dr.s + 760 * dr.s + 2 * pad, y + lh * len(lines) + 2 * pad)
            dr.panel(layer, box)
            d = ImageDraw.Draw(layer)
            for i, line in enumerate(lines):
                d.text((box[0] + pad, box[1] + pad + i * lh), line, font=fr, fill=WHITE)
            y = box[3] + 10 * dr.s
    if "done" in shot and src_t >= shot["done"]:          # the reply's last words, as a chip
        label = "← I am done"
        f = dr.font("mono", 28)
        tw, th = dr.text_size(label, f)
        pad = 12 * dr.s
        box = (50 * dr.s, y, 50 * dr.s + tw + 2 * pad, y + th + 2 * pad)
        dr.panel(layer, box, outline=(110, 220, 120))
        ImageDraw.Draw(layer).text((box[0] + pad, box[1] + pad - f.getbbox(label)[1]), label, font=f,
                                   fill=(110, 220, 120))


def info_box(dr, layer, shot, src_t):
    """Shot 5: the real model output and confidence, in a blueprint box on the right."""
    rows = [(k, v) for k, v, at in shot["info"] if src_t >= at]
    if not rows:
        return
    fk, fv = dr.font("serif", 30), dr.font("mono", 34)
    lh = 58 * dr.s
    pad = 22 * dr.s
    w = 470 * dr.s
    x1, y0 = dr.w - 50 * dr.s, 130 * dr.s
    box = (x1 - w, y0, x1, y0 + lh * len(rows) + 2 * pad)
    dr.panel(layer, box)
    d = ImageDraw.Draw(layer)
    for i, (k, v) in enumerate(rows):
        y = box[1] + pad + i * lh
        d.text((box[0] + pad, y + 4 * dr.s), k, font=fk, fill=ACCENT)
        d.text((box[0] + 190 * dr.s, y), v, font=fv, fill=YELLOW if k in ("model", "confidence") else WHITE)


def chat(dr, layer, shot, src_t, x0):
    """Shot 6, right half: the real conversation, each line from the moment it happened."""
    d = ImageDraw.Draw(layer)
    title_f = dr.font("serif", 34)
    d.text((x0 + 50 * dr.s, 50 * dr.s), "over MQTT", font=title_f, fill=ACCENT)
    y = 120 * dr.s
    width = dr.w - x0 - 100 * dr.s
    for who, text, at in shot["chat"]:
        if src_t < at:
            continue
        if who == "note" and src_t >= 7.5:                 # "thinking" only while it thinks
            continue
        shown = text
        if who == "you" and text == "yes":                 # typed out
            shown = text[: max(1, int((src_t - at) / 0.15) + 1)]
        f = dr.font("mono" if who in ("model", "note") else "serif", 26 if who in ("model", "note") else 34)
        lines = dr.wrap(shown, f, width * (0.8 if who != "model" else 1.0) - 40 * dr.s)
        lh = dr.text_size("Ag", f)[1] + 12 * dr.s
        pad = 18 * dr.s
        bw = max(dr.text_size(line, f)[0] for line in lines) + 2 * pad
        bh = lh * len(lines) + 2 * pad
        if who == "you":
            bx = x0 + 50 * dr.s + width - bw
            dr.panel(layer, (bx, y, bx + bw, y + bh), outline=ACCENT)
            color = WHITE
        elif who == "pet":
            bx = x0 + 50 * dr.s
            dr.panel(layer, (bx, y, bx + bw, y + bh), outline=LED_ON)
            color = WHITE
        else:
            bx = x0 + 50 * dr.s
            color = YELLOW if who == "model" else ACCENT
        tag = {"you": "you", "pet": "pet", "model": "model", "note": ""}[who]
        if tag:
            d.text((bx, y - 26 * dr.s), tag, font=dr.font("serif", 22), fill=ACCENT)
        for i, line in enumerate(lines):
            d.text((bx + pad, y + pad + i * lh), line, font=f, fill=color)
        y += bh + 46 * dr.s


def led_face(dr, layer, key, centre, gap):
    bits = frame_for(key)
    d = ImageDraw.Draw(layer)
    r = gap * 0.36
    for i, b in enumerate(bits):
        x = centre[0] + (i % 13 - 6) * gap
        y = centre[1] + (i // 13 - 3.5) * gap
        d.ellipse([x - r, y - r, x + r, y + r], fill=(LED_ON if b == "1" else LED_OFF) + (255,))


FLOW = [  # (title, detail) - the pet's real order of checks (demo mode: --llm qwen --rules-first)
    ("MQTT message", "from the phone or laptop page"),
    ("Stop words · can't-do list", "\"stop\" halts the wheels at once · \"backflip\" gets a polite no"),
    ("Keyword rules", "\"spin\", \"drive forward 2 s\", \"good morning\" … match? skip the model"),
    ("Small LLM + grammar", "Qwen2.5-0.5B on the UNO Q · the grammar allows only whitelisted commands"),
    ("Confidence check", None),                                       # drawn as three coloured chips
    ("Skills (the whitelist)", "drive · turn · spin · face · text · tilt from the IMU …"),
    ("Reply over MQTT", "\"I am done\"  (or the question / refusal)"),
]


def flow(dr, img, t):
    """The "how it works" diagram, one step per beat, then a dot runs down the whole chain."""
    s = dr.s
    d = ImageDraw.Draw(img)
    tf = dr.font("serif", 46)
    d.text((70 * s, 46 * s), "How it works", font=tf, fill=WHITE)
    x0, bw, bh, gap = 230 * s, 1150 * s, 104 * s, 30 * s     # wide enough for the longest detail line
    y0 = 150 * s
    fb, fd = dr.font("serif", 36), dr.font("mono", 21)
    shown = int(t / BEAT) + 1                              # one more box every beat
    centres = []
    for i, (title, detail) in enumerate(FLOW):
        y = y0 + i * (bh + gap)
        centres.append((x0 + bw / 2, y, y + bh))
        if i >= shown:
            continue
        k = ease((t - i * BEAT) / 0.25)
        outline = LED_ON if i not in (3,) else YELLOW      # the model step in yellow, like the explainer
        dr.panel(img, (x0, y, x0 + bw, y + bh), alpha=int(255 * k), outline=outline)
        d.text((x0 + 26 * s, y + 14 * s), f"{i + 1}  {title}", font=fb, fill=WHITE)
        if detail:
            d.text((x0 + 62 * s, y + 64 * s), detail, font=fd, fill=ACCENT)
        else:                                              # the three outcomes, with the real thresholds
            cx = x0 + 62 * s
            for label, col in [("act  > 0.5", (110, 220, 120)), ("ask first  0.2 – 0.5", (255, 176, 0)),
                               ("refuse  < 0.2", (235, 90, 90))]:
                lw = dr.text_size(label, fd)[0]
                d.rounded_rectangle([cx, y + 58 * s, cx + lw + 24 * s, y + 92 * s], 8 * s, outline=col,
                                    width=max(1, round(2 * s)))
                d.text((cx + 12 * s, y + 62 * s), label, font=fd, fill=col)
                cx += lw + 50 * s
        if i:                                              # the arrow from the box above
            ax = x0 + bw / 2
            d.line([(ax, y - gap + 4 * s), (ax, y - 6 * s)], fill=LED_ON, width=max(1, round(3 * s)))
            d.polygon([(ax, y - 2 * s), (ax - 9 * s, y - 14 * s), (ax + 9 * s, y - 14 * s)], fill=LED_ON)
    # the shortcut: a keyword rule that matches goes straight to the skills (no model call)
    if shown > 6:
        k = ease((t - 6 * BEAT) / 0.4)
        xr = x0 + bw + 70 * s
        _, a0, a1 = centres[2]
        _, b0, b1 = centres[5]
        ya, yb = (a0 + a1) / 2, (b0 + b1) / 2
        col = tuple(int(c * k + n * (1 - k)) for c, n in zip(LED_ON, NAVY))
        w = max(1, round(3 * s))
        d.line([(x0 + bw, ya), (xr, ya), (xr, yb), (x0 + bw + 14 * s, yb)], fill=col, width=w)
        d.polygon([(x0 + bw, yb), (x0 + bw + 14 * s, yb - 9 * s), (x0 + bw + 14 * s, yb + 9 * s)], fill=col)
        lf = dr.font("serif", 26)
        for j, line in enumerate(["rule matched:", "no model needed"]):
            d.text((xr + 18 * s, (ya + yb) / 2 - 30 * s + j * 32 * s), line, font=lf, fill=col)
    # a message travelling down the chain
    if t > 7.6:
        p = ease((t - 7.6) / 1.4)
        _, top, _ = centres[0]
        _, _, bottom = centres[-1]
        yy = top + (bottom - top) * p
        r = 11 * s
        d.ellipse([x0 - 40 * s - r, yy - r, x0 - 40 * s + r, yy + r], fill=YELLOW)


def card(dr, kind, t, length):
    img = dr.bg.copy()
    d = ImageDraw.Draw(img)
    s = dr.s
    if kind == "mqtt":
        title = "Commands over MQTT, from a phone or laptop"
        f = dr.font("serif", 62)
        tw, th = dr.text_size(title, f)
        a = int(255 * ease(t / 0.4))
        d.text(((dr.w - tw) / 2, 230 * s), title, font=f, fill=WHITE + (a,))
        boxes = [("phone or laptop", "the controller page"), ("MQTT broker", "test.mosquitto.org"),
                 ("UNO Q", "the desk pet")]
        bw, bh, gap = 420 * s, 170 * s, 160 * s
        x = (dr.w - 3 * bw - 2 * gap) / 2
        y = 520 * s
        fb, fs = dr.font("serif", 42), dr.font("mono", 26)
        for i, (name, sub) in enumerate(boxes):
            if t < 0.35 + i * 0.35:
                break
            bx = x + i * (bw + gap)
            dr.panel(img, (bx, y, bx + bw, y + bh), alpha=255)
            nw = dr.text_size(name, fb)[0]; sw = dr.text_size(sub, fs)[0]
            d.text((bx + (bw - nw) / 2, y + 40 * s), name, font=fb, fill=WHITE)
            d.text((bx + (bw - sw) / 2, y + 105 * s), sub, font=fs, fill=ACCENT)
            if i:
                ax0, ax1, ay = bx - gap + 18 * s, bx - 18 * s, y + bh / 2
                for dy, label, back in [(-22 * s, "command", False), (22 * s, "reply", True)]:
                    yy = ay + dy
                    d.line([(ax0, yy), (ax1, yy)], fill=LED_ON, width=max(1, round(3 * s)))
                    tip = ax0 if back else ax1
                    sgn = 1 if back else -1
                    d.polygon([(tip, yy), (tip + sgn * 16 * s, yy - 9 * s), (tip + sgn * 16 * s, yy + 9 * s)], fill=LED_ON)
                    lf = dr.font("mono", 20)
                    lw = dr.text_size(label, lf)[0]
                    d.text(((ax0 + ax1 - lw) / 2, yy + (-32 * s if not back else 10 * s)), label, font=lf, fill=ACCENT)
    elif kind == "flow":
        flow(dr, img, t)
    else:                                                  # the end card
        led_face(dr, img, "happy", (dr.w / 2, 330 * s), 34 * s)
        for text, kind_, size, y, col in [("Desk Pet", "serif", 110, 520, WHITE),
                                          ("Mohammed  ·  ME193", "serif", 50, 680, ACCENT),
                                          ("github.com/mohdalmheiri/ME193-Robotics", "mono", 38, 800, YELLOW)]:
            f = dr.font(kind_, size)
            tw = dr.text_size(text, f)[0]
            d.text(((dr.w - tw) / 2, y * s), text, font=f, fill=col)
        fade = ease((t - (length - 0.8)) / 0.8)            # fade to black at the very end
        if fade > 0:
            img = Image.blend(img, Image.new("RGBA", img.size, (0, 0, 0, 255)), fade)
    return img


# --------------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------------
def piece_length(p):
    return p[3] if p[0] == "hold" else (p[3] - p[2]) / p[4]


def render(preview, stills=None, only=None):
    w, h, fps = (854, 480, 30) if preview else (1920, 1080, 60)
    resample = Image.BILINEAR if preview else Image.LANCZOS
    dr = Draw(w, h)
    total = sum(s["beats"] for s in SHOTS) * BEAT
    gains = {}
    for s in SHOTS:
        for p in s.get("pieces", []):
            if p[1] not in gains:
                gains[p[1]] = colour_gain(p[1], p[2])
    out = os.path.join(HERE, "renders", f"system_video_{'preview' if preview else '1080p'}"
                       f"{f'_shot{only}' if only else ''}.mp4")
    music = os.path.join(HERE, "music", f"system_music{f'_shot{only}' if only else ''}.wav")
    if not stills:
        skip = 4 * make_music.BAR                          # start where the arpeggio comes in
        track = make_music.make(total + skip)[:, int(skip * make_music.RATE):][:, : int(total * make_music.RATE)]
        k = int(0.8 * make_music.RATE)
        track[:, :k] *= np.linspace(0, 1, k)
        track *= 10 ** (MUSIC_DB / 20)
        if only:                                           # one shot: its part of the music
            a = sum(x["beats"] for x in SHOTS[:only - 1]) * BEAT
            track = track[:, int(a * make_music.RATE): int((a + SHOTS[only - 1]["beats"] * BEAT) * make_music.RATE)]
        os.makedirs(os.path.dirname(music), exist_ok=True)
        make_music.save(track, music)
        enc = subprocess.Popen([FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-i", music, "-map", "0:v", "-map", "1:a",
                                "-c:v", "libx264", "-preset", "veryfast" if preview else "medium",
                                "-crf", "22" if preview else "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                                "-shortest", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    wanted = sorted(stills or [])
    frame_no, start, prev_last = 0, 0.0, None
    for shot in SHOTS:
        length = shot["beats"] * BEAT
        n0, n1 = round(start * fps), round((start + length) * fps)
        readers, last = {}, None
        if only and SHOTS.index(shot) != only - 1:          # --only: skip the other shots
            if "card" in shot and SHOTS.index(shot) + 1 < len(SHOTS):
                SHOTS[SHOTS.index(shot) + 1].setdefault("dissolve", 0.25)
            start += length
            continue
        for n in range(n0, n1):
            t = n / fps - start
            gt = n / fps
            if stills and not (wanted and gt + 0.5 / fps >= wanted[0]):
                if not ("pieces" in shot):                 # cards are cheap; footage must still decode in order
                    continue
            if "card" in shot:
                img = card(dr, shot["card"], t, length)
                src_t = 0
            else:
                acc = 0.0
                for idx, p in enumerate(shot["pieces"]):
                    if t < acc + piece_length(p) or idx == len(shot["pieces"]) - 1:
                        break
                    acc += piece_length(p)
                src_t = p[2] if p[0] == "hold" else min(p[3], p[2] + (t - acc) * p[4])
                if idx not in readers:
                    readers[idx] = Reader(p[1], p[2])
                frame = readers[idx].at(src_t)
                frame = np.clip(frame * gains[p[1]], 0, 255).astype(np.uint8)
                if shot.get("split"):
                    left = Image.fromarray(frame).resize((w // 2, h), resample, box=(520, 0, 1480, 1080))
                    img = dr.bg.copy()
                    img.paste(left, (0, 0))
                    chat(dr, img, shot, src_t, w // 2)
                    ImageDraw.Draw(img).line([(w // 2, 0), (w // 2, h)], fill=LED_ON, width=max(1, round(2 * dr.s)))
                else:
                    z, cx, cy = zoom_at(shot.get("zoom"), t)
                    img = zoomed(frame, z, cx, cy, w, h, resample).convert("RGBA")
                    chips_and_replies(dr, img, shot, src_t)
                    if "info" in shot:
                        info_box(dr, img, shot, src_t)
                if len(p) > 5 and p[0] == "clip":
                    badge(dr, img, p[5])
                if "caption" in shot:
                    caption(dr, img, shot["caption"][0], t - shot["caption"][1])
                for text, c0, c1 in shot.get("captions", []):      # captions that change within a shot
                    if c0 <= t < c1:
                        caption(dr, img, text, t - c0)
            img = img.convert("RGB")
            if shot.get("dissolve") and prev_last is not None and t < shot["dissolve"]:
                img = Image.blend(prev_last, img, ease(t / shot["dissolve"]))
            if stills:
                while wanted and gt + 0.5 / fps >= wanted[0]:
                    name = os.path.join(HERE, "renders", f"system_still_{wanted.pop(0):06.2f}.png")
                    img.save(name); print("saved", name)
            else:
                enc.stdin.write(img.tobytes())
            last = img
            frame_no += 1
        prev_last = last
        nxt_index = SHOTS.index(shot) + 1
        if "card" in shot and nxt_index < len(SHOTS):     # the shot after a card dissolves in from it
            SHOTS[nxt_index].setdefault("dissolve", 0.25)
        start += length
        print(f"{shot['name']:26} {length:5.2f} s", flush=True)
        if stills and not wanted:
            break
    if not stills:
        enc.stdin.close(); enc.wait()
        print(f"saved {out} ({total:.1f} s)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--stills", type=float, nargs="*", help="save frames at these times instead of the video")
    ap.add_argument("--only", type=int, help="render just this shot (1-12), with its part of the music")
    a = ap.parse_args()
    render(a.preview, a.stills, a.only)


if __name__ == "__main__":
    main()
