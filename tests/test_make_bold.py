"""Tests for tools/make_bold.py: the bold is the regular with its strokes thickened, and
nothing else.

Run: python3 -m unittest discover tests
"""
import math
import pathlib
import re
import sys
import unicodedata
import unittest

import fontforge

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
# the tests' shared SFD comparison
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import lig_geometry as geo
import make_bold
from add_circled import COMPONENTS, LETTER_NAME, RING_NAME
from add_ligatures import GENERATED
from add_marks import MARKS
from helpers import CIRCUMFLEX_STACKS, assert_lookups_carry_over
from make_bold import BOLDER, CIRCLED, PEN, SHARED
from measure import (
    area,
    covered,
    gap,
    ink,
    length,
    outline,
    pieces,
    slant,
    spans_at_y,
    vertical_edges,
)
from project import (
    ADVANCE,
    BOLD_SFD,
    OVERLAP,
    ROOT,
    ROUNDING,
    SFD,
    SYMBOL_SIDE,
    is_alphanumeric,
    is_letter,
)
from sfd_files import rerun_differences

THREE_END = re.compile(r".+\.tight_[lr]2")  # the outer glyph of a tightened three

GENERATOR = ROOT / "tools" / "make_bold.py"
# The pieces cut flat at both sides of the cell, which a row of them joins at.
THROUGH_PIECES = ("hyphen.mid", "equal.mid", "greater.shaft", "less.shaft", "uni23AF")
# Known exception to how far a part may move up or down: ΅'s dieresis moves 30 down, below
# the tonos that the turned pen grows into it. ΐ ΰ, built on ΅, are rare enough that their
# dieresis may sit 30 below ϊ ϋ's in the bold.
MOVED_FURTHER = {("dieresistonos", "dieresis")}
# Known exceptions to an outline keeping the regular's counters: the pen is wider than the
# narrow wedges of ₦ (39 and 47 wide in the regular) and of ₩'s V's (24 to 29), and shuts them;
# ₩'s white between its bars narrows from 53-57 to 13-17. Maple Mono Bold's close as far: ₩'s to
# 10-16, ₦'s to 20-22. They keep their pieces.
SHUT_COUNTERS = ("uni20A6", "uni20A9")
# Known exception to how far an outline may grow up: ⇪'s ⇧, the bold ⇧ lifted clear of its bar
# (make_bold.LIFTED), which grows round, as heavy as ⇧'s shaft walls. Past what the pen grows ⇧
# itself, it rises by no more than it needs to keep make_bold.LIFTED_WHITE from the bar: the
# regular's white between the two, less what the pens grow them toward each other, the round
# bar's reach up and ⇧'s down.
LIFTED_FURTHER = ("uni21EA",)
# Known exception to how far an outline may grow across: ->> <<-'s inner head, which moves
# along its shaft, away from the outer head, until the white between them is Fira Code Bold's
# (make_bold.HEADS_APART). It moves no further than the pen's width past what the pen grows it.
HEADS_FURTHER = ("greater.twohead", "less.twohead")
# How heavy | and ¦ are against I's stem, each across its middle: from Fira Code Bold's 0.896,
# the least of the reference bolds, to Monaspace Radon Bold's 1.112, the most (Intel One Mono's
# 0.903, Maple Mono's 1.000, Monaspace Neon's 1.003).
BAR_TO_STEM = (0.896, 1.112)


class GeneratorTest(unittest.TestCase):
    def test_rerunning_changes_nothing(self):
        # Fails when the regular or the generator changed without a rerun, or when the bold
        # was edited by hand, as well as when a run is not repeatable.
        self.assertEqual(rerun_differences(BOLD_SFD, GENERATOR), [])

    def test_every_glyph_has_one_class(self):
        font = fontforge.open(str(SFD))
        classes = make_bold.classify(font)
        self.assertEqual(sorted(classes), sorted(g.glyphname for g in font.glyphs()))
        self.assertLessEqual(set(classes.values()), {SHARED, BOLDER, CIRCLED})

    def test_unencoded_unreferenced_glyph_must_be_classed(self):
        # Only the generators' glyphs are known to grow; any other one has to be classed.
        font = fontforge.font()
        # glyphs() skips an unencoded glyph until something is set on it.
        font.createChar(-1, "colon.eq").width = ADVANCE
        self.assertEqual(make_bold.classify(font)["colon.eq"], BOLDER)
        font.createChar(-1, "mystery").width = ADVANCE
        with self.assertRaisesRegex(SystemExit, "mystery"):
            make_bold.classify(font)

    def test_tonos_is_the_acute_turned(self):
        # The bold turns the tonos's pen by TURNED's angle, so it grows the tonos as the bold
        # acute turned only while the regular draws the tonos as the acute's stroke turned by as
        # much. The tonos is shorter than the acute, which grew along its own slant.
        font = fontforge.open(str(SFD))
        acute, tonos = font["acute"].foreground, font["tonos"].foreground
        turn = slant(tonos) - slant(acute)
        # Rounding moves each end of a stroke at most ROUNDING across it, which turns its axis
        # by at most atan(ROUNDING / half its length); both strokes are rounded.
        delta = 0
        for layer in (tonos, acute):
            x0, y0, x1, y1 = layer.boundingBox()
            delta += math.degrees(math.atan2(ROUNDING, math.hypot(x1 - x0, y1 - y0) / 2))
        self.assertAlmostEqual(turn, math.degrees(make_bold.TURNED["tonos"]), delta=delta)

    def test_middle_stroke_exits_on_two_strokes(self):
        # A pen is measured from one stem; of two, it can't tell which.
        layer = geo.union(geo.rect(100, 0, 190, 500), geo.rect(410, 0, 500, 500))
        with self.assertRaisesRegex(SystemExit, "twin"):
            make_bold.middle_stroke(layer, "twin")

    def test_raised_exits_past_its_stems(self):
        # An H with its counter closed below and its stems 210 above the bar: rising by half
        # that, the bar would pass the stems' round ends. The bars end inside the stems, as
        # removeOverlap() mishandles edges that coincide.
        layer = geo.union(geo.rect(100, 0, 190, 700), geo.rect(410, 0, 500, 700),
                          geo.rect(150, 20, 450, 90), geo.rect(150, 400, 450, 490))
        with self.assertRaisesRegex(SystemExit, "ladder"):
            make_bold.raised("ladder", layer, (700 - 490) / 2)


class BoldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.regular = fontforge.open(str(SFD))
        cls.bold = fontforge.open(str(BOLD_SFD))
        cls.classes = make_bold.classify(cls.regular)

    def of_class(self, kind):
        return [name for name, found in self.classes.items() if found == kind]

    def test_glyphs_match_the_regulars(self):
        def listed(font):
            return [(g.glyphname, g.unicode, g.width, g.glyphclass) for g in font.glyphs()]
        self.assertEqual(listed(self.bold), listed(self.regular))

    def test_shared_glyphs_keep_the_regulars_ink(self):
        scratch_font = fontforge.font()
        scratch = scratch_font.createChar(-1, "scratch")

        def drawn(font, name):
            # Rounded as the bold rounds a part it unlinks, scaled off the grid (◉'s dot): with
            # a glyph's round(), which rounds a control point's offset from its point, not the
            # control point itself (docs/fontforge-pitfalls.md).
            scratch.foreground = ink(font, name)
            scratch.round()
            return outline(scratch.foreground)
        changed = [name for name in self.of_class(SHARED)
                   if drawn(self.bold, name) != drawn(self.regular, name)]
        self.assertEqual(changed, [])

    def test_circled_figures_grow_as_the_small_figures_do(self):
        # So ① reads beside bold text as ¹ does; the ring, which runs past the cell, stays.
        self.assertEqual(outline(self.bold[RING_NAME].foreground),
                         outline(self.regular[RING_NAME].foreground))

        def growth(name):
            return area(ink(self.bold, name)) / area(ink(self.regular, name))
        light = {}
        for name in set(COMPONENTS) - {RING_NAME}:
            # The small zero's dot, which the circled one lacks, grows by more for its size.
            small = {"zero.circled": "six.small", LETTER_NAME: "i.small"}.get(
                name, f"{name.split('.')[0]}.small")
            if growth(name) < 0.95 * growth(small):
                light[name] = (round(growth(name), 2), round(growth(small), 2))
        self.assertEqual(light, {})

    def test_anchors_carry_over(self):
        # The marks' anchors place them in shaped text as the regular does; the bold moves none.
        moved = {g.glyphname: (self.bold[g.glyphname].anchorPoints, g.anchorPoints)
                 for g in self.regular.glyphs()
                 if sorted(self.bold[g.glyphname].anchorPoints) != sorted(g.anchorPoints)}
        self.assertEqual(moved, {})

    def test_combining_marks_rise_with_their_accents(self):
        # The anchors carry over, so a shaped mark lands where the precomposed bold letters put
        # its accent only while the combining mark rises as far as raise_clear() raises the
        # accent over the lowercase letters at its height.
        wrong = {}
        for code, accent in MARKS.items():
            name = self.regular[code].glyphname
            [(_, regular, *_)], [(_, bold, *_)] = (font[code].references
                                                    for font in (self.regular, self.bold))
            rises = set()
            for glyph in self.regular.glyphs():
                if glyph.unicode < 0 or unicodedata.category(chr(glyph.unicode)) != "Ll":
                    continue
                before = [m for part, m, *_ in glyph.references if part == accent]
                after = [m for part, m, *_ in self.bold[glyph.glyphname].references
                         if part == accent]
                if len(before) == 1 and len(after) == 1 and before[0][5] == regular[5]:
                    rises.add(after[0][5] - before[0][5])
            if rises and rises != {bold[5] - regular[5]}:
                wrong[name] = (sorted(rises), bold[5] - regular[5])
        self.assertEqual(wrong, {})

    def test_bolder_glyphs_have_more_ink(self):
        # Parts included: a bolder glyph built on a shared one grows too.
        thinner = {}
        for name in self.of_class(BOLDER):
            found, regular = (area(ink(font, name)) for font in (self.bold, self.regular))
            if not regular:
                continue
            if found <= regular:
                thinner[name] = (round(found), round(regular))
        self.assertEqual(thinner, {})

    def outlines(self, name):
        """The bold glyph's own outline, and the regular's it grew from: the glyph's own, with
        the parts the bold drew into it where the regular places them. A part the bold keeps
        as a reference grows as its own glyph, wherever the bold moves it."""
        kept = {part for part, *_ in self.bold[name].references}
        regular = self.regular[name].foreground.dup()
        for part, matrix, *_ in self.regular[name].references:
            if part not in kept:
                regular += geo.transformed(ink(self.regular, part), matrix)
        return self.bold[name].foreground, regular

    def outgrown(self, axis):
        """{name: (bold box, regular box)} for each bolder glyph whose outline reaches past
        the regular's it grew from, along `axis` (0 across, 1 up and down), by more than its
        pen's reach (make_bold.pen_of(): the small parts' is lighter, the heavy marks' heavier,
        the tonos's turned) and a unit of rounding: a stem grows half the pen's width on each
        side, a level stroke half its height; ⇪'s top further (LIFTED_FURTHER), ->> <<-'s
        inner head along its shaft (HEADS_FURTHER), and ⁰ ₀'s ring by the pen's width more on
        each side, as it moves clear of its dot (DOTTED). Covers a trim or an overlap removal that
        failed and left its box, and a condensed outline, which takes in each side by at most
        the pen it then grows by."""
        # make_bold's own pens: test_small_parts_are_as_much_bolder_as_the_letters,
        # test_bars_are_as_heavy_against_the_stems_as_the_reference_bolds and the heavy marks'
        # tests in tests/test_symbols.py hold them to the fonts.
        pens = make_bold.pens(self.regular)
        found = {}
        for name in self.of_class(BOLDER):
            bold, regular = self.outlines(name)
            if not len(regular):
                continue
            pen = make_bold.pen_of(name, pens)
            limits = [make_bold.reach(pen)[axis] + ROUNDING] * 2  # one side, then the other
            if axis == 1 and name in LIFTED_FURTHER:
                base = make_bold.LIFTED[name]
                rise, rest = make_bold.lifted_piece(self.regular, name, base)
                white = gap(geo.moved(self.regular[base].foreground, 0, rise), rest)
                level = make_bold.reach((*PEN, 0))[1]
                toward = make_bold.reach(pen)[1] + level
                needed = max(0, max(2 * SYMBOL_SIDE, make_bold.LIFTED_WHITE) - (white - toward))
                limits[1] = level + needed + ROUNDING
            if axis == 0 and name in HEADS_FURTHER:
                shaft = 0 if regular.boundingBox()[0] < 0 else 1  # the side it runs on into
                limits[shaft] += PEN[0]
            if axis == 0 and name in make_bold.DOTTED:
                limits = [limit + pen[0] for limit in limits]
            box, regular_box = bold.boundingBox(), regular.boundingBox()
            if any(abs(box[side] - regular_box[side]) > limit
                   for side, limit in zip((axis, axis + 2), limits, strict=True)):
                found[name] = (box, regular_box)
        return found

    def test_bolder_glyphs_keep_their_pieces_and_counters(self):
        # The pen joins no two pieces, splits none, and opens no white: a notch whose mouth it
        # shut would be a new counter. Nor does it shut a counter, but the narrow ones
        # SHUT_COUNTERS names. The regular's outline is united first, as the bold's parts are.
        def count(layer):
            return (sum(c.isClockwise() for c in layer),
                    sum(not c.isClockwise() for c in layer))
        changed = {}
        for name in self.of_class(BOLDER):
            bold, regular = self.outlines(name)
            if not len(regular):
                continue
            (pieces, counters), (was_pieces, was_counters) = count(bold), count(geo.union(regular))
            shut = name in SHUT_COUNTERS and counters < was_counters
            if pieces != was_pieces or (counters != was_counters and not shut):
                changed[name] = ((pieces, counters), (was_pieces, was_counters))
        self.assertEqual(changed, {})

    def test_bolder_glyphs_grow_no_taller_than_the_pen(self):
        # So a bold letter keeps the regular's rows.
        self.assertEqual(self.outgrown(1), {})

    def test_bolder_glyphs_grow_no_wider_than_the_pen(self):
        self.assertEqual(self.outgrown(0), {})

    def test_bars_are_as_heavy_against_the_stems_as_the_reference_bolds(self):
        # The regular draws | lighter than its stems, and a pen that grows every stroke alike
        # would leave the bold || thin beside I|l.
        def weights(name):
            """Each piece's stroke across its middle."""
            return [make_bold.middle_stroke(piece, name) for piece in pieces(ink(self.bold, name))]
        [stem] = weights("I")
        low, high = BAR_TO_STEM
        for name in ("bar", "brokenbar"):
            with self.subTest(glyph=name):
                for weight in weights(name):
                    self.assertGreaterEqual(weight / stem, low)
                    self.assertLessEqual(weight / stem, high)

    def test_small_parts_are_as_much_bolder_as_the_letters(self):
        # So a bold superscript stands against a bold letter as the regular's do: one.small's
        # stem keeps its share of one's, each across its middle, and minus.small's stroke grows
        # by that share of what the hyphen's grows, up and down.
        def share(font):
            small, stem = (make_bold.middle_stroke(font[name].foreground, name)
                           for name in ("one.small", "one"))
            return small / stem, stem
        (bold, stem), (regular, _) = share(self.bold), share(self.regular)
        # Rounding puts each bold stem within ROUNDING of its width; one stem wider and the
        # other narrower moves the share by up to this.
        self.assertAlmostEqual(bold, regular, delta=ROUNDING * (1 + regular) / (stem - ROUNDING))

        def grown(name):
            (_, y0, _, y1), (_, b0, _, b1) = (font[name].boundingBox()
                                              for font in (self.bold, self.regular))
            return (y1 - y0) - (b1 - b0)
        # Each bold stroke is within ROUNDING of what the pen grew it to: minus.small's, and the
        # hyphen's, which the share scales.
        self.assertAlmostEqual(grown("minus.small"), grown("hyphen") * regular,
                               delta=ROUNDING * (1 + regular))

    def test_apart_parts_keep_the_regulars_gap(self):
        # Each part APART names moves clear of the rest by at least the regular's gap, which
        # the pen grew the two into; the outlines' rounding may take a unit of it.
        for name, (part, _) in make_bold.APART.items():
            with self.subTest(glyph=name):
                bold, regular = (gap(*make_bold.parted(font, font[name], part))
                                 for font in (self.bold, self.regular))
                self.assertGreaterEqual(bold, regular - ROUNDING)

    def test_bitcoin_ticks_keep_the_regulars_white(self):
        # |'s pen grows ₿'s ticks toward each other, which would all but join them; they stand
        # apart as in the regular, so ₿ keeps two ticks at 12 px.
        def whites(font):
            _, foot, _, top = font["B"].boundingBox()
            _, y0, _, y1 = font["uni20BF"].boundingBox()
            found = []
            for y in ((top + y1) / 2, (y0 + foot) / 2):
                (_, a), (b, _) = spans_at_y(font["uni20BF"].foreground, y)
                found.append(b - a)
            return found
        for bold, regular in zip(whites(self.bold), whites(self.regular), strict=True):
            self.assertGreaterEqual(bold, regular - ROUNDING)

    def test_small_zero_dot_keeps_the_regulars_white(self):
        # The pen grows ⁰ ₀'s dot and ring toward each other, which all but joins them into θ;
        # the dot stands as clear of the ring as in the regular.
        def whites(font):
            layer = font["zero.small"].foreground
            _, y0, _, y1 = layer.boundingBox()
            (_, a), (b, c), (d, _) = spans_at_y(layer, (y0 + y1) / 2)
            return b - a, d - c
        for bold, regular in zip(whites(self.bold), whites(self.regular), strict=True):
            self.assertGreaterEqual(bold, regular - ROUNDING)

    def test_small_zero_dot_is_as_heavy_as_its_ring(self):
        # FreeType's autohinter takes the stem of every superscript and subscript from ⁰ or ₀,
        # the narrowest it finds there, so a lighter dot hints the bold ¹ ² ³ ₁ ₂ ₃ ª º as
        # light. It merges stems within 1/100 em of each other (af_sort_and_quantize_widths()).
        layer = self.bold["zero.small"].foreground
        _, y0, _, y1 = layer.boundingBox()
        left, dot, right = (b - a for a, b in spans_at_y(layer, (y0 + y1) / 2))
        self.assertGreaterEqual(dot, min(left, right) - self.bold.em / 100)

    def test_per_mille_and_percent_slashes_grow_by_the_pen(self):
        # ‰'s slash shortens until it clears the zero under it (make_bold.SLASHES). Shortened
        # along its length, it keeps its weight, so the pen grows it as it grows %'s: square to
        # its slant, by the reach both ways of the pen turned with it.
        def weight(font, name):
            """The slash's stroke square to its slant at its middle, and the slant."""
            slash = max(pieces(ink(font, name)),
                        key=lambda piece: piece.boundingBox()[3] - piece.boundingBox()[1])
            _, y0, _, y1 = slash.boundingBox()
            [low], [middle], [high] = (spans_at_y(slash, y0 + t * (y1 - y0))
                                       for t in (0.3, 0.5, 0.7))
            slant = math.atan2(0.4 * (y1 - y0), (sum(high) - sum(low)) / 2)
            return (middle[1] - middle[0]) * math.sin(slant), slant
        for name in ("percent", "perthousand"):
            with self.subTest(glyph=name):
                (bold, slant), (regular, _) = weight(self.bold, name), weight(self.regular, name)
                pen = 2 * make_bold.reach((*PEN, slant))[1]
                self.assertAlmostEqual(bold - regular, pen, delta=ROUNDING)

    def test_symbols_keep_their_side_room(self):
        # Each glyph but the letters and figures keeps the room from the cell's sides the
        # regular gives it, down to SYMBOL_SIDE, so two side by side keep twice that between
        # them (tests/test_symbols.py). The letterlike symbols, ℓ ℹ among them, count as
        # symbols, but Ω K Å, which are letters (project.is_alphanumeric()). A letter or figure,
        # as the cell is drawn round its stems, keeps to the cell or its overhang, as
        # tests/test_sanity.py holds it.
        wrong = {}
        for glyph in self.regular.glyphs():
            if is_alphanumeric(code := glyph.unicode) or code < 0:
                continue
            x0, _, x1, _ = glyph.boundingBox()
            b0, _, b1, _ = self.bold[glyph.glyphname].boundingBox()
            if b0 < min(x0, SYMBOL_SIDE) or b1 > max(x1, ADVANCE - SYMBOL_SIDE):
                wrong[glyph.glyphname] = ((b0, b1), (x0, x1))
        self.assertEqual(wrong, {})

    def test_letters_condense_only_to_keep_the_cell(self):
        # A letter or figure grows its pen's whole width, but where that would take it past the
        # cell, or its regular overhang, and there it is condensed to just touch it. A symbol
        # built on it, as Ω (U+2126) is on Ω (U+03A9), doesn't narrow it further.
        pens = make_bold.pens(self.regular)
        wrong = {}
        for name in self.of_class(BOLDER):
            glyph = self.regular[name]
            if (not is_alphanumeric(glyph.unicode) or glyph.references
                    or not len(glyph.foreground)):
                continue
            x0, _, x1, _ = glyph.foreground.boundingBox()
            b0, _, b1, _ = self.bold[name].foreground.boundingBox()
            across = make_bold.reach(make_bold.pen_of(name, pens))[0]
            condensed = (b1 - b0) < (x1 - x0) + 2 * (across - ROUNDING)
            if condensed and b0 > min(x0, 0) + ROUNDING and b1 < max(x1, ADVANCE) - ROUNDING:
                wrong[name] = ((b0, b1), (x0, x1))
        self.assertEqual(wrong, {})

    def test_pieces_keep_their_overlap(self):
        # A ligature piece cut flat past the cell, where it overlaps the next piece, ends at the
        # same line as the regular's, so the seams keep their overlap and no rounded corner
        # shows. Its round ends past the cell, as <='s tips and <|'s point, grow like any stroke,
        # but for a tightened glyph's side toward its partner, which moves back to where the
        # regular's stands (make_bold.TIGHT). A three's outer glyph moves back past it, by what
        # the pen grows its unmoved middle neighbour, a copy of its own glyph, toward it.
        wrong, cut = {}, set()
        for name in self.of_class(BOLDER):
            if not (GENERATED.fullmatch(name) or name == "uni23AF"):
                continue
            regular, found = ink(self.regular, name), ink(self.bold, name)
            if not len(regular):
                continue
            x0, _, x1, _ = regular.boundingBox()
            flat = {x for x, *_ in vertical_edges(regular)}
            ends = ((0, x0, x0 < 0, -OVERLAP, -1), (2, x1, x1 > ADVANCE, ADVANCE + OVERLAP, 1))
            for side, x, past, seam, outward in ends:
                grown = found.boundingBox()[side]
                if x == seam and x in flat:
                    cut.add((name, side))
                    if grown != x:
                        wrong[name, side] = (grown, x)
                elif name in make_bold.TIGHT and outward == -make_bold.TIGHT[name][0][0]:
                    beyond = 0
                    if THREE_END.fullmatch(name):
                        middle = name.split(".")[0]
                        r0, _, r1, _ = ink(self.regular, middle).boundingBox()
                        b0, _, b1, _ = ink(self.bold, middle).boundingBox()
                        beyond = r0 - b0 if outward > 0 else b1 - r1
                    if abs(grown - (x - outward * beyond)) > ROUNDING:
                        wrong[name, side] = (grown, x)
                elif past and outward * (grown - x) < ROUNDING:
                    wrong[name, side] = (grown, x)
        self.assertLessEqual({(name, side) for name in THROUGH_PIECES for side in (0, 2)}, cut)
        self.assertEqual(wrong, {})

    def test_references_and_lookups_carry_over(self):
        # Each reference of the bold is one of the regular's, turned and scaled as there, and
        # a part's references with one matrix are all kept or all drawn. A kept part grows, or
        # not, as its own glyph does, so it is of the glyph's class; and a bolder glyph keeps it
        # only moved, turned 180° or mirrored, as a quarter turn or a scale would turn or scale
        # the pen. A dropped part is drawn into the glyph's own outline, which covers its
        # regular ink.
        #
        # A part may move into the cell, or clear of a part or a letter the pen grew it into,
        # by no more than the pens grew the two toward each other, and a unit of rounding.
        # Across, a part grows toward its neighbour by half its own pen
        # and the neighbour toward it by half the neighbour's: a full pen, or in a TIGHT or
        # DOUBLES glyph the part's own pen, as the neighbour is a copy of the part. Up or down,
        # the part's pen's reach and a full pen's (make_bold.reach()).
        pens = make_bold.pens(self.regular)
        stacks = {self.regular[ord(char)].glyphname for char in CIRCUMFLEX_STACKS}

        def listed(glyph):
            return sorted((name, tuple(matrix)) for name, matrix, *_ in glyph.references)

        def moved_too_far(glyph, found, kept):
            # Sorted by name and matrix, a DOUBLES mark's copies pair left with left: spread()
            # moves them apart, never past each other.
            rises = {part: m[5] - e[5] for (part, m), (_, e) in zip(found, kept, strict=True)}
            for (part, m), (_, e) in zip(found, kept, strict=True):
                pen = make_bold.pen_of(part, pens)
                up = make_bold.reach(pen)[1] + PEN[1] / 2
                if (glyph, part) in MOVED_FURTHER:
                    up = PEN[0]
                elif glyph in stacks and part != "circumflex" and not is_letter(
                        self.regular[part].unicode):
                    # The accent stands beside the circumflex, so it rises with it and clears
                    # what the pens grew the two toward each other across: a full pen.
                    up = rises["circumflex"] + PEN[0]
                copies = glyph in make_bold.TIGHT or glyph in make_bold.DOUBLES
                across = pen[0] if copies else (pen[0] + PEN[0]) / 2
                if abs(m[4] - e[4]) > across + ROUNDING or abs(m[5] - e[5]) > up + ROUNDING:
                    return True
            return False

        def keeps_the_pen(glyph, part, matrix):
            # A shared glyph doesn't grow, so its parts may turn or scale.
            return self.classes[part] == self.classes[glyph] and (
                self.classes[glyph] != BOLDER
                or tuple(round(abs(v), 4) for v in matrix[:4]) == (1, 0, 0, 1))

        def undrawn(glyph, part, matrix):
            # Rounding moves the outline's edge at most half a unit's diagonal, so it may leave
            # that much of the part's ink, times the part's outline's length, uncovered.
            layer = geo.transformed(ink(self.regular, part), matrix)
            missed = (1 - covered(layer, self.bold[glyph].foreground)) * area(layer)
            return missed > length(layer) * math.sqrt(0.5)
        wrong = {}
        for glyph in self.regular.glyphs():
            name = glyph.glyphname
            if glyph.unicode == ord("⑳"):
                # Its figures narrow to stay clear of the ring, which test_add_circled.py holds.
                continue
            found = listed(self.bold[name])
            in_bold = {(part, m[:4]) for part, m in found}
            kept = [(part, m) for part, m in listed(glyph) if (part, m[:4]) in in_bold]
            dropped = [(part, m) for part, m in listed(glyph) if (part, m[:4]) not in in_bold]
            if ([(part, m[:4]) for part, m in found] != [(part, m[:4]) for part, m in kept]
                    or moved_too_far(name, found, kept)
                    or not all(keeps_the_pen(name, part, m) for part, m in kept)
                    or any(undrawn(name, part, m) for part, m in dropped)):
                wrong[name] = (found, listed(glyph))
        self.assertEqual(wrong, {})
        assert_lookups_carry_over(self, self.bold, self.regular)


if __name__ == "__main__":
    unittest.main()
