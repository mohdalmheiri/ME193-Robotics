"""Scene 8 (2:35-3:00): the confidence meter. REAL numbers:
  - thresholds from src/settings.py: CONFIDENCE_METHOD "product", LOW 0.2, HIGH 0.5
    (src/llm.py confidence(): the product of the RAW chances of the chosen tokens, before the grammar)
  - on the UNO Q (docs/lab_log.md, docs/demo_day.md): "type HELLO" -> text: HELLO 0.80 (acted);
    "yo put a smiley up" -> face: happy 0.37 (asked); "show everyone you're worn out" -> text: BRB 0.13 (refused)
  - our example on the laptop (docs/video/token_data.json): the product of its 7 raw chances = 0.048

    ~/miniforge3/envs/manim/bin/manim -ql --media_dir ~/me193-video-media scene8_confidence.py Confidence

Voice-over: "The pet also checks how sure the model was. It multiplies the chances of every token
the model chose, before the grammar stepped in. Above 0.5, it acts: 'type HELLO' scored 0.80.
Between 0.2 and 0.5, it asks first: 'yo put a smiley up', 0.37, 'Want me to?'. Below 0.2, it
refuses. And our example? That 9% for 'ft' pulls it down to 0.05. The grammar made the command
valid, but the model wasn't sure, so the pet wouldn't act on it alone. In the real pet, the
keyword rules catch this message first."
"""
import json
import math
import os
import sys

from manim import (DOWN, GREEN_C, LEFT, RED_C, RIGHT, UP, FadeIn, FadeOut, Indicate, Line, Rectangle, Scene,
                   Text, Triangle, VGroup, Write)

from common import FittedScene, ACCENT, HIGHLIGHT, PROJECT, TEXT, background

sys.path.insert(0, os.path.join(PROJECT, "src"))
import settings                                         # noqa: E402  (the pet's real thresholds)

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = json.load(open(os.path.join(HERE, "..", "token_data.json")))
MSG = next(m for m in DATA["messages"] if m["message"] == "drive forward two feet")
LOW, HIGH = settings.LOW_THRESHOLD, settings.HIGH_THRESHOLD
AMBER = "#FFB000"
X0, X1, Y = -5.5, 5.5, 0.9                              # the meter: 0 at X0, 1 at X1
BOARD = [  # (message, answer, confidence, what the pet did), measured on the UNO Q
    ('"type HELLO"', "text: HELLO", 0.80, "acts"),
    ('"yo put a smiley up"', "face: happy", 0.37, 'asks "Want me to?"'),
    ('"show everyone\nyou\'re worn out"', "text: BRB", 0.13, "refuses"),
]


def x_of(c):
    return X0 + (X1 - X0) * c


def marker(c, color=TEXT):
    """A small triangle under the meter, pointing up at confidence c."""
    return Triangle(fill_color=color, fill_opacity=1, stroke_width=0).scale(0.13).move_to([x_of(c), Y - 0.8, 0])


class Confidence(FittedScene):
    def construct(self):
        self.add(background())
        heading = Text("How sure was it?", font_size=42, color=TEXT).to_edge(UP, buff=0.3)
        self.play(Write(heading), run_time=0.8)
        how = Text("confidence = the chances of every chosen token, multiplied (raw, before the grammar)",
                   font_size=22, color=ACCENT).next_to(heading, DOWN, buff=0.25)
        self.cue("how")
        self.play(FadeIn(how), run_time=0.6)

        # the meter: refuse | ask | act
        zones = VGroup()
        for a, b, color, label in [(0, LOW, RED_C, "refuse"), (LOW, HIGH, AMBER, "ask first"), (HIGH, 1, GREEN_C, "act")]:
            r = Rectangle(width=x_of(b) - x_of(a), height=0.5, stroke_width=0, fill_color=color, fill_opacity=0.4)
            r.move_to([(x_of(a) + x_of(b)) / 2, Y, 0])
            t = Text(label, font_size=24, color=color).next_to(r, UP, buff=0.12)
            zones.add(VGroup(r, t))
        ticks = VGroup(*[Text(f"{v:g}", font_size=20, color=TEXT).move_to([x_of(v), Y - 0.45, 0])
                         for v in (0, LOW, HIGH, 1)])
        self.cue("meter")
        self.play(FadeIn(zones, lag_ratio=0.3), FadeIn(ticks), run_time=1.2)

        # three real messages on the board
        board = VGroup()
        for msg, answer, c, did in BOARD:
            color = GREEN_C if c >= HIGH else AMBER if c >= LOW else RED_C
            m = marker(c, color)
            label = Text(f"{msg}\n{answer}  {c:.2f}\n→ {did}", font_size=19, color=TEXT, line_spacing=0.75)
            label.next_to(m, DOWN, buff=0.15)
            board.add(VGroup(m, label))
        for item, name in zip(board, ["hello", "smiley", "worn"]):
            self.cue(name)
            self.play(FadeIn(item, shift=UP * 0.15), run_time=0.6)
            self.wait(0.9)
        note = Text("(measured on the UNO Q)", font_size=18, color=ACCENT).to_edge(DOWN, buff=0.3).to_edge(RIGHT)
        self.play(FadeIn(note), run_time=0.3)
        self.wait(0.8)

        # our example: valid, but not sure
        self.cue("example")
        self.play(*[FadeOut(item[1]) for item in board], FadeOut(note), run_time=0.5)
        steps = MSG["steps"]
        parts = " × ".join(f"{s['chosen_raw'] * 100:.1f}%" for s in steps)     # each chosen token's raw chance
        conf = MSG["confidence_product_raw"]
        assert abs(conf - math.prod(s["chosen_raw"] for s in steps)) < 1e-12
        title = Text("drive forward two feet  →  drive: forward 2 ft", font_size=24, color=TEXT)
        product = Text(f"{parts} = {conf:.3f}", font_size=22, color=TEXT)
        group = VGroup(title, product).arrange(DOWN, buff=0.2).move_to(DOWN * 1.2)
        self.play(FadeIn(group), run_time=0.7)
        ft = next(s for s in steps if s["chosen"] == " ft")
        weak = Text(f"'ft' was only {ft['chosen_raw']:.1%} before the grammar", font_size=22, color=HIGHLIGHT)
        weak.next_to(group, DOWN, buff=0.2)
        self.cue("ft")
        self.play(FadeIn(weak), run_time=0.5)
        m = marker(conf, HIGHLIGHT)
        self.play(FadeIn(m, shift=UP * 0.15), Indicate(zones[0], color=RED_C), run_time=0.9)
        self.wait(0.6)

        lesson = Text("the grammar makes it valid; the confidence remembers the doubt", font_size=26,
                      color=HIGHLIGHT)
        aside = Text("(in the real pet, the keyword rules answer this message first; laptop numbers)",
                     font_size=18, color=ACCENT)
        VGroup(lesson, aside).arrange(DOWN, buff=0.15).to_edge(DOWN, buff=0.3)
        self.cue("lesson")
        self.play(FadeOut(weak), FadeIn(lesson), run_time=0.7)
        self.cue("aside")
        self.play(FadeIn(aside), run_time=0.5)
        self.wait(2.2)
        self.cue("end")
        self.play(*[FadeOut(x) for x in self.mobjects if x is not self.mobjects[0]], run_time=0.6)
