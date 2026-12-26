"""Draw the circled figures into the SFD: ① … ⑳ ⓪ (U+2460–U+2473, U+24EA) and the black
❶ … ❿ ⓫ … ⓴ ⓿ (U+2776–U+277F, U+24EB–U+24F4, U+24FF); and ⓘ (U+24D8), which CLI tools
print before a notice.

Usage: python3 tools/add_circled.py [SFD]

Each takes one cell, as terminals count it, and its ring runs REACH past the cell on each side.
A fallback font's ③ is two cells wide.

A white one is a reference to one ring and to its figures:

- The ring (circle.figure) is ●'s outline WIDTH by HEIGHT, with the same outline inside it for
  the counter, so its stroke is even. It stands on the middle of the capitals, as © does. Held
  to its cell, as Monaspace's is, the only reference's with them, it left the figures too little
  room to read at 13 pt.
- A figure (one.circled …) is the small figure of the superscripts made FIGURE_WIDTH as wide
  and FIGURE_HEIGHT as tall. It centres on the cell, and every figure stands on one row.
- The zero (zero.circled) is the small zero without its dot: in a ring no O stands beside it,
  and the dot would fill the narrowed zero of ⑩ ⑳.
- Two figures are each narrowed, stand apart, and are centred as a pair. The 1s of
  ⑩ … ⑲ are a 1 without a foot (one.footless.circled): with one it is as wide as the second
  figure, and the ten numbers look alike at text sizes.

A black one is its white one filled: the ring's outer outline, with the white one's figures
cut out of it BLACK_WEIGHT heavier. A hole can't be a reference, so each is an outline.

ⓘ is the ring over a component of its own (i.circled), the small i of the superscripts at
LETTER_SCALE: ⁱ grows in the bold and slants in the italic, and ⓘ does neither.

The script owns these glyphs (CODES) and their components (COMPONENTS), and redraws them in
place, so running it again changes nothing but ModificationTime. Run tools/add_marks.py and
tools/add_ligatures.py after it.
"""
import psMat

import lig_geometry as geo
import measure
from project import ADVANCE, invalid_glyphs, run_generator

# code point -> number
WHITE = {**{0x2460 + n - 1: n for n in range(1, 21)}, 0x24EA: 0}
BLACK = {**{0x2776 + n - 1: n for n in range(1, 11)}, **{0x24EB + n - 11: n for n in range(11, 21)},
         0x24FF: 0}
INFORMATION = 0x24D8
CODES = (*WHITE, *BLACK, INFORMATION)
RING_NAME = "circle.figure"
FIGURES = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
FIGURE_NAMES = tuple(f"{figure}.circled" for figure in FIGURES)
FOOTLESS_NAME = "one.footless.circled"
LETTER_NAME = "i.circled"
# unencoded, built into the circled figures and ⓘ
COMPONENTS = (RING_NAME, *FIGURE_NAMES, FOOTLESS_NAME, LETTER_NAME)

DISC = 0x25CF
CX = ADVANCE / 2
# How far the ring runs into the cell on each side. Inside its own cell the figures stay too
# small to read easily, so the circled numbers are an exception to the cell. Ghostty draws them
# whole before a space and fits them into one cell anywhere else, where the figures are still as
# large as in the widest ring that keeps to the cell.
REACH = 70
WIDTH, HEIGHT = ADVANCE + 2 * REACH, 800
RING = 44  # the ring's stroke, about half the stem, as Monaspace's is
# The figures over the small figures: 510 tall, a little over x.
FIGURE_WIDTH, FIGURE_HEIGHT = 1.68, 1.55
LETTER_SCALE = 1.55  # ⓘ's i
# How wide the 1 of ⑩ … ⑲ is over the small 1, the figure after it and each of ⑳'s over one
# alone, and the white between a pair's boxes: as wide as the ring leaves room for, once the
# bold's have grown.
ONE_WIDTH, SECOND_WIDTH, TEEN_GAP = 1.02, 0.667, 40
TWENTY_WIDTH, TWENTY_GAP = 0.595, 28
# {component: (width, height)} over the small figure or letter it is drawn from. The bold's pen
# grows with it (make_bold.py).
SCALES = {**dict.fromkeys(FIGURE_NAMES, (FIGURE_WIDTH, FIGURE_HEIGHT)),
          FOOTLESS_NAME: (ONE_WIDTH, FIGURE_HEIGHT), LETTER_NAME: (LETTER_SCALE, LETTER_SCALE)}
# How much heavier a black one's figures are cut than its white one's are drawn. A screen
# spreads the light round a dark figure, so on a dark background ❸'s read thinner than ③'s.
BLACK_WEIGHT = 18
FOOT = 100  # the small 1's stem is cut at this height, clear of its foot, and drawn down again


def ring(font):
    """●'s outline made WIDTH by HEIGHT, with the same outline RING further in as its counter."""
    disc = measure.ink(font, DISC)
    x0, y0, x1, y1 = disc.boundingBox()
    _, _, _, cap = font["H"].boundingBox()

    def inset(by):
        return geo.centred(geo.transformed(disc, psMat.scale((WIDTH - 2 * by) / (x1 - x0),
                                                             (HEIGHT - 2 * by) / (y1 - y0))),
                           CX, cap / 2)

    out = inset(0)
    out += geo.holes(inset(RING))
    return geo.cleanup(out)


def plain_zero(font):
    """The small zero's ring: its widest outline with the counter inside it, without the dot."""
    return max(measure.pieces(measure.ink(font, "zero.small")), key=measure.ink_width).dup()


def footless_one(font):
    """The small 1 without its foot: its stem runs down to a round end where the foot stood. The
    component is drawn at its width in the numbers, as the TTF would bake a narrowed reference
    into each of them and leave it unused."""
    one = measure.ink(font, "one.small")
    _, y0, _, _ = one.boundingBox()
    [(x0, x1)] = measure.spans_at_y(one, FOOT)
    x, stem = (x0 + x1) / 2, x1 - x0
    return geo.union(geo.trim(one, y0=FOOT - 10), geo.line((x, FOOT), (x, y0 + stem / 2), stem))


def figures(font, cy):
    """{component name: outline}: each small figure at its SCALES, its ink centred on the cell,
    all on one row: the zero's middle stands at `cy`."""
    small = {name: measure.ink(font, f"{figure}.small")
             for name, figure in zip(FIGURE_NAMES, FIGURES)}
    small[FIGURE_NAMES[0]] = plain_zero(font)
    small[FOOTLESS_NAME] = footless_one(font)
    _, y0, _, y1 = small[FIGURE_NAMES[0]].boundingBox()
    out = {}
    for name, layer in small.items():
        tall = geo.transformed(layer, psMat.scale(*SCALES[name]))
        x0, _, x1, _ = tall.boundingBox()
        out[name] = geo.cleanup(geo.moved(tall, round(CX - (x0 + x1) / 2),
                                          round(cy - (y0 + y1) / 2 * FIGURE_HEIGHT)))
    return out


def circled(drawn, number):
    """The ring over the number's figures, as references; `drawn` holds the figures' outlines."""
    names = [FIGURE_NAMES[int(digit)] for digit in str(number)]
    ring_part = (RING_NAME, psMat.identity())
    if len(names) == 1:
        return geo.Ref(ring_part, (names[0], psMat.identity()))
    if number == 20:
        widths, gap = (TWENTY_WIDTH, TWENTY_WIDTH), TWENTY_GAP
    else:
        names = [FOOTLESS_NAME if name == FIGURE_NAMES[1] else name for name in names]
        widths = [1 if name == FOOTLESS_NAME else SECOND_WIDTH for name in names]
        gap = TEEN_GAP
    placed = geo.side_by_side([(drawn[name], width) for name, width in zip(names, widths)],
                              gap, CX)
    return geo.Ref(ring_part, *zip(names, placed))


def filled(drawn, white):
    """The white circled number `white` (a Ref) as a black one: the ring filled in, with the
    figures cut out of it, BLACK_WEIGHT heavier."""
    (ring_name, _), *placed = white.parts
    return geo.knocked_out(drawn[ring_name],
                           [geo.transformed(drawn[name], matrix) for name, matrix in placed],
                           BLACK_WEIGHT)


def information(font, cy):
    """ⓘ and its i, centred in the ring, whose middle is at `cy`."""
    letter = geo.transformed(measure.ink(font, "i.small"), psMat.scale(*SCALES[LETTER_NAME]))
    return {LETTER_NAME: geo.cleanup(geo.centred(letter, CX, cy)),
            INFORMATION: geo.Ref((RING_NAME, psMat.identity()), (LETTER_NAME, psMat.identity()))}


def build(font):
    """Every glyph: code point (or a component's name) -> outline layer, or Ref for a glyph
    made of references."""
    out = {RING_NAME: ring(font)}
    _, y0, _, y1 = out[RING_NAME].boundingBox()
    out.update(figures(font, (y0 + y1) / 2))
    out.update(information(font, (y0 + y1) / 2))
    by_number = {}
    for code, number in WHITE.items():
        out[code] = by_number[number] = circled(out, number)
    for code, number in BLACK.items():
        out[code] = filled(out, by_number[number])
    return out


def invalid(font):
    """{glyph name: validate() flags} of the circled figures and components that fail
    validate()."""
    return invalid_glyphs(font, (*CODES, *COMPONENTS))


if __name__ == "__main__":
    run_generator(__file__, __doc__, lambda font: geo.write_glyphs(font, build(font)), invalid)
