"""
Desk pet body: a round "mochi" shell on a two-wheeled base.

Every size is a named setting at the top, so a part that prints a little
off is fixed by changing one number and re-running this script.

Coordinates (mm): x = forward (the face points +x), y = left, z = up,
z = 0 is the floor. Run: python desk_pet_cad.py  -> writes STEP + STL files.

Parts:
  base        plate, motor cradles, front skid, board stand, deck pillars, shell posts
  deck        shelf above the motors: power bank cradle + Maker Drive slot
  clamp       strap that screws down over both motors (print 1)
  shell       the mochi body: face window, wheel arches, side hatch
"""
import cadquery as cq

# ---------------------------------------------------------------- measured
WHEEL_D = 65.5          # measured 65.47
WHEEL_W = 25.5          # measured
MATRIX_W, MATRIX_H = 28.9, 17.6          # measured LED matrix size
MATRIX_FROM_LEFT, MATRIX_FROM_TOP = 38.26, 4.26   # measured, USB-C pointing left
BANK_L, BANK_W, BANK_H = 103.0, 27.3, 27.3        # measured power bank

# ---------------------------------------------------------------- datasheets
BOARD_L, BOARD_H, BOARD_T = 68.58, 53.34, 1.6     # UNO Q outline
MOTOR_L, MOTOR_T, MOTOR_H = 70.0, 18.8, 22.5      # TT motor body (T = along shaft)
SHAFT_FROM_END = 11.2   # gearbox end -> shaft centre (typical TT; not measured)
DRIVE_L, DRIVE_W, DRIVE_T = 43.0, 35.0, 14.0      # Cytron Maker Drive
MPU_L, MPU_W = 21.0, 16.0                         # MPU-6050 breakout

# ---------------------------------------------------------------- choices
CLR = 0.4               # print clearance for snug fits
WALL = 2.4              # shell wall
PLATE_T = 3.0
AXLE_X = -28.0          # wheels sit in the back half; face + board in front
ARCH_SLACK = 8.0        # extra wheel-arch length toward the back (shaft position estimated)
SHAFT_TIP_TO_TIP = 36.6  # measured: the D-shaft sticks out of BOTH sides of the gearbox
MOTOR_GAP = 20.0        # gap between the motors: both inner shaft ends (2 x 8.9) + 2 mm
WHEEL_GAP = 2.0         # motor body -> wheel inner face (estimated)
R_WHEEL = WHEEL_D / 2
AXLE_Z = R_WHEEL
PLATE_TOP = AXLE_Z - MOTOR_H / 2          # motors sit on the plate
PLATE_R = 64.0
SHELL_R = 72.0          # outer radius of the mochi
SHELL_BOTTOM = 12.0     # skirt hides the plate edge
SHELL_TOP = 125.0
TOP_FILLET = 50.0       # how round the top is
FACE_X = 65.5           # flat face plane
TAPE = 6.5              # gap behind the board: its back has two ~5 mm connectors
BACK_CONNECTORS = ((11.0, 21.5), (51.0, 62.0))  # mm from the USB-C edge (from photo)
BOARD_LEDGE_Z = 30.0    # board bottom edge rests here
STAND_X = 31.5          # front of motors is at ~30.8; stand starts just past it
DECK_Z = 66.0           # underside of the deck (wheel tops are at 65.5)
DECK_T = 3.0
# pilot raised 2.6 -> 3.0: printed vertical holes come out ~0.3 mm small,
# and the M3s would not start in 2.6 holes (test fit)
M3_PILOT, M3_CLEAR = 3.0, 3.4

# face window (see make_shell): from just below the matrix to well above it
WIN_W, WIN_H = 48.0, 42.0

# derived ------------------------------------------------------------
motor_y = MOTOR_GAP / 2 + MOTOR_T / 2                 # motor centre |y|
motor_x0 = AXLE_X - SHAFT_FROM_END                    # gearbox end (rear)
motor_x1 = motor_x0 + MOTOR_L                         # can end (front)
wheel_in = MOTOR_GAP / 2 + MOTOR_T + WHEEL_GAP        # wheel inner face |y|
wheel_c = wheel_in + WHEEL_W / 2
board_x = STAND_X + 2.5 + TAPE                        # back face of the board
board_front = board_x + BOARD_T
# put the matrix on the robot's centre line (y = 0). Viewer sees USB-C on the
# left, which is the robot's -y side.
matrix_cy_from_left = MATRIX_FROM_LEFT + MATRIX_W / 2
board_y_left = -matrix_cy_from_left                   # USB-C edge
board_y_right = board_y_left + BOARD_L
matrix_cz = BOARD_LEDGE_Z + BOARD_H - MATRIX_FROM_TOP - MATRIX_H / 2
# ---- where the LED matrix REALLY is (test fit, Dec 5) ----------------
# The two matrix measurements were read from the wrong edges: 38.26 mm is from
# the edge OPPOSITE the USB-C to the far side of the matrix, and 4.26 mm is from
# the top of the bottom header, not from the board's top edge. The board stand
# above was printed with the old numbers (board_y_left), so the board itself
# stays where it is; only the face window and visor move to the real matrix.
# Re-measured with a ruler against the bare board (Dec 5): the LED grid spans
# 31.0-59.2 mm from the USB-C edge (centre 45.1) and 5.2-20.5 mm above the
# board's bottom edge (centre 12.9).
LED_W, LED_H = 28.2, 15.3                             # lit area of the 13 x 8 grid
FACE_Y = board_y_left + 45.1
FACE_Z = BOARD_LEDGE_Z + 12.9
matrix_cz = FACE_Z
# window: 3 mm below the lowest LED row, extending upward (people look down
# at a desk robot, and the matrix sits ~30 mm behind the window)
WIN_CZ = (FACE_Z - LED_H / 2 - 3) + WIN_H / 2
shell_posts = [(50, 30), (50, -30), (-58, 16), (-58, -16)]
deck_pillars = [(-50, 9), (-50, -9)]
REAR_POST = (motor_x0 - 5, 0)                  # rear motor strap screw
USB_CZ = BOARD_LEDGE_Z + BOARD_H - 18.5      # UNO Q USB-C socket centre height (ruler photos: 17-20 mm below the top edge)
MPU_SEAT_X0 = -40.4                            # back edge of the MPU seat on the rear strap
FRONT_STRAP_X0, FRONT_STRAP_X1 = motor_x1 - 16, motor_x1 - 4
FRONT_SCREW_Y = MOTOR_GAP / 2 + MOTOR_T + CLR + 2.5   # front strap screws |y|


def box(x0, x1, y0, y1, z0, z1):
    return (cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False)
            .translate((x0, y0, z0)))


def wedge_y(pts_xz, y0, y1):
    """A prism: polygon in the XZ plane, spanning y0..y1."""
    return (cq.Workplane("XZ").polyline(pts_xz).close().extrude(y1 - y0)
            .translate((0, y1, 0)))


def cyl_z(x, y, r, z0, z1):
    return cq.Workplane("XY").circle(r).extrude(z1 - z0).translate((x, y, z0))


# ================================================================== BASE
def make_base():
    z0 = PLATE_TOP - PLATE_T
    plate = cq.Workplane("XY").circle(PLATE_R).extrude(PLATE_T).translate((0, 0, z0))
    # wheel slots
    # wheel slots run all the way out to the edge (test fit: the thin strip
    # of plate outside each wheel left too little room for the wheel's wobble)
    for s in (1, -1):
        y0 = s * (wheel_in - 2.5)
        y1 = s * (PLATE_R + 1)
        plate = plate.cut(box(AXLE_X - ARCH_SLACK - R_WHEEL - 6, AXLE_X + R_WHEEL + 10,
                              min(y0, y1), max(y0, y1), z0 - 1, PLATE_TOP + 1))
    base = plate

    # motor cradles: low walls each side of each motor, front and rear.
    # The rear cradles sit inside the wheels, so they only get inner walls.
    zt = PLATE_TOP + MOTOR_H + CLR
    for s in (1, -1):
        yc = s * motor_y
        for xa, xb, outer_wall in ((motor_x0 + 4, motor_x0 + 16, False),
                                   (FRONT_STRAP_X0, FRONT_STRAP_X1, True)):
            y_in = yc - s * (MOTOR_T / 2 + CLR)          # inner face of motor
            y_out = yc + s * (MOTOR_T / 2 + CLR)
            # inner walls stay below the inner shaft end (axle is ~11 mm up)
            w = box(xa, xb, min(y_in, y_in - s * 2.4), max(y_in, y_in - s * 2.4),
                    PLATE_TOP, PLATE_TOP + 6)
            base = base.union(w)
            if outer_wall:
                ow = box(xa, xb, min(y_out, y_out + s * 5), max(y_out, y_out + s * 5),
                         PLATE_TOP, zt)
                ow = ow.cut(cyl_z((xa + xb) / 2, s * FRONT_SCREW_Y, M3_PILOT / 2,
                                  zt - 10, zt + 1))
                base = base.union(ow)
    # rear clamp post (behind the gearboxes, centre line) with an M3 pilot
    x, y = REAR_POST
    p = cyl_z(x, y, 4.5, PLATE_TOP, zt)
    p = p.cut(cyl_z(x, y, M3_PILOT / 2, PLATE_TOP, zt + 1))
    base = base.union(p)

    # board stand: a backer wall. The board stands on a lipped ledge, rests
    # on two spacer ribs, and a screwed-down clip holds its top edge.
    # Nothing is taped or glued to the (borrowed) board.
    top = BOARD_LEDGE_Z + BOARD_H
    stand = box(STAND_X, STAND_X + 2.5, board_y_left, board_y_right, PLATE_TOP, top)
    beam = box(STAND_X - 6, STAND_X + 2.5, board_y_left, board_y_right, top - 7, top)
    # 45-degree ramps under everything that sticks out, so it prints with no supports
    beam = beam.union(wedge_y([(STAND_X - 6, top - 7), (STAND_X, top - 13),
                               (STAND_X, top - 7)], board_y_left, board_y_right))
    for y in CLIP_SCREWS_Y:
        beam = beam.cut(cyl_z(STAND_X - 2, y, M3_PILOT / 2, top - 8, top + 1))
    # spacer pads touch the board's back only where there are no connectors
    gaps, prev = [], 0.0
    for a, b in BACK_CONNECTORS:
        gaps.append((prev, a - 1.5)); prev = b + 1.5
    gaps.append((prev, BOARD_L))
    ribs = None
    for a, b in gaps:
        for z0_, z1_ in ((BOARD_LEDGE_Z, BOARD_LEDGE_Z + 4), (top - 4, top)):
            pad = box(STAND_X + 2.5, board_x, board_y_left + a, board_y_left + b, z0_, z1_)
            ribs = pad if ribs is None else ribs.union(pad)
    # solid plinth under the board (prints without supports)
    ledge = box(STAND_X, board_front + 1.2, board_y_left, board_y_right,
                PLATE_TOP, BOARD_LEDGE_Z)
    lip = box(board_front + 0.2, board_front + 1.4, board_y_left, board_y_right,
              BOARD_LEDGE_Z, BOARD_LEDGE_Z + 1.0)
    # side finger that stops the board sliding sideways (right side only:
    # the left side has the USB-C port)
    finger = box(STAND_X, board_front + 1.5, board_y_right + 0.3, board_y_right + 2.3,
                 BOARD_LEDGE_Z - 3, BOARD_LEDGE_Z + 20)
    finger_base = box(STAND_X, board_front + 1.5, board_y_right, board_y_right + 2.3,
                      BOARD_LEDGE_Z - 3, BOARD_LEDGE_Z)
    base = (base.union(stand).union(beam).union(ribs).union(ledge).union(lip)
            .union(finger).union(finger_base))
    # gussets in front of the stand (behind it are the motors)
    xs = STAND_X + 2.5
    for y in (board_y_left + 10, board_y_right - 4):
        g = (cq.Workplane("XZ").polyline([(xs, PLATE_TOP), (xs + 12, PLATE_TOP),
                                          (xs, BOARD_LEDGE_Z - 3)]).close()
             .extrude(2).translate((0, y + 1, 0)))
        base = base.union(g)

    # deck pillars (rear) - the stand top carries the front of the deck
    for x, y in deck_pillars:
        p = cyl_z(x, y, 4, PLATE_TOP, DECK_Z)
        p = p.cut(cyl_z(x, y, M3_PILOT / 2, DECK_Z - 12, DECK_Z + 1))
        base = base.union(p)
    # deck tabs on the stand
    for y in (-10, 10):
        tab = wedge_y([(STAND_X, DECK_Z - 14), (STAND_X, DECK_Z), (STAND_X - 8, DECK_Z),
                       (STAND_X - 8, DECK_Z - 6)], y - 4, y + 4)
        # test fit: a screw here can't be reached under the stand's top beam,
        # so the tab gets a locating peg instead (deck drops onto it; the two
        # rear screws hold the deck down)
        tab = tab.union(cyl_z(STAND_X - 4, y, 1.45, DECK_Z - 0.5, DECK_Z + DECK_T - 0.3))
        base = base.union(tab)

    # skids are separate parts (so the base prints flat); screw holes here
    for x, _ in SKIDS:
        base = base.cut(cyl_z(x, 0, M3_CLEAR / 2, z0 - 1, PLATE_TOP + 1))

    # shell posts: through holes, screws go up into the shell bosses
    for x, y in shell_posts:
        base = base.cut(cyl_z(x, y, M3_CLEAR / 2, z0 - 1, PLATE_TOP + 1))
    # wire holes through the plate
    for x, y in ((0, 0), (STAND_X - 6, board_y_left + 12)):
        base = base.cut(cyl_z(x, y, 5, z0 - 1, PLATE_TOP + 1))
    return base


# ================================================================== MPU TRAY
MPU_X0 = -53.0      # back edge of the tray on the deck (board lies 16 along x, 21 along y)


def mpu_tray(zt):
    """Returns (solid, cut) for a slide-in tray on the deck. Rails run along y."""
    rail_h, lift = 5.5, 3.0
    xo0, xo1 = MPU_X0, MPU_X0 + MPU_W + CLR
    solid = None
    for xa, xb, ga, gb in ((xo0 - 2.5, xo0, xo0 - 1.2, xo0 + 0.1),
                           (xo1, xo1 + 2.5, xo1 - 0.1, xo1 + 1.2)):
        rail = box(xa, xb, -MPU_L / 2 - 1, MPU_L / 2 + 1, zt, zt + rail_h)
        rail = rail.cut(box(ga, gb, -MPU_L / 2 - 2, MPU_L / 2 + 2, zt + lift, zt + lift + 2.0))
        solid = rail if solid is None else solid.union(rail)
    stop = box(xo0 - 2.5, xo1 + 2.5, -MPU_L / 2 - 3, -MPU_L / 2 - 1, zt, zt + rail_h)
    solid = solid.union(stop)
    cut = box(xo0 + 2, xo1 - 2, -MPU_L / 2 + 2, MPU_L / 2 - 2, DECK_Z - 1, zt + 1)
    return solid, cut


# ================================================================== SKIDS
SKIDS = ((52.0, 0.0), (-58.0, 2.0))   # (x, lift): front touches the floor,
                                      # rear sits 2 mm up (only if it tips back)


def make_skid(lift):
    """Post + ball that screws to the underside of the plate (M3 from above).
    Print it flat end down, ball up."""
    r = 6.0
    z0 = PLATE_TOP - PLATE_T
    post = cyl_z(0, 0, r, lift + r, z0)
    ball = cq.Workplane("XY").sphere(r).translate((0, 0, lift + r))
    skid = post.union(ball).cut(cyl_z(0, 0, M3_PILOT / 2, z0 - 10, z0 + 1))
    return skid


# ================================================================== BOARD CLIP
CLIP_SCREWS_Y = (board_y_left + 6, board_y_right - 6)


def make_board_clip():
    """Screws onto the stand's top beam; a 1 mm lip hooks over the board's
    top edge (the header plastic starts 1.27 mm below the edge, so it clears)."""
    top = BOARD_LEDGE_Z + BOARD_H
    clip = box(STAND_X - 6, board_front + 1.4, board_y_left + 1, board_y_right - 1,
               top, top + 3)
    clip = clip.union(box(board_front + 0.2, board_front + 1.4, board_y_left + 1,
                          board_y_right - 1, top - 1.0, top))
    for y in CLIP_SCREWS_Y:
        clip = clip.cut(cyl_z(STAND_X - 2, y, M3_CLEAR / 2, top - 1, top + 4))
    return clip


# ================================================================== CLAMP
def make_clamp():
    """Two straps that hold both motors down (print one of each, as one file).
    Rear strap: one M3 screw into the centre post; the deck pillars pass
    through it, which also stops it turning. It stays inside the wheels.
    Front strap: two M3 screws into the front cradle walls."""
    zt = PLATE_TOP + MOTOR_H + CLR
    inside_wheels = wheel_in - 1.0
    rear = box(motor_x0 - 9, motor_x0 + 12, -inside_wheels, inside_wheels, zt, zt + 3)
    rear = rear.cut(cyl_z(*REAR_POST, M3_CLEAR / 2, zt - 1, zt + 4))
    for x, y in deck_pillars:
        rear = rear.cut(cyl_z(x, y, 4.6, zt - 1, zt + 4))
    # MPU-6050 seat on top of the rear strap (test fit: the deck tray didn't
    # suit this breakout's sideways pins). Two side rails + two back stops,
    # 1.6 mm tall, hold the 16 x 21 mm board flat; its pins point forward off
    # the strap's front edge. The back stops leave the strap screw reachable.
    m0, m1 = MPU_SEAT_X0, MPU_SEAT_X0 + MPU_W + CLR
    hw = MPU_L / 2 + CLR / 2
    for sy in (1, -1):
        ya, yb = sorted((sy * hw, sy * (hw + 2.0)))
        rear = rear.union(box(m0, m1, ya, yb, zt + 3, zt + 3 + 1.6))
        ya, yb = sorted((sy * 5.5, sy * (hw + 2.0)))
        rear = rear.union(box(m0 - 2.0, m0, ya, yb, zt + 3, zt + 3 + 1.6))
    span = FRONT_SCREW_Y + 3
    front = box(FRONT_STRAP_X0, FRONT_STRAP_X1, -span, span, zt, zt + 3)
    for s in (1, -1):
        front = front.cut(cyl_z((FRONT_STRAP_X0 + FRONT_STRAP_X1) / 2, s * FRONT_SCREW_Y,
                                M3_CLEAR / 2, zt - 1, zt + 4))
    return rear.union(front)


# ================================================================== DECK
def make_deck():
    x0, x1 = -55.0, STAND_X
    y = 20.0
    deck = box(x0, x1, -y, y, DECK_Z, DECK_Z + DECK_T)
    for x, yy in deck_pillars:
        deck = deck.cut(cyl_z(x, yy, M3_CLEAR / 2, DECK_Z - 1, DECK_Z + DECK_T + 1))
    for yy in (-10, 10):
        deck = deck.cut(cyl_z(STAND_X - 4, yy, M3_CLEAR / 2, DECK_Z - 1, DECK_Z + DECK_T + 1))
    zt = DECK_Z + DECK_T
    # power bank cradle: lies across (along y), button/port end on -y
    bx0, bx1 = -28.0, -28.0 + BANK_W + 2 * CLR
    cradle = box(bx0 - 2.4, bx1 + 2.4, -y, y, zt, zt + 10)
    cradle = cradle.cut(box(bx0, bx1, -y - 1, y + 1, zt, zt + 11))
    deck = deck.union(cradle)
    # strap slots for a velcro strap around the bank
    for yy in (-16, 16):
        deck = deck.cut(box(bx0 - 6, bx0 - 2.5, yy - 4, yy + 4, DECK_Z - 1, zt + 1))
        deck = deck.cut(box(bx1 + 2.5, bx1 + 6, yy - 4, yy + 4, DECK_Z - 1, zt + 1))
    # Maker Drive stands upright on its SHORT edge between two walls, so its
    # screw terminals face one side and its input pins the other (test fit:
    # standing on the long edge put the terminal openings against the floor).
    # No end walls, so nothing blocks the wires or the jumper plugs.
    mx0 = 8.5
    for xa, xb in ((mx0 - 2.4, mx0), (mx0 + DRIVE_T + CLR, mx0 + DRIVE_T + CLR + 2.4)):
        deck = deck.union(box(xa, xb, -DRIVE_W / 2 - 1, DRIVE_W / 2 + 1, zt, zt + 10))
    # (the MPU-6050 tray is gone: this breakout's pins stick out sideways and
    # hit the shell. The sensor sits in a seat on the rear motor strap instead.)
    # strap slots either side of the Maker Drive (velcro holds it in its slot)
    for yy in (0,):
        deck = deck.cut(box(mx0 - 7, mx0 - 3.4, yy - 5, yy + 5, DECK_Z - 1, zt + 1))
        deck = deck.cut(box(mx0 + DRIVE_T + CLR + 3.4, mx0 + DRIVE_T + CLR + 7,
                            yy - 5, yy + 5, DECK_Z - 1, zt + 1))
    # wire pass-through
    deck = deck.cut(box(-8, 2, -6, 6, DECK_Z - 1, zt + 1))
    return deck


# ================================================================== SHELL
def mochi_solid(r, z0, z1, fillet):
    s = cq.Workplane("XY").circle(r).extrude(z1 - z0).translate((0, 0, z0))
    return s.faces(">Z").edges().fillet(fillet)


def make_shell():
    outer = mochi_solid(SHELL_R, SHELL_BOTTOM, SHELL_TOP, TOP_FILLET)
    inner = mochi_solid(SHELL_R - WALL, SHELL_BOTTOM - 1, SHELL_TOP - WALL,
                        TOP_FILLET - WALL)
    shell = outer.cut(inner)

    # face window: bigger than the matrix and extended UPWARD, because the
    # matrix sits ~30 mm behind the face and people look down at a desk robot
    win = (cq.Workplane("YZ").rect(WIN_W, WIN_H).extrude(30)
           .edges("|X").fillet(5).translate((SHELL_R - 18, FACE_Y, WIN_CZ)))
    shell = shell.cut(win)

    # wheel arches
    for s in (1, -1):
        y0, y1 = s * (wheel_in - 3), s * (wheel_in + WHEEL_W + 3)
        # a slot, not a circle: covers the axle anywhere from AXLE_X back to
        # AXLE_X - ARCH_SLACK (the shaft position on the gearbox wasn't measured)
        for ax in (AXLE_X, AXLE_X - ARCH_SLACK):
            arch = (cq.Workplane("XZ").circle(R_WHEEL + 4).extrude(abs(y1 - y0))
                    .translate((ax, max(y0, y1), AXLE_Z)))
            shell = shell.cut(arch)
        shell = shell.cut(box(AXLE_X - ARCH_SLACK, AXLE_X, min(y0, y1), max(y0, y1),
                              0, AXLE_Z + R_WHEEL + 4))

    # side hatch on the -y side: reach the power bank button + charging port
    hatch = (cq.Workplane("XZ").ellipse(20, 15).extrude(20)
             .translate((-14, -SHELL_R + 8, DECK_Z + DECK_T + BANK_H / 2 + 2)))
    shell = shell.cut(hatch)

    # USB-C port opening on the -y side, in front of the UNO Q's USB-C socket.
    # The board's USB-C edge is only ~1.5 mm from the shell wall, so no plug
    # can reach the socket with the shell on. This stadium slot lets the power
    # cable (or the laptop, for deploys) plug straight in from outside.
    usb = (cq.Workplane("XZ").slot2D(24, 16, angle=90).extrude(-25)
           .translate((board_front + 1.6, -SHELL_R + 12, USB_CZ)))
    shell = shell.cut(usb)

    # screw bosses that come down to the plate
    for x, y in shell_posts:
        boss = cyl_z(x, y, 4.2, PLATE_TOP, PLATE_TOP + 16)
        # rib to the wall
        d = (x ** 2 + y ** 2) ** 0.5
        ux, uy = x / d, y / d
        rib = (cq.Workplane("XY").rect(SHELL_R - d, 3).extrude(16)
               .rotate((0, 0, 0), (0, 0, 1), __import__("math").degrees(
                   __import__("math").atan2(uy, ux)))
               .translate(((d + (SHELL_R - d) / 2) * ux, (d + (SHELL_R - d) / 2) * uy,
                           PLATE_TOP)))
        boss = boss.union(rib).intersect(
            mochi_solid(SHELL_R - 0.5, SHELL_BOTTOM, SHELL_TOP, TOP_FILLET))
        boss = boss.cut(cyl_z(x, y, M3_PILOT / 2, PLATE_TOP - 1, PLATE_TOP + 14))
        shell = shell.union(boss)

    # ear peg holes on top
    for s in (1, -1):
        shell = shell.cut(cyl_z(ANT_X, s * ANT_Y, 3.2, SHELL_TOP - 30, SHELL_TOP + 5))
    # visor peg holes (through the wall, hidden behind the visor)
    for s in (1, -1):
        # start deep enough to go through the wall wherever the peg lands
        shell = shell.cut(cq.Workplane("YZ").circle(1.7).extrude(35)
                          .translate((SHELL_R - 30, FACE_Y + s * VISOR_PEG_Y, WIN_CZ)))
    return shell


# ================================================================== VISOR
VISOR_W, VISOR_H, VISOR_T = 84.0, 58.0, 2.6   # curved black face panel
VISOR_PEG_Y = 33.0


def make_visor():
    """Curved panel that hugs the front of the shell, with the face window.
    Two pegs on the back locate it; a little glue holds it."""
    # test fit: the visor rocked on the shell. 0.3 mm gap so it seats on the
    # shell's real (slightly bumpy) surface, and 2.6 mm thick so it can't warp.
    # Print it standing up, exactly as oriented in the file (like the shell).
    gap = 0.3
    skin = (mochi_solid(SHELL_R + gap + VISOR_T, SHELL_BOTTOM, SHELL_TOP + gap + VISOR_T,
                        TOP_FILLET + gap + VISOR_T)
            .cut(mochi_solid(SHELL_R + gap, SHELL_BOTTOM - 1, SHELL_TOP + gap, TOP_FILLET + gap)))
    outline = (cq.Workplane("YZ").rect(VISOR_W, VISOR_H).extrude(SHELL_R + 10)
               .edges("|X").fillet(VISOR_H / 2 - 0.5).translate((0, FACE_Y, WIN_CZ)))
    visor = skin.intersect(outline)
    win = (cq.Workplane("YZ").rect(WIN_W, WIN_H).extrude(30)
           .edges("|X").fillet(5).translate((SHELL_R - 18, FACE_Y, WIN_CZ)))
    visor = visor.cut(win)
    for s in (1, -1):
        y = FACE_Y + s * VISOR_PEG_Y
        x_surf = (SHELL_R ** 2 - y ** 2) ** 0.5
        peg = (cq.Workplane("YZ").circle(1.35).extrude(4.5)
               .translate((x_surf - 3.5, y, WIN_CZ)))
        visor = visor.union(peg)
    return visor


ANT_X, ANT_Y = 8.0, 34.0              # antenna positions (+/- y)


def antenna_base_z():
    """Height of the shell's outer surface at the antenna spot."""
    r = (ANT_X ** 2 + ANT_Y ** 2) ** 0.5
    rc, zc = SHELL_R - TOP_FILLET, SHELL_TOP - TOP_FILLET
    return zc + (TOP_FILLET ** 2 - (r - rc) ** 2) ** 0.5


def make_antenna():
    """Peg + ball socket + thin stalk + ball tip. Origin = shell surface."""
    # test fit: 5.7 mm peg was loose in the shell's hole -> 6.1 mm (snug press fit)
    peg = cyl_z(0, 0, 3.05, -8, 1)
    socket = cq.Workplane("XY").sphere(5.0).translate((0, 0, 1.5))
    stalk = cyl_z(0, 0, 2.2, 1.5, 22)
    tip = cq.Workplane("XY").sphere(4.5).translate((0, 0, 24))
    return peg.union(socket).union(stalk).union(tip)


def make_ear():
    e = cq.Workplane("XY").sphere(12)
    e = e.intersect(box(-20, 20, -20, 20, 0, 20))           # dome half
    peg = cyl_z(0, 0, 3.0 - 0.15, -8, 0.5)
    return e.union(peg)


def make_window():
    return (cq.Workplane("XY").rect(MATRIX_W + 3 + 7.5, MATRIX_H + 3 + 7.5)
            .extrude(1.5).edges("|Z").fillet(3.8))


if __name__ == "__main__":
    import os
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
    os.makedirs(out, exist_ok=True)
    parts = {
        "base": make_base(),
        "deck": make_deck(),
        "clamp": make_clamp(),
        "shell": make_shell(),
        "antenna": make_antenna(),
        "visor": make_visor(),
        "board_clip": make_board_clip(),
        "skid_front": make_skid(0.0),
        "skid_rear": make_skid(2.0),
    }
    for name, p in parts.items():
        cq.exporters.export(p, os.path.join(out, f"{name}.step"))
        cq.exporters.export(p, os.path.join(out, f"{name}.stl"), tolerance=0.05,
                            angularTolerance=0.1)
        print("wrote", name)
    print("board y:", round(board_y_left, 1), round(board_y_right, 1),
          " matrix centre z:", round(matrix_cz, 1), " motors x:",
          round(motor_x0, 1), round(motor_x1, 1))
