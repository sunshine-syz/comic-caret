"""Tests for tools/add_circled.py and what the circled figures ① … ⑳ ⓪ and ❶ … ⓴ ⓿ must keep.

Run: python3 -m unittest discover tests

Their centring is checked with every other glyph in test_consistency.py.
"""
import pathlib
import sys
import unicodedata
import unittest

import fontforge

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
# the SFD comparison
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import add_circled
import lig_geometry as geo
import measure
from helpers import SfdTestCase
from make_bold import CIRCLED_BLACK_WEIGHT, PEN
from project import ADVANCE, BOLD_SFD, ROOT, ROUNDING, SFD, SYMBOL_SIDE
from sfd_files import rerun_differences

GENERATOR = ROOT / "tools" / "add_circled.py"
# The least white between a circled number's figures and its ring: Monaspace's ⑳ keeps 24.4,
# scaled to our advance from its 620, the closest of the only reference with them.
RING_CLEARANCE = 23
# The least white between the two figures of ⑩ … ⑳: Monaspace's ⑳ keeps 32.5 at our advance,
# its closest pair.
PAIR_CLEARANCE = 32
# How wide the 1 of ⑩ … ⑲ is at most over the figure after it: Monaspace Bold's 113 beside its
# ⑰'s 179, the largest share of its two styles. As wide as the other figure, the 1 made the ten
# numbers look alike at 12-16 px.
ONE_SHARE = 0.63


def box_area(contour):
    x0, y0, x1, y1 = contour.boundingBox()
    return (x1 - x0) * (y1 - y0)


class GeneratorTest(unittest.TestCase):
    def test_rerunning_changes_nothing(self):
        # Fails when the generator changed without a rerun, or a circled figure is missing or
        # was edited by hand.
        self.assertEqual(rerun_differences(SFD, GENERATOR), [])


class CircledTest(SfdTestCase):
    o_growth = ROUNDING
    black_weight = add_circled.BLACK_WEIGHT

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ring = measure.ink(cls.font, add_circled.RING_NAME)

    def figures(self, code):
        """The ink of each figure of the circled number at `code`, as placed, left to right."""
        return [geo.transformed(measure.ink(self.font, name), matrix)
                for name, matrix, *_ in self.font[code].references
                if name != add_circled.RING_NAME]

    def black(self, code):
        """(the disc, [the figures cut out of it, as ink, left to right]) of a black number."""
        disc, *rest = sorted(self.font[code].foreground, key=lambda c: -box_area(c))
        rim, cut = fontforge.layer(), fontforge.layer()
        rim += disc
        for contour in rest:
            cut += contour
        return rim, sorted(measure.pieces(geo.holes(cut)), key=lambda p: p.boundingBox()[0])

    def test_each_is_the_ring_over_its_numbers_figures(self):
        # The number is Unicode's, not the generator's table: ⑫ shows a one and a two.
        for code in add_circled.WHITE:
            number = int(unicodedata.numeric(chr(code)))
            names = [f"{add_circled.FIGURES[int(digit)]}.circled" for digit in str(number)]
            if number in range(10, 20):  # their 1s have no foot
                names = [add_circled.FOOTLESS_NAME if name == "one.circled" else name
                         for name in names]
            with self.subTest(char=chr(code)):
                glyph = self.font[code]
                self.assertEqual(len(glyph.foreground), 0)
                self.assertEqual([name for name, *_ in glyph.references],
                                 [add_circled.RING_NAME, *names])
                lefts = [layer.boundingBox()[0] for layer in self.figures(code)]
                self.assertEqual(lefts, sorted(lefts))

    def test_figures_are_at_least_as_tall_as_the_superscripts(self):
        # Lower, they fill in at text sizes: at 0.82 of the small figures' height, Monaspace's
        # share of its ring, ❸ was a grey disc at 13 pt on a Retina screen (2026-12-26).
        def height(name):
            _, y0, _, y1 = measure.ink(self.font, name).boundingBox()
            return y1 - y0
        low = {name: (height(name), height(small))
               for name, figure in zip(add_circled.FIGURE_NAMES, add_circled.FIGURES)
               if height(name) < height(small := f"{figure}.small")}
        self.assertEqual(low, {})

    def test_the_ring_stands_as_tall_as_o(self):
        # It fills the cell's width, so only its height is left to give the figures room.
        def rows(name):
            _, y0, _, y1 = measure.ink(self.font, name).boundingBox()
            return y1 - y0
        self.assertAlmostEqual(rows(add_circled.RING_NAME), rows("O"), delta=self.o_growth)

    def test_figures_keep_clear_of_the_ring(self):
        close = {}
        for code in add_circled.WHITE:
            for layer in self.figures(code):
                if (white := measure.gap(layer, self.ring)) < RING_CLEARANCE:
                    close[chr(code)] = round(white, 1)
        self.assertEqual(close, {})

    def test_the_information_sign_keeps_its_i_clear_of_the_ring(self):
        # ⓘ stands beside ① in a list, so it is the same ring, round the small i.
        glyph = self.font[add_circled.INFORMATION]
        self.assertEqual(len(glyph.foreground), 0)
        self.assertEqual([name for name, *_ in glyph.references],
                         [add_circled.RING_NAME, add_circled.LETTER_NAME])
        [letter] = self.figures(add_circled.INFORMATION)
        self.assertGreaterEqual(measure.gap(letter, self.ring), RING_CLEARANCE)

    def test_two_figures_stand_apart(self):
        close = {}
        for code in add_circled.WHITE:
            figures = self.figures(code)
            if len(figures) == 2 and (white := measure.gap(*figures)) < PAIR_CLEARANCE:
                close[chr(code)] = round(white, 1)
        self.assertEqual(close, {})

    def test_a_teens_one_leaves_room_for_its_second_figure(self):
        wide = {}
        for code, number in add_circled.WHITE.items():
            if number in range(10, 20) and number != 11:
                one, second = map(measure.ink_width, self.figures(code))
                if one / second > ONE_SHARE:
                    wide[chr(code)] = round(one / second, 3)
        self.assertEqual(wide, {})

    def test_every_figure_stands_on_one_row(self):
        # Each figure is a component, narrowed or moved only sideways.
        rows = {(matrix[3], matrix[5]) for code in add_circled.WHITE
                for name, matrix, *_ in self.font[code].references}
        self.assertEqual(rows, {(1, 0)})

    def test_a_black_one_is_its_white_one_filled(self):
        # The ring filled in, with the white one's figures cut out of it, heavier. The number
        # is Unicode's.
        white = {unicodedata.numeric(chr(code)): code for code in add_circled.WHITE}
        self.assertEqual({unicodedata.numeric(chr(code)) for code in add_circled.BLACK},
                         set(white))
        disc = geo.outer(self.ring)
        for code in add_circled.BLACK:
            figures = self.figures(white[unicodedata.numeric(chr(code))])
            with self.subTest(char=chr(code)):
                self.assertEqual(self.font[code].references, ())
                rim, cut = self.black(code)
                self.assertLessEqual(measure.outline_distance(rim, disc), ROUNDING)
                self.assertEqual(len(cut), len(figures))
                for hole, figure in zip(cut, figures):
                    # The figure lies in its hole, which is half the added weight wider on each
                    # side; a pair's move apart by as much.
                    dx = measure.ink_center(hole) - measure.ink_center(figure)
                    self.assertLessEqual(abs(dx), self.black_weight / 2 + ROUNDING)
                    figure = geo.moved(figure, dx, 0)
                    self.assertGreater(measure.covered(figure, hole), 0.99)
                    for outer, inner in zip(hole.boundingBox(), figure.boundingBox()):
                        self.assertLessEqual(abs(outer - inner),
                                             self.black_weight / 2 + ROUNDING)
                    # A screen spreads the light round a dark figure: cut as thin as the white
                    # one's stroke, it reads thinner.
                    self.assertGreater(measure.area(hole), measure.area(figure))

    def test_a_black_ones_figures_keep_their_white(self):
        close = {}
        for code in add_circled.BLACK:
            rim, cut = self.black(code)
            if min(measure.gap(hole, rim) for hole in cut) < RING_CLEARANCE:
                close[chr(code)] = "rim"
            if len(cut) == 2 and measure.gap(*cut) < PAIR_CLEARANCE:
                close[chr(code)] = "pair"
        self.assertEqual(close, {})

    def test_two_side_by_side_do_not_touch(self):
        # The ring keeps a symbol's side room, so two circled numbers in a row stay apart.
        x0, _, x1, _ = self.ring.boundingBox()
        self.assertGreaterEqual(x0, SYMBOL_SIDE)
        self.assertLessEqual(x1, ADVANCE - SYMBOL_SIDE)


class BoldCircledTest(CircledTest):
    sfd = BOLD_SFD
    o_growth = PEN[1] + ROUNDING  # the bold keeps the regular's ring, and the pen grows O
    black_weight = CIRCLED_BLACK_WEIGHT


if __name__ == "__main__":
    unittest.main()
