"""Draw the circled figures into the SFD: ① … ⑳ ⓪ (U+2460–U+2473, U+24EA) and the black
❶ … ❿ ⓫ … ⓴ ⓿ (U+2776–U+277F, U+24EB–U+24F4, U+24FF); and ⓘ (U+24D8), which CLI tools
print before a notice.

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
- Two figures are each narrowed, stand apart, and are centred as a pair. The 1s of
  ⑩ … ⑲ are a 1 without a foot (one.footless.circled): with one it is as wide as the second
  figure, and the ten numbers look alike at text sizes.

A black one is its white one filled: the ring's outer outline, with the white one's figures
cut out of it where they stand, as Monaspace's ❶ carries its ①'s figure. A hole can't be a
reference, so each is an outline.

ⓘ is the ring over a component of its own (i.circled), the small i of the superscripts at
LETTER_SCALE: ⁱ grows in the bold and slants in the italic, and ⓘ does neither.

The script owns these glyphs (CODES) and their components (COMPONENTS), and redraws them in
place, so running it again changes nothing but ModificationTime. Run tools/add_marks.py and
tools/add_ligatures.py after it.
"""
import psMat

import lig_geometry as geo
import measure
from project import ADVANCE, SYMBOL_SIDE, invalid_glyphs, run_generator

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
DIAMETER = ADVANCE - 2 * SYMBOL_SIDE  # 0.95 of the cell; Monaspace's ring takes 0.97 of its own
# The ring's stroke: ◦'s, about half a stem. Monaspace's ring is 0.47 of its stem, and its
# circled figures' strokes are 0.43 to 0.54 of it.
RING = 46
# The figures' height over the small figures': 270, 0.47 of the ring's height, as Monaspace's
# are (287 in 606). The small figures whole, 0.58, are the size a CJK fallback font draws.
FIGURE_HEIGHT = 0.82
LETTER_SCALE = 0.95  # ⓘ's i, taller than the figures: its dot needs the height
# How wide each of two figures is over one alone, and the white between their boxes. ⑩ … ⑲:
# the 1 is 101 wide beside 178 to 188, as Monaspace's is 103 beside 173 to 190, and the pair
# keeps 48 or more from the ring, room the bold's figures grow into. ⑳: two wide figures, which
# keep 29 (Monaspace's 24). Monaspace's figures stand 33 (⑳) to 58 (⑪) apart at our cell.
ONE_WIDTH, SECOND_WIDTH, TEEN_GAP = 0.81, 0.86, 40
TWENTY_WIDTH, TWENTY_GAP = 0.80, 33
FOOT = 100  # the small 1's stem is cut at this height, clear of its foot, and drawn down again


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


def footless_one(font):
    """The small 1 without its foot, ONE_WIDTH as wide: its stem runs down to a round end where
    the foot stood. Drawn at its width, as the TTF would bake a narrowed reference into each
    number and leave this component unused."""
    one = measure.ink(font, "one.small")
    _, y0, _, _ = one.boundingBox()
    [(x0, x1)] = measure.spans_at_y(one, FOOT)
    x, stem = (x0 + x1) / 2, x1 - x0
    whole = geo.union(geo.trim(one, y0=FOOT - 10), geo.line((x, FOOT), (x, y0 + stem / 2), stem))
    return geo.transformed(whole, psMat.scale(ONE_WIDTH, 1))


def figures(font, cy):
    """{component name: outline}: each small figure FIGURE_HEIGHT as tall, its ink centred on
    the cell, all on one row: the zero's middle stands at `cy`."""
    small = {name: measure.ink(font, f"{figure}.small")
             for name, figure in zip(FIGURE_NAMES, FIGURES)}
    small[FIGURE_NAMES[0]] = plain_zero(font)
    small[FOOTLESS_NAME] = footless_one(font)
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
    figures cut out of it where the white one places them."""
    (ring_name, _), *placed = white.parts
    return geo.knocked_out(drawn[ring_name],
                           [geo.transformed(drawn[name], matrix) for name, matrix in placed])


def information(font, cy):
    """ⓘ and its i, centred in the ring, whose middle is at `cy`."""
    letter = geo.transformed(measure.ink(font, "i.small"), psMat.scale(LETTER_SCALE))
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
