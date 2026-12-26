"""Draw the math signs into the SFD: the rest of Mathematical Operators (U+2200–U+22FF), and
the brackets, long arrows, double-struck letters and other signs that math text puts beside
them, with the pieces of brackets and integrals taller than a line.

Usage: python3 tools/add_math.py [SFD]

Most signs are built from few parts, so a family reads as one:

- A relation is a stack (stack()) of a head (lesser(), precedes(), subset(), square(), the
  triangle()), the bars of ≡ and the font's own ~, centred on the math axis. Its opposite is
  it turned 180° or mirrored, and its negation is it under a slash of ≠'s lean (negated()).
- ⊕ … ⊝ are ○ and ⊞ … ⊡ are ☐ with a sign inside, as ⊙ and ⊘ are.
- The large ⋀ ⋁ ⋂ ⋃ stand as tall as ∑ and ∏, and ∐ is ∏ turned.
- ⌈ ⌉ ⌊ ⌋ are [ without its foot; ⟦ ⟪ ⦃ … are drawn as tall as [.
- The pieces of tall brackets and integrals (bracket_pieces()) have │'s stem and reach, so they
  join across lines as it does.
- The long arrows take the smaller heads of ↔ and ⇔, so their shafts look longer than →'s.
- ℂ ℍ ℕ ℙ ℚ ℝ ℤ ⅀ are drawn in a light stroke, DOUBLE, with one stroke doubled.

The script owns these glyphs (CODES), and redraws them in place, so running it again changes
nothing but ModificationTime. Run tools/add_marks.py and tools/add_ligatures.py after it.
"""
import itertools
import math

import fontforge
import psMat

import lig_geometry as geo
import measure
from add_box_drawing import BOTTOM, LIGHT, TOP
from project import ADVANCE, AXIS, invalid_glyphs, run_generator

CX = ADVANCE / 2
STROKE = 80      # between the ≡ bars' 75 and <'s 84
DENSE = 68       # where three strokes or more share a height or a width
DOUBLE = 50      # the double-struck letters' stroke; 55 of white between a doubled one's
DOUBLED = 105    # from one stroke of a double to the other
HALF = 180       # a relation's reach to each side of CX, to its strokes' middle
GAP = 66         # between the parts of a stack; ≈'s waves keep 69 or more
LEAN = 0.5       # ≠'s slash: this far across for each unit up
STEEP = 0.3      # a slash through ~, so it crosses the wave's fall and runs along neither rise
BIG = (-172, 670)      # the foot and top of ∑ and ∏
TALL = (-145, 800)     # and of [ ]
CAP = 668
DOT = 108        # ⋯'s dots
OVERLINE = 790   # ‾'s middle, over the letters, as high as Maple Mono's


def path(start, *steps, closed=False):
    """An open contour from `start`: each step a point to run straight to, or three, a cubic's
    two handles and its end."""
    contour = fontforge.contour()
    contour.moveTo(*start)
    for step in steps:
        if isinstance(step[0], tuple):
            contour.cubicTo(*step)
        else:
            contour.lineTo(*step)
    contour.closed = closed
    return contour


def arc(cx, cy, rx, ry, start, end):
    """The path along an ellipse from `start` to `end`, in degrees."""
    count = math.ceil(abs(end - start) / 45)
    step = math.radians((end - start) / count)
    k = 4 / 3 * math.tan(step / 4)

    def at(angle, along=0):
        return (cx + rx * (math.cos(angle) - along * math.sin(angle)),
                cy + ry * (math.sin(angle) + along * math.cos(angle)))
    angles = [math.radians(start) + i * step for i in range(count + 1)]
    return path(at(angles[0]), *((at(a, k), at(b, -k), at(b)) for a, b in itertools.pairwise(angles)))


def drawn(*paths, stroke=STROKE):
    """The paths stroked with round ends and corners, as one outline. A path that closes or
    crosses itself keeps its counters."""
    strokes = []
    for each in paths:
        layer = fontforge.layer()
        layer += each
        strokes.append(geo.as_ring(layer.stroke("circular", stroke, "round", "round")))
    return geo.union(*strokes)


def lines(*segments, stroke=STROKE):
    return geo.union(*(geo.line(a, b, stroke) for a, b in segments))


def closed(points, stroke=STROKE):
    """The outline of a polygon with round corners: a ring."""
    return drawn(path(points[0], *points[1:], closed=True), stroke=stroke)


def loop(cx, cy, rx, ry, stroke):
    """An ellipse's ring, `rx` and `ry` to the stroke's middle."""
    def disc(by):
        unit = geo.circle(0, 0, 100)
        return geo.transformed(unit, (((rx + by) / 100), 0, 0, (ry + by) / 100, cx, cy))
    out = disc(stroke / 2)
    out += geo.holes(disc(-stroke / 2))
    return out


def scaled(layer, sx, sy=None):
    """`layer` scaled about the middle of its box."""
    x0, y0, x1, y1 = layer.boundingBox()
    return geo.transformed(layer, geo.about(psMat.scale(sx, sx if sy is None else sy),
                                            (x0 + x1) / 2, (y0 + y1) / 2))


def spun(layer, degrees):
    x0, y0, x1, y1 = layer.boundingBox()
    return geo.transformed(layer, geo.about(psMat.rotate(math.radians(degrees)),
                                            (x0 + x1) / 2, (y0 + y1) / 2))


def height(layer):
    _, y0, _, y1 = layer.boundingBox()
    return y1 - y0


def merged(*layers):
    """Layers that don't touch, as one."""
    out = fontforge.layer()
    for layer in layers:
        out += layer.dup()
    return out


def stack(*parts, gap=GAP, centre=AXIS):
    """The parts, top first, `gap` apart, centred as one on `centre` and each on CX."""
    y = centre + (sum(map(height, parts)) + gap * (len(parts) - 1)) / 2
    out = []
    for part in parts:
        out.append(geo.centred(part, CX, y - height(part) / 2))
        y -= height(part) + gap
    return out


def stacked(*parts, **options):
    return merged(*stack(*parts, **options))


def slash(cx, cy, reach, stroke=STROKE, lean=LEAN):
    """A stroke through (cx, cy) that ends `reach` over and under it, leaning as ≠'s slash
    does, or steeper where that would take it out of the cell."""
    across = min(lean * reach, 175)
    return geo.line((cx - across, cy - reach), (cx + across, cy + reach), stroke)


def negated(layer, over=62, stroke=STROKE, cx=CX, lean=LEAN):
    """The sign under a slash that ends `over` past its top and foot."""
    _, y0, _, y1 = layer.boundingBox()
    reach = (y1 - y0) / 2 + over - stroke / 2
    return geo.union(layer, slash(cx, (y0 + y1) / 2, reach, stroke, lean))


def flipped(layer):
    return geo.mirrored_x(layer, CX)


def turned(layer, cy=AXIS):
    return geo.transformed(layer, geo.turned(CX, cy))


# The heads, each centred on (CX, AXIS), pointing or opening as < and ⊂ do, `tall` over all.

def lesser(tall=440, half=HALF, stroke=84):
    y = (tall - stroke) / 2
    return drawn(path((CX + half, AXIS + y), (CX - half, AXIS), (CX + half, AXIS - y)),
                 stroke=stroke)


def precedes(tall=440, half=HALF, stroke=STROKE):
    y = (tall - stroke) / 2

    def arm(up):
        return path((CX - half, AXIS), ((CX - half * 0.1, AXIS + up * y * 0.1),
                                        (CX + half * 0.7, AXIS + up * y * 0.35),
                                        (CX + half, AXIS + up * y)))
    return drawn(arm(1), arm(-1), stroke=stroke)


def subset(tall=430, half=HALF, stroke=STROKE):
    y = (tall - stroke) / 2
    x0, x1 = CX - half, CX + half
    bend = min(y, half * 1.1)
    k = 0.5523 * bend
    return drawn(path((x1, AXIS + y), (x0 + bend, AXIS + y),
                      ((x0 + bend - k, AXIS + y), (x0, AXIS + 0.5523 * y), (x0, AXIS)),
                      ((x0, AXIS - 0.5523 * y), (x0 + bend - k, AXIS - y), (x0 + bend, AXIS - y)),
                      (x1, AXIS - y)), stroke=stroke)


def square(tall=430, half=HALF, stroke=STROKE):
    y = (tall - stroke) / 2
    x0, x1 = CX - half, CX + half
    return drawn(path((x1, AXIS + y), (x0, AXIS + y), (x0, AXIS - y), (x1, AXIS - y)),
                 stroke=stroke)


def triangle(tall=430, half=HALF, stroke=STROKE):
    y = (tall - stroke) / 2
    return closed([(CX - half, AXIS), (CX + half, AXIS + y), (CX + half, AXIS - y)], stroke)


def element(tall=490, half=HALF, stroke=STROKE):
    return geo.union(subset(tall, half, stroke),
                     geo.line((CX - half, AXIS), (CX + half, AXIS), stroke))


def nested(count, step, tall, half, stroke):
    """`count` < one in another, `step` from tip to tip, their arms parallel and their open ends
    level."""
    rise = (tall - stroke) / 2 / (2 * half)  # up for each unit across
    out = []
    for i in range(count):
        inner = half - i * step / 2
        out.append(geo.moved(lesser(4 * inner * rise + stroke, inner, stroke), i * step / 2, 0))
    return merged(*out)


class Parts:
    """The parts taken from the font's own glyphs."""

    def __init__(self, font):
        self.font = font
        self.bar = geo.centred(sorted(measure.pieces(self.ink("≡")),
                                      key=lambda p: p.boundingBox()[1])[1], CX, AXIS)
        self.wave = geo.centred(self.ink("~"), CX, AXIS)
        self.equal = geo.centred(self.ink("="), CX, AXIS)
        self.period = self.ink(".")

    def ink(self, char):
        return measure.ink(self.font, ord(char) if len(char) == 1 else char)

    def ref(self, char, matrix=None):
        return geo.Ref((self.font[ord(char)].glyphname, matrix or psMat.identity()))

    def dot(self, x, y, across=DOT):
        x0, _, x1, _ = self.period.boundingBox()
        return geo.centred(scaled(self.period, across / (x1 - x0)), x, y)

    def rule(self, half, y=AXIS, x=CX):
        """A bar of ≡ `half` long to each side of x."""
        x0, _, x1, _ = self.bar.boundingBox()
        layer = geo.stretch_span(self.bar, x0 + 90, x1 - 90, 2 * half - (x1 - x0))
        return geo.centred(layer, x, y)

    def letters(self, text, tall, across, heavier):
        """Small letters set `across` wide in all and `tall` high, their strokes thickened."""
        inks = [self.ink(char) for char in text]
        top = max(layer.boundingBox()[3] for layer in inks)
        out, width = [], across / len(text)
        for i, layer in enumerate(inks):
            x0, _, x1, _ = layer.boundingBox()
            small = geo.transformed(layer, psMat.scale(min(tall / top, width * 0.74 / (x1 - x0)),
                                                       tall / top))
            grown = geo.clockwise(small.stroke("circular", heavier, "round", "round"))
            _, y0, _, y1 = small.boundingBox()
            out.append(geo.centred(geo.union(small, grown),
                                   CX - across / 2 + width * (i + 0.5), (y0 + y1) / 2))
        return merged(*out)


def relations(p):
    """The stacks: orderings, tildes, equals signs and their negations."""
    bar, wave = p.bar, p.wave
    back = flipped(wave)
    out = {"∼": p.ref("~"), "∽": back}
    # Tildes.
    out["≁"] = negated(wave, 120, lean=STEEP)
    out["≂"], out["≃"] = stacked(bar, wave), stacked(wave, bar)
    out["⋍"] = stacked(back, bar)
    out["≄"] = negated(out["≃"], 70, 70, lean=STEEP)
    out["≅"], out["≌"] = stacked(wave, bar, bar), stacked(back, bar, bar)
    out["≇"] = negated(out["≅"], 60, 66, cx=CX + 2, lean=STEEP)
    parts = stack(wave, bar, bar)
    out["≆"] = merged(parts[0], struck(*parts[1:]))
    almost = p.ink("≈")
    out["≉"] = negated(almost, 70, 70, lean=STEEP)
    flat = scaled(wave, 1, 0.76)  # flatter, so three keep the white between ≈'s two
    out["≋"] = merged(*(geo.moved(flat, 0, dy) for dy in (208, 0, -208)))
    out["≊"] = geo.centred(merged(*(geo.moved(flat, 0, dy) for dy in (208, 0)),
                                  geo.moved(bar, 0, -190)), CX, AXIS)
    out["≀"] = spun(wave, 90)
    out["∻"] = merged(wave, p.dot(CX, AXIS + 215), p.dot(CX, AXIS - 215))
    # Equals signs with something on, over or in them.
    equal = p.equal
    top = equal.boundingBox()[3]
    foot = equal.boundingBox()[1]
    dot_up, dot_down = top + 62 + DOT / 2, foot - 62 - DOT / 2
    out["≐"] = merged(equal, p.dot(CX, dot_up))
    out["≑"] = merged(equal, p.dot(CX, dot_up), p.dot(CX, dot_down))
    out["≒"] = merged(equal, p.dot(CX - 150, dot_up), p.dot(CX + 150, dot_down))
    out["≓"] = merged(equal, p.dot(CX + 150, dot_up), p.dot(CX - 150, dot_down))
    colon = [p.dot(105, AXIS + 104, 118), p.dot(105, AXIS - 104, 118)]
    out["≔"] = merged(*colon, *(p.rule(160, AXIS + dy, 390) for dy in (104, -104)))
    out["≕"] = flipped(out["≔"])
    ring = loop(CX, AXIS, 68, 68, 54)
    out["≖"] = geo.union(merged(*(p.rule(215, AXIS + dy) for dy in (150, -150))),
                         loop(CX, AXIS, 122, 122, 62))
    over = {"≗": ring, "≘": drawn(arc(CX, 0, 130, 110, 160, 20), stroke=64),
            "≙": drawn(path((205, 0), (300, 130), (395, 0)), stroke=66),
            "≚": drawn(path((205, 130), (300, 0), (395, 130)), stroke=66),
            "≛": scaled(p.ink("★"), 0.42),
            "≜": closed([(180, 0), (300, 190), (420, 0)], 54),
            "≝": p.letters("def", 190, 440, 12), "≞": p.letters("m", 230, 400, 8),
            "≟": p.letters("?", 230, 170, 18)}
    for char, mark in over.items():
        _, y0, _, y1 = mark.boundingBox()
        out[char] = merged(equal, geo.centred(mark, CX, top + 54 + (y1 - y0) / 2))
    same = p.ink("≡")
    out["≢"] = negated(same, 56)
    out["≣"] = merged(*(geo.moved(bar, 0, dy) for dy in (225, 75, -75, -225)))
    # Dots beside, over and round a minus.
    minus = geo.centred(p.ink("−"), CX, AXIS)
    out["∸"] = merged(minus, p.dot(CX, AXIS + 160, 130))
    out["∹"] = merged(p.rule(150, AXIS, 200), p.dot(470, AXIS + 118, 130),
                      p.dot(470, AXIS - 118, 130))
    out["∺"] = merged(minus, *(p.dot(CX + x, AXIS + y, 120)
                               for x in (-130, 130) for y in (-165, 165)))
    return out


# Each sign that points or opens left -> the one that does so right.
OPPOSITE = dict(zip("≮≰≦≨≲≴⋦⪅≶≸⋚⋜⋖≪⋘⩽⪡⫷⩹⪦≺⊀≼⋠⋞≾⋨⪯⪻⊲⊴⋪⋬⩤⊂⊏⊄⊆⊈⊊⊑⋢⋤⋐",
                    "≯≱≧≩≳≵⋧⪆≷≹⋛⋝⋗≫⋙⩾⪢⫸⩺⪧≻⊁≽⋡⋟≿⋩⪰⪼⊳⊵⋫⋭⩥⊃⊐⊅⊇⊉⊋⊒⋣⋥⋑"))


def orderings(p, face):
    """{sign that points left: its outline}, every head turned by `face`: as it is for the signs
    of OPPOSITE that point left, flipped() for those that point right. The slashes and the
    waves lean one way in both."""
    out, bar, wave, low_wave = {}, p.bar, p.wave, scaled(p.wave, 1, 0.82)

    def short_slashed(head, *below):
        head, *below = stack(face(head), *below)
        return merged(head, struck(*below))
    # < over a bar, two bars, a tilde, or its opposite.
    less = face(geo.centred(p.ink("<"), CX, AXIS))
    mid, low = lesser(330), lesser(270, stroke=78)
    out["≮"] = negated(less, 48)
    out["≰"] = negated(face(geo.centred(p.ink("≤"), CX, AXIS)), 48, cx=CX + 18)  # so no pinhole
    out["≦"] = stacked(face(mid), bar, bar)
    out["≨"] = short_slashed(mid, bar, bar)
    out["≲"] = stacked(face(mid), wave)
    out["≴"] = negated(out["≲"], 44, 70, lean=STEEP)
    out["⋦"] = short_slashed(mid, wave)
    out["⪅"] = stacked(face(low), low_wave, low_wave, gap=30)
    out["≶"] = stacked(face(lesser(300)), face(flipped(lesser(300))))
    out["≸"] = negated(out["≶"], 34)
    out["⋚"] = stacked(face(low), bar, face(flipped(low)), gap=52)
    out["⋜"] = stacked(bar, face(lesser(400)), gap=60)
    out["⋖"] = merged(less, face(p.dot(CX + 130, AXIS, 120)))
    out["≪"] = face(merged(*(geo.moved(lesser(430, 95, STROKE), dx, 0) for dx in (-100, 100))))
    out["⋘"] = face(merged(*(geo.moved(lesser(420, 80, 54), dx, 0)
                             for dx in (-136, 0, 136))))
    out["⩽"] = face(geo.centred(merged(
        drawn(path((CX + HALF, 520), (CX - HALF, 350), (CX + HALF, 180)), stroke=84),
        geo.line((CX - HALF, 180), (CX + HALF, 10), STROKE)), CX, AXIS))
    out["⪡"] = face(nested(2, 205, 560, 205, 60))
    out["⫷"] = face(nested(3, 152, 620, 218, 46))
    out["⩹"] = merged(less, face(loop(CX + 135, AXIS, 55, 55, 50)))
    out["⪦"] = face(drawn(path((CX + 60, AXIS + 150), (CX - HALF, AXIS), (CX + 60, AXIS - 150),
                               ((CX + 230, AXIS - 120), (CX + 230, AXIS + 120),
                                (CX + 60, AXIS + 150)))))
    # ≺, alone and with a curve, a bar or a tilde under it.
    under = path((CX - HALF, AXIS - 145), ((CX - 20, AXIS - 155), (CX + 120, AXIS - 200),
                                           (CX + HALF, AXIS - 345)))
    curved = geo.centred(merged(precedes(400), drawn(under)), CX, AXIS)
    out["≺"] = face(precedes())
    out["⊀"] = negated(out["≺"], cx=CX + 5)  # as for ≇, in the italic
    out["≼"] = face(curved)
    out["⋠"] = negated(out["≼"], 20)
    out["⋞"] = face(geo.mirrored_y(curved, AXIS))
    out["≾"] = stacked(face(precedes(340)), wave)
    out["⋨"] = short_slashed(precedes(340), wave)
    out["⪯"] = stacked(face(precedes(400)), bar)
    out["⪻"] = face(merged(*(geo.moved(precedes(430, 85, 62), dx, 0)
                             for dx in (-115, 115))))
    # ⊲.
    out["⊲"] = face(triangle(420))
    out["⊴"] = stacked(face(triangle(390)), bar)
    out["⋪"] = negated(out["⊲"])
    out["⋬"] = negated(out["⊴"], 40)
    out["⩤"] = face(geo.union(triangle(500, 200, 74),
                              geo.line((CX - 200, AXIS), (CX + 200, AXIS), 66)))
    # ⊂ and ⊏.
    for head, (plain, no, one, not_one, some) in (subset, "⊂⊄⊆⊈⊊"), (square, "⊏ ⊑⋢⋤"):
        out[plain] = face(head())
        if no != " ":
            out[no] = negated(out[plain])
        out[one] = stacked(face(head(390)), bar)
        out[not_one] = negated(out[one], 40)
        out[some] = short_slashed(head(390), bar)
    out["⋐"] = face(merged(subset(520, 195, DENSE),
                             geo.moved(subset(230, 122, DENSE), 73, 0)))
    return out


def elements(p):
    """∈ and its kin, and ∋'s, which are theirs turned."""
    out = {"∈": element(), "∊": element(360, 145, 70)}
    out["∉"] = negated(out["∈"], 50)
    whole, small = out["∈"], out["∊"]
    x0, x1 = CX - HALF, CX + HALF
    tick = geo.line((x1 - 5, AXIS - 65), (x1 - 5, AXIS + 65), 60)
    reach = geo.line((x0 - 95, AXIS), (x0, AXIS), STROKE)
    shifted = geo.moved(element(490, 150), 45, 0)
    out["⋲"] = geo.union(shifted, geo.moved(reach, 40, 0))
    out["⋳"] = geo.union(element(540), tick)
    out["⋴"] = geo.union(element(400, 150, 64), geo.line((CX + 145, AXIS - 50),
                                                         (CX + 145, AXIS + 50), 48))
    out["⋵"] = stacked(p.dot(CX, 0), element(470))
    out["⋶"] = stacked(p.bar, element(470))
    out["⋷"] = stacked(p.rule(170), small)
    out["⋸"] = stacked(element(470), p.bar)
    inner = [geo.line((x0, AXIS + dy), (x1, AXIS + dy), DENSE) for dy in (-75, 75)]
    out["⋹"] = geo.union(subset(530, HALF, DENSE), *inner)
    out["⋿"] = geo.union(square(520), geo.line((x0, AXIS), (x1, AXIS), STROKE))
    for left, right in zip("∈∊⋲⋳⋴", "∋∍⋺⋻⋼"):
        out[right] = geo.Ref((f"uni{ord(left):04X}", geo.turned(CX, AXIS)))
    out["∌"] = negated(turned(whole), 50)
    out["⋽"], out["⋾"] = stacked(p.bar, turned(element(470))), stacked(p.rule(170), turned(small))
    return out


def struck(*parts):
    """The parts, stacked already, under one slash of their own, which keeps clear of the head
    over them."""
    _, y0, _, _ = parts[-1].boundingBox()
    _, _, _, y1 = parts[0].boundingBox()
    return geo.union(merged(*parts), slash(CX, (y0 + y1) / 2 - 18, (y1 - y0) / 2 + 14, 70))


def operators(p):
    """Set, logic and lattice signs, and the signs drawn inside ○ and ☐."""
    out = {}
    y0, y1 = AXIS - 200, AXIS + 200  # the ends of a stroke 480 tall

    def cup(half, low, high, stroke):
        k = 0.5523 * half
        bend = low + half
        return drawn(path((CX - half, high), (CX - half, bend),
                          ((CX - half, bend - k), (CX - k, low), (CX, low)),
                          ((CX + k, low), (CX + half, bend - k), (CX + half, bend)),
                          (CX + half, high)), stroke=stroke)

    def box(half, low, high, stroke):
        return drawn(path((CX - half, high), (CX - half, low), (CX + half, low),
                          (CX + half, high)), stroke=stroke)

    def vee(half, low, high, stroke=84):
        return drawn(path((CX - half, high), (CX, low), (CX + half, high)), stroke=stroke)

    def over(char, base, big=False):
        middle = sum(BIG) / 2 if big else AXIS
        out[char] = geo.Ref((f"uni{ord(base):04X}", geo.turned(CX, middle)))
    out["∪"], out["⊔"], out["∨"] = cup(180, y0, y1, 84), box(180, y0, y1, STROKE), vee(180, y0, y1)
    for char, base in zip("∩⊓∧", "∪⊔∨"):
        over(char, base)
    low, high = BIG[0] + 45, BIG[1] - 45
    out["⋃"], out["⨆"], out["⋁"] = (cup(200, low, high, 90), box(200, low, high, 90),
                                    vee(205, low, high, 90))
    for char, base in zip("⋂⨅⋀", "⋃⨆⋁"):
        over(char, base, big=True)
    plus = [((CX - 78, 300), (CX + 78, 300)), ((CX, 222), (CX, 378))]
    tall = cup(200, -30, 560, 74)
    out["⊎"] = merged(tall, lines(*plus, stroke=62))
    out["⊍"] = merged(tall, p.dot(CX, 300, 120))
    out["⊌"] = merged(tall, lines(((CX - 85, 300), (CX + 85, 300)),
                                  ((CX - 85, 300), (CX - 25, 360)),
                                  ((CX - 85, 300), (CX - 25, 240)), stroke=54))
    out["⨄"] = merged(cup(205, low, high, 82), geo.moved(lines(*plus, stroke=66), 0, -40))
    out["⋓"] = merged(cup(200, AXIS - 215, AXIS + 215, DENSE),
                      cup(68, AXIS - 78, AXIS + 215, DENSE))
    over("⋒", "⋓")
    out["⋔"] = geo.union(turned(cup(185, y0, y1 - 30, STROKE)),
                         geo.line((CX, y0), (CX, AXIS + 285), STROKE))
    out["⊻"], out["⊽"] = stacked(vee(170, 0, 330), p.bar), stacked(p.bar, vee(170, 0, 330))
    over("⊼", "⊻")
    out["⋎"] = drawn(path((CX - 185, y1), ((CX - 85, y1 - 130), (CX - 10, AXIS - 20), (CX, y0)),
                          ((CX + 10, AXIS - 20), (CX + 85, y1 - 130), (CX + 185, y1))))
    over("⋏", "⋎")
    out["⨿"] = geo.union(box(150, AXIS - 200, AXIS + 200, STROKE),
                         lines(((CX - 215, AXIS - 200), (CX + 215, AXIS - 200)),
                               ((CX - 215, AXIS + 200), (CX - 85, AXIS + 200)),
                               ((CX + 85, AXIS + 200), (CX + 215, AXIS + 200)), stroke=STROKE))
    # In ○ and ☐, from ring to ring as ⊘'s slash.
    ring, frame = p.ink("○"), p.ink("☐")
    [(_, inner), *_] = measure.spans_at_y(ring, AXIS)
    [(_, wall), *_] = measure.spans_at_y(frame, AXIS)
    r, w = CX - inner + 20, CX - wall + 20
    across, up = ((CX - r, AXIS), (CX + r, AXIS)), ((CX, AXIS - r), (CX, AXIS + r))
    d = (CX - inner) * math.sqrt(0.5) + 20
    out["⊕"] = geo.union(ring, lines(across, up, stroke=78))
    out["⊖"] = geo.union(ring, lines(across, stroke=78))
    out["⊗"] = geo.union(ring, lines(((CX - d, AXIS - d), (CX + d, AXIS + d)),
                                     ((CX - d, AXIS + d), (CX + d, AXIS - d)), stroke=78))
    out["⊚"] = merged(ring, loop(CX, AXIS, 77, 77, 48))  # between ⊙'s dot and ◎'s ring
    # Three spokes from ring to ring: at text sizes a free asterisk reads as ⊙'s dot.
    out["⊛"] = geo.union(ring, lines(*(((CX - r * math.cos(turn), AXIS - r * math.sin(turn)),
                                        (CX + r * math.cos(turn), AXIS + r * math.sin(turn)))
                                       for turn in map(math.radians, (30, 90, 150))), stroke=56))
    out["⊜"] = merged(ring, *(p.rule(100, AXIS + dy) for dy in (68, -68)))
    out["⊝"] = merged(ring, p.rule(100))
    out["⊞"] = geo.union(frame, lines(((CX - w, AXIS), (CX + w, AXIS)),
                                      ((CX, AXIS - w), (CX, AXIS + w)), stroke=76))
    out["⊟"] = geo.union(frame, lines(((CX - w, AXIS), (CX + w, AXIS)), stroke=76))
    e = w - 8
    out["⊠"] = geo.union(frame, lines(((CX - e, AXIS - e), (CX + e, AXIS + e)),
                                      ((CX - e, AXIS + e), (CX + e, AXIS - e)), stroke=72))
    out["⊡"] = geo.Ref((p.font[ord("☐")].glyphname, psMat.identity()),
                       (p.font[ord("∙")].glyphname, psMat.identity()))
    for large, usual in zip("⨀⨂⨁⨝", "⊙⊗⊕⋈"):
        out[large] = geo.Ref((f"uni{ord(usual):04X}", psMat.identity()))
    # Turnstiles.
    a, b = AXIS - 235, AXIS + 235
    stem = {x: ((x, a), (x, b)) for x in (90, 110, 205, 225, 320)}
    out["⊢"] = lines(stem[110], ((110, AXIS), (505, AXIS)))
    out["⊤"] = lines(((95, b), (505, b)), ((CX, a), (CX, b)))
    out["⊺"] = lines(((130, b), (470, b)), ((CX, -130), (CX, b)))
    out["⊦"] = lines(((175, AXIS - 165), (175, AXIS + 165)), ((175, AXIS), (440, AXIS)))
    out["⊧"] = lines(((175, AXIS - 200), (175, AXIS + 200)), ((175, AXIS - 72), (440, AXIS - 72)),
                     ((175, AXIS + 72), (440, AXIS + 72)), stroke=74)
    out["⊨"] = lines(stem[110], ((110, AXIS - 78), (505, AXIS - 78)),
                     ((110, AXIS + 78), (505, AXIS + 78)))
    out["⊩"] = lines(stem[90], stem[225], ((225, AXIS), (510, AXIS)), stroke=76)
    out["⊪"] = lines(((70, a), (70, b)), ((190, a), (190, b)), ((310, a), (310, b)),
                     ((310, AXIS), (530, AXIS)), stroke=66)
    out["⊫"] = lines(stem[90], stem[225], ((225, AXIS - 78), (510, AXIS - 78)),
                     ((225, AXIS + 78), (510, AXIS + 78)), stroke=74)
    for plain, no, cx in ("⊢", "⊬", 362), ("⊨", "⊭", 362), ("⊩", "⊮", 402), ("⊫", "⊯", 402):
        out[no] = negated(out[plain], 40, 72, cx)
    over("⊣", "⊢")
    over("⊥", "⊤")
    out["⟂"] = geo.Ref((f"uni{ord('⊥'):04X}", psMat.identity()))
    # Products and joins.
    s, t = 205, 165
    tie = [(CX - s, AXIS - t), (CX - s, AXIS + t), (CX + s, AXIS - t), (CX + s, AXIS + t)]
    out["⋈"] = closed(tie, 76)
    out["⋉"] = drawn(path((CX + s, AXIS + t), tie[0], tie[1], (CX + s, AXIS - t)), stroke=76)
    out["⋋"] = lines((tie[1], tie[2]), (tie[0], (CX, AXIS)))
    over("⋊", "⋉")
    out["⋌"] = flipped(out["⋋"])
    x = 150
    out["⋇"] = merged(lines(((CX - x, AXIS - x), (CX + x, AXIS + x)),
                            ((CX - x, AXIS + x), (CX + x, AXIS - x)),
                            ((CX - 205, AXIS), (CX + 205, AXIS)), stroke=DENSE),
                      p.dot(CX, AXIS + 200, 104), p.dot(CX, AXIS - 200, 104))
    return out


def singles(p):
    """The signs that stand alone: roots, integrals, angles, dots, fractions and the like."""
    out = {}
    out["∁"] = drawn(path((445, 520), ((445, 600), (380, 628), (310, 628)),
                          ((190, 628), (155, 520), (155, 334)), ((155, 148), (190, 40), (310, 40)),
                          ((380, 40), (445, 68), (445, 148))), stroke=86)
    out["∎"] = drawn(path((170, 20), (170, 480), (430, 480), (430, 20), closed=True), stroke=40)
    out["∎"] = geo.outer(out["∎"])
    _, bottom, _, top = p.ink("∏").boundingBox()
    out["∐"] = p.ref("∏", geo.turned(CX, (bottom + top) / 2))
    _, bottom, _, top = p.ink("±").boundingBox()
    out["∓"] = p.ref("±", geo.turned(CX, AXIS))
    out["∔"] = merged(scaled(geo.moved(p.ink("+"), 0, -50), 0.94), p.dot(CX, 540, 120))
    out["∕"], out["⧸"] = p.ref("/"), p.ref("/")
    out["⧹"] = p.ref("\\")
    out["∖"] = lines(((150, 490), (450, 48)), stroke=84)
    a0, b0, a1, b1 = p.ink("*").boundingBox()
    out["∗"] = p.ref("*", psMat.translate(0, round(AXIS - (b0 + b1) / 2)))
    out["∘"] = loop(CX, AXIS, 100, 100, 72)
    _, b0, _, b1 = p.period.boundingBox()
    mid = (b0 + b1) / 2

    def dots(*places):
        return geo.Ref(*((p.font[ord(".")].glyphname,
                          psMat.translate(round(x - CX) - 1, round(AXIS + y - mid)))
                         for x, y in places))
    out["⋅"] = dots((CX, 0))
    out["∶"] = dots((CX, 135), (CX, -135))
    out["∷"] = dots((165, 135), (435, 135), (165, -135), (435, -135))
    a0, b0, a1, b1 = p.ink("∴").boundingBox()
    out["∵"] = p.ref("∴", geo.turned((a0 + a1) / 2, (b0 + b1) / 2))
    out["⋰"] = merged(*(p.dot(CX + d, AXIS + d, 112) for d in (-175, 0, 175)))
    out["⋱"] = merged(*(p.dot(CX + d, AXIS - d, 112) for d in (-175, 0, 175)))
    out["⋆"] = scaled(p.ink("★"), 0.62)
    out["‾"] = p.ref("─", psMat.translate(0, OVERLINE - AXIS))
    out["⋄"] = closed([(CX - 130, AXIS), (CX, AXIS + 130), (CX + 130, AXIS), (CX, AXIS - 130)], 76)
    # Roots carry a small figure in the hook of √.
    root = p.ink("√")
    for char, figure in ("∛", "three.small"), ("∜", "four.small"):
        out[char] = merged(root, geo.centred(scaled(p.ink(figure), 0.95), 135, 545))
    out["∝"] = drawn(path((520, 395), ((420, 395), (330, 143), (195, 143)),
                          ((60, 143), (60, 395), (195, 395)), ((330, 395), (420, 143), (520, 143))))
    out["∿"] = drawn(path((70, AXIS), ((120, 500), (250, 500), (CX, AXIS)),
                          ((350, 38), (480, 38), (530, AXIS))))
    out["∾"] = drawn(path((175, 150), ((95, 160), (72, 215), (72, 270)),
                          ((72, 345), (115, 392), (180, 392)), ((310, 392), (290, 146), (420, 146)),
                          ((485, 146), (528, 193), (528, 268)),
                          ((528, 323), (505, 378), (425, 388))))
    smile = drawn(arc(CX, AXIS + 290, 215, 215, 208, 332))
    out["≍"] = merged(smile, turned(smile))
    out["≭"] = negated(out["≍"], 70)
    hump = path((80, 0), (185, 0), ((205, 0), (195, 130), (CX, 130)),
                ((405, 130), (395, 0), (415, 0)), (520, 0))
    up = geo.moved(drawn(hump, stroke=74), 0, AXIS + 85)
    out["≎"] = merged(up, turned(up))
    out["≏"] = merged(geo.moved(up, 0, -10), geo.moved(p.bar, 0, -105))
    bow = drawn(arc(CX - 145, AXIS, 240, 330, -64, 64), stroke=70)
    out["≬"] = geo.union(bow, flipped(bow))
    curl = drawn(path((75, AXIS), ((270, AXIS), (500, 300), (510, 425)),
                      ((512, 505), (395, 510), (390, 435))), stroke=70)
    out["⊰"] = geo.union(curl, geo.mirrored_y(curl, AXIS))
    out["⊱"] = flipped(out["⊰"])
    out["⊸"] = geo.union(loop(445, AXIS, 82, 82, 66), lines(((60, AXIS), (370, AXIS))))
    out["⟜"] = geo.Ref((f"uni{ord('⊸'):04X}", geo.turned(CX, AXIS)))
    out["⊹"] = lines(((85, AXIS), (185, AXIS)), ((415, AXIS), (515, AXIS)),
                     ((CX, AXIS + 115), (CX, AXIS + 215)), ((CX, AXIS - 115), (CX, AXIS - 215)))
    out["⋕"] = lines(((CX - 85, AXIS - 285), (CX - 85, AXIS + 285)),
                     ((CX + 85, AXIS - 285), (CX + 85, AXIS + 285)),
                     ((80, AXIS + 85), (520, AXIS + 85)), ((80, AXIS - 85), (520, AXIS - 85)),
                     stroke=74)
    # Divides and parallel, shorter than | and ‖.
    a, b = AXIS - 270, AXIS + 270
    out["∣"] = lines(((CX, a), (CX, b)), stroke=78)
    out["∥"] = lines(((CX - 85, a), (CX - 85, b)), ((CX + 85, a), (CX + 85, b)), stroke=78)
    out["∤"] = geo.union(out["∣"], geo.line((165, 185), (435, 353), 74))
    out["∦"] = geo.union(out["∥"], geo.line((110, 135), (490, 403), 74))
    out["⫴"] = lines(*(((CX + d, -80), (CX + d, 730)) for d in (-140, 0, 140)), stroke=74)
    # Angles.
    out["∟"] = drawn(path((100, 470), (100, 69), (500, 69)))
    out["∠"] = drawn(path((475, 480), (85, 59), (515, 59)))
    out["∡"] = geo.union(drawn(path((475, 500), (85, 59), (515, 59)), stroke=76),
                         drawn(arc(85, 59, 255, 255, -18, 66), stroke=62))
    out["∢"] = geo.union(drawn(path((520, AXIS + 185), (80, AXIS), (520, AXIS - 185)), stroke=76),
                         drawn(arc(80, AXIS, 270, 270, -40, 40), stroke=62))
    out["⊾"] = geo.union(drawn(path((100, 480), (100, 59), (520, 59)), stroke=76),
                         drawn(arc(100, 59, 230, 230, 0, 90), stroke=60))
    out["⊿"] = closed([(505, 480), (505, 59), (85, 59)], 76)
    # Integrals.
    whole = p.ink("∫")
    middle = sum(whole.boundingBox()[1::2]) / 2

    def integral(cx, hook, stroke):
        half = path((cx, middle), ((cx + 10, middle + 200), (cx + 5, middle + 260),
                                   (cx + 12, middle + 345)),
                    ((cx + 18, middle + 440), (cx + hook, middle + 455), (cx + hook, middle + 370)))
        top = drawn(half, stroke=stroke)
        return geo.union(top, geo.transformed(top, geo.turned(cx, middle)))
    double = [integral(x, 95, 70) for x in (200, 400)]
    triple = [integral(x, 72, 54) for x in (150, 300, 450)]
    out["∬"], out["∭"] = merged(*double), merged(*triple)
    out["∮"] = geo.union(whole, loop(CX, middle, 160, 145, 62))
    out["∯"] = geo.union(*double, loop(CX, middle, 232, 130, 56))
    out["∰"] = geo.union(*triple, loop(CX, middle, 242, 120, 46))

    def arrowhead(x, y, down):
        """A solid head that points down for `down` 1 and up for -1; an open one would leave
        pinholes between its arms, the ring and the stem."""
        head = geo.polygon([(x - 58, y + down * 40), (x + 58, y + down * 40), (x, y - down * 52)])
        return geo.union(head, geo.clockwise(head.stroke("circular", 30, "round", "round")))
    out["∱"] = geo.union(whole, drawn(arc(CX, 270, 160, 130, 160, 0), stroke=62),
                         arrowhead(CX + 160, 225, 1))
    ringed = geo.union(whole, loop(CX - 25, middle, 160, 145, 60))
    out["∲"] = geo.union(ringed, arrowhead(CX + 139, middle - 5, 1))
    out["∳"] = geo.union(ringed, arrowhead(CX + 139, middle + 5, -1))
    # A colon and a comma of rings, a barb, and a cross as wide as ✕.
    comma = geo.union(loop(CX, 100, 70, 70, 60),
                      drawn(path((CX + 70, 100), ((CX + 75, 0), (CX + 30, -70), (CX - 50, -110))),
                            stroke=60))
    out["⨟"] = merged(comma, loop(CX, 420, 70, 70, 60))
    out["⨾"] = geo.centred(scaled(out["⨟"], 0.82), CX, 215)
    out["⦂"] = merged(*(loop(CX, AXIS + dy, 72, 72, 60) for dy in (130, -130)))
    out["⨡"] = drawn(path((CX - 40, -145), (CX - 40, 720), (CX + 120, 560)))
    out["⨯"], out["⦁"] = p.ref("✕"), p.ref("•")
    out["⫽"] = lines(((100, -95), (310, 750)), ((290, -95), (500, 750)), stroke=74)
    out["⫿"] = closed([(205, -100), (205, 755), (395, 755), (395, -100)], 78)
    return out


def brackets(p):
    """Ceilings, floors and the doubled brackets, as tall as [ ]."""
    out, (low, high) = {}, TALL
    whole = p.ink("[")
    [(x0, x1)] = measure.spans_at_y(whole, 0)
    x, stem = (x0 + x1) / 2, x1 - x0
    out["⌈"] = geo.union(geo.trim(whole, y0=0), geo.line((x, 20), (x, low + stem / 2), stem))
    out["⌉"] = flipped(out["⌈"])
    middle = (low + high) / 2

    def turn(char, base):
        out[char] = geo.Ref((f"uni{ord(base):04X}", geo.turned(CX, middle)))
    turn("⌋", "⌈")
    turn("⌊", "⌉")
    a, b = low + 35, high - 35
    out["⟦"] = geo.union(drawn(path((460, a), (150, a), (150, b), (460, b)), stroke=70),
                         geo.line((280, a), (280, b), 70))
    out["⟪"] = merged(*(drawn(path((x + 165, b), (x, middle), (x + 165, a)), stroke=74)
                        for x in (125, 295)))
    k = 150
    out["⦇"] = drawn(path((405, b), ((230, b - 40), (k, middle + 200), (k, middle)),
                          ((k, middle - 200), (230, a + 40), (405, a)), closed=True), stroke=74)
    out["⦉"] = closed([(405, b), (150, middle), (405, a)], 74)
    brace = drawn(path((430, b), (370, b), ((230, b), (290, middle + 60), (130, middle)),
                       ((290, middle - 60), (230, a), (370, a)), (430, a), closed=True), stroke=72)
    out["⦃"] = brace
    out["⟆"] = drawn(path((420, b - 60), ((420, b + 25), (220, b + 25), (205, b - 130)),
                          ((190, b - 330), (420, a + 330), (400, a + 130)),
                          ((390, a - 25), (190, a - 25), (190, a + 60))), stroke=78)
    out["⟅"] = flipped(out["⟆"])
    for right, left in zip("⟧⟫⦈⦊⦄", "⟦⟪⦇⦉⦃"):
        turn(right, left)
    return out


def bracket_pieces(p):
    """The pieces of brackets and integrals taller than a line. Their stems are │'s, in the
    middle of the cell, and run as far past the line box, so they join as it does; their ends
    are as high and low as those of the bracket of one line."""
    low, high = TALL[0] + LIGHT / 2, TALL[1] - LIGHT / 2
    middle = (low + high) / 2

    def piece(*steps):
        return drawn(path((CX, BOTTOM - 2 * LIGHT), *steps), stroke=LIGHT)
    # The left bracket's top end -> its foot, and the right one's top and foot.
    tops = {"⎛⎝⎞⎠": piece((CX, 230), ((CX, 500), (CX + 75, 670), (418, high))),
            "⎡⎣⎤⎦": piece((CX, high), (403, high)),
            "⎧⎩⎫⎭": piece((CX, 560), ((CX, 710), (CX + 45, high), (463, high)))}
    out = {}
    for (top, foot, right_top, right_foot), end in tops.items():
        out[top], out[foot] = end, geo.mirrored_y(end, middle)
        out[right_top], out[right_foot] = flipped(out[top]), flipped(out[foot])
    half = piece((CX, 90), ((CX, 230), (CX - 55, middle), (137, middle)))
    out["⎨"] = geo.union(half, geo.mirrored_y(half, middle))
    out["⎬"] = flipped(out["⎨"])
    out["⌠"] = piece((CX, 580), ((CX, 700), (CX + 35, high), (CX + 95, high)),
                     ((CX + 155, high), (483, high - 50), (483, high - 130)))
    out["⌡"] = turned(out["⌠"], middle)
    out = {char: geo.trim(layer, y0=BOTTOM, y1=TOP) for char, layer in out.items()}
    out.update((char, p.ref("│")) for char in "⎜⎟⎢⎥⎪⎮")
    return out


def arrows(p):
    """The long arrows: ↔'s and ⇔'s right half on a shaft from the cell's side to the head."""
    out = {}
    single, double = p.ink("↔"), p.ink("⇔")
    left, _, _, _ = single.boundingBox()

    def half(whole, *paths, stroke):
        return geo.union(geo.trim(whole, x0=CX), *(geo.line(a, b, stroke) for a, b in paths))
    [(y0, y1)] = measure.spans_at_x(single, CX)
    shaft, w = (y0 + y1) / 2, y1 - y0
    x = left + w / 2
    out["⟶"] = half(single, ((x, shaft), (CX + 40, shaft)), stroke=w)
    pairs = measure.spans_at_x(double, CX)
    rails = [((x, (a + b) / 2), (CX + 40, (a + b) / 2)) for a, b in pairs]
    v = pairs[0][1] - pairs[0][0]
    out["⟹"] = half(double, *rails, stroke=v)
    reach = 150
    out["⟾"] = geo.union(out["⟹"], geo.line((x, shaft - reach), (x, shaft + reach), v))
    for right, left in zip("⟶⟹⟾", "⟵⟸⟽"):
        out[left] = flipped(out[right])
    out["⟷"], out["⟺"], out["⟼"] = p.ref("↔"), p.ref("⇔"), p.ref("↦")
    out["⟻"] = flipped(p.ink("↦"))
    wave = path((x, shaft - 20), ((95, shaft + 110), (130, shaft + 110), (165, shaft)),
                ((200, shaft - 110), (235, shaft - 110), (270, shaft)),
                ((300, shaft + 60), (320, shaft), (360, shaft)), (CX + 120, shaft))
    out["⟿"] = geo.union(geo.trim(single, x0=CX + 60), drawn(wave, stroke=w - 6))
    return out


def letters(p):
    """The double-struck letters, ℵ ℘ ℧, and the variants of the Greek letters TeX uses."""
    out, low, high = {}, DOUBLE / 2, CAP - DOUBLE / 2

    def struck_twice(*paths):
        return drawn(*paths, stroke=DOUBLE)
    a, b = 90, 90 + DOUBLED
    mid = CAP / 2
    curve = arc(330, mid, 240, mid - low, 48, 312)
    out["ℂ"] = struck_twice(curve, path((b, 95), (b, CAP - 95)))
    out["ℍ"] = struck_twice(
        path((80, low), (80, high), (185, high), (185, low), closed=True),
        path((415, low), (415, high), (520, high), (520, low), closed=True),
        path((185, mid), (415, mid)))
    out["ℕ"] = struck_twice(path((80, low), (80, high), (185, high), (520, low), (520, high)),
                            path((520, low), (415, low), (80, high)))
    stems = path((a, low), (a, high), (b, high), (b, low), closed=True)
    bowl = path((b, high), (340, high), ((560, high), (560, 300), (340, 300)), (b, 300))
    out["ℙ"] = struck_twice(stems, bowl)
    out["ℝ"] = geo.union(out["ℙ"], geo.line((330, 300), (525, low), DOUBLE))
    out["ℚ"] = struck_twice(arc(CX, mid, 230, mid - low, 90, 270),
                            arc(CX, mid, 230, mid - low, -90, 90),
                            path((175, 100), (175, CAP - 100)),
                            path((350, 110), ((400, 20), (450, -60), (540, -90))))
    out["ℤ"] = struck_twice(path((90, high), (510, high), (195, low)),
                            path((405, high), (90, low), (510, low)))
    foot, top = BIG[0] + 25, BIG[1] - 25
    centre = (foot + top) / 2
    out["⅀"] = struck_twice(path((510, top - 70), (510, top), (90, top), (300, centre), (90, foot),
                                 (510, foot), (510, foot + 70)),
                            path((195, top), (405, centre), (195, foot)))
    # ℵ's arms leave the diagonal apart, and the lower one ends in a foot, or it reads as X.
    out["ℵ"] = geo.union(geo.line((95, 610), (505, 55), 90),
                         drawn(path((415, 625), ((430, 560), (500, 560), (485, 470)),
                                    ((475, 390), (430, 330), (350, 265))),
                               path((215, 446), ((130, 380), (115, 290), (165, 215)),
                                    ((205, 150), (190, 52), (100, 52)))))
    # From its head down round the loop at its foot, up over the bowl and into the curl.
    out["℘"] = drawn(path((330, 580), ((200, 540), (110, 430), (130, 330)),
                          ((150, 230), (270, 110), (255, -20)), ((245, -150), (80, -150), (90, -30)),
                          ((100, 110), (250, 440), (400, 440)), ((500, 440), (540, 380), (530, 300)),
                          ((515, 180), (390, 90), (330, 170)), ((310, 200), (330, 250), (375, 235))),
                     stroke=62)
    x0, y0, x1, y1 = p.ink("Ω").boundingBox()
    out["℧"] = p.ref("Ω", geo.turned((x0 + x1) / 2, (y0 + y1) / 2))
    x_height = p.font.os2_xheight
    half = x_height / 2
    out["ϕ"] = geo.union(loop(CX, half, 205, half - 38, 84), geo.line((CX, -205), (CX, 690), 82))
    out["ϵ"] = geo.union(drawn(arc(320, half, 205, half - 38, 55, 305), stroke=86),
                         geo.line((125, half), (415, half), 78))
    omega = p.ink("ω")
    out["ϖ"] = geo.union(omega, p.rule(255, x_height - 35))
    out["ϱ"] = geo.union(loop(CX + 5, half, 200, half - 38, 86),
                         drawn(path((105, half), ((95, -60), (110, -130), (230, -135)), (370, -135),
                                    ((430, -135), (450, -165), (440, -215))), stroke=84))
    out["ϑ"] = drawn(path((70, 330), ((110, 420), (140, 380), (140, 260)),
                          ((140, 90), (200, 35), (300, 35)), ((420, 35), (470, 170), (470, 360)),
                          ((470, 540), (420, 640), (330, 640)),
                          ((190, 640), (180, 390), (330, 390)),
                          ((430, 390), (490, 400), (530, 430))), stroke=84)
    # A stem, a diagonal and a leg, as Fira Code's: crossed, they would read as x.
    out["ϰ"] = drawn(path((72, 400), ((120, 470), (172, 420), (166, 310)),
                          ((160, 200), (145, 130), (115, 45)), (485, 430)),
                     path((405, 335), ((390, 190), (380, 42), (450, 42)),
                          ((495, 42), (512, 75), (528, 120))), stroke=80)
    return out


def build(font):
    """{code point: outline layer, or Ref for a glyph made of references}."""
    p = Parts(font)
    out = relations(p)
    out.update(orderings(p, lambda layer: layer))
    out.update((OPPOSITE[left], layer) for left, layer in orderings(p, flipped).items())
    for family in elements, operators, singles, brackets, bracket_pieces, arrows, letters:
        out.update(family(p))
    outlines = {ord(char): geo.cleanup(shape) for char, shape in out.items()
                if not isinstance(shape, geo.Ref)}
    # References last, as a glyph must exist before another refers to it.
    return outlines | {ord(char): shape for char, shape in out.items()
                       if isinstance(shape, geo.Ref)}


# Every sign the script draws: Mathematical Operators but the ones the font drew before it.
OWN_ELSEWHERE = "∀∂∃∄∅∆∇∏∑−∙√∞∫∴≈≠≡≤≥⊘⊙⊶⊷⋮⋯"
CODES = tuple(sorted({*range(0x2200, 0x2300)} - {*map(ord, OWN_ELSEWHERE)} | {*map(ord,
    "ℂℍℕℙℚℝℤ⅀ℵ℘℧ϑϕϖϰϱϵ⌈⌉⌊⌋⟂⟅⟆⟜⟦⟧⟪⟫⟵⟶⟷⟸⟹⟺⟻⟼⟽⟾⟿⨀⨁⨂⨄⨅⨆⨝⨟⨡⨯⨾⨿⩤⩥⩹⩺⩽⩾⪅⪆⪡⪢⪦⪧⪯⪰⪻⪼⫴⫷⫸⫽⫿"
    "⦁⦂⦃⦄⦇⦈⦉⦊⧸⧹⌠⌡⎛⎜⎝⎞⎟⎠⎡⎢⎣⎤⎥⎦⎧⎨⎩⎪⎫⎬⎭⎮‾")}))


def invalid(font):
    """{glyph name: validate() flags} of the signs that fail validate()."""
    return invalid_glyphs(font, CODES)


if __name__ == "__main__":
    run_generator(__file__, __doc__, lambda font: geo.write_glyphs(font, build(font)), invalid)
