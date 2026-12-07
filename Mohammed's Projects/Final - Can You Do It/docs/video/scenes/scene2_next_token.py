"""Scene 2 (0:15-0:35): next-token prediction, with the REAL probabilities for
"drive forward two feet" (docs/video/token_data.json, steps 1-5; step 6 is scene 7).

    ~/miniforge3/envs/manim/bin/manim -ql --media_dir ~/me193-video-media scene2_next_token.py NextToken

Voice-over: "A language model does one thing. It reads all the text so far (here, the
pet's rules, nine examples and my message: 381 tokens) and gives a probability to every
possible next token. 'Drive' gets 61%. It picks the most likely one, adds it to the
answer, and does it again: a colon, 'forward', a space, '2'. One token at a time."
"""
import json
import os

from manim import (DOWN, LEFT, RIGHT, UP, Arrow, FadeIn, FadeOut, GrowFromEdge, Indicate, Rectangle,
                   RoundedRectangle, Scene, Text, Transform, VGroup, Write)

from common import FittedScene, ACCENT, HIGHLIGHT, LED_ON, TEXT, background

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = json.load(open(os.path.join(HERE, "..", "token_data.json")))
MSG = next(m for m in DATA["messages"] if m["message"] == "drive forward two feet")
PROMPT_TOKENS = 381          # the pet's full prompt for this message (docs/video/find_attention.py)
MONO = "Menlo"


def show(token):
    """How a token is drawn: a space as ␣, the end as ⟨end⟩."""
    if token == "":
        return "⟨end⟩"
    return token.replace(" ", "␣")


def bar_chart(step, width=1.95, n=5):
    """The top n tokens of a step as horizontal bars (real raw probabilities)."""
    rows = VGroup()
    for i, t in enumerate(step["raw_top"][:n]):
        label = Text(show(t["token"]), font=MONO, font_size=28, color=TEXT)
        bar = Rectangle(width=max(0.05, width * t["p"]), height=0.42, stroke_width=0,
                        fill_color=HIGHLIGHT if i == 0 else ACCENT, fill_opacity=0.9 if i == 0 else 0.55)
        pct = Text(f"{t['p']:.1%}", font_size=25, color=TEXT)
        label.move_to([0, -i * 0.7, 0]).align_to([-0.2, 0, 0], RIGHT)
        bar.move_to([0, -i * 0.7, 0]).align_to([0, 0, 0], LEFT)
        pct.next_to(bar, RIGHT, buff=0.12)
        rows.add(VGroup(label, bar, pct))
    return rows


class NextToken(FittedScene):
    def construct(self):
        self.add(background())
        heading = Text("Predicting the next token", font_size=42, color=TEXT).to_edge(UP, buff=0.3)
        self.play(Write(heading), run_time=1.0)

        # what the model reads
        rules = Text("You turn messages to a desk pet\ninto pet commands.\ntext · face · clear · drive · turn …",
                     font_size=22, color=TEXT, line_spacing=0.8)
        examples = Text("+ 9 examples", font_size=24, color=TEXT)
        message = Text("drive forward two feet", font_size=26, color=ACCENT)
        blocks = VGroup()
        for content, color in [(rules, "#3A6EA5"), (examples, "#3A6EA5"), (message, ACCENT)]:
            box = RoundedRectangle(corner_radius=0.14, width=4.6, height=content.height + 0.4)
            box.set_stroke(color, 2).set_fill("#0A1A2F", 0.85)
            content.move_to(box)
            blocks.add(VGroup(box, content))
        blocks.arrange(DOWN, buff=0.18).to_edge(LEFT, buff=0.3).shift(UP * 0.35)
        count = Text(f"what the model reads: {PROMPT_TOKENS} tokens", font_size=24, color=ACCENT)
        count.next_to(blocks, DOWN, buff=0.22)
        every = Text("(read in full for every message)", font_size=20, color=ACCENT).next_to(count, DOWN, buff=0.08)
        self.cue("prompt")
        self.play(FadeIn(blocks, shift=RIGHT * 0.2), run_time=1.0)
        self.cue("count")
        self.play(FadeIn(count), run_time=0.4)
        self.play(Indicate(count, color=HIGHLIGHT, scale_factor=1.15), FadeIn(every), run_time=1.0)

        model = RoundedRectangle(corner_radius=0.18, width=2.6, height=1.4).set_stroke(LED_ON, 3)
        model_label = Text("Qwen2.5-0.5B\n(on the robot)", font_size=23, color=TEXT, line_spacing=0.8)
        model_group = VGroup(model, model_label.move_to(model)).next_to(blocks, RIGHT, buff=0.45)
        arrow_in = Arrow(blocks.get_right(), model_group.get_left(), buff=0.1, color=TEXT, stroke_width=3)
        self.cue("model")
        self.play(FadeIn(arrow_in), FadeIn(model_group), run_time=0.6)

        steps = MSG["steps"]
        chart = bar_chart(steps[0]).next_to(model_group, RIGHT, buff=0.85)
        chart.shift(UP * (model_group.get_center()[1] - chart[0].get_center()[1]))   # top bar level with the box
        arrow_out = Arrow(model_group.get_right(), [chart.get_left()[0] - 0.1, model_group.get_center()[1], 0],
                          buff=0.1, color=TEXT, stroke_width=3)
        chart_title = Text("next token", font_size=26, color=ACCENT).next_to(chart, UP, buff=0.25)
        self.cue("chart")
        self.play(FadeIn(arrow_out), FadeIn(chart_title), run_time=0.4)
        self.play(*[GrowFromEdge(row[1], LEFT) for row in chart], *[FadeIn(row[0]) for row in chart],
                  *[FadeIn(row[2]) for row in chart], run_time=1.2)
        self.wait(0.8)

        answer_label = Text("answer:", font_size=30, color=TEXT).to_edge(DOWN, buff=0.75).shift(LEFT * 1.8)
        answer = Text(".", font=MONO, font_size=36, color=HIGHLIGHT).next_to(answer_label, RIGHT, buff=0.3)
        answer.set_opacity(0)
        self.play(FadeIn(answer_label), run_time=0.3)
        so_far = ""
        quick = self.cue_time("step2") is not None               # with the voice: steps 3-5 go quicker
        for i, step in enumerate(steps[:5]):                     # steps 1-5 (step 6 is scene 7)
            self.cue(f"step{i + 1}")
            fast = quick and i >= 2
            if i > 0:
                new_chart = bar_chart(step).move_to(chart, aligned_edge=LEFT)
                self.play(Transform(chart, new_chart), run_time=0.3 if fast else 0.5)
            if i == 1:                                           # the first time ␣ appears
                space_note = Text("(␣ = a space)", font=MONO, font_size=22, color=ACCENT)
                space_note.next_to(chart_title, UP, buff=0.1)
                self.play(FadeIn(space_note), run_time=0.4)
            chosen = chart[0][0].copy()
            so_far += step["chosen"]
            new_answer = Text(so_far, font=MONO, font_size=36, color=HIGHLIGHT)
            new_answer.next_to(answer_label, RIGHT, buff=0.3)
            self.play(chosen.animate.move_to(new_answer.get_right() + LEFT * 0.2).set_opacity(0),
                      Transform(answer, new_answer), run_time=0.7 if i == 0 else 0.35 if fast else 0.5)
            self.remove(chosen)
            self.wait(0.6 if i == 0 else 0.1 if fast else 0.25)
        note = Text("one token at a time", font_size=26, color=ACCENT).next_to(answer, DOWN, buff=0.2)
        self.play(FadeIn(note), run_time=0.4)
        self.wait(1.2)
        self.cue("end")
        self.play(*[FadeOut(m) for m in self.mobjects if m is not self.mobjects[0]], run_time=0.6)
