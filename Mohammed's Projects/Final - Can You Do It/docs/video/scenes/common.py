"""Shared pieces for the video scenes (Manim Community).

The LED matrix uses the pet's REAL frames (src/faces.py), so what's on screen is what
the robot shows. Colours follow the 3Blue1Brown look (dark background, soft blues and
yellows); the lit LEDs use the pet's orange, like the phone controller page.
"""
import os
import sys

import os as _os

from manim import (BLUE_C, DOWN, GREY_E, UP, Circle, Line, Rectangle, Square, VGroup, WHITE,
                   YELLOW_C, config)

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(PROJECT, "src"))
from faces import frame_for                      # noqa: E402  (the pet's own frames)

LED_ON = "#3DA5FF"          # blue, like the UNO Q's own matrix
LED_OFF = "#1C2636"
ACCENT = BLUE_C
HIGHLIGHT = YELLOW_C
TEXT = WHITE


def led_matrix(dot=0.165, gap=0.45):
    """The 13 x 8 matrix as dots, row by row (index = row * 13 + col)."""
    dots = VGroup(*[Circle(radius=dot, stroke_width=0, fill_color=LED_OFF, fill_opacity=1)
                    for _ in range(13 * 8)])
    for i, d in enumerate(dots):
        d.move_to([(i % 13 - 6) * gap, (3.5 - i // 13) * gap, 0])
    frame = Square(side_length=1).stretch_to_fit_width(13 * gap + 0.25).stretch_to_fit_height(8 * gap + 0.25)
    frame.set_stroke("#6F8FB5", 3).move_to(dots)                # a visible outline on the blueprint
    return VGroup(frame, dots)


def show_key(scene, matrix, key, run_time=0.12):
    """Light the matrix like the pet does for a frame key ("thinking_3", "bounce:happy", ...)."""
    bits = frame_for(key)
    dots = matrix[1]
    anims = [d.animate.set_fill(LED_ON if b == "1" else LED_OFF) for d, b in zip(dots, bits)
             if (d.get_fill_color().to_hex().upper() == LED_ON.upper()) != (b == "1")]
    if anims:
        scene.play(*anims, run_time=run_time)
    else:
        scene.wait(run_time)


def background(style=None):
    """The video's background (one style for every scene). style: "navy" (gradient + faint
    dot grid like the LED matrix), "shell" (dark grey + soft blue glow behind the matrix),
    "blueprint" (very dark blue + fine grid lines). Default from the BG environment variable."""
    style = style or _os.environ.get("BG", "blueprint")      # Mohammed's pick for every scene
    w, h = config.frame_width, config.frame_height
    layers = VGroup()
    if style == "navy":
        base = Rectangle(width=w, height=h, stroke_width=0)
        base.set_fill(color=["#0B1630", "#16264A"], opacity=1).set_sheen_direction(UP)
        layers.add(base)
        grid = VGroup(*[Circle(radius=0.025, stroke_width=0, fill_color="#5C7DB8", fill_opacity=0.10)
                        .move_to([x * 0.4, y * 0.4, 0])
                        for x in range(-int(w / 0.8) - 1, int(w / 0.8) + 2)
                        for y in range(-int(h / 0.8) - 1, int(h / 0.8) + 2)])
        layers.add(grid)
    elif style == "shell":
        layers.add(Rectangle(width=w, height=h, stroke_width=0, fill_color="#26282C", fill_opacity=1))
        for r, op in [(3.4, 0.05), (2.8, 0.06), (2.2, 0.07), (1.7, 0.08)]:     # a soft glow
            layers.add(Circle(radius=r, stroke_width=0, fill_color="#2E6FB8", fill_opacity=op).shift(DOWN * 0.6))
    elif style == "blueprint":
        layers.add(Rectangle(width=w, height=h, stroke_width=0, fill_color="#0A1A2F", fill_opacity=1))
        step = 0.5
        for i in range(-int(w / step / 2) - 1, int(w / step / 2) + 2):
            layers.add(Line([i * step, -h / 2, 0], [i * step, h / 2, 0], stroke_width=1,
                            stroke_color="#3A6EA5", stroke_opacity=0.18 if i % 4 else 0.32))
        for j in range(-int(h / step / 2) - 1, int(h / step / 2) + 2):
            layers.add(Line([-w / 2, j * step, 0], [w / 2, j * step, 0], stroke_width=1,
                            stroke_color="#3A6EA5", stroke_opacity=0.18 if j % 4 else 0.32))
    return layers
