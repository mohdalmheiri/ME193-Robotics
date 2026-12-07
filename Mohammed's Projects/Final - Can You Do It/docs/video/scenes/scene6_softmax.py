"""Scene 6 (1:50-2:10): from the last layer to probabilities, with the REAL raw scores (logits)
of step 1 for "drive forward two feet" (docs/video/token_data.json, made by make_token_data.py).

    ~/miniforge3/envs/manim/bin/manim -ql --media_dir ~/me193-video-media scene6_softmax.py Softmax

Facts on screen (all checked):
  - Qwen2.5-0.5B ties its output to its input table (tie_word_embeddings: true in its config), so
    the score of a token = the last position's 896 numbers compared with that token's own row.
  - Step 1 scores: drive 21.82, text 20.50, unknown 19.84, report 18.75, stop 18.50; the whole
    vocabulary runs from -12.8 to 21.8.
  - Softmax: chance = e^score / (sum of e^score over all 151,936). drive vs text: a gap of 1.32
    gives e^1.32 = 3.7x, and 61.4% / 16.5% = 3.7x.

Voice-over: "After the last layer, the model takes the numbers at the very end and compares them
with every token's row in that same table from the start: 151,936 scores. Softmax turns scores into
chances that add up to 100%. A score just 1.3 higher means 3.7 times the chance. So 'drive' gets 61%."
"""
import json
import math
import os

from manim import (DOWN, LEFT, RIGHT, UP, Arrow, FadeIn, FadeOut, Indicate, ReplacementTransform,
                   RoundedRectangle, Scene, SurroundingRectangle, Text, VGroup, Write)

from common import FittedScene, ACCENT, HIGHLIGHT, TEXT, background
from scene2_next_token import bar_chart, show
from scene5_mlp import column

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = json.load(open(os.path.join(HERE, "..", "token_data.json")))
MSG = next(m for m in DATA["messages"] if m["message"] == "drive forward two feet")
STEP = MSG["steps"][0]                      # step 1: what the first answer token should be
VOCAB = DATA["vocab_size"]                  # 151,936
MONO = "Menlo"
N = 5                                       # how many tokens are shown


def score_list():
    """The top N real scores, one row each, plus a row for everything else."""
    rows = VGroup()
    for i, t in enumerate(STEP["raw_top"][:N]):
        label = Text(show(t["token"]), font=MONO, font_size=28, color=TEXT)
        value = Text(f"{t['logit']:.1f}", font=MONO, font_size=28, color=HIGHLIGHT if i == 0 else ACCENT)
        label.move_to([0, -i * 0.7, 0]).align_to([-0.2, 0, 0], RIGHT)
        value.move_to([0, -i * 0.7, 0]).align_to([0.2, 0, 0], LEFT)
        rows.add(VGroup(label, value))
    rest = Text(f"⋮  {VOCAB - N:,} more, down to {STEP['logit_min']:.1f}", font_size=22, color=ACCENT)
    rest.next_to(rows, DOWN, buff=0.3)
    return VGroup(rows, rest)


class Softmax(FittedScene):
    def construct(self):
        self.add(background())
        heading = Text("Scores, then softmax", font_size=42, color=TEXT).to_edge(UP, buff=0.3)
        self.play(Write(heading), run_time=0.9)

        # 1. the last position's 896 numbers, compared with every token's row -> one score each
        last = column("896 numbers").scale(0.9).move_to(LEFT * 5.4 + DOWN * 0.2)
        last_label = Text("last position,\nafter 24 layers", font_size=22, color=TEXT,
                          line_spacing=0.8).next_to(last, UP, buff=0.2)
        self.play(FadeIn(last), FadeIn(last_label), run_time=0.7)

        compare = Text(f"compare with all {VOCAB:,}\ntoken rows (the same table\nas the embeddings)",
                       font_size=22, color=ACCENT, line_spacing=0.8).move_to(LEFT * 2.2 + UP * 1.3)
        arrow = Arrow(last.get_right() + RIGHT * 0.1, LEFT * 0.0 + DOWN * 0.2, buff=0.1, color=TEXT,
                      stroke_width=3)
        self.cue("compare")
        self.play(FadeIn(arrow), FadeIn(compare), run_time=0.8)

        scores = score_list().move_to(RIGHT * 2.3 + DOWN * 0.3)
        scores_title = Text(f"{VOCAB:,} scores", font_size=28, color=TEXT).next_to(scores, UP, buff=0.35)
        self.cue("scores")
        self.play(FadeIn(scores_title), FadeIn(scores[0], lag_ratio=0.15), run_time=1.2)
        self.play(FadeIn(scores[1]), run_time=0.5)
        self.wait(1.0)

        # 2. softmax: scores -> chances that add up to 100%
        self.cue("move")
        self.play(FadeOut(VGroup(last, last_label, arrow, compare)), run_time=0.5)
        self.play(VGroup(scores, scores_title).animate.move_to(LEFT * 4.6 + DOWN * 0.3), run_time=0.7)
        rule = Text(f"softmax:  chance = e^score ÷ (sum of e^score over all {VOCAB:,} tokens)", font_size=24,
                    color=TEXT).next_to(heading, DOWN, buff=0.3)
        sm_arrow = Arrow(LEFT * 2.7 + DOWN * 0.3, RIGHT * 1.2 + DOWN * 0.3, buff=0, color=HIGHLIGHT, stroke_width=4)
        formula = Text("softmax", font_size=30, color=HIGHLIGHT).next_to(sm_arrow, UP, buff=0.15)
        self.cue("softmax")
        self.play(Write(formula), FadeIn(sm_arrow), FadeIn(rule), run_time=1.0)

        chances = bar_chart(STEP, width=2.6).move_to(RIGHT * 4.2 + DOWN * 0.3)
        chances_title = Text("chances (add up to 100%)", font_size=28, color=TEXT)
        chances_title.next_to(chances, UP, buff=0.35)
        self.cue("chances")
        self.play(ReplacementTransform(scores[0].copy(), chances), FadeIn(chances_title), run_time=1.3)
        self.wait(0.6)

        # 3. a small score gap is a big chance gap (both from the real numbers)
        top, second = STEP["raw_top"][0], STEP["raw_top"][1]
        gap = top["logit"] - second["logit"]
        boxes = VGroup(SurroundingRectangle(VGroup(scores[0][0], scores[0][1]), color=HIGHLIGHT, buff=0.1),
                       SurroundingRectangle(VGroup(chances[0], chances[1]), color=HIGHLIGHT, buff=0.1))
        note = Text(f"score {gap:.1f} higher  →  {math.exp(gap):.1f}× the chance "
                    f"({top['p']:.1%} vs {second['p']:.1%})", font_size=24, color=HIGHLIGHT)
        note.to_edge(DOWN, buff=0.5)
        self.cue("gap")
        self.play(FadeIn(boxes), FadeIn(note), run_time=0.8)
        self.wait(1.6)

        # 4. the winner becomes the first answer token
        self.cue("answer")
        self.play(FadeOut(VGroup(formula, rule, sm_arrow, boxes, note, scores, scores_title)), run_time=0.5)
        answer_box = RoundedRectangle(corner_radius=0.14, width=3.8, height=0.9).set_stroke(ACCENT, 2)
        answer_box.set_fill("#0A1A2F", 0.85).move_to(LEFT * 3.6 + DOWN * 0.3)
        answer = Text(f"answer: {show(top['token'])}", font=MONO, font_size=30, color=HIGHLIGHT).move_to(answer_box).set_z_index(1)   # above the box fill
        pick = Arrow(chances[0].get_left() + LEFT * 0.1, answer_box.get_right(), buff=0.15, color=HIGHLIGHT,
                     stroke_width=3)
        self.play(FadeIn(answer_box), FadeIn(pick), ReplacementTransform(chances[0][0].copy(), answer), run_time=0.8)
        self.play(Indicate(answer, color=HIGHLIGHT), run_time=0.8)
        self.wait(1.2)
        self.cue("end")
        self.play(*[FadeOut(m) for m in self.mobjects if m is not self.mobjects[0]], run_time=0.6)
