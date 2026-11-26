"""The pet's faces: 8 x 13 drawings for the LED matrix ('#' = pixel on).

The whole matrix is the face (no outline), so the eyes and mouth can be big
enough to read from across a desk. "confused" is also what the pet shows when
it refuses a command.
"""

from font import picture

FACES = {
    "happy": [
        ".............",
        "..##.....##..",
        "..##.....##..",
        ".............",
        "..#.......#..",
        "...#.....#...",
        "....#####....",
        ".............",
    ],
    "sad": [
        ".............",
        "..##.....##..",
        "..##.....##..",
        ".............",
        ".............",
        "....#####....",
        "...#.....#...",
        "..#.......#..",
    ],
    "sleepy": [          # closed eyes, small mouth
        ".............",
        ".............",
        ".###.....###.",
        ".............",
        ".............",
        ".....###.....",
        ".............",
        ".............",
    ],
    "dizzy": [           # X eyes, wobbly mouth
        ".............",
        "..#.#...#.#..",
        "...#.....#...",
        "..#.#...#.#..",
        ".............",
        "....#...#....",
        "...#.#.#.#...",
        ".............",
    ],
    "confused": [        # one raised eyebrow, uneven eyes, crooked mouth
        ".............",
        "........###..",
        "..##.........",
        "..##.....##..",
        ".........##..",
        ".............",
        "....##.......",
        "......#####..",
    ],
}

BLANK = ["." * 13] * 8   # all pixels off (used by the "clear" skill)


def face_frame(name):
    """Frame string for a face name, or for "blank"."""
    if name == "blank":
        return picture(BLANK)
    return picture(FACES[name])
