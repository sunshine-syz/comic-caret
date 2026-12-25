"""Draw the spinner frames into the SFD, the shapes cli-spinners' text spinners cycle through,
and the status marks of CLI tools.

Usage: python3 tools/add_shapes.py [SFD]

Each frame is cut or built from the font's own ○ ● ☐ ■ ◦ ✶ and strokes, so a spinner's
frames share one centre and box and it turns without pulsing:

- ◐ ◑ ◒ ◓ and ◴ ◵ ◶ ◷ are ○ with a half or a quarter of ● inside; ◜ ◝ ◞ ◟ ◠ ◡ are pieces
  of ○; ◰ ◱ ◲ ◳ are ☐ with a quarter of ■; ◢ ◣ ◤ ◥ are ■'s halves, rounded; ▯ is ☐
  narrowed and ▮ is it filled.
- ◎ ⦾ are ○ over ◦, ⊙ is ○ over ∙ (the period on the math axis) and ⦿ is ◉; ◌ is ○ in
  eight dashes and ◍ is ○ with bars inside; ⧆ ⧇ are ☐ over a small `*` and ◦.
- ☰ … ☷ are bars of the hyphen's stroke, ✷ ✸ ✹ ✺ stars of ✶'s size with more points,
  ⊶ ⊷ a small ○ and ● joined by a stroke, ☖ ☗ and ▰ ▱ rings of ☐'s stroke and their fills,
  and ‼ is two !.

The status marks are those Claude Code, Codex, Gemini CLI, opencode and prompts print:

- ✦ is a star of four tips, a little larger than ✶, and ✱ three strokes crossed.
- ↻ is a ring open at the top that ends in an arrow's head, and ⟳ is it turned 180°, as
  Monaspace draws both.
- ⊘ is ○ with a slash inside it, and ⌕ a lens with its handle at the lower left.

The script owns these glyphs (CODES) and the components it builds them from (COMPONENTS:
asterisk.small and the square.* quarters), and redraws them in place, so running it again
changes nothing but ModificationTime. Run tools/add_marks.py and tools/add_ligatures.py after
it.
"""
import math

import fontforge
import psMat

import lig_geometry as geo
import measure
from project import ADVANCE, AXIS, invalid_glyphs, run_generator

CX = ADVANCE / 2  # the cell's middle; ○ ● ☐ ■ center on it and on AXIS
DEG = math.pi / 180

CIRCLE, DISC, BOX, SQUARE, WHITE_BULLET = 0x25CB, 0x25CF, 0x2610, 0x25A0, 0x25E6
HALVES = {0x25D0: {"x1": CX}, 0x25D1: {"x0": CX}, 0x25D2: {"y1": AXIS}, 0x25D3: {"y0": AXIS}}
QUADRANTS = {"upper left": {"x1": CX, "y0": AXIS}, "lower left": {"x1": CX, "y1": AXIS},
             "lower right": {"x0": CX, "y1": AXIS}, "upper right": {"x0": CX, "y0": AXIS}}
CIRCLE_QUADRANTS = dict(zip((0x25F4, 0x25F5, 0x25F6, 0x25F7), QUADRANTS.values()))
SQUARE_QUADRANTS = dict(zip((0x25F0, 0x25F1, 0x25F2, 0x25F3), QUADRANTS.values()))
# ◰ ◱ ◲ ◳ are references to ☐ and to a quarter of ■, a component of its own, which overlap
# as ∄'s E and slash do (validate() reports the overlap, 0x4, as it does for ∄).
SQUARE_QUARTERS = dict(zip(SQUARE_QUADRANTS, ("square.upperleft", "square.lowerleft",
                                              "square.lowerright", "square.upperright")))
OVERLAPPING_REFERENCES = 0x4
QUARTER_INSET = 6  # the quarters' edges under ☐'s stroke, so none coincides with its outline
CORNER = 40  # the radius of ■'s corners
ARCS = {0x25DC: QUADRANTS["upper left"], 0x25DD: QUADRANTS["upper right"],
        0x25DE: QUADRANTS["lower right"], 0x25DF: QUADRANTS["lower left"],
        0x25E0: {"y0": AXIS}, 0x25E1: {"y1": AXIS}}
LOWER_RIGHT, LOWER_LEFT, UPPER_LEFT, UPPER_RIGHT = 0x25E2, 0x25E3, 0x25E4, 0x25E5
BLACK_BAR, WHITE_BAR = 0x25AE, 0x25AF
# ▮ ▯'s width, at which ▯'s counter is Fira Code's, the only reference with them: 125 across,
# x scaled to our advance (its ▯ is 285). Fira Code's width over height times ☐'s height,
# 264, left 104: ☐'s stroke stays while the box is smaller than Fira Code's.
BAR_WIDTH = 287
BULLSEYE, CIRCLED_BULLET, CIRCLED_WHITE_BULLET, DOTTED, FILLED = 0x25CE, 0x2299, 0x29BE, 0x25CC, 0x25CD
# The white between ◎'s rings at the sides: over Maple Mono's 57 at our size, the narrowest
# reference's (Fira Code's 78), by the hand's wobble. ◦ whole left 53, and ◎ read as ◉ at
# 12-14 px.
BULLSEYE_WHITE = 60
FISHEYE, CIRCLED_FISHEYE, BULLET_OPERATOR = 0x25C9, 0x29BF, 0x2219
SQUARED_ASTERISK, SQUARED_CIRCLE = 0x29C6, 0x29C7
# ⧆ is references to ☐ and to `*` made small, a component of its own; its parts don't
# overlap, so validate() is clean.
SMALL_ASTERISK = "asterisk.small"
DASHES = 8          # ◌: Maple Mono's, the only reference's, has eight
DASH_GAP = 60       # along the ring's middle, so the gaps stay open at 12 px
FILL_BARS = 3       # ◍: three bars of ◦'s stroke leave gaps of 47 to 68 in ○'s counter
THIN = 41           # ◦'s ring, which the bars inside ◍ and between ⊶ ⊷'s ends take
ASTERISK_SCALE = 0.48  # ⧆'s `*` in ☐'s counter, half a stroke clear of it, thickened like the small figures
TRIGRAMS = range(0x2630, 0x2638)
# Bit k of a trigram's offset from ☰ breaks line k from the top: ☱ (1) breaks the top line,
# ☲ (2) the middle one, ☴ (4) the bottom one, ☷ (7) all three.
TRIGRAM_PITCH = 189  # the bars span 84% of ○'s height, as Fira Code's span its ○'s
TRIGRAM_INSET = 55   # from the cell's sides; Fira Code's bars keep 14% of the cell
BROKEN_GAP = 90      # between a broken line's halves: 18% of the line, under Fira Code's 23%
SIX_STAR = 0x2736
# No reference draws ✷ ✸ ✹ ✺, so their inner radii and SPOKE are as drawn. Against ✶'s ink, ✷
# carries 1.06 times as much, ✸ (the heavy one) 1.20, ✹ 1.24 and ✺ 1.14.
STARS = {0x2737: (8, 0.60), 0x2738: (8, 0.74), 0x2739: (12, 0.72)}  # (points, inner radius over the outer)
ASTERISK_STAR, SPOKES, SPOKE = 0x273A, 8, 50  # ✺: sixteen points as eight spokes
TIP = 20  # the stars' tips are rounded as ✶'s are, by pushing a smaller polygon out this far
SPARKLE, SPARKLE_RADIUS, SPARKLE_WAIST = 0x2726, 262, 92  # ✦: its sides bend in to (92, 92)
SPARKLE_TIP = 16
HEAVY_ASTERISK, ASTERISK_ARM, ASTERISK_STROKE = 0x2731, 200, 108  # ✱: to the round ends' centres
RELOAD, RELOAD_TURNED = 0x21BB, 0x27F3
RELOAD_RADIUS, RELOAD_STROKE = 214, 84  # to the stroke's middle; the stroke is the arrows'
RELOAD_START, RELOAD_END = 55, 118  # degrees; the ring runs clockwise from one to the other
# ↻'s head is a corner whose sides run left and down from its tip, which stands this far right
# of the ring's end and above it: the white between the head and the ring stays open.
RELOAD_HEAD, RELOAD_TIP = 142, (34, 14)
CIRCLED_SLASH = 0x2298
SLASH_STROKE = 78  # the hyphen's; ○'s own 97 left 143 of white on each side, under Monaspace's 147
FIND, LENS_RADIUS, LENS_STROKE, HANDLE_STROKE = 0x2315, 168, 80, 92
FIND_INSET = 34  # ⌕'s sides from the cell's
ORIGINAL_OF, IMAGE_OF = 0x22B6, 0x22B7
# ⊶ ⊷'s ○ and ● across. Their centres stand on the cell's quarters, 300 apart, so the pair
# spans ☐'s width, as the stars do.
SMALL_ROUND = 200
SHOGI_WHITE, SHOGI_BLACK = 0x2616, 0x2617
# No reference draws ☖ ☗; kept as drawn. On ☐'s width the roof meets at 122° and the sides lean
# in 3°.
SHOGI_SHOULDER, SHOGI_TAPER = 140, 20  # the shoulders this far below the apex, the base narrower
BLACK_PARALLELOGRAM, WHITE_PARALLELOGRAM = 0x25B0, 0x25B1
# No reference draws ▰ ▱; kept as drawn: 0.6 of ☐'s height, leaning 17°.
PARALLELOGRAM_HEIGHT, SLANT = 300, 90  # on the math axis, leaning right
DOUBLE_EXCLAMATION, EXCLAMATION_OFFSET = 0x203C, 123  # the dots 94 apart: Maple Mono's are 93

COMPONENTS = (SMALL_ASTERISK, *SQUARE_QUARTERS.values())  # unencoded, built into the frames
CODES = (*HALVES, *CIRCLE_QUADRANTS, *ARCS, *SQUARE_QUADRANTS,
         LOWER_RIGHT, LOWER_LEFT, UPPER_LEFT, UPPER_RIGHT, BLACK_BAR, WHITE_BAR,
         BULLSEYE, CIRCLED_BULLET, CIRCLED_WHITE_BULLET, CIRCLED_FISHEYE, BULLET_OPERATOR,
         DOTTED, FILLED, SQUARED_ASTERISK, SQUARED_CIRCLE, *TRIGRAMS, *STARS, ASTERISK_STAR,
         ORIGINAL_OF, IMAGE_OF, SHOGI_WHITE, SHOGI_BLACK, BLACK_PARALLELOGRAM,
         WHITE_PARALLELOGRAM, DOUBLE_EXCLAMATION, SPARKLE, HEAVY_ASTERISK, RELOAD,
         RELOAD_TURNED, CIRCLED_SLASH, FIND)


def weighted(font, key, layer, delta):
    """`layer` with its strokes `delta` heavier. changeWeight only works on a glyph, so the
    glyph at `key`, which the caller is about to redraw, is the workspace."""
    glyph = geo.glyph_for(font, key)
    glyph.references = ()
    glyph.foreground = layer
    glyph.changeWeight(delta, "CJK", 0, 0, "auto")
    glyph.correctDirection()  # changeWeight can leave contours reversed
    return glyph.foreground.dup()


def bar(font, x0, x1, yc):
    """The hyphen's stroke, its straight middle stretched or shrunk to run x0..x1, centred on
    yc."""
    hyphen = measure.ink(font, "hyphen")
    hx0, _, hx1, _ = hyphen.boundingBox()
    layer = geo.stretch_span(hyphen, hx0 + 60, hx1 - 60, (x1 - x0) - (hx1 - hx0))
    bx0, by0, _, by1 = layer.boundingBox()
    return geo.moved(layer, x0 - bx0, yc - (by0 + by1) / 2)


def inset(points, d):
    """A clockwise polygon's corners moved inward so every edge lies `d` closer to the middle:
    the centre line of a ring of stroke 2d that fills the polygon."""
    n = len(points)
    edges = []
    for i in range(n):
        (x0, y0), (x1, y1) = points[i], points[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        nx, ny = dy / length, -dx / length  # the right-hand normal points inward
        edges.append(((x0 + nx * d, y0 + ny * d), (dx, dy)))
    out = []
    for i in range(n):
        (px, py), (dx1, dy1) = edges[i - 1]
        (qx, qy), (dx2, dy2) = edges[i]
        t = ((qx - px) * dy2 - (qy - py) * dx2) / (dx1 * dy2 - dy1 * dx2)
        out.append((px + dx1 * t, py + dy1 * t))
    return out


def ring_and_fill(points, stroke):
    """(ring, fill): a closed polygon drawn as a ring of `stroke` with round corners, filling
    the polygon, and the ring filled in."""
    path = geo.polygon(inset(points, stroke / 2))
    ring = geo.as_ring(geo.cleanup(path.stroke("circular", stroke, "round", "round")))
    return ring, geo.outer(ring)


def rounded(points, r):
    """A clockwise polygon with every corner rounded to radius `r`, as `ring_and_fill` fills
    it. Drawn arc by arc: FontForge's stroke draws some right angles with a miter."""
    centres = inset(points, r)
    n = len(centres)
    contour = fontforge.contour()
    for i, (cx, cy) in enumerate(centres):
        (px, py), (qx, qy) = centres[i - 1], centres[(i + 1) % n]
        start = math.atan2(cx - px, -(cy - py))  # the outward normal of the edge coming in
        sweep = math.atan2(qx - cx, -(qy - cy)) - start
        end = start + (sweep + math.pi) % (2 * math.pi) - math.pi  # clockwise, so below start
        # one cubic per quarter, broken where the arc is level or upright, at its extrema
        quarter = math.pi / 2
        stops = [*(m * quarter for m in range(math.ceil(start / quarter - 1e-9) - 1,
                                              math.floor(end / quarter + 1e-9), -1)), end]
        a = start
        point = (cx + r * math.cos(a), cy + r * math.sin(a))
        contour.lineTo(*point) if i else contour.moveTo(*point)
        for b in stops:
            k = 4 / 3 * math.tan((b - a) / 4) * r
            to = (cx + r * math.cos(b), cy + r * math.sin(b))
            contour.cubicTo((point[0] - k * math.sin(a), point[1] + k * math.cos(a)),
                            (to[0] + k * math.sin(b), to[1] - k * math.cos(b)), to)
            a, point = b, to
    contour.closed = True
    layer = fontforge.layer()
    layer += contour
    return layer


def circle_cuts(font):
    ring, disc = measure.ink(font, f"uni{CIRCLE:04X}"), measure.ink(font, f"uni{DISC:04X}")
    out = {}
    for code, cut in {**HALVES, **CIRCLE_QUADRANTS}.items():
        out[code] = geo.cleanup(geo.union(ring, geo.trim(disc, **cut)))
    for code, cut in ARCS.items():
        out[code] = geo.cleanup(geo.trim(ring, **cut))
    return out


def square_cuts(font):
    box, square = measure.ink(font, f"uni{BOX:04X}"), measure.ink(font, f"uni{SQUARE:04X}")
    # The quarters are cut from ■ shrunk by QUARTER_INSET on every side, under ☐'s stroke:
    # a segment that coincides with another's troubles some rasterizers.
    x0, y0, x1, y1 = square.boundingBox()
    shrink = psMat.scale(1 - 2 * QUARTER_INSET / (x1 - x0), 1 - 2 * QUARTER_INSET / (y1 - y0))
    shrunk = geo.transformed(square, geo.about(shrink, (x0 + x1) / 2, (y0 + y1) / 2))
    out = {}
    for code, cut in SQUARE_QUADRANTS.items():
        out[SQUARE_QUARTERS[code]] = geo.cleanup(geo.trim(shrunk, **cut))
        out[code] = geo.Ref((f"uni{BOX:04X}", psMat.identity()), (SQUARE_QUARTERS[code], psMat.identity()))
    # ◢: ■'s lower right half with every corner rounded as ■'s are, as ▲ ▶ ◆ are. Its sharp
    # corners stand out past ■'s box by the radius times √2, so the rounded ones reach the
    # box: cut from ■ corner to corner, they fell 11 short of it, and stayed sharp.
    reach = CORNER * math.sqrt(2)
    lower_right = rounded([(x0 - reach, y0), (x1, y1 + reach), (x1, y0)], CORNER)
    lower_right.round()
    out[LOWER_RIGHT] = lower_right
    out[LOWER_LEFT] = geo.mirrored_x(lower_right, CX)
    out[UPPER_LEFT] = geo.Ref((f"uni{LOWER_RIGHT:04X}", geo.turned(CX, AXIS)))
    out[UPPER_RIGHT] = geo.Ref((f"uni{LOWER_LEFT:04X}", geo.turned(CX, AXIS)))
    # ▯: ☐ with the straight middle of its top and bottom shrunk, its corners kept.
    narrow = geo.centred(geo.stretch_span(box, x0 + 100, x1 - 100, BAR_WIDTH - (x1 - x0)), CX, AXIS)
    out[WHITE_BAR] = geo.cleanup(narrow)
    out[BLACK_BAR] = geo.outer(out[WHITE_BAR])
    return out


def rings(font):
    ring, disc = measure.ink(font, f"uni{CIRCLE:04X}"), measure.ink(font, f"uni{DISC:04X}")
    circle_name, box_name = f"uni{CIRCLE:04X}", f"uni{BOX:04X}"
    bullet_name = f"uni{WHITE_BULLET:04X}"
    # ◎: ◦ inside ○, scaled about its centre until the white between them at the sides, where
    # ○'s counter is narrowest, is BULLSEYE_WHITE.
    bullet = measure.ink(font, bullet_name)
    (_, inner), _ = measure.spans_at_y(ring, AXIS)[:2]
    bx0, by0, bx1, by1 = bullet.boundingBox()
    shrink = (bx1 - bx0 - 2 * (BULLSEYE_WHITE - (bx0 - inner))) / (bx1 - bx0)
    *scale, dx, dy = geo.about(psMat.scale(shrink), (bx0 + bx1) / 2, (by0 + by1) / 2)
    centre = (*scale, round(dx), round(dy))  # offsets in whole units, as ◉'s
    out = {BULLSEYE: geo.Ref((circle_name, psMat.identity()), (bullet_name, centre)),
           CIRCLED_WHITE_BULLET: geo.Ref((f"uni{BULLSEYE:04X}", psMat.identity())),  # drawn alike everywhere
           CIRCLED_FISHEYE: geo.Ref((f"uni{FISHEYE:04X}", psMat.identity())),
           SQUARED_CIRCLE: geo.Ref((box_name, psMat.identity()), (bullet_name, psMat.identity()))}
    # ∙: the period moved onto the math axis, centred in the cell.
    px0, py0, px1, py1 = font["period"].boundingBox()
    dot = psMat.translate(round(CX - (px0 + px1) / 2), round(AXIS - (py0 + py1) / 2))
    out[BULLET_OPERATOR] = geo.Ref(("period", dot))
    out[CIRCLED_BULLET] = geo.Ref((circle_name, psMat.identity()),
                              (f"uni{BULLET_OPERATOR:04X}", psMat.identity()))
    # ◌: the ring cut into dashes by wedges from the centre, one dash on each axis.
    rx0, ry0, rx1, ry1 = ring.boundingBox()
    (_, inner_left), (inner_right, _) = measure.spans_at_y(ring, AXIS)
    r_out = ((rx1 - rx0) + (ry1 - ry0)) / 4
    r_mid = (r_out + (inner_right - inner_left) / 2) / 2
    span, gap = 2 * math.pi / DASHES, DASH_GAP / r_mid
    pieces = []
    for k in range(DASHES):
        a0, a1 = k * span - span / 2 + gap / 2, k * span + span / 2 - gap / 2
        reach = 2 * r_out
        wedge = geo.polygon([(CX, AXIS)] + [(CX + reach * math.cos(a), AXIS + reach * math.sin(a))
                                            for a in (a0, (a0 + a1) / 2, a1)])
        pieces.append(geo.clip(ring, wedge))
    out[DOTTED] = geo.cleanup(geo.union(*pieces))
    # ◍: bars of ◦'s stroke spaced evenly across the counter, ending inside the ring: cut by
    # ● shrunk into the ring's band, since removeOverlap mishandles ends on the ring's edge.
    step = (inner_right - inner_left) / (FILL_BARS + 1)
    inside = geo.transformed(disc, geo.about(psMat.scale(r_mid / r_out), CX, AXIS))
    bars = [geo.clip(geo.rect(x - THIN / 2, ry0, x + THIN / 2, ry1), inside)
            for x in (inner_left + step * (k + 1) for k in range(FILL_BARS))]
    out[FILLED] = geo.cleanup(geo.union(ring, *bars))
    # ⧆: ☐ over `*` at half size, thickened back like the small figures, centred in the cell.
    asterisk = measure.ink(font, "asterisk")
    ax0, ay0, ax1, ay1 = asterisk.boundingBox()
    small = geo.transformed(asterisk, geo.about(psMat.scale(ASTERISK_SCALE),
                                                (ax0 + ax1) / 2, (ay0 + ay1) / 2))
    small = weighted(font, SMALL_ASTERISK, small, 12)
    out[SMALL_ASTERISK] = geo.cleanup(geo.centred(small, CX, AXIS))
    out[SQUARED_ASTERISK] = geo.Ref((box_name, psMat.identity()), (SMALL_ASTERISK, psMat.identity()))
    return out


def trigrams(font):
    x0, x1 = TRIGRAM_INSET, ADVANCE - TRIGRAM_INSET
    out = {}
    for code in TRIGRAMS:
        parts = []
        for k, y in enumerate((AXIS + TRIGRAM_PITCH, AXIS, AXIS - TRIGRAM_PITCH)):
            if (code - TRIGRAMS.start) >> k & 1:
                parts += [bar(font, x0, CX - BROKEN_GAP / 2, y), bar(font, CX + BROKEN_GAP / 2, x1, y)]
            else:
                parts.append(bar(font, x0, x1, y))
        out[code] = geo.cleanup(geo.union(*parts))
    return out


def stars(font):
    """Stars of ✶'s radius: a polygon with `points` tips, one straight up, pushed out by TIP
    so its tips round off as ✶'s do; ✺ is eight spokes of the stroke SPOKE."""
    _, y0, _, y1 = font[SIX_STAR].boundingBox()  # ✶ points up, so its height is 2 radii
    radius = (y1 - y0) / 2 - TIP
    out = {}
    for code, (points, inner) in STARS.items():
        corners = []
        for k in range(2 * points):
            a = 90 * DEG + k * math.pi / points
            r = radius if k % 2 == 0 else radius * inner
            corners.append((CX + r * math.cos(a), AXIS + r * math.sin(a)))
        poly = geo.polygon(corners)
        pushed = geo.clockwise(poly.stroke("circular", 2 * TIP, "round", "round"))
        out[code] = geo.cleanup(geo.union(poly, pushed))
    reach = radius + TIP - SPOKE / 2
    spokes = [geo.line((CX - reach * math.cos(a), AXIS - reach * math.sin(a)),
                       (CX + reach * math.cos(a), AXIS + reach * math.sin(a)), SPOKE)
              for a in (90 * DEG + k * math.pi / SPOKES for k in range(SPOKES))]
    out[ASTERISK_STAR] = geo.cleanup(geo.union(*spokes))
    return out


def joined_rounds(font):
    """⊶ ⊷: ○ and ● made small (their ring thickened back towards ◦'s), 300 apart, joined
    by a stroke of ◦'s ring that ends inside both."""
    ring, disc = measure.ink(font, f"uni{CIRCLE:04X}"), measure.ink(font, f"uni{DISC:04X}")
    rx0, _, rx1, _ = ring.boundingBox()
    scale = SMALL_ROUND / (rx1 - rx0)
    small_ring = weighted(font, ORIGINAL_OF, geo.transformed(ring, psMat.scale(scale)), 6)
    small_disc = geo.transformed(disc, psMat.scale(scale))
    left, right = CX - 150, CX + 150  # the cell's quarters
    link = geo.line((left + SMALL_ROUND / 2 - 10, AXIS), (right - SMALL_ROUND / 2 + 10, AXIS), THIN)
    return {ORIGINAL_OF: geo.cleanup(geo.union(geo.centred(small_ring, left, AXIS), link,
                                               geo.centred(small_disc, right, AXIS))),
            IMAGE_OF: geo.cleanup(geo.union(geo.centred(small_disc, left, AXIS), link,
                                            geo.centred(small_ring, right, AXIS)))}


def polygons(font):
    """☖ ☗: a shogi piece filling ☐'s box, its apex at the top and its base a little narrower
    than its shoulders; ▰ ▱: a parallelogram on the math axis leaning right. Both are rings
    of ☐'s stroke and their fills, drawn as strokes (a sheared ring would thin)."""
    box = measure.ink(font, f"uni{BOX:04X}")
    x0, y0, x1, y1 = box.boundingBox()
    (a, b), *_ = measure.spans_at_x(box, CX)
    stroke = b - a
    shogi = [(CX, y1), (x1, y1 - SHOGI_SHOULDER), (x1 - SHOGI_TAPER, y0), (x0 + SHOGI_TAPER, y0),
             (x0, y1 - SHOGI_SHOULDER)]
    top, bottom = AXIS + PARALLELOGRAM_HEIGHT / 2, AXIS - PARALLELOGRAM_HEIGHT / 2
    parallelogram = [(x0 + SLANT, top), (x1, top), (x1 - SLANT, bottom), (x0, bottom)]
    out = {}
    out[SHOGI_WHITE], out[SHOGI_BLACK] = ring_and_fill(shogi, stroke)
    out[WHITE_PARALLELOGRAM], out[BLACK_PARALLELOGRAM] = ring_and_fill(parallelogram, stroke)
    return out


def crossed_marks():
    """✦, its corners pushed out by SPARKLE_TIP so its tips round off, and ✱, one stroke
    upright."""
    reach, waist = SPARKLE_RADIUS - SPARKLE_TIP, SPARKLE_WAIST
    corners = [(0, reach), (waist, waist), (reach, 0), (waist, -waist),
               (0, -reach), (-waist, -waist), (-reach, 0), (-waist, waist)]
    star = geo.polygon([(CX + x, AXIS + y) for x, y in corners])
    edge = geo.clockwise(star.stroke("circular", 2 * SPARKLE_TIP, "round", "round"))
    arms = [(ASTERISK_ARM * math.cos(a), ASTERISK_ARM * math.sin(a))
            for a in (90 * DEG, 30 * DEG, 150 * DEG)]
    strokes = [geo.line((CX - x, AXIS - y), (CX + x, AXIS + y), ASTERISK_STROKE) for x, y in arms]
    return {SPARKLE: geo.cleanup(geo.union(star, edge)),
            HEAVY_ASTERISK: geo.cleanup(geo.union(*strokes))}


def reload_arrows():
    """↻, and ⟳ as it turned 180°."""
    steps = 6  # cubics along the ring
    step = (RELOAD_END - 360 - RELOAD_START) * DEG / steps
    handle = 4 / 3 * math.tan(step / 4) * RELOAD_RADIUS

    def at(angle, along=0):
        """The point of the ring at `angle`, moved `along` the way it turns."""
        return (RELOAD_RADIUS * math.cos(angle) - along * math.sin(angle),
                RELOAD_RADIUS * math.sin(angle) + along * math.cos(angle))

    ring = fontforge.contour()
    ring.moveTo(*at(RELOAD_START * DEG))
    for k in range(steps):
        a, b = RELOAD_START * DEG + k * step, RELOAD_START * DEG + (k + 1) * step
        ring.cubicTo(at(a, handle), at(b, -handle), at(b))
    x, y = (end + offset for end, offset in zip(at(RELOAD_END * DEG), RELOAD_TIP))
    head = fontforge.contour()
    head.moveTo(x - RELOAD_HEAD, y)
    head.lineTo(x, y)
    head.lineTo(x, y - RELOAD_HEAD)
    arrow = geo.union(geo.stroked(ring, RELOAD_STROKE), geo.stroked(head, RELOAD_STROKE))
    return {RELOAD: geo.cleanup(geo.centred(arrow, CX, AXIS)),
            RELOAD_TURNED: geo.Ref((f"uni{RELOAD:04X}", geo.turned(CX, AXIS)))}


def ringed_marks(font):
    """⊘ and ⌕."""
    ring = measure.ink(font, f"uni{CIRCLE:04X}")
    (_, inner), *_ = measure.spans_at_y(ring, AXIS)
    reach = (CX - inner) * math.sqrt(0.5) + SLASH_STROKE / 4  # the slash ends in the ring
    slash = geo.line((CX - reach, AXIS - reach), (CX + reach, AXIS + reach), SLASH_STROKE)
    # ⌕: the lens in the cell's upper right corner, the handle in the lower left one.
    far = CX - FIND_INSET
    centre = far - LENS_RADIUS - LENS_STROKE / 2
    lens = geo.circle(centre, centre, LENS_RADIUS + LENS_STROKE / 2)
    lens += geo.holes(geo.circle(centre, centre, LENS_RADIUS - LENS_STROKE / 2))
    start, end = centre - LENS_RADIUS * math.sqrt(0.5), HANDLE_STROKE / 2 - far
    find = geo.union(lens, geo.line((start, start), (end, end), HANDLE_STROKE))
    return {CIRCLED_SLASH: geo.cleanup(geo.union(ring, slash)),
            FIND: geo.cleanup(geo.centred(find, CX, AXIS))}


def build(font):
    """Every frame and mark: code point (or a component's name) -> outline layer, or Ref for a glyph
    made of references."""
    # Every cut is at AXIS, so ○ must be centred there, or the halves come out uneven.
    _, y0, _, y1 = font[CIRCLE].boundingBox()
    assert abs((y0 + y1) / 2 - AXIS) <= 1, f"○ is centred on {(y0 + y1) / 2}, not {AXIS}"
    out = {}
    for family in (circle_cuts, square_cuts, rings, trigrams, stars, joined_rounds, polygons):
        out.update(family(font))
    out.update(crossed_marks() | reload_arrows() | ringed_marks(font))
    out[DOUBLE_EXCLAMATION] = geo.Ref(("exclam", psMat.translate(-EXCLAMATION_OFFSET, 0)),
                                  ("exclam", psMat.translate(EXCLAMATION_OFFSET, 0)))
    return out


def invalid(font):
    """{glyph name: validate() flags} of the frames and components that fail validate()."""
    return invalid_glyphs(font, (*CODES, *COMPONENTS),
                          allowed=dict.fromkeys(SQUARE_QUADRANTS, OVERLAPPING_REFERENCES))


if __name__ == "__main__":
    run_generator(__file__, __doc__, lambda font: geo.write_glyphs(font, build(font)), invalid)
