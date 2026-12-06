"""Still frames of scene 1 on each background option:  BG=navy|shell|blueprint manim -s ..."""
from manim import DOWN, UP, RoundedRectangle, Scene, Text
from common import ACCENT, TEXT, background, frame_for, led_matrix, LED_ON, LED_OFF


class BgPreview(Scene):
    def construct(self):
        self.add(background())
        title = Text("How my desk pet understands you", font_size=24, color=TEXT).to_edge(UP)
        matrix = led_matrix().shift(DOWN * 0.55)
        for d, b in zip(matrix[1], frame_for("thinking_2")):
            d.set_fill(LED_ON if b == "1" else LED_OFF)
        msg = Text("drive forward two feet", font_size=44, color=TEXT)
        bubble = RoundedRectangle(corner_radius=0.25, width=msg.width + 0.8, height=1.1).set_stroke(ACCENT, 3)
        bubble.move_to(UP * 2.1); msg.move_to(bubble)
        cap = Text("the language model is thinking (≈ 4 s on the robot)", font_size=24, color=ACCENT)
        cap.next_to(matrix, DOWN, buff=0.3)
        self.add(title, matrix, bubble, msg, cap)
