"""Scene 7 (2:10-2:35), the climax: the grammar crosses out impossible tokens. REAL data for step 6
of "drive forward two feet" (docs/video/token_data.json), after the model has written "drive: forward 2".

    ~/miniforge3/envs/manim/bin/manim -ql --media_dir ~/me193-video-media scene7_grammar.py Grammar

Facts on screen (all checked):
  - "two" -> "2" is the model's own choice (99.9% raw), not the grammar.
  - Step 6 raw: <end> 80.3%, " ft" 9.4%, " feet" 3.0%, " fe" 1.0%, "-foot" 0.9%, " inch" 0.4%.
  - The grammar is generated from src/skills.py: after a number only more digits, or a space and
    cm | ft | in | s. Here only 19 of the 151,936 tokens are allowed; <end>, " feet", " fe", "-foot"
    and " inch" are not.
  - The allowed tokens share the chances again: " ft" 93.9%. Next step: <end> (97.9%).
  - Python then turns 2 ft into 61 cm and caps it at MAX_DRIVE_CM = 50 (src/settings.py).
  - In the real pet the keyword rules answer this message first; here we ask the model directly.

Voice-over: "Here's where my pet differs from a chatbot. I asked the model directly. After 'drive:
forward 2', it wants to stop: 80% on 'end'. But a number needs a unit. The grammar, built from the
pet's list of skills, allows only 19 of the 151,936 tokens here. 'End', 'feet', 'inch' are crossed
out. The chances left are shared out again, and 'ft' goes from 9% to 94%. The answer is always a
command the pet can run. Then Python turns two feet into 61 centimetres, and caps it at 50."
"""
import json
import os

from manim import (DOWN, LEFT, RED_C, RIGHT, UP, FadeIn, FadeOut, Indicate, Line, Rectangle, RoundedRectangle,
                   Scene, Text, Transform, VGroup, Write)

from common import FittedScene, ACCENT, HIGHLIGHT, TEXT, background
from scene2_next_token import show

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = json.load(open(os.path.join(HERE, "..", "token_data.json")))
VOCAB = DATA["vocab_size"]
MSG = next(m for m in DATA["messages"] if m["message"] == "drive forward two feet")
STEP = MSG["steps"][5]                      # step 6: after "drive: forward 2"
TWO = MSG["steps"][4]                       # step 5: "2"
END = MSG["steps"][6]                       # step 7: the end
MONO = "Menlo"
N = 6                                       # rows shown
BAR_W = 5.0                                 # width of a 100% bar
ROW = 0.62


def bar_row(i, token, p, allowed):
    label = Text(show(token), font=MONO, font_size=28, color=TEXT)
    bar = Rectangle(width=max(0.04, BAR_W * p), height=0.4, stroke_width=0,
                    fill_color=HIGHLIGHT if token == " ft" else ACCENT, fill_opacity=0.85)
    pct = Text(f"{p:.1%}", font_size=24, color=TEXT)
    y = -i * ROW
    label.move_to([0, y, 0]).align_to([-2.4, 0, 0], RIGHT)
    bar.move_to([0, y, 0]).align_to([-2.2, 0, 0], LEFT)
    pct.next_to(bar, RIGHT, buff=0.12)
    return VGroup(label, bar, pct)


class Grammar(FittedScene):
    def construct(self):
        self.add(background())
        heading = Text("The grammar crosses out impossible tokens", font_size=40, color=TEXT).to_edge(UP, buff=0.3)
        self.play(Write(heading), run_time=1.0)

        message = Text("message: drive forward two feet", font_size=24, color=ACCENT)
        box = RoundedRectangle(corner_radius=0.14, width=7.0, height=0.75).set_stroke(ACCENT, 2)
        box.set_fill("#0A1A2F", 0.85)
        answer = Text(f"answer: {STEP['so_far']}", font=MONO, font_size=28, color=TEXT).set_z_index(1)
        top = VGroup(message, box).arrange(DOWN, buff=0.2).next_to(heading, DOWN, buff=0.35)
        answer.move_to(box)
        two_note = Text(f"('two' → '2' was the model's own choice: {TWO['chosen_raw']:.1%})", font_size=20,
                        color=ACCENT).next_to(box, DOWN, buff=0.15)
        self.cue("answer")
        self.play(FadeIn(message), FadeIn(box), FadeIn(answer), run_time=0.7)
        self.play(FadeIn(two_note), run_time=0.4)
        self.wait(0.8)

        # the model's raw wishes for the next token
        rows = VGroup(*[bar_row(i, t["token"], t["p"], t["allowed"]) for i, t in enumerate(STEP["raw_top"][:N])])
        rows.next_to(two_note, DOWN, buff=0.45).shift(RIGHT * 0.3)
        title = Text("what the model wants next", font_size=24, color=TEXT)
        title.next_to(rows, UP, buff=0.15).align_to(rows, LEFT)
        self.cue("wants")
        self.play(FadeOut(two_note), FadeIn(title), FadeIn(rows, lag_ratio=0.15), run_time=1.2)
        self.play(Indicate(rows[0], color=HIGHLIGHT, scale_factor=1.05), run_time=0.9)
        self.wait(0.6)

        # the grammar: a number needs a unit
        rule = Text(f"grammar: after a number, more digits or a space + cm | ft | in | s\n"
                    f"only {STEP['n_allowed']} of {VOCAB:,} tokens allowed here",
                    font_size=22, color=HIGHLIGHT, line_spacing=0.8).to_edge(DOWN, buff=0.35)
        self.cue("rule")
        self.play(FadeIn(rule), run_time=0.6)
        crosses = VGroup()
        for row, t in zip(rows, STEP["raw_top"][:N]):
            if not t["allowed"]:
                strike = Line(row.get_left() + LEFT * 0.1, row.get_right() + RIGHT * 0.1, color=RED_C, stroke_width=5)
                crosses.add(strike)
        self.cue("cross")
        self.play(*[FadeIn(c) for c in crosses], lag_ratio=0.25, run_time=1.4)
        self.wait(0.8)

        # the allowed tokens share the chances again
        ft_i = next(i for i, t in enumerate(STEP["raw_top"][:N]) if t["token"] == " ft")
        ft_new = next(t["p"] for t in STEP["allowed_top"] if t["token"] == " ft")
        dim = [VGroup(rows[i], c) for i, c in zip([i for i, t in enumerate(STEP["raw_top"][:N]) if not t["allowed"]],
                                                     crosses)]
        new_ft = bar_row(ft_i, " ft", ft_new, True).move_to(rows[ft_i], aligned_edge=LEFT)
        self.cue("winner")
        self.play(*[d.animate.set_opacity(0.25) for d in dim], Transform(rows[ft_i], new_ft), run_time=1.3)
        shared = Text(f"shared out again: ft {STEP['chosen_raw']:.1%} → {ft_new:.1%}", font_size=24,
                      color=HIGHLIGHT).to_edge(DOWN, buff=0.5)
        self.play(FadeOut(rule), FadeIn(shared), run_time=0.5)
        self.wait(1.0)

        # the answer: always a command the pet can run
        done = Text(f"answer: {STEP['so_far']}{STEP['chosen']}", font=MONO, font_size=28, color=HIGHLIGHT)
        done.move_to(box).set_z_index(1)
        self.cue("done")
        self.play(Transform(answer, done), run_time=0.7)
        end_note = Text(f"then ⟨end⟩ ({END['chosen_raw']:.1%})", font_size=20, color=ACCENT).next_to(box, RIGHT, buff=0.2)
        self.play(FadeIn(end_note), run_time=0.4)
        self.wait(0.6)
        python = Text("Python: 2 ft = 61 cm  →  capped at 50 cm (MAX_DRIVE_CM)", font_size=24, color=TEXT)
        python.to_edge(DOWN, buff=0.5)
        self.cue("python")
        self.play(FadeOut(shared), FadeIn(python), run_time=0.6)
        self.wait(1.8)
        self.cue("end")
        self.play(*[FadeOut(m) for m in self.mobjects if m is not self.mobjects[0]], run_time=0.6)
