"""Scene 4 (1:00-1:30): attention, one REAL head (layer 8, head 7 counting from 0 = the 8th
head in layer 9) over "drive forward two feet" (docs/video/attention_grid.json).

    ~/miniforge3/envs/manim/bin/manim -ql --media_dir ~/me193-video-media scene4_attention.py Attention

Voice-over: "Attention lets each token pull in information from the others. Here's one real
head from my model, the 8th head in layer 9: it makes every word look at the word right
before it. 'Feet' gives 94% of its attention to 'two'. That's just one of its 14 heads, in
one of its 24 layers. Others do other jobs, and together they let the model work out what
the words mean in context."
"""
import json
import os

from manim import (DOWN, LEFT, RIGHT, UP, CurvedArrow, FadeIn, FadeOut, Indicate, Rectangle,
                   Scene, Square, SurroundingRectangle, Text, VGroup, Write)

from common import FittedScene, ACCENT, HIGHLIGHT, LED_ON, TEXT, background

HERE = os.path.dirname(os.path.abspath(__file__))
G = json.load(open(os.path.join(HERE, "..", "attention_grid.json")))
MONO = "Menlo"
CELL = 1.15
PANEL_X = 1.55                      # the right-hand text panel starts here


def grid():
    """Rows = the word paying attention; columns = where it goes (incl. before the message)."""
    cols = ["before"] + [w.strip() for w in G["words"]]
    cells, texts = VGroup(), VGroup()
    for r, row in enumerate(G["rows"]):
        values = [row["before_message"]] + row["to_words"]
        for c, v in enumerate(values):
            future = c - 1 > r                                  # a later word: can't be seen
            sq = Square(side_length=CELL * 0.94, stroke_width=1, stroke_color="#3A6EA5")
            sq.set_fill(LED_ON, opacity=0.08 + 0.85 * v if not future else 0.0)
            sq.move_to([c * CELL, -r * CELL, 0])
            label = Text("–" if future else f"{v:.0%}" if v >= 0.005 else "0%", font_size=26,
                         color=TEXT if v < 0.5 else "#0A1A2F").move_to(sq)
            cells.add(sq)
            texts.add(label)
    col_labels = VGroup(*[(Text(c, font=MONO, font_size=19, color=ACCENT) if c != "before" else
                           Text("before\nthe message", font_size=16, color=ACCENT, line_spacing=0.7))
                          .move_to([i * CELL, CELL * 0.85, 0]) for i, c in enumerate(cols)])
    row_labels = VGroup(*[Text(w.strip(), font=MONO, font_size=24, color=TEXT).move_to([-CELL * 1.2, -r * CELL, 0])
                          for r, w in enumerate(G["words"])])
    return VGroup(cells, texts, col_labels, row_labels)


class Attention(FittedScene):
    def construct(self):
        self.add(background())
        heading = Text("Attention", font_size=42, color=TEXT).to_edge(UP, buff=0.3)
        self.play(Write(heading), run_time=0.8)

        g = grid().scale(1.0).move_to(LEFT * 3.15 + DOWN * 0.5)
        cells, texts, col_labels, row_labels = g
        from_label = Text("from", font_size=20, color=TEXT).next_to(row_labels, UP, buff=0.35)
        to_label = Text("looks at →", font_size=20, color=ACCENT).next_to(col_labels, UP, buff=0.12)
        self.play(FadeIn(row_labels), FadeIn(col_labels), FadeIn(from_label), FadeIn(to_label), run_time=0.7)
        self.cue("cells")
        self.play(FadeIn(cells, lag_ratio=0.03), FadeIn(texts, lag_ratio=0.03), run_time=1.6)

        head = Text(f"one real head:\nlayer {G['layer'] + 1}, head {G['head'] + 1}", font_size=28, color=HIGHLIGHT,
                    line_spacing=0.8).move_to([PANEL_X, 1.6, 0], aligned_edge=LEFT)
        what = Text("each word looks at\nthe word just before it", font_size=26, color=TEXT, line_spacing=0.8)
        what.next_to(head, DOWN, buff=0.35).align_to(head, LEFT)
        self.cue("head")
        self.play(FadeIn(head), run_time=0.5)
        self.cue("what")
        self.play(FadeIn(what), run_time=0.5)
        self.wait(0.8)

        # the "feet" row, and its 94% to "two"
        r = 3
        row_box = SurroundingRectangle(VGroup(row_labels[r], *cells[r * 5:(r + 1) * 5]), color=HIGHLIGHT,
                                       buff=0.06, stroke_width=3)
        target = cells[r * 5 + 3]
        self.cue("row")
        self.play(FadeIn(row_box), Indicate(texts[r * 5 + 3], color=HIGHLIGHT, scale_factor=1.3), run_time=0.9)
        words = VGroup(*[Text(w.strip(), font=MONO, font_size=26, color=TEXT) for w in G["words"]]).arrange(RIGHT, buff=0.3)
        words.next_to(what, DOWN, buff=0.7).align_to(head, LEFT)
        arrow = CurvedArrow(words[3].get_top() + UP * 0.05, words[2].get_top() + UP * 0.05, angle=1.2,
                            color=HIGHLIGHT, stroke_width=4)
        pct = Text(f"{G['rows'][3]['to_words'][2]:.0%}", font_size=26, color=HIGHLIGHT).next_to(arrow, UP, buff=0.05)
        self.cue("arrow")
        self.play(FadeIn(words), run_time=0.4)
        self.play(FadeIn(arrow), FadeIn(pct), run_time=0.7)
        self.wait(1.5)

        # one of 336 heads
        self.cue("tiles")
        self.play(FadeOut(VGroup(g, from_label, to_label, row_box, words, arrow, pct, what)), run_time=0.6)
        tiles = VGroup()
        for L in range(G["layers"]):
            for H in range(G["heads_per_layer"]):
                t = Rectangle(width=0.36, height=0.18, stroke_width=0.6, stroke_color="#3A6EA5")
                lit = (L, H) == (G["layer"], G["head"])
                t.set_fill(HIGHLIGHT if lit else LED_ON, opacity=1.0 if lit else 0.12)
                t.move_to([H * 0.4, -L * 0.21, 0])
                tiles.add(t)
        tiles.move_to(LEFT * 2.6 + DOWN * 0.4)
        axis_l = Text("24 layers", font_size=22, color=ACCENT).rotate(1.5708).next_to(tiles, LEFT, buff=0.2)
        axis_h = Text("14 heads per layer", font_size=22, color=ACCENT).next_to(tiles, DOWN, buff=0.15)
        count = Text(f"one of {G['layers'] * G['heads_per_layer']} heads\n(14 per layer × 24 layers)", font_size=28,
                     color=TEXT, line_spacing=0.8)
        count.next_to(head, DOWN, buff=0.5).align_to(head, LEFT)
        self.play(FadeIn(tiles, lag_ratio=0.002), FadeIn(axis_l), FadeIn(axis_h), run_time=1.4)
        self.cue("count")
        self.play(FadeIn(count), Indicate(tiles[G["layer"] * G["heads_per_layer"] + G["head"]], color=HIGHLIGHT,
                                          scale_factor=2.0), run_time=1.0)
        self.wait(1.8)
        self.cue("end")
        self.play(*[FadeOut(m) for m in self.mobjects if m is not self.mobjects[0]], run_time=0.6)
