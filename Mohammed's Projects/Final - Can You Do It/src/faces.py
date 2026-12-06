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
    "dizzy": [           # ring eyes with a gap (frame 1 of the spinning eyes), wavy mouth
        ".............",
        "...##....##..",
        "..#.#...#.#..",
        "..###...###..",
        ".............",
        ".............",
        "...#.#.#.#...",
        "....#.#.#....",
    ],
    "confused": [        # a face on the left and a "?" on the right (chosen 2026-12-03)
        "..........##.",
        ".##..##..#..#",
        ".##..##.....#",
        "...........#.",
        "..........#..",
        "..###........",
        ".............",
        "..........#..",
    ],
}

# The first dizzy face (until 2026-12-03): X eyes, wobbly mouth. Kept as an
# option (not in FACES); to switch back, put it in FACES["dizzy"].
DIZZY_V1 = [
    ".............",
    "..#.#...#.#..",
    "...#.....#...",
    "..#.#...#.#..",
    ".............",
    "....#...#....",
    "...#.#.#.#...",
    ".............",
]

# The first confused face (until 2026-12-03): one raised eyebrow, uneven eyes,
# crooked mouth. Kept as an option, but NOT in FACES, so no command can ask for
# it (everything in FACES goes into the model's grammar and prompt).
# To switch back, put it in FACES["confused"] (and CONFUSED_V1_BLINK in BLINK).
CONFUSED_V1 = [
    ".............",
    "........###..",
    "..##.........",
    "..##.....##..",
    ".........##..",
    ".............",
    "....##.......",
    "......#####..",
]

BLANK = ["." * 13] * 8   # all pixels off (used by the "clear" skill)

# Faces the pet shows by itself. They are NOT in FACES, so no command (and no
# model answer) can ask for them; only pet.py uses them.
INTERNAL_FACES = {
    "blank": BLANK,
}

# The first thinking face (until 2026-12-06): eyes up, "..." for a mouth. It looked
# frozen during the 3-8 s model call, so it's kept here only as an option.
THINKING_V1 = [
    "..##.....##..",
    "..##.....##..",
    ".............",
    ".............",
    ".............",
    "...#..#..#...",
    ".............",
    ".............",
]


# Thinking, animated (Mohammed's pick, design "H"): a small ring in the top-right
# corner with two lit pixels going round it, and the eyes leaning toward where they
# are. pet.py steps through the frames every THINKING_STEP_S while the model runs.
_RING = [(0, 10), (0, 11), (0, 12), (1, 12), (2, 12), (2, 11), (2, 10), (1, 10)]


def _thinking_frame(step):
    eyes = "...##.##....." if step in (0, 1, 2, 7) else "....##.##...."
    rows = [".............", eyes, eyes, ".............", ".............", ".....##......",
            ".............", "............."]
    for k in (step, step + 1):
        r, c = _RING[k % 8]
        rows[r] = rows[r][:c] + "#" + rows[r][c + 1:]
    return rows


THINKING_SPIN = [f"thinking_{i}" for i in range(8)]
for _i in range(8):
    INTERNAL_FACES[THINKING_SPIN[_i]] = _thinking_frame(_i)
INTERNAL_FACES["thinking"] = INTERNAL_FACES["thinking_0"]   # a single frame, where one is needed

# Animation frames (2026-12-03), also only shown by the pet itself
INTERNAL_FACES.update({
    "peek": [            # waking up: eyes half open (one row), small mouth
        ".............",
        ".............",
        "..##.....##..",
        ".............",
        ".............",
        ".....###.....",
        ".............",
        ".............",
    ],
    "yawn": [            # squinting eyes, mouth opening
        ".............",
        ".............",
        ".###.....###.",
        ".............",
        ".....###.....",
        "....#...#....",
        ".....###.....",
        ".............",
    ],
    "yawn_wide": [       # mouth wide open
        ".............",
        ".............",
        ".###.....###.",
        ".............",
        ".....###.....",
        "....#...#....",
        "....#...#....",
        ".....###.....",
    ],
    "whoa": [            # picked up or tilted: wide eyes, a wide "O" mouth
        ".............",
        "..###...###..",
        "..#.#...#.#..",
        "..###...###..",
        ".............",
        ".....###.....",
        "....#...#....",
        ".....###.....",
    ],
})

# Dizzy, animated: each eye is a 3x3 ring with one pixel missing, and the gap
# travels clockwise around the ring ("spinning eyes"). Frame 0 = FACES["dizzy"].
def _spin_frame(gap):
    cells = [(0, 0), (0, 1), (0, 2), (1, 2), (2, 2), (2, 1), (2, 0), (1, 0)]
    eye = [["#", "#", "#"], ["#", ".", "#"], ["#", "#", "#"]]
    r, c = cells[gap]
    eye[r][c] = "."
    eye = ["".join(row) for row in eye]
    return (["............."] + [".." + eye[i] + "..." + eye[i] + ".." for i in range(3)]
            + [".............", ".............", "...#.#.#.#...", "....#.#.#...."])


DIZZY_SPIN = [f"dizzy_spin_{i}" for i in range(4)]
for _i, _gap in enumerate((0, 2, 4, 6)):
    INTERNAL_FACES[DIZZY_SPIN[_i]] = _spin_frame(_gap)

# Faces whose eyes may glance left/right: rows 1-2 hold only the eyes.
GLANCE_FACES = {"happy", "sad"}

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
    "confused": [        # eyes closed to a line, the "?" stays
        "..........##.",
        ".........#..#",
        ".##..##.....#",
        "...........#.",
        "..........#..",
        "..###........",
        ".............",
        "..........#..",
    ],
}

CONFUSED_V1_BLINK = [
    ".............",
    "........###..",
    ".............",
    "..##.....##..",
    ".............",
    ".............",
    "....##.......",
    "......#####..",
]


def _rows(name):
    """The drawing (8 rows) for a face name."""
    return INTERNAL_FACES[name] if name in INTERNAL_FACES else FACES[name]


def frame_for(key):
    """Frame string for an animation key: a face name, or "<effect>:<face>".

        "happy"               the face
        "blink:happy"         eyes closed (faces in BLINK)
        "glance_left:happy"   eyes moved one column left (faces in GLANCE_FACES)
        "glance_right:happy"  ...or right
        "bounce:happy"        the whole face one row higher
    """
    effect, _, name = key.rpartition(":")
    if effect == "blink":
        return face_frame(name, blink=True)
    rows = list(_rows(name))
    if effect in ("glance_left", "glance_right") and name in GLANCE_FACES:
        for r in (1, 2):                                   # the eye rows
            rows[r] = rows[r][1:] + "." if effect == "glance_left" else "." + rows[r][:-1]
    elif effect == "bounce":
        rows = rows[1:] + ["." * 13]
    return picture(rows)


def face_frame(name, blink=False):
    """Frame string for a face name (or "blank" / "thinking"), optionally mid-blink."""
    if blink and name in BLINK:
        return picture(BLINK[name])
    if name in INTERNAL_FACES:
        return picture(INTERNAL_FACES[name])
    return picture(FACES[name])
