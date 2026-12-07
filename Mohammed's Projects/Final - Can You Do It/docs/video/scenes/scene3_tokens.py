"""Scene 3 (0:35-1:00): tokens and embeddings, from the REAL tokenizer and embeddings of
Qwen2.5-0.5B-Instruct (docs/video/embedding_data.json, made by make_embedding_data.py).

    ~/miniforge3/envs/manim/bin/manim -ql --media_dir ~/me193-video-media scene3_tokens.py Tokens

Voice-over: "First the text is cut into tokens, pieces of words from a list of 151,936. My
message is four tokens: 'drive', 'forward', 'two', 'feet'. Each token is then swapped for a
list of 896 numbers, its embedding. These numbers aren't random. For twenty words I checked,
every word's closest neighbour was a word of the same kind: numbers near numbers, units near
units. Here they are, squashed down to two dimensions."
"""
import json
import os

from manim import (Indicate, DL, DOWN, DR, LEFT, RIGHT, UL, UP, UR, Circle, Dot, FadeIn, FadeOut,
                   ReplacementTransform, RoundedRectangle, Scene, SurroundingRectangle, Text, VGroup,
                   Write)

from common import FittedScene, ACCENT, HIGHLIGHT, TEXT, background

HERE = os.path.dirname(os.path.abspath(__file__))
D = json.load(open(os.path.join(HERE, "..", "embedding_data.json")))
MONO = "Menlo"
CHIP_COLORS = ["#3DA5FF", "#5CD6A3", "#F2C94C", "#F28B82"]
PROJECTION = os.environ.get("PROJ", "t-SNE (cosine, seed 193)")     # see docs/video/compare_projections.py
PROJ = json.load(open(os.path.join(HERE, "..", "projections.json")))
GROUP_COLORS = {"numbers": "#F2C94C", "units": "#F28B82", "directions": "#5CD6A3", "feelings": "#B39DDB"}


def scatter(method, width=11.6, height=4.7, center_y=-0.75):
    """The 20 words at their real projected positions, scaled to fill the frame; labels in
    the first free spot around each dot; a faint outline around each group."""
    pts = PROJ[method]["points"]
    xs, ys = [p["x"] for p in pts], [p["y"] for p in pts]
    sx = width / (max(xs) - min(xs)); sy = height / (max(ys) - min(ys))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    placed = []

    def overlaps(m):
        l, r = m.get_left()[0], m.get_right()[0]; b, t = m.get_bottom()[1], m.get_top()[1]
        return any(l < R and r > L and b < T and t > B for L, R, B, T in placed)

    positions = [[(p["x"] - cx) * sx, (p["y"] - cy) * sy + center_y, 0] for p in pts]
    for x, y, _ in positions:
        placed.append((x - 0.15, x + 0.15, y - 0.15, y + 0.15))
    dots, by_group = VGroup(), {}
    for p, pos in zip(pts, positions):
        color = GROUP_COLORS[p["group"]]
        dot = Dot(pos, radius=0.13, color=color)
        label = Text(p["word"], font_size=28, color=color)
        for direction in (UP, DOWN, RIGHT, LEFT, UR, UL, DR, DL):
            label.next_to(dot, direction, buff=0.08)
            if not overlaps(label):
                break
        placed.append((label.get_left()[0] - 0.05, label.get_right()[0] + 0.05,
                       label.get_bottom()[1] - 0.04, label.get_top()[1] + 0.04))
        item = VGroup(dot, label)
        if p["word"] in ("two", "feet"):                         # from our message
            item.add(Circle(radius=0.26, color=HIGHLIGHT, stroke_width=4).move_to(dot))
        dots.add(item)
        by_group.setdefault(p["group"], VGroup()).add(item)
    outlines = VGroup()
    for name, g in by_group.items():                 # a faint outline, with the group's name on it
        box = SurroundingRectangle(g, color=GROUP_COLORS[name], buff=0.15, corner_radius=0.25,
                                   stroke_width=2, stroke_opacity=0.55, fill_opacity=0.06)
        box.set_fill(GROUP_COLORS[name])
        tag = Text(name, font_size=20, color=GROUP_COLORS[name]).next_to(box, DOWN, buff=0.06)
        outlines.add(VGroup(box, tag))
    return dots, outlines, VGroup()


class ScatterStill(FittedScene):
    """A still of the 2D picture alone (PROJ=<method> manim -s ...), to compare methods."""
    def construct(self):
        self.add(background())
        heading = Text("Tokens and embeddings", font_size=42, color=TEXT).to_edge(UP, buff=0.3)
        dots, outlines, legend = scatter(PROJECTION)
        fact = Text(f"nearest neighbour in the same group: 20 of 20 words", font_size=24, color=ACCENT)
        fact.next_to(heading, DOWN, buff=0.15)
        squashed = Text(f"(real embeddings, 896 numbers squashed to 2D: {PROJECTION})", font_size=20, color=ACCENT)
        squashed.next_to(fact, DOWN, buff=0.06)
        self.add(heading, outlines, dots, legend, fact, squashed)


class Tokens(FittedScene):
    def construct(self):
        self.add(background())
        heading = Text("Tokens and embeddings", font_size=42, color=TEXT).to_edge(UP, buff=0.3)
        self.play(Write(heading), run_time=0.9)

        msg = Text(D["message"], font_size=44, color=TEXT).shift(UP * 1.6)
        self.play(FadeIn(msg), run_time=0.5)

        chips = VGroup()
        for t, i, c in zip(D["tokens"], D["ids"], CHIP_COLORS):
            label = Text(t.replace(" ", "␣"), font=MONO, font_size=32, color=TEXT)
            box = RoundedRectangle(corner_radius=0.12, width=label.width + 0.4, height=0.75)
            box.set_stroke(c, 3).set_fill(c, 0.15)
            idt = Text(f"id {i}", font_size=20, color=c)
            chips.add(VGroup(box, label.move_to(box), idt.next_to(box, DOWN, buff=0.12)))
        chips.arrange(RIGHT, buff=0.45).move_to(UP * 1.5)
        vocab = Text(f"tokens from a list of {D['vocab']:,}", font_size=24, color=ACCENT).next_to(chips, DOWN, buff=0.55)
        self.cue("chips")
        self.play(ReplacementTransform(msg, VGroup(*[ch[:2] for ch in chips])), run_time=1.0)
        self.cue("ids")
        self.play(*[FadeIn(ch[2]) for ch in chips], FadeIn(vocab), run_time=0.6)
        self.wait(1.0)

        # each token -> a column of its real first numbers, then "896 numbers"
        columns = VGroup()
        for ch, t, c in zip(chips, D["tokens"], CHIP_COLORS):
            nums = VGroup(*[Text(f"{x:+.3f}", font=MONO, font_size=20, color=TEXT) for x in D["first_numbers"][t]])
            nums.add(Text("⋮", font_size=26, color=TEXT))
            nums.arrange(DOWN, buff=0.12)
            frame = RoundedRectangle(corner_radius=0.1, width=nums.width + 0.35, height=nums.height + 0.3)
            frame.set_stroke(c, 2)
            col = VGroup(frame, nums.move_to(frame))
            col.next_to(ch, DOWN, buff=0.25)
            columns.add(col)
        dims = Text(f"each token becomes {D['dim']} numbers (its embedding)", font_size=24, color=ACCENT)
        dims.next_to(columns, DOWN, buff=0.3)
        self.cue("columns")
        self.play(FadeOut(vocab), *[FadeIn(col, shift=DOWN * 0.2) for col in columns], run_time=1.0)
        self.cue("dims")
        self.play(FadeIn(dims), run_time=0.5)
        self.wait(1.5)

        # the squashed 2D picture of 20 real words
        self.cue("map")
        self.play(FadeOut(VGroup(chips, columns, dims)), run_time=0.6)
        dots, outlines, legend = scatter(PROJECTION)
        self.play(FadeIn(outlines), FadeIn(dots, lag_ratio=0.05), FadeIn(legend), run_time=1.6)
        fact = Text(f"nearest neighbour in the same group: {D['nearest_same_group']} of {len(dots)} words",
                    font_size=24, color=ACCENT).next_to(heading, DOWN, buff=0.15)
        squashed = Text(f"(real embeddings, {D['dim']} numbers squashed to 2D)", font_size=20, color=ACCENT)
        squashed.next_to(fact, DOWN, buff=0.06)
        self.cue("fact")
        self.play(FadeIn(fact), run_time=0.5)
        # "numbers sit near numbers, units near units": those two groups light up in turn
        # (outlines are in the data's group order: numbers, units, directions, feelings)
        self.cue("numbers")
        self.play(Indicate(outlines[0][0], color=HIGHLIGHT, scale_factor=1.06), run_time=0.8)
        self.cue("units")
        self.play(Indicate(outlines[1][0], color=HIGHLIGHT, scale_factor=1.06), run_time=0.8)
        self.cue("squashed")
        self.play(FadeIn(squashed), run_time=0.5)
        self.wait(1.5)
        self.cue("end")
        self.play(*[FadeOut(m) for m in self.mobjects if m is not self.mobjects[0]], run_time=0.6)
