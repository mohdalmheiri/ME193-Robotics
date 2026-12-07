"""Scene 5 (1:30-1:50): the MLP and the 24 layers, with the REAL 4,864 MLP activations of
"feet" in layer 9 (docs/video/mlp_data.json) and the model's exact size.

    ~/miniforge3/envs/manim/bin/manim -ql --media_dir ~/me193-video-media scene5_mlp.py MLP

Voice-over: "After attention, every token goes through a small neural network, an MLP. It
widens the 896 numbers to 4,864 neurons, then squeezes them back to 896. Here are the real
values for 'feet' in that same layer: only about one in seven responds strongly. Attention,
then MLP: that's one layer. My model stacks 24 of them, with 494 million learned numbers in all."
"""
import json
import os

import numpy as np
from manim import (DOWN, LEFT, RIGHT, UP, Arrow, Dot, FadeIn, FadeOut, Rectangle, RoundedRectangle,
                   Scene, Text, VGroup, Write)

from common import FittedScene, ACCENT, HIGHLIGHT, LED_ON, TEXT, background

HERE = os.path.dirname(os.path.abspath(__file__))
M = json.load(open(os.path.join(HERE, "..", "mlp_data.json")))
MONO = "Menlo"
DIM_DOT = "#2B4060"   # an unlit LED, a bit brighter than LED_OFF so the grid shows on the blueprint


def column(label, height=3.2, n=16, color=LED_ON):
    """An abstract column of numbers (a token's vector)."""
    cells = VGroup(*[Rectangle(width=0.45, height=height / n * 0.85, stroke_width=0, fill_color=color,
                               fill_opacity=0.25 + 0.6 * abs(np.sin(i * 1.7)))
                     for i in range(n)]).arrange(DOWN, buff=height / n * 0.15)
    text = Text(label, font_size=22, color=ACCENT).next_to(cells, DOWN, buff=0.15)
    return VGroup(cells, text)


def neuron_grid(values, cols=70, size=4.0):
    """All 4,864 real activations as a dot grid, like a big LED matrix: strong ones (|value| above
    10% of the largest) lit yellow, the rest dim. 70 x 70 = 4,900 slots; the last 36 stay empty."""
    a = np.abs(np.array(values)); strong = a > 0.1 * a.max()
    pitch = size / cols; r = pitch * 0.38
    dim, lit = VGroup(), VGroup()
    for i, s in enumerate(strong):
        row, col = divmod(i, cols)
        d = Dot([-size / 2 + (col + 0.5) * pitch, size / 2 - (row + 0.5) * pitch, 0], radius=r, stroke_width=0)
        if s:
            lit.add(d.set_fill(HIGHLIGHT, 1.0))
        else:
            dim.add(d.set_fill(DIM_DOT, 1.0))
    return VGroup(dim, lit)


class MLP(FittedScene):
    def construct(self):
        self.add(background())
        heading = Text("The MLP, and 24 layers", font_size=42, color=TEXT).to_edge(UP, buff=0.3)
        self.play(Write(heading), run_time=0.9)

        left = column(f"{M['hidden']} numbers").move_to(LEFT * 5.6 + DOWN * 0.3)
        word = Text("feet", font=MONO, font_size=28, color=TEXT).next_to(left, UP, buff=0.2)
        strip = neuron_grid(M["activations"]).move_to(DOWN * 0.45)
        strip_label = Text(f"{M['mlp']:,} neurons ('feet', layer {M['layer'] + 1}, real values)", font_size=22,
                           color=ACCENT).next_to(strip, DOWN, buff=0.2)
        right = column(f"{M['hidden']} numbers").move_to(RIGHT * 5.6 + DOWN * 0.3)
        a1 = Arrow(left[0].get_right(), strip.get_left(), buff=0.15, color=TEXT, stroke_width=3)
        a2 = Arrow(strip.get_right(), right[0].get_left(), buff=0.15, color=TEXT, stroke_width=3)
        self.cue("column")
        self.play(FadeIn(left), FadeIn(word), run_time=0.6)
        self.cue("grid")
        self.play(FadeIn(a1), run_time=0.3)
        self.play(FadeIn(strip[0]), FadeIn(strip_label), run_time=0.8)   # all dim first
        self.cue("lit")
        self.play(FadeIn(strip[1], lag_ratio=0.001), run_time=1.4)        # then the strong ones light up
        strong = Text(f"about 1 in 7 respond strongly ({M['strong']} of {M['mlp']:,})", font_size=24,
                      color=HIGHLIGHT).next_to(strip, UP, buff=0.2)
        self.cue("strong")
        self.play(FadeIn(strong), run_time=0.5)
        self.cue("out")
        self.play(FadeIn(a2), FadeIn(right), run_time=0.6)
        self.wait(1.6)

        # one layer = attention + MLP; 24 of them
        self.cue("layer")
        self.play(FadeOut(VGroup(left, word, strip, strip_label, right, a1, a2, strong)), run_time=0.6)
        def block(text, color):
            box = RoundedRectangle(corner_radius=0.16, width=3.0, height=1.2).set_stroke(color, 4).set_fill(color, 0.15)
            return VGroup(box, Text(text, font_size=34, color=TEXT).move_to(box))
        attn, mlp = block("Attention", LED_ON), block("MLP", HIGHLIGHT)
        layer = VGroup(attn, mlp).arrange(RIGHT, buff=0.7).move_to(UP * 0.5 + LEFT * 3.0)
        plus = Arrow(attn.get_right(), mlp.get_left(), buff=0.05, color=TEXT, stroke_width=3)
        one = Text("= one layer", font_size=34, color=TEXT).next_to(layer, DOWN, buff=0.35)
        self.play(FadeIn(attn), FadeIn(plus), FadeIn(mlp), run_time=0.7)
        self.cue("one_layer")
        self.play(FadeIn(one), run_time=0.4)
        self.wait(0.6)

        stack = VGroup()
        for i in range(M["layers"]):
            r = RoundedRectangle(corner_radius=0.05, width=3.2, height=0.13).set_stroke("#6F8FB5", 1)
            r.set_fill(LED_ON if i % 2 == 0 else HIGHLIGHT, 0.35)
            stack.add(r)
        stack.arrange(UP, buff=0.04).move_to(RIGHT * 3.9 + UP * 0.3)
        count = Text(f"× {M['layers']} layers", font_size=32, color=TEXT).next_to(stack, DOWN, buff=0.3)
        self.cue("stack")
        self.play(FadeIn(stack, lag_ratio=0.08), FadeIn(count), run_time=1.6)
        params = Text(f"{M['parameters']:,} learned numbers", font_size=30, color=HIGHLIGHT)
        params.to_edge(DOWN, buff=0.45)
        self.cue("params")
        self.play(FadeIn(params, shift=UP * 0.2), run_time=0.6)
        self.wait(1.8)
        self.cue("end")
        self.play(*[FadeOut(m) for m in self.mobjects if m is not self.mobjects[0]], run_time=0.6)
