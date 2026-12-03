"""Draw the circled figures into the SFD: ① … ⑳ ⓪ (U+2460–U+2473, U+24EA) and the black
❶ … ❿ ⓫ … ⓴ ⓿ (U+2776–U+277F, U+24EB–U+24F4, U+24FF).

Usage: python3 tools/add_circled.py [SFD]

Each is one cell wide, so a terminal draws it at one size whatever follows it: a fallback
font's ③ is two cells wide, and Ghostty shrinks it into one unless a space follows.

A white one is a reference to one ring and to its figures:

- The ring (circle.figure) is ●'s outline as wide as a symbol may be, 570, with the same
  outline inside it for the counter, so its stroke is even and as light as ◦'s. It stands on
  the middle of the capitals, as © does.
- A figure (one.circled …) is the small figure of the superscripts made FIGURE_HEIGHT as
  tall, so it is as tall in its ring as Monaspace's, the only reference's with them. It keeps
  the small figure's width and centres on the cell, and every figure stands on one row.
- The zero (zero.circled) is the small zero without its dot: in a ring no O stands beside it,
  and the dot would fill the narrowed zero of ⑩ ⑳.
- Two figures are each narrowed to DOUBLE_WIDTH and stand GAP apart, the pair centred.

A black one is its white one filled: the ring's outer outline, with the white one's figures
cut out of it where they stand, as Monaspace's ❶ carries its ①'s figure. A hole can't be a
reference, so each is an outline.

The script owns these glyphs (CODES) and their components (COMPONENTS), and redraws them in
place, so running it again changes nothing but ModificationTime. Run tools/add_marks.py and
tools/add_ligatures.py after it.
"""
import fontforge
import psMat

import lig_geometry as geo
import measure
from project import ADVANCE, SYMBOL_SIDE, run_generator, validation_errors

# code point -> number
WHITE = {**{0x2460 + n - 1: n for n in range(1, 21)}, 0x24EA: 0}
BLACK = {**{0x2776 + n - 1: n for n in range(1, 11)}, **{0x24EB + n - 11: n for n in range(11, 21)},
         0x24FF: 0}
CODES = (*WHITE, *BLACK)
RING_NAME = "circle.figure"
FIGURES = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
FIGURE_NAMES = tuple(f"{figure}.circled" for figure in FIGURES)
COMPONENTS = (RING_NAME, *FIGURE_NAMES)  # unencoded, built into the circled figures

DISC = 0x25CF
CX = ADVANCE / 2
DIAMETER = ADVANCE - 2 * SYMBOL_SIDE  # 0.95 of the cell; Monaspace's ring takes 0.97 of its own
# The ring's stroke: ◦'s, about half a stem. Monaspace's ring is 0.47 of its stem, and its
# circled figures' strokes are 0.43 to 0.54 of it.
RING = 46
# The figures' height over the small figures': 270, 0.47 of the ring's height, as Monaspace's
# are (287 in 606). The small figures whole, 0.58, are the size a CJK fallback font draws.
FIGURE_HEIGHT = 0.82
# Two figures side by side, each this wide over one alone, span 0.75 of the ring's counter:
# Monaspace's pairs span 0.69 (⑩) to 0.76 (⑳) of its own.
DOUBLE_WIDTH = 0.76
# Between the two figures' boxes, so their ink stands at least 33 apart: Monaspace's stand 33
# (⑳) to 58 (⑪) apart at our cell. They then keep 32 to 36 from the ring, over Monaspace's 24.
GAP = 33


class Ref:
    """A glyph made of references: [(glyph name, matrix)], in the order the SFD lists them."""

    def __init__(self, *parts):
        self.parts = parts


def ring(font):
    """●'s outline DIAMETER across, with the same outline RING further in as its counter."""
    disc = measure.ink(font, DISC)
    x0, y0, x1, y1 = disc.boundingBox()

    def across(diameter):
        return geo.transformed(disc, psMat.scale(diameter / (x1 - x0), diameter / (y1 - y0)))

    _, _, _, cap = font["H"].boundingBox()
    out = geo.centred(across(DIAMETER), CX, cap / 2)
    out += geo.holes(geo.centred(across(DIAMETER - 2 * RING), CX, cap / 2))
    return geo.cleanup(out)


def plain_zero(font):
    """The small zero's ring: its widest outline with the counter inside it, without the dot."""
    return max(measure.pieces(measure.ink(font, "zero.small")), key=measure.ink_width).dup()


def figures(font, cy):
    """{component name: outline}: each small figure FIGURE_HEIGHT as tall, its ink centred on
    the cell, all on one row: the zero's middle stands at `cy`."""
    small = {name: measure.ink(font, f"{figure}.small") for name, figure in zip(FIGURE_NAMES, FIGURES)}
    small[FIGURE_NAMES[0]] = plain_zero(font)
    _, y0, _, y1 = small[FIGURE_NAMES[0]].boundingBox()
    out = {}
    for name, layer in small.items():
        low = geo.transformed(layer, psMat.scale(1, FIGURE_HEIGHT))
        x0, _, x1, _ = low.boundingBox()
        out[name] = geo.cleanup(geo.moved(low, round(CX - (x0 + x1) / 2),
                                          round(cy - (y0 + y1) / 2 * FIGURE_HEIGHT)))
    return out


def circled(drawn, number):
    """The ring over the number's figures, as references; `drawn` holds the figures' outlines."""
    names = [FIGURE_NAMES[int(digit)] for digit in str(number)]
    if len(names) == 1:
        return Ref((RING_NAME, psMat.identity()), (names[0], psMat.identity()))
    boxes = [drawn[name].boundingBox() for name in names]
    span = sum((x1 - x0) * DOUBLE_WIDTH for x0, _, x1, _ in boxes) + GAP * (len(names) - 1)
    parts, x = [(RING_NAME, psMat.identity())], CX - span / 2
    for name, (x0, _, x1, _) in zip(names, boxes):
        parts.append((name, (DOUBLE_WIDTH, 0, 0, 1, round(x - x0 * DOUBLE_WIDTH), 0)))
        x += (x1 - x0) * DOUBLE_WIDTH + GAP
    return Ref(*parts)


def filled(drawn, white):
    """The white circled number `white` (a Ref) as a black one: the ring filled in, with the
    figures cut out of it where the white one places them."""
    (ring_name, _), *placed = white.parts
    out = geo.outer(drawn[ring_name])
    for name, matrix in placed:
        out += geo.holes(geo.transformed(drawn[name], matrix))
    return geo.cleanup(out)


def build(font):
    """Every glyph: code point (or a component's name) -> outline layer, or Ref for a glyph
    made of references."""
    out = {RING_NAME: ring(font)}
    _, y0, _, y1 = out[RING_NAME].boundingBox()
    out.update(figures(font, (y0 + y1) / 2))
    by_number = {}
    for code, number in WHITE.items():
        out[code] = by_number[number] = circled(out, number)
    for code, number in BLACK.items():
        out[code] = filled(out, by_number[number])
    return out


def glyph_for(font, key):
    """The glyph at a code point, or with a name for a component, created if missing."""
    if key in font:
        return font[key]
    if not isinstance(key, str):
        return font.createChar(key, f"uni{key:04X}")
    glyph = font.createChar(-1, key)
    font.encoding = "UnicodeBmp"  # an unencoded glyph switches the font to a Custom encoding
    return glyph


def add_glyphs(font, outlines):
    for key, drawn in outlines.items():
        glyph = glyph_for(font, key)
        glyph.references = ()
        glyph.foreground = fontforge.layer()
        if isinstance(drawn, Ref):
            # FontForge writes references in reverse order.
            for name, matrix in reversed(drawn.parts):
                glyph.addReference(name, matrix)
        else:
            glyph.foreground = drawn
            glyph.correctDirection()
        glyph.width = ADVANCE
        glyph.autoHint()
    font.encoding = "UnicodeBmp"


def invalid(font):
    """{glyph name: validate() flags} of the circled figures and components that fail
    validate()."""
    return {font[key].glyphname: flags for key in (*CODES, *COMPONENTS)
            if (flags := validation_errors(font[key]))}


if __name__ == "__main__":
    run_generator(__file__, __doc__, lambda font: add_glyphs(font, build(font)), invalid)
