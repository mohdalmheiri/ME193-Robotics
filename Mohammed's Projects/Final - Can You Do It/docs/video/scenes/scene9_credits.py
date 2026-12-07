"""Scene 9 (end card, ~7 s): credits, including 3Blue1Brown (lesson structure + Manim).

    ~/miniforge3/envs/manim/bin/manim -ql --media_dir ~/me193-video-media scene9_credits.py Credits

No voice-over (or a short "Thanks for watching").
"""
from manim import DOWN, RIGHT, UP, FadeIn, FadeOut, Scene, Text, VGroup, Write

from common import FittedScene, ACCENT, HIGHLIGHT, TEXT, background, led_matrix, show_key

LINES = [
    ("Lesson structure", "3Blue1Brown, Deep Learning series, chapters 5–7\n(transformers, attention, MLPs)"),
    ("Animation", "Manim Community, the community edition of\n3Blue1Brown's animation library Manim"),
    ("Model", "Qwen2.5-0.5B-Instruct (Qwen team, Alibaba Cloud)"),
    ("Data", "every number shown comes from the real model\nrunning the pet's own prompt"),
    ("Music", "original, generated in code by Claude"),
]


class Credits(FittedScene):
    def construct(self):
        self.add(background())
        heading = Text("Credits", font_size=42, color=TEXT).to_edge(UP, buff=0.35)
        self.play(Write(heading), run_time=0.7)
        rows = VGroup()
        for what, who in LINES:
            k = Text(what, font_size=24, color=HIGHLIGHT)
            v = VGroup(*[Text(line, font_size=22, color=TEXT) for line in who.split("\n")]).arrange(DOWN, buff=0.08)
            rows.add(VGroup(k, v).arrange(DOWN, buff=0.08))
        # two columns: the sources on the left (lesson, animation, model), data and music on the right
        columns = VGroup(VGroup(*rows[:3]).arrange(DOWN, buff=0.3), VGroup(*rows[3:]).arrange(DOWN, buff=0.3))
        columns.arrange(RIGHT, buff=0.9, aligned_edge=UP).next_to(heading, DOWN, buff=0.4)
        self.play(FadeIn(rows, lag_ratio=0.25), run_time=1.6)

        pet = led_matrix().scale(0.35).to_edge(DOWN, buff=0.35).shift(DOWN * 0.0)
        caption = VGroup(Text("Made by Mohammed", font_size=26, color=TEXT),
                         Text("ME193-3 Final: a desk pet on an Arduino UNO Q", font_size=20, color=ACCENT))
        caption.arrange(DOWN, buff=0.08).next_to(pet, UP, buff=0.12)
        self.play(FadeIn(pet), FadeIn(caption), run_time=0.5)
        show_key(self, pet, "happy", run_time=0.3)
        self.wait(5.0)                                  # long enough for the music to come up after the voice
        self.cue("end")
        self.play(*[FadeOut(m) for m in self.mobjects if m is not self.mobjects[0]], run_time=0.8)
