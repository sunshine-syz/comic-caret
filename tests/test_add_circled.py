"""Tests for tools/add_circled.py and what the circled figures ① … ⑳ ⓪ must keep.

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
from project import ADVANCE, ROOT, SFD, SYMBOL_SIDE
from sfd_files import rerun_differences

GENERATOR = ROOT / "tools" / "add_circled.py"
# The least white between a circled number's figures and its ring: Monaspace's ⑳ keeps 24.4,
# scaled to our advance from its 620, the closest of the only reference with them.
RING_CLEARANCE = 23
# The least white between the two figures of ⑩ … ⑳: Monaspace's ⑳ keeps 32.5 at our advance,
# its closest pair.
PAIR_CLEARANCE = 32


class GeneratorTest(unittest.TestCase):
    def test_rerunning_changes_nothing(self):
        # Fails when the generator changed without a rerun, or a circled figure is missing or
        # was edited by hand.
        self.assertEqual(rerun_differences(SFD, GENERATOR), [])


class CircledTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font = fontforge.open(str(SFD))
        cls.ring = measure.ink(cls.font, add_circled.RING_NAME)

    def figures(self, code):
        """The ink of each figure of the circled number at `code`, as placed, left to right."""
        return [geo.transformed(measure.ink(self.font, name), matrix)
                for name, matrix, *_ in self.font[code].references
                if name != add_circled.RING_NAME]

    def test_each_is_the_ring_over_its_numbers_figures(self):
        # The number is Unicode's, not the generator's table: ⑫ shows a one and a two.
        for code in add_circled.CODES:
            number = int(unicodedata.numeric(chr(code)))
            names = [f"{add_circled.FIGURES[int(digit)]}.circled" for digit in str(number)]
            with self.subTest(char=chr(code)):
                glyph = self.font[code]
                self.assertEqual(len(glyph.foreground), 0)
                self.assertEqual([name for name, *_ in glyph.references],
                                 [add_circled.RING_NAME, *names])
                lefts = [layer.boundingBox()[0] for layer in self.figures(code)]
                self.assertEqual(lefts, sorted(lefts))

    def test_figures_keep_clear_of_the_ring(self):
        close = {}
        for code in add_circled.CODES:
            for layer in self.figures(code):
                if (white := measure.gap(layer, self.ring)) < RING_CLEARANCE:
                    close[chr(code)] = round(white, 1)
        self.assertEqual(close, {})

    def test_two_figures_stand_apart(self):
        close = {}
        for code in add_circled.CODES:
            figures = self.figures(code)
            if len(figures) == 2 and (white := measure.gap(*figures)) < PAIR_CLEARANCE:
                close[chr(code)] = round(white, 1)
        self.assertEqual(close, {})

    def test_every_figure_stands_on_one_row(self):
        # Each figure is one component, moved only sideways: ① ⑩ ⑪ show one 1 at one height.
        rows = {(matrix[3], matrix[5]) for code in add_circled.CODES
                for name, matrix, *_ in self.font[code].references}
        self.assertEqual(rows, {(1, 0)})

    def test_two_side_by_side_do_not_touch(self):
        # The ring keeps a symbol's side room, so two circled numbers in a row stay apart.
        x0, _, x1, _ = self.ring.boundingBox()
        self.assertGreaterEqual(x0, SYMBOL_SIDE)
        self.assertLessEqual(x1, ADVANCE - SYMBOL_SIDE)


if __name__ == "__main__":
    unittest.main()
