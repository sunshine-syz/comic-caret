"""Tests for tools/add_math.py and what the math signs must keep.

Run: python3 -m unittest discover tests

The cell, the line box and the side room are checked with every other glyph in test_sanity.py
and test_symbols.py.
"""
import itertools
import pathlib
import sys
import unicodedata
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
# the SFD comparison
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import add_math
import measure
from helpers import SfdTestCase
from project import ADVANCE, AXIS, BOLD_SFD, LINE_BOTTOM, LINE_TOP, ROOT, SFD, WOBBLE
from sfd_files import rerun_differences

GENERATOR = ROOT / "tools" / "add_math.py"
BLOCK = range(0x2200, 0x2300)
# Signs with a mark or a slash on one side, which stand on the axis without it, and those that
# stand on a row of their own.
OFF_AXIS = frozenset("∀∂∃∄∆∇∏∑√∫∴∐∖∔∸≏≐≗≘≙≚≛≜≝≞≟∛∜∬∭∮∯∰∱∲∳∟∠∡⊾∕∁⊎⊍⊌⊺⋀⋁⋂⋃⋔⊿∎∵∓≓≒")
# Sign -> the one it negates, where Unicode gives the pair no decomposition.
NEGATED = {"≨": "≦", "≩": "≧", "⊊": "⊆", "⊋": "⊇", "⋤": "⊑", "⋥": "⊒", "⋦": "≲", "⋧": "≳",
           "⋨": "≾", "⋩": "≿", "≆": "≅", "⊬": "⊢", "⊭": "⊨", "⊮": "⊩", "⊯": "⊫"}
# The tall brackets and the integral, each from its top piece down.
TALL = ("⎛⎜⎝", "⎞⎟⎠", "⎡⎢⎣", "⎤⎥⎦", "⎧⎪⎨⎪⎩", "⎫⎪⎬⎪⎭", "⌠⎮⌡")


class GeneratorTest(unittest.TestCase):
    def test_rerunning_changes_nothing(self):
        # Fails when the generator changed without a rerun, or a sign is missing or was edited
        # by hand.
        self.assertEqual(rerun_differences(SFD, GENERATOR), [])


class MathTest(SfdTestCase):
    def ink(self, char):
        return measure.ink(self.font, ord(char))

    def test_the_block_is_complete(self):
        self.assertEqual([chr(code) for code in BLOCK if code not in self.font], [])

    def test_relations_and_operators_stand_on_the_axis(self):
        # A sign beside = or + reads as one line with it.
        off = {}
        for code in set(add_math.CODES) & set(BLOCK) - set(map(ord, OFF_AXIS | set("≨≩⊊⊋⋤⋥⋦⋧⋨⋩≆"))):
            _, y0, _, y1 = self.ink(chr(code)).boundingBox()
            if abs((y0 + y1) / 2 - AXIS) > WOBBLE:
                off[chr(code)] = round((y0 + y1) / 2)
        self.assertEqual(off, {})

    def test_a_negation_adds_its_slash(self):
        # The slash is what tells the two apart, so it adds ink that the plain sign lacks.
        pairs = dict(NEGATED)
        for code in BLOCK:
            parts = unicodedata.decomposition(chr(code)).split()
            if len(parts) == 2 and parts[1] == "0338":
                pairs[chr(code)] = chr(int(parts[0], 16))
        alike = [sign for sign, plain in pairs.items()
                 if measure.area(self.ink(sign)) < 1.04 * measure.area(self.ink(plain))]
        self.assertEqual(alike, [])

    def test_opposites_mirror_each_other(self):
        # ≪ and ≫ carry the same ink on opposite sides; the slashes and waves lean one way.
        uneven = {}
        for left, right in add_math.OPPOSITE.items():
            if left in "≮≰≨≲≴⋦⪅≸⊀⋠≾⋨⋪⋬⊄⊈⊊⋢⋤":
                continue
            box, other = (self.ink(char).boundingBox() for char in (left, right))
            mirrored = (ADVANCE - other[2], other[1], ADVANCE - other[0], other[3])
            if max(abs(a - b) for a, b in zip(box, mirrored)) > WOBBLE:
                uneven[left + right] = (box, mirrored)
        self.assertEqual(uneven, {})

    def test_counters_stay_open(self):
        # A ring or a triangle the pen or a failed merge filled reads as its black shape.
        filled = [char for char in "⊲⊳⊴⊵⊿⋄⋈⋉⋊∝∘⊸⟜≖≗≜≬⨟⨾⦂⦃⦄⦇⦈⦉⦊⩤⩥⩹⩺⪦⪧⫿ℂℍℕℙℚℝℤ⅀℘ϑϕ"
                  if all(contour.isClockwise() for contour in self.ink(char))]
        self.assertEqual(filled, [])

    def test_strokes_side_by_side_stay_apart(self):
        # Where two strokes of a sign run on side by side, the white between them stays at least a
        # third of a pixel at 16 px, or the two read as one heavy stroke.
        close = {}
        for char in "≋≊≣≪≫⋘⋙⪅⪆⟪⟫∥⫴⫽∬∭⋐⋑≦≧≲≳⋚⋛⪡⪢⫷⫸⪻⪼⊌⊍⊎":
            parts = measure.pieces(self.ink(char))
            white = min((measure.gap(a, b) for i, a in enumerate(parts) for b in parts[i + 1:]),
                        default=0)
            if white < 21:
                close[char] = round(white, 1)
        self.assertEqual(close, {})

    def test_signs_in_a_ring_stay_apart(self):
        # Their ring is most of their ink, so what stands in it has to tell them apart: by half
        # the ink of ⊙'s dot, which is all that tells ⊙ from ○.
        def apart(a, b):
            # On a row, the ink only one of them has lies between every other edge of both.
            edges = [sorted(x for char in (a, b) for span in spans[char][i] for x in span)
                     for i in range(len(rows))]
            return sum(sum(row[1::2]) - sum(row[::2]) for row in edges)
        signs = "⊕⊖⊗⊘⊙⊚⊛⊜⊝◎"
        rows = range(3, 540, 6)
        spans = {char: [measure.spans_at_y(self.ink(char), y) for y in rows]
                 for char in signs + "○"}
        least = apart("⊙", "○") / 2
        alike = {a + b: round(apart(a, b) / least, 2)
                 for a, b in itertools.combinations(signs, 2) if apart(a, b) < least}
        self.assertEqual(alike, {})

    def test_open_strokes_close_no_loop(self):
        # A lazy S whose ends meet its middle reads as ∞, and ϰ or ℵ with a loop as another letter.
        looped = [char for char in "∼∽∾∿≀ϰℵ"
                  if not all(contour.isClockwise() for contour in self.ink(char))]
        self.assertEqual(looped, [])

    def test_kappa_symbol_is_no_x(self):
        # x narrows to its crossing in the middle; ϰ is a stem, a diagonal and a leg, so there it
        # is as wide as two strokes with white between them.
        def across_the_middle(char):
            spans = measure.spans_at_y(self.ink(char), self.font.os2_xheight / 2)
            return spans[-1][1] - spans[0][0]
        self.assertGreater(across_the_middle("ϰ"), 2 * across_the_middle("x"))

    def test_tall_brackets_join_across_lines(self):
        # Each piece runs as far past the line box as │ does where the next one follows, in one
        # stem of one width and place, and stays in the line box where the bracket ends.
        _, low, _, high = self.ink("│").boundingBox()
        wrong = []
        for column in TALL:
            stems = {tuple((round(x0), round(x1)) for x0, x1 in
                           measure.spans_at_y(self.ink(char), y))
                     for upper, lower in itertools.pairwise(column)
                     for char, y in ((upper, LINE_BOTTOM), (upper, low + 1),
                                     (lower, LINE_TOP), (lower, high - 1))}
            boxes = [self.ink(char).boundingBox() for char in column]
            if (len(stems) != 1 or len(*stems) != 1
                    or boxes[0][3] > LINE_TOP or boxes[-1][1] < LINE_BOTTOM
                    or any(box[1] != low for box in boxes[:-1])
                    or any(box[3] != high for box in boxes[1:])):
                wrong.append(column)
        self.assertEqual(wrong, [])

    def test_a_row_of_overlines_joins_over_the_letters(self):
        # SymPy draws the foot of a sum with a row of ‾, so it runs into the next cell as ─ does.
        left, _, right, _ = self.ink("─").boundingBox()
        x0, low, x1, high = self.ink("‾").boundingBox()
        self.assertEqual((x0, x1), (left, right))
        self.assertGreater(low, self.ink("d").boundingBox()[3])
        self.assertLessEqual(high, LINE_TOP)


class BoldMathTest(MathTest):
    sfd = BOLD_SFD


if __name__ == "__main__":
    unittest.main()
