"""Title card (~3.5 s, no voice): comes right after Mohammed's robot clip, before scene 1.

    ~/miniforge3/envs/manim/bin/manim -ql --media_dir ~/me193-video-media scene0_title.py Title
"""
from manim import DOWN, FadeIn, FadeOut, Line, Scene, Text, VGroup, Write

from common import ACCENT, HIGHLIGHT, TEXT, background


class Title(Scene):
    def construct(self):
        self.add(background())
        self.wait(0.3)                                  # background only: room for the cut from the robot clip
        title = Text("How My Desk Pet Understands You", font_size=50, color=TEXT)
        rule = Line([-3.2, 0, 0], [3.2, 0, 0], color=ACCENT, stroke_width=2)
        subtitle = Text("A small language model on an Arduino UNO Q", font_size=28, color=ACCENT)
        byline = Text("Mohammed · ME193", font_size=24, color=HIGHLIGHT)
        card = VGroup(title, rule, subtitle, byline).arrange(DOWN, buff=0.3)
        self.play(Write(title), run_time=1.0)
        self.play(FadeIn(rule), FadeIn(subtitle, shift=DOWN * 0.1), FadeIn(byline, shift=DOWN * 0.1), run_time=0.5)
        self.wait(1.3)
        self.play(FadeOut(card), run_time=0.4)
