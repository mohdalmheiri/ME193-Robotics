"""Scene 1 (0:00-0:15): the pet, the message, the thinking ring, the answer.

    ~/miniforge3/envs/manim/bin/manim -ql docs/video/scenes/scene1_intro.py Intro   (preview)
    ~/miniforge3/envs/manim/bin/manim -qh docs/video/scenes/scene1_intro.py Intro   (1080p)

Voice-over: "This is my desk pet. I type plain English, like 'drive forward two feet',
and a small language model running on the robot itself turns it into a command it can
do. Here's what happens inside that model in those few seconds."
"""
from manim import (DOWN, LEFT, RIGHT, UP, AddTextLetterByLetter, Arrow, FadeIn, FadeOut,
                   RoundedRectangle, Scene, Text, VGroup, Write)

from common import ACCENT, HIGHLIGHT, LED_ON, TEXT, background, led_matrix, show_key

MESSAGE = "drive forward two feet"
ANSWER = "drive: forward 2 ft"          # the model's real answer (docs/video/token_data.json)
MODEL_SECONDS = 3.9                     # "type HELLO"-like model time on the board, 2026-12-06


class Intro(Scene):
    def construct(self):
        self.add(background())
        self.wait(0.5)                     # room for the cut from Mohammed's robot footage
        title = Text("How my desk pet understands you", font_size=40, color=TEXT)
        self.play(Write(title), run_time=1.5)
        self.play(title.animate.scale(0.6).to_edge(UP, buff=0.3), run_time=0.8)

        matrix = led_matrix().shift(DOWN * 0.85)
        self.play(FadeIn(matrix), run_time=0.6)
        show_key(self, matrix, "happy", run_time=0.4)

        bubble_text = Text(MESSAGE, font_size=44, color=TEXT)
        bubble = RoundedRectangle(corner_radius=0.25, width=bubble_text.width + 0.8, height=1.1)
        bubble.set_stroke(ACCENT, 3).move_to(UP * 2.35)
        bubble_text.move_to(bubble)
        self.play(FadeIn(bubble), run_time=0.3)
        self.play(AddTextLetterByLetter(bubble_text), run_time=1.6)

        caption = Text(f"the language model is thinking (≈ {MODEL_SECONDS:.0f} s on the robot)",
                       font_size=24, color=ACCENT).next_to(matrix, DOWN, buff=0.25)
        self.play(FadeIn(caption), run_time=0.3)
        steps = int(MODEL_SECONDS / 0.12)
        for k in range(steps):                                   # the pet's real thinking ring
            show_key(self, matrix, f"thinking_{k % 8}", run_time=0.12)

        answer = Text(ANSWER, font_size=34, color=HIGHLIGHT, font="Menlo").move_to(caption)
        self.play(FadeOut(caption), FadeIn(answer, shift=UP * 0.2), run_time=0.4)
        show_key(self, matrix, "happy", run_time=0.15)
        for key in ["bounce:happy", "happy", "bounce:happy", "happy"]:   # the pet's real hop
            show_key(self, matrix, key, run_time=0.15)
        arrow = Arrow(LEFT * 0.7, RIGHT * 0.7, color=LED_ON, buff=0).next_to(matrix, RIGHT, buff=0.4)
        drive = Text("2 ft", font_size=30, color=LED_ON).next_to(arrow, UP, buff=0.1)
        self.play(FadeIn(VGroup(arrow, drive), shift=RIGHT * 0.3), run_time=0.6)
        self.wait(1.2)
        self.play(*[FadeOut(m) for m in [bubble, bubble_text, answer, arrow, drive, matrix, title]], run_time=0.8)
