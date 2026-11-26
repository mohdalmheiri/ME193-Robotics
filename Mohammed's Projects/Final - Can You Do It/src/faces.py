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

# Faces the pet shows by itself. They are NOT in FACES, so no command (and no
# model answer) can ask for them; only pet.py uses them.
INTERNAL_FACES = {
    "blank": BLANK,
    "thinking": [        # eyes looking up, "..." for a mouth: the model is running
        "..##.....##..",
        "..##.....##..",
        ".............",
        ".............",
        ".............",
        "...#..#..#...",
        ".............",
        ".............",
    ],
}

# Closed-eye versions for blinking: the same face with the eyes as lines.
# Only faces with open eyes blink (sleepy and dizzy don't).
BLINK = {
    "happy": [
        ".............",
        ".............",
        "..##.....##..",
        ".............",
        "..#.......#..",
        "...#.....#...",
        "....#####....",
        ".............",
    ],
    "sad": [
        ".............",
        ".............",
        "..##.....##..",
        ".............",
        ".............",
        "....#####....",
        "...#.....#...",
        "..#.......#..",
    ],
    "confused": [
        ".............",
        "........###..",
        ".............",
        "..##.....##..",
        ".............",
        ".............",
        "....##.......",
        "......#####..",
    ],
}


def face_frame(name, blink=False):
    """Frame string for a face name (or "blank" / "thinking"), optionally mid-blink."""
    if blink and name in BLINK:
        return picture(BLINK[name])
    if name in INTERNAL_FACES:
        return picture(INTERNAL_FACES[name])
    return picture(FACES[name])
