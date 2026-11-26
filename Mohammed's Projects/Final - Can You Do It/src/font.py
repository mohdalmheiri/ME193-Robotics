"""Turns text into frames for the 8 x 13 LED matrix.

A "frame" is one picture on the matrix, stored as a string of 104 characters
('0' = off, '1' = on), row by row from the top left. That is exactly the format
the HW4 / MT1 sketch's draw_frame() takes, so the same frames work on the fake
matrix and on the real one.

Reused from my earlier UNO Q apps:
- FONT and render_text(): HW4 - Door-to-door Service/ArduinoApps/mqtt-led-matrix/python/main.py
- frame_from_columns() and text_frames(): MT1 - A Little Ping Pong/unoq_scoreboard/python/main.py
"""

MATRIX_ROWS = 8     # the UNO Q matrix is 8 pixels tall...
MATRIX_COLS = 13    # ...and 13 pixels wide

SCROLL_DELAY_SECONDS = 0.08   # time between scroll steps (same as HW4 / MT1)

# 3x5 pixel font: each letter is 5 rows of 3 columns, '#' = pixel on.
# Uppercase only (lowercase is turned into uppercase); any other character
# becomes a blank space.
FONT = {
    "0": ["###", "#.#", "#.#", "#.#", "###"],
    "1": [".#.", "##.", ".#.", ".#.", "###"],
    "2": ["###", "..#", "###", "#..", "###"],
    "3": ["###", "..#", "###", "..#", "###"],
    "4": ["#.#", "#.#", "###", "..#", "..#"],
    "5": ["###", "#..", "###", "..#", "###"],
    "6": ["###", "#..", "###", "#.#", "###"],
    "7": ["###", "..#", "..#", "..#", "..#"],
    "8": ["###", "#.#", "###", "#.#", "###"],
    "9": ["###", "#.#", "###", "..#", "###"],
    "A": [".#.", "#.#", "###", "#.#", "#.#"],
    "B": ["##.", "#.#", "##.", "#.#", "##."],
    "C": [".##", "#..", "#..", "#..", ".##"],
    "D": ["##.", "#.#", "#.#", "#.#", "##."],
    "E": ["###", "#..", "##.", "#..", "###"],
    "F": ["###", "#..", "##.", "#..", "#.."],
    "G": [".##", "#..", "#.#", "#.#", ".##"],
    "H": ["#.#", "#.#", "###", "#.#", "#.#"],
    "I": ["###", ".#.", ".#.", ".#.", "###"],
    "J": ["..#", "..#", "..#", "#.#", ".#."],
    "K": ["#.#", "#.#", "##.", "#.#", "#.#"],
    "L": ["#..", "#..", "#..", "#..", "###"],
    "M": ["#.#", "###", "#.#", "#.#", "#.#"],
    "N": ["#.#", "##.", "#.#", ".##", "#.#"],
    "O": [".#.", "#.#", "#.#", "#.#", ".#."],
    "P": ["##.", "#.#", "##.", "#..", "#.."],
    "Q": [".#.", "#.#", "#.#", ".#.", "..#"],
    "R": ["##.", "#.#", "##.", "#.#", "#.#"],
    "S": [".##", "#..", ".#.", "..#", "##."],
    "T": ["###", ".#.", ".#.", ".#.", ".#."],
    "U": ["#.#", "#.#", "#.#", "#.#", ".#."],
    "V": ["#.#", "#.#", "#.#", "#.#", ".#."],
    "W": ["#.#", "#.#", "#.#", "###", "#.#"],
    "X": ["#.#", "#.#", ".#.", "#.#", "#.#"],
    "Y": ["#.#", "#.#", ".#.", ".#.", ".#."],
    "Z": ["###", "..#", ".#.", "#..", "###"],
    ".": ["...", "...", "...", "...", ".#."],
    ",": ["...", "...", "...", ".#.", "#.."],
    "!": [".#.", ".#.", ".#.", "...", ".#."],
    "?": ["##.", "..#", ".#.", "...", ".#."],
    ":": ["...", ".#.", "...", ".#.", "..."],
    "'": [".#.", ".#.", "...", "...", "..."],
    "/": ["..#", ".#.", ".#.", "#..", "#.."],
    "-": ["...", "...", "###", "...", "..."],
    "_": ["...", "...", "...", "...", "###"],
    " ": ["...", "...", "...", "...", "..."],
}
CHAR_ROWS = 5                                  # each letter is 5 pixels tall
CHAR_COLS = 3                                  # and 3 pixels wide
CHAR_GAP = 1                                   # 1 empty column between letters
ROW_OFFSET = (MATRIX_ROWS - CHAR_ROWS) // 2    # = 1: puts the letters in the middle rows


def picture(rows):
    """Turn a drawing (8 strings of 13 characters, '#' = on) into a frame string."""
    # Go through every row, and every character in it, in order; '#' -> '1', else '0'.
    return "".join("1" if ch == "#" else "0" for row in rows for ch in row)


def render_text(text):
    """Draw text as a list of pixel columns, left to right.

    Each column is a list of MATRIX_ROWS numbers (0 or 1), top to bottom.
    Working in columns makes scrolling easy: moving the text one step left is
    just starting one column later.
    """
    columns = []
    for ch in text.upper():                       # the font only has capitals
        glyph = FONT.get(ch, FONT[" "])           # unknown character -> blank
        for c in range(CHAR_COLS):                # the letter's 3 columns
            col = [0] * MATRIX_ROWS               # start with a dark column
            for r in range(CHAR_ROWS):            # the letter's 5 rows
                if glyph[r][c] == "#":
                    col[ROW_OFFSET + r] = 1       # shift down to the middle rows
            columns.append(col)
        # the empty gap column(s) after each letter
        columns.extend([[0] * MATRIX_ROWS for _ in range(CHAR_GAP)])
    # drop the gap after the last letter, so centering isn't off by one
    return columns[:-CHAR_GAP] if columns else columns


def frame_from_columns(window):
    """Turn exactly MATRIX_COLS columns into a frame string (row by row)."""
    bits = [0] * (MATRIX_ROWS * MATRIX_COLS)
    for c, col in enumerate(window):
        for r, v in enumerate(col):
            bits[r * MATRIX_COLS + c] = v         # pixel (row r, column c)
    return "".join(str(b) for b in bits)


def text_frames(text, hold=2.0):
    """Frames that show `text`, as a list of (frame, seconds to show it).

    If the text fits on the 13 columns, it is centered and held still for
    `hold` seconds. If not, it scrolls once from right to left.
    """
    cols = render_text(text)
    blank = [0] * MATRIX_ROWS
    if len(cols) <= MATRIX_COLS:
        # fits: pad with blank columns on both sides to center it
        left = (MATRIX_COLS - len(cols)) // 2
        window = [blank] * left + cols + [blank] * (MATRIX_COLS - len(cols) - left)
        return [(frame_from_columns(window), hold)]
    # too long: put a screen's width of blank columns before and after the
    # text, then slide a 13-column window along it one column at a time
    strip = [blank] * MATRIX_COLS + cols + [blank] * MATRIX_COLS
    return [(frame_from_columns(strip[i:i + MATRIX_COLS]), SCROLL_DELAY_SECONDS)
            for i in range(len(strip) - MATRIX_COLS + 1)]
