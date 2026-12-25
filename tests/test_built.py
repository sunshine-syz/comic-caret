"""The built fonts keep what the SFD holds: every character, its advance and its outline, and
the font's names; and they pass ots, the sanitizer browsers run web fonts through.

Run python3 tools/add_ligatures.py and ./build.sh first; see CLAUDE.md.
"""
import itertools
import json
import math
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import zipfile
from typing import ClassVar

import fontforge

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # the tests' shared helpers
import lig_geometry as geo
import project
import sfnt
from add_marks import MARKS, is_top
from bump_version import font_version, sfd_version
from helpers import (
    CIRCUMFLEX_STACKS,
    NerdBuilds,
    nerd_fonts,
    newest_sfd,
    require_current_build,
    require_uvx,
    style_of,
)
from make_italic import SLANT, UPRIGHT, encoded_style
from measure import gap, ink
from project import (
    ADVANCE,
    AXIS,
    FORMATS,
    LINE_BOTTOM,
    LINE_TOP,
    MARK_CLEARANCE,
    ROOT,
    ROUNDING,
    SFD,
    STYLES,
    font_file,
    is_alphanumeric,
    takes_no_cell,
)

FONTS = {style: [font_file(style, ext) for ext in FORMATS] for style in STYLES}
# Converting to TrueType's quadratic curves moves an extreme point by up to 4 units.
BOX_TOLERANCE = 5
# ots, the sanitizer browsers run web fonts through. Pinned, and resolved as of a day as Font
# Bakery is, so that a stricter release can't fail a sound font; bump them on purpose.
OTS = "opentype-sanitizer==9.2.0"
OTS_EXCLUDE_NEWER = "2026-09-30"
SANITIZE = 'import ots, sys; sys.exit(ots.sanitize(sys.argv[1], "/dev/null").returncode)'
# FreeType, for the light autohinting Linux desktops apply by default; pinned as ots is.
FREETYPE = ["--with", "freetype-py==2.5.1", "--with", "fonttools==4.66.1"]
FREETYPE_EXCLUDE_NEWER = "2026-09-30"
# FreeType's load flags: its light autohinting, and native hinting, which runs the font's own
# hints, as hintfull, monochrome and Windows do.
HINTING = {"light": "FT_LOAD_TARGET_LIGHT", "native": "FT_LOAD_DEFAULT"}
# The pieces that run a bar on into the next cell, by the middle piece of the run they meet.
SEAMED = {"hyphen.mid": ["hyphen.sta", "hyphen.end", "less.arrow", "greater.arrow",
                         "less.twohead", "greater.twohead", "less.shaft", "greater.shaft"],
          "equal.mid": ["equal.sta", "equal.end", "less.darrow", "greater.darrow", "less.dtail",
                        "greater.dtail"],
          "underscore.mid": ["underscore.sta", "underscore.end"],
          "numbersign.mid": ["numbersign.sta", "numbersign.end"]}
# Prints {piece: [sizes]}: the pixel sizes, 8 to 36, where the piece's bar ends at a seam on a
# corner of the middle piece's (its first or last point at a height) and lands half a pixel
# or more off the middle piece's there under the hinting a HINTING flag names.
SEAMS = """
import json, sys
import freetype
from fontTools.ttLib import TTFont

path, seamed, flag = sys.argv[1], json.loads(sys.argv[2]), getattr(freetype, sys.argv[3])
order = TTFont(path).getGlyphOrder()
face = freetype.Face(path)

def hinted(name, size):
    face.set_pixel_sizes(0, size)
    face.load_glyph(order.index(name), freetype.FT_LOAD_NO_SCALE)
    points = [tuple(p) for p in face.glyph.outline.points]
    face.load_glyph(order.index(name), flag | freetype.FT_LOAD_NO_BITMAP)
    return dict(zip(points, (y for _, y in face.glyph.outline.points)))

def corners(points):
    heights = {y for _, y in points}
    return ({min(p for p in points if p[1] == y) for y in heights}
            | {max(p for p in points if p[1] == y) for y in heights})

off = {}
for middle, pieces in seamed.items():
    for size in range(8, 37):
        mid = hinted(middle, size)
        for name in pieces:
            piece = hinted(name, size)
            shared = corners(mid) & corners(piece)
            if any(abs(piece[c] - mid[c]) >= 32 for c in shared):
                off.setdefault(name, []).append(size)
print(json.dumps(off))
"""
# Prints {glyph: [glyf box, its points' box, hmtx side bearing]} for each glyph whose box or
# side bearing is not its points', and the head table's box and hhea's extents when they are
# not theirs.
BOXES = """
import json, sys
from fontTools.ttLib import TTFont

font = TTFont(sys.argv[1])
glyf, hmtx, head, hhea = font["glyf"], font["hmtx"], font["head"], font["hhea"]
off, boxes = {}, []
for name in font.getGlyphOrder():
    glyph = glyf[name]
    if glyph.numberOfContours == 0:
        continue
    found = [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax]
    glyph.recalcBounds(glyf)
    box = [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax]
    boxes.append(box)
    if found != box or hmtx[name][1] != box[0]:
        off[name] = [found, box, hmtx[name][1]]
union = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
         max(b[3] for b in boxes)]
if [head.xMin, head.yMin, head.xMax, head.yMax] != union:
    off["head"] = [[head.xMin, head.yMin, head.xMax, head.yMax], union]
extents = [hhea.minLeftSideBearing, hhea.minRightSideBearing, hhea.xMaxExtent]
hhea.recalc(font)  # from the boxes recalculated above
if extents != [hhea.minLeftSideBearing, hhea.minRightSideBearing, hhea.xMaxExtent]:
    off["hhea"] = [extents, [hhea.minLeftSideBearing, hhea.minRightSideBearing, hhea.xMaxExtent]]
print(json.dumps(off))
"""
# Prints {glyph: {size: contrast}} for = and the pieces of == under native hinting at 8 to 16
# px: how much lighter than the lighter bar the lightest pixel row between the bars is, from 0,
# one grey band, to 1.
EQUALS_BARS = """
import json, sys
import freetype

face = freetype.Face(sys.argv[1])
contrast = {}
for name in json.loads(sys.argv[2]):
    contrast[name] = {}
    for size in range(8, 17):
        face.set_pixel_sizes(0, size)
        face.load_glyph(face.get_name_index(name.encode()),
                        freetype.FT_LOAD_DEFAULT | freetype.FT_LOAD_NO_BITMAP | freetype.FT_LOAD_RENDER)
        bitmap = face.glyph.bitmap
        rows = [max(bitmap.buffer[r * bitmap.pitch:r * bitmap.pitch + bitmap.width]) / 255
                for r in range(bitmap.rows)]
        if len(rows) < 3:  # no row between two bars
            contrast[name][size] = 0
            continue
        gap = min(range(1, len(rows) - 1), key=rows.__getitem__)
        contrast[name][size] = min(max(rows[:gap]), max(rows[gap + 1:])) - rows[gap]
print(json.dumps(contrast))
"""
# Prints {glyph: {size: [low, high]}} for = and the glyphs in sys.argv[3] at 8 to 24 px under
# the hinting the flag sys.argv[2] names: the hinted heights, in px, of the lower bar's top and
# the upper bar's foot, or null where they can't be found. A head or slash crosses the bitmap's
# rows, so the bars are found in the outline: their inner edges are the level edges that lie,
# unhinted, within the wobble sys.argv[4] inside ='s. FreeType's CFF hinter may close a contour
# with a point of its own, after the contour's points, so points are matched by contour.
BAR_EDGES = """
import json, sys
import freetype

face, flag = freetype.Face(sys.argv[1]), getattr(freetype, sys.argv[2])
WOBBLE = float(sys.argv[4])

def contours(gid, flags):
    face.load_glyph(gid, flags | freetype.FT_LOAD_NO_BITMAP)
    points, ends = face.glyph.outline.points, face.glyph.outline.contours
    return [points[a:b + 1] for a, b in zip([0] + [end + 1 for end in ends[:-1]], ends)]

def level_points(rings, height, inward):
    # A bar edge runs level within half the wobble, as level() draws the pieces, and runs
    # across at least twice the wobble: flatter than the heads' arms and ≠'s slash.
    found = set()
    for c, ring in enumerate(rings):
        for i, ((xa, ya), (xb, yb)) in enumerate(zip(ring, ring[1:] + ring[:1])):
            if abs(ya - yb) > WOBBLE / 2 or abs(xa - xb) < 2 * WOBBLE:
                continue
            for k, y in ((i, ya), ((i + 1) % len(ring), yb)):
                if 0 <= (y - height) * inward <= WOBBLE:
                    found.add((c, k))
    return found

(_, lower_top), (upper_foot, _) = sorted(
    (min(y for _, y in ring), max(y for _, y in ring))
    for ring in contours(face.get_name_index(b"equal"), freetype.FT_LOAD_NO_SCALE))
edges = {}
for name in ["equal"] + json.loads(sys.argv[3]):
    gid = face.get_name_index(name.encode())
    rings = contours(gid, freetype.FT_LOAD_NO_SCALE)
    lower, upper = level_points(rings, lower_top, -1), level_points(rings, upper_foot, 1)
    edges[name] = {}
    for size in range(8, 25):
        face.set_pixel_sizes(0, size)
        hinted = contours(gid, flag)
        if (not lower or not upper or len(hinted) != len(rings)
                or any(len(h) < len(r) for h, r in zip(hinted, rings))):
            edges[name][size] = None
            continue
        edges[name][size] = [max(hinted[c][k][1] for c, k in lower) / 64,
                             min(hinted[c][k][1] for c, k in upper) / 64]
print(json.dumps(edges))
"""
# Prints {"<greek> <end>": [sizes]}: the pixel sizes, 8 to 24, where the hinted end ("top" or
# "foot") of a Greek letter lands half a pixel or more off the Latin letter named for it in
# sys.argv[3], {end: {greek: latin}}, under the hinting the HINTING flag sys.argv[2] names.
GREEK_ROWS = """
import json, sys
import freetype

face, flag = freetype.Face(sys.argv[1]), getattr(freetype, sys.argv[2])

def ends(char, size):
    face.set_pixel_sizes(0, size)
    face.load_char(char, flag | freetype.FT_LOAD_NO_BITMAP)
    ys = [y for _, y in face.glyph.outline.points]
    return {"foot": min(ys), "top": max(ys)}

off = {}
for end, rows in json.loads(sys.argv[3]).items():
    for greek, latin in rows.items():
        for size in range(8, 25):
            if abs(ends(greek, size)[end] - ends(latin, size)[end]) >= 32:
                off.setdefault(f"{greek} {end}", []).append(size)
print(json.dumps(off, ensure_ascii=False))
"""
# Prints {piece: [sizes]}: the pixel sizes, 8 to 36, where a run piece in sys.argv[2],
# {piece: plain}, lies off its plain character's rows under the hinting the HINTING flag
# sys.argv[3] names: in the bitmap's middle column, past the round ends, some pixel row's
# coverage differs by half or more. Less is an edge left inside a row in both, a few units
# apart, which reads alike.
PLAIN_ROWS = """
import json, sys
import freetype

face, flag = freetype.Face(sys.argv[1]), getattr(freetype, sys.argv[3])

def column(name):
    face.load_glyph(face.get_name_index(name.encode()), flag | freetype.FT_LOAD_RENDER)
    bitmap, top = face.glyph.bitmap, face.glyph.bitmap_top
    middle = bitmap.width // 2
    return {top - r: bitmap.buffer[r * bitmap.pitch + middle] for r in range(bitmap.rows)}

off = {}
for piece, plain in json.loads(sys.argv[2]).items():
    for size in [*range(8, 25), 28, 32, 36]:
        face.set_pixel_sizes(0, size)
        a, b = column(piece), column(plain)
        if any(abs(a.get(row, 0) - b.get(row, 0)) >= 128 for row in a.keys() | b.keys()):
            off.setdefault(piece, []).append(size)
print(json.dumps(off))
"""
# Prints [glyph]: the OTF's glyphs that have horizontal stems and hint masks, none of which
# sets one of those stems, so the CFF hinter leaves the glyph unhinted.
UNMASKED = """
import json, sys
from fontTools.ttLib import TTFont

font = TTFont(sys.argv[1])
strings = font["CFF "].cff.topDictIndex[0].CharStrings
off = []
for name in font.getGlyphOrder():
    strings[name].decompile()
    program = strings[name].program
    first = next(i for i, token in enumerate(program) if isinstance(token, str))
    if program[first] not in ("hstem", "hstemhm"):
        continue
    stems = first // 2  # an odd count of numbers leads with the glyph's width
    masks = [program[i + 1] for i, token in enumerate(program) if token == "hintmask"]
    if masks and not any(int.from_bytes(m, "big") >> (8 * len(m) - stems) for m in masks):
        off.append(name)
print(json.dumps(off))
"""
# Prints {row: [sizes]}: the pixel sizes, 8 to 36, where the pictures of a row in sys.argv[2]
# don't share their top and foot pixel rows (the outermost rows a pixel of which is at least
# half covered, or none where no pixel is) under the font's own hints.
PICTURE_ROWS = """
import json, sys
import freetype

face = freetype.Face(sys.argv[1])

def ends(char):
    face.load_char(char, freetype.FT_LOAD_DEFAULT | freetype.FT_LOAD_RENDER)
    bitmap, top = face.glyph.bitmap, face.glyph.bitmap_top
    dark = [r for r in range(bitmap.rows)
            if max(bitmap.buffer[r * bitmap.pitch:r * bitmap.pitch + bitmap.width]) >= 128]
    return (top - dark[0], top - dark[-1]) if dark else None

off = {}
for row in json.loads(sys.argv[2]):
    for size in [*range(8, 25), 28, 32, 36]:
        face.set_pixel_sizes(0, size)
        if len({ends(char) for char in row}) > 1:
            off.setdefault(row, []).append(size)
print(json.dumps(off, ensure_ascii=False))
"""
# Prints {pair: [sizes]}: the pixel sizes, 8 to 36, where the two characters of a pair in
# sys.argv[2] stand on different pixel rows under the font's own hints: some row's darkest
# pixel differs by half or more. Less is a round end a few units apart, which reads alike.
PAIR_ROWS = """
import json, sys
import freetype

face = freetype.Face(sys.argv[1])

def rows(char):
    face.load_char(char, freetype.FT_LOAD_DEFAULT | freetype.FT_LOAD_RENDER)
    bitmap, top = face.glyph.bitmap, face.glyph.bitmap_top
    return {top - r: max(bitmap.buffer[r * bitmap.pitch:r * bitmap.pitch + bitmap.width])
            for r in range(bitmap.rows)}

off = {}
for pair in json.loads(sys.argv[2]):
    for size in [*range(8, 25), 28, 32, 36]:
        face.set_pixel_sizes(0, size)
        a, b = rows(pair[0]), rows(pair[1])
        if any(abs(a.get(row, 0) - b.get(row, 0)) >= 128 for row in a.keys() | b.keys()):
            off.setdefault(pair, []).append(size)
print(json.dumps(off, ensure_ascii=False))
"""
OPEN = "import fontforge, sys; fontforge.open(sys.argv[1])"
HHEA_LINE = 4  # offset of hhea.ascender, then descender and lineGap
OS2_LINE = 68  # offset of OS/2.sTypoAscender, then sTypoDescender, sTypoLineGap, usWinAscent
#                and usWinDescent
HEAD_REVISION = 4  # offset of head.fontRevision, a 16.16 fixed-point number
HEAD_MODIFIED = 28  # offset of head.modified
HEAD_MAC_STYLE = 44  # offset of head.macStyle; bit 0 is bold
MAC_EPOCH = 2082844800  # seconds from 1904-01-01, where head's dates count from, to 1970-01-01
GENERATE = ROOT / "tools" / "generate.py"


def shaped(font, text):
    """hb-shape's JSON glyphs for `text`, ligatures off, with their extents."""
    return project.shaped(font, text, "--show-extents", "--features=-calt",
                          "--preserve-default-ignorables")


def shape(font, text):
    """[(glyph name, advance, (x0, y0, x1, y1))] for each character of `text`, ligatures off."""
    return [(g["g"], g["ax"], (g["xb"], g["yb"] + g["h"], g["xb"] + g["w"], g["yb"]))
            for g in shaped(font, text)]


def placed(font, text):
    """[(cluster, glyph name, (x0, y0, x1, y1))]: each glyph's ink where shaping puts it."""
    out, pen = [], 0
    for g in shaped(font, text):
        x, y = pen + g["dx"], g["dy"]
        out.append((g["cl"], g["g"], (x + g["xb"], y + g["yb"] + g["h"],
                                      x + g["xb"] + g["w"], y + g["yb"])))
        pen += g["ax"]
    return out


def advances(font):
    """{glyph name: advance} as the font file itself gives them, whatever shaping does."""
    opened = fontforge.open(str(font))
    widths = {glyph.glyphname: glyph.width for glyph in opened.glyphs()}
    opened.close()
    return widths


def english_names(font):
    """{name ID: text} of the font file's Windows English (US) name records."""
    return {name_id: text.decode("utf-16-be")
            for *key, name_id, text in sfnt.names(sfnt.tables(font)[b"name"])
            if tuple(key) == sfnt.WINDOWS_ENGLISH}


def line_boxes(font):
    """The font file's line box as each platform reads it: hhea's ascender, descender and line
    gap (macOS, FreeType), OS/2's typo ones (DirectWrite, with USE_TYPO_METRICS) and its win
    ascent and descent (GDI), the descents counted down."""
    tables = sfnt.tables(font)
    ascent, descent, gap = struct.unpack_from(">3h", tables[b"hhea"], HHEA_LINE)
    typo_ascent, typo_descent, typo_gap, win_ascent, win_descent = struct.unpack_from(
        ">3h2H", tables[b"OS/2"], OS2_LINE)
    return {"hhea": (ascent, descent, gap), "typo": (typo_ascent, typo_descent, typo_gap),
            "win": (win_ascent, -win_descent, 0)}


def name_platforms(font):
    """{platform ID} of the font file's name records."""
    return {platform for platform, *_ in sfnt.names(sfnt.tables(font)[b"name"])}


def cmap_encodings(font):
    """{(platform, encoding)} of the font file's cmap subtables."""
    cmap = sfnt.tables(font)[b"cmap"]
    count = struct.unpack_from(">H", cmap, 2)[0]
    return {struct.unpack_from(">HH", cmap, 4 + 8 * i) for i in range(count)}


def opening_warnings(font):
    """The lines FontForge prints while it opens `font`. Its C code writes them to the
    process's stderr, past Python's sys.stderr, so a subprocess is the simplest way to catch
    them."""
    result = subprocess.run([sys.executable, "-c", OPEN, str(font)],
                            capture_output=True, text=True, check=True)
    return result.stderr.splitlines()


def sanitize(font):
    """ots run on `font`: its exit status, and what it printed."""
    command = ["uvx", "--exclude-newer", OTS_EXCLUDE_NEWER, "--from", OTS, "python", "-c",
               SANITIZE, str(font)]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def run_freetype(script, *args):
    """The JSON that `script` prints when the pinned FreeType runs it with `args`."""
    command = ["uvx", "--exclude-newer", FREETYPE_EXCLUDE_NEWER, *FREETYPE, "python", "-c",
               script, *map(str, args)]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


class BuiltFontTest(unittest.TestCase):
    style = "Regular"

    @classmethod
    def setUpClass(cls):
        require_current_build((cls.style,))
        cls.fonts = FONTS[cls.style]
        sfd = fontforge.open(str(STYLES[cls.style]))
        glyphs = sorted((g for g in sfd.glyphs() if g.unicode >= 0), key=lambda g: g.unicode)
        cls.text = "".join(chr(g.unicode) for g in glyphs if not takes_no_cell(g.unicode))
        cls.names = [g.glyphname for g in glyphs if not takes_no_cell(g.unicode)]
        cls.boxes = [g.boundingBox() for g in glyphs if not takes_no_cell(g.unicode)]
        cls.marks = [(chr(g.unicode), g.glyphname, g.boundingBox())
                     for g in glyphs if takes_no_cell(g.unicode)]
        cls.widths = {g.glyphname: g.width for g in sfd.glyphs()}
        # The version string takes the form the OpenType spec gives it, and the unique ID the
        # one fontmake gives it, which names the release rather than the day of the build.
        cls.version = font_version(sfd.version)
        cls.font_names = {1: sfd.familyname, 2: cls.style,
                          3: f"{cls.version};{sfd.os2_vendor};{sfd.fontname}", 4: sfd.fullname,
                          5: f"Version {cls.version}", 6: sfd.fontname}

    def test_width_tables_declare_the_cell(self):
        # Apps that size the cell from these tables, not from the glyphs, read the cell here.
        for font in self.fonts:
            with self.subTest(font=font.name):
                tables = sfnt.tables(font)
                avg_char_width = struct.unpack_from(">h", tables[b"OS/2"], 2)[0]
                advance_width_max = struct.unpack_from(">H", tables[b"hhea"], 10)[0]
                is_fixed_pitch = struct.unpack_from(">I", tables[b"post"], 12)[0]
                self.assertEqual(avg_char_width, ADVANCE)
                self.assertEqual(advance_width_max, ADVANCE)
                self.assertNotEqual(is_fixed_pitch, 0)

    def test_every_character_reaches_its_glyph_one_cell_wide(self):
        # But the combining marks and the zero-width format characters, which take no room.
        # Each is shaped alone: a shaper zeroes a mark's advance and puts a run of marks in
        # canonical order.
        for font in self.fonts:
            with self.subTest(font=font.name):
                shaped = shape(font, self.text)
                self.assertEqual([name for name, _, _ in shaped], self.names)
                self.assertEqual({advance for _, advance, _ in shaped}, {ADVANCE})
                marks = [shape(font, char) for char, _, _ in self.marks]
                self.assertEqual([[(name, advance) for name, advance, _ in glyphs]
                                  for glyphs in marks],
                                 [[(name, 0)] for _, name, _ in self.marks])

    def test_outlines_keep_their_extent(self):
        # A composite generated in the process that edited its base keeps the old bounds.
        for font in self.fonts:
            with self.subTest(font=font.name):
                built = shape(font, self.text)
                built += [glyph for char, _, _ in self.marks for glyph in shape(font, char)]
                boxes = self.boxes + [box for _, _, box in self.marks]
                moved = {name: box for (name, _, box), sfd_box in zip(built, boxes, strict=True)
                         if any(abs(a - b) > BOX_TOLERANCE for a, b in zip(box, sfd_box))}
                self.assertEqual(moved, {})

    def test_the_fonts_give_every_glyph_its_advance(self):
        # hb-shape zeroes a mark's advance whatever the font gives it, and FontForge gives
        # every glyph of a TTF one advance when all but the zero-width ones share it.
        for font in self.fonts:
            with self.subTest(font=font.name):
                wrong = {name: width for name, width in advances(font).items()
                         if name in self.widths and width != self.widths[name]}
                self.assertEqual(wrong, {})

    def test_fonts_carry_the_names_of_the_sfd(self):
        # The typographic family and subfamily, where a font has them, name the same family
        # and style as 1 and 2 do for a regular or an italic.
        for font in self.fonts:
            with self.subTest(font=font.name):
                names = english_names(font)
                expected = self.font_names | {typographic: self.font_names[legacy]
                                              for typographic, legacy in ((16, 1), (17, 2))
                                              if typographic in names}
                self.assertEqual({name_id: names.get(name_id) for name_id in expected},
                                 expected)

    def test_head_carries_the_version_of_the_names(self):
        # fontconfig reads the version here, so head must carry name ID 5's X.Y00.
        # 1/0x10000 is the step of the 16.16 number.
        for font in self.fonts:
            with self.subTest(font=font.name):
                revision = struct.unpack_from(">l", sfnt.tables(font)[b"head"], HEAD_REVISION)[0]
                self.assertAlmostEqual(revision / 0x10000, float(self.version),
                                       delta=1 / 0x10000)

    def test_fonts_carry_no_fontforge_table(self):
        # FFTM is FontForge's record of when it and the font were made; nothing else reads it.
        for font in self.fonts:
            with self.subTest(font=font.name):
                self.assertNotIn(b"FFTM", set(sfnt.tables(font)))

    def test_formats_share_the_modification_date(self):
        # Both are dated by SOURCE_DATE_EPOCH, so the two files of one build agree.
        otf, ttf = (struct.unpack_from(">q", sfnt.tables(font)[b"head"], HEAD_MODIFIED)[0]
                    for font in self.fonts)
        self.assertEqual(otf, ttf)

    def test_every_platform_reads_one_line_box(self):
        # So a terminal, a GDI app and a browser space lines alike, 1.35 em apart.
        for font in self.fonts:
            with self.subTest(font=font.name):
                self.assertEqual(set(line_boxes(font).values()), {(LINE_TOP, LINE_BOTTOM, 0)})

    def test_cmap_has_no_mac_roman_subtable(self):
        # Every current platform reads the Unicode subtables; the Mac Roman one only repeats
        # 256 of their characters in an old encoding.
        for font in self.fonts:
            with self.subTest(font=font.name):
                self.assertNotIn(sfnt.MAC_ROMAN, cmap_encodings(font))

    def test_hint_masks_name_only_the_glyphs_stems(self):
        # A CFF hint mask has a bit for each of the glyph's stems; one set past them is
        # malformed, and FontForge warns about it as it reads the glyph.
        otf = font_file(self.style, "otf")
        self.assertEqual([line for line in opening_warnings(otf) if "Hint mask" in line], [])

    def test_otf_takes_no_hints_from_the_composites(self):
        # FontForge keeps a composite's hints when a part is redrawn, and does not mark them
        # stale: Braille's dots shipped with the stems of the rows they had left. So the build
        # hints every composite again, and the SFD's composites without their hints build the
        # same glyphs.
        head, *glyphs = project.STYLES[self.style].read_text(encoding="utf-8").split(
            "\nStartChar: ")
        bare = [glyph if "\nRefer: " not in glyph else "\n".join(
            line for line in glyph.split("\n") if not line.startswith(("HStem: ", "VStem: ")))
            for glyph in glyphs]
        self.assertNotEqual(bare, glyphs)
        with tempfile.TemporaryDirectory() as tmp:
            copy, out = pathlib.Path(tmp) / "bare.sfd", pathlib.Path(tmp) / "bare.otf"
            copy.write_text("\nStartChar: ".join([head, *bare]), encoding="utf-8")
            subprocess.run(["fontforge", "-quiet", "-script", str(GENERATE), str(copy), str(out)],
                           check=True, capture_output=True)
            same = sfnt.tables(out)[b"CFF "] == sfnt.tables(font_file(self.style, "otf"))[b"CFF "]
            self.assertTrue(same, "the OTF's glyphs change with the composites' saved hints")

    def test_letters_have_a_hint_edge_in_each_zone_that_holds_them(self):
        # The CFF hinter aligns hint edges, not the outline's extremes, to the alignment zones:
        # a letter or figure whose top or foot lies in a zone where none of its stems or ghosts
        # ends stood a row off the rest, as the bold E did at 14, 20 and 23 px.
        otf = fontforge.open(str(font_file(self.style, "otf")))
        blues, other = otf.private["BlueValues"], otf.private["OtherBlues"]
        fuzz = 1  # the CFF default; the fonts set no BlueFuzz
        tops = list(zip(blues[2::2], blues[3::2]))
        feet = [tuple(blues[:2]), *zip(other[::2], other[1::2])]
        for glyph in otf.glyphs():
            if not is_alphanumeric(glyph.unicode):
                continue
            # FontForge reads a top ghost as (edge, -20) and a bottom one as (edge + 21, -21).
            # Any other negative width is undefined in CFF, and FreeType aligned neither edge
            # of such a stem to a zone: the bold U's top stood a row high at 20 and 23 px.
            # Two ghosts across one span share a hint mask, and their edges cross as they are
            # hinted: the italic m's right foot fell under the baseline at 20 and 22 px.
            hints = glyph.hhints
            ghosts = [sorted((y, y + w)) for y, w in hints if w in (-20, -21)]
            with self.subTest(glyph=glyph.glyphname, hints=hints):
                self.assertTrue(all(w >= 0 or w in (-20, -21) for _, w in hints))
                self.assertFalse(any(a0 < b1 and b0 < a1 for (a0, a1), (b0, b1)
                                     in itertools.combinations(ghosts, 2)))
            top_edges = [y if w == -20 else y + w for y, w in hints if w != -21]
            foot_edges = [y + w if w == -21 else y for y, w in hints if w != -20]
            _, y0, _, y1 = glyph.boundingBox()
            for y, zones, edges in ((y1, tops, top_edges), (y0, feet, foot_edges)):
                for low, high in zones:
                    if low - fuzz <= y <= high + fuzz:
                        with self.subTest(glyph=glyph.glyphname, extreme=y):
                            self.assertTrue(any(low - fuzz <= e <= high + fuzz for e in edges))
        otf.close()

    def test_mac_style_has_the_bold_bit_in_the_bold_alone(self):
        # make_bold leaves macStyle to FontForge, which derives it from the weight.
        for font in self.fonts:
            with self.subTest(font=font.name):
                mac_style = struct.unpack_from(">H", sfnt.tables(font)[b"head"], HEAD_MAC_STYLE)[0]
                self.assertEqual(mac_style & 1, int(self.style == "Bold"))


class GenerateDateTest(unittest.TestCase):
    def test_both_formats_carry_the_build_time(self):
        epoch = 1700000000
        with tempfile.TemporaryDirectory() as tmp:
            for ext in FORMATS:
                out = pathlib.Path(tmp) / f"ComicCaret-Regular.{ext}"
                result = subprocess.run(
                    ["fontforge", "-quiet", "-script", str(GENERATE), str(SFD), str(out)],
                    check=False, text=True, capture_output=True,
                    env={**os.environ, "SOURCE_DATE_EPOCH": str(epoch)})
                self.assertEqual(result.returncode, 0, result.stderr)
                with self.subTest(format=ext):
                    head = sfnt.tables(out)[b"head"]
                    self.assertEqual(struct.unpack_from(">q", head, HEAD_MODIFIED)[0],
                                     epoch + MAC_EPOCH)


class ItalicBuiltFontTest(BuiltFontTest):
    style = "Italic"


class BoldBuiltFontTest(BuiltFontTest):
    style = "Bold"


class LigatureSeamTest(unittest.TestCase):
    """Under FreeType's light and native hinting, each ligature piece's bar meets the next
    piece's on the same pixel rows. The autohinter, and ttfautohint's hints, which follow it,
    hint each glyph alone, so a bar edge that strays from its profile, or an arm end aligned to
    the baseline or x-height zone, moves that piece's bar a row off. The seams are checked
    in the TrueType fonts only: FreeType reads the OpenType fonts' own hints. Skips without
    uvx."""

    style = "Regular"

    @classmethod
    def setUpClass(cls):
        require_uvx()
        require_current_build((cls.style,))

    def test_pieces_meet_on_the_same_pixel_rows(self):
        for hinting, flag in HINTING.items():
            off = run_freetype(SEAMS, font_file(self.style, "ttf"), json.dumps(SEAMED), flag)
            with self.subTest(hinting=hinting):
                self.assertEqual(off, {})

    def test_equals_keeps_two_bars_under_native_hinting(self):
        # Each font's own hints keep a white row between the bars at text sizes. The unhinted
        # TTF blurred them into one grey band at 11 px (0.02), and every font did at 8 px while
        # the gap was 106. The floors are the references' lowest: Intel One Mono's, 0.33 at 8 px
        # and 0.64 at 9 px, where Fira Code keeps 0.75 and Maple Mono 0.78.
        # The pieces of == are drawn level on a profile of their own (add_ligatures.RUNS).
        floors = {8: 0.33, **dict.fromkeys(range(9, 17), 0.64)}
        glyphs = ["equal", "equal.sta", "equal.mid", "equal.end"]
        for ext in FORMATS:
            found = run_freetype(EQUALS_BARS, font_file(self.style, ext), json.dumps(glyphs))
            for glyph, contrasts in found.items():
                for size, contrast in contrasts.items():
                    with self.subTest(ext=ext, glyph=glyph, size=size):
                        self.assertGreaterEqual(contrast, floors[int(size)])

    # The references' lowest white row between ='s bars, measured as below at 8 to 16 px:
    # Intel One Mono's 0.875 at 8 px. The bold's is the reference bolds' lowest, Fira Code
    # Bold's 0.71875 at 11 px.
    white_floor = 0.875
    # The glyphs drawn with ='s bars, and those of them that stand alone beside =.
    DRAWN_BARS = ("notequal", "arrowdblleft", "arrowdblright", "arrowdblboth", "less.darrow",
                  "greater.darrow", "less.dtail", "greater.dtail")
    BESIDE_EQUAL = ("notequal", "arrowdblleft", "arrowdblright", "arrowdblboth")
    # Known exceptions, by format and glyph, at the sizes given or at every size (None): the
    # TTF's double arrows, which ttfautohint places from their heads' ends where it links them
    # to the bars (⇔ at 11-12, 16-17 and 20-21 px in the regular), and from a cause not found
    # at 22-23 px (12 in the bold).
    off_equals_rows: ClassVar = {
        "ttf": dict.fromkeys(["arrowdblleft", "arrowdblright", "arrowdblboth"])}

    def bar_edges(self, ext, glyphs):
        return run_freetype(BAR_EDGES, font_file(self.style, ext), HINTING["native"],
                            json.dumps(glyphs), project.WOBBLE)

    def test_drawn_bars_keep_a_white_row_under_native_hinting(self):
        # ttfautohint hinted ≠ and ⇔, outside its Latin ranges, with stem widths of their own
        # that put their bars on touching rows at 8 px. White: the share of the whitest pixel
        # row that lies between the bars' hinted inner edges, from 0, touching, to 1.
        for ext in FORMATS:
            for glyph, sizes in self.bar_edges(ext, self.DRAWN_BARS).items():
                for size, edges in sizes.items():
                    if int(size) > 16:
                        continue
                    with self.subTest(ext=ext, glyph=glyph, size=size):
                        self.assertIsNotNone(edges, "no bars found")
                        low, high = edges
                        white = max(max(0, min(high, row + 1) - max(low, row))
                                    for row in range(math.floor(low) - 1, math.ceil(high) + 1))
                        self.assertGreaterEqual(white, self.white_floor)

    def test_bars_beside_equals_stand_on_its_rows_under_native_hinting(self):
        # As ≠ sits beside = in a line, its bars round to ='s rows. ttfautohint snapped ≠'s
        # slash foot to the baseline zone and placed the bars from it, a row off = at 9-12 px.
        for ext in FORMATS:
            edges = self.bar_edges(ext, self.BESIDE_EQUAL)
            for glyph in self.BESIDE_EQUAL:
                known = self.off_equals_rows.get(ext, {}).get(glyph, set())
                for size, bars in edges[glyph].items():
                    if known is None or int(size) in known:
                        continue
                    equals = edges["equal"][size]
                    with self.subTest(ext=ext, glyph=glyph, size=size):
                        self.assertIsNotNone(bars, "no bars found")
                        self.assertIsNotNone(equals, "no bars found in =")
                        for edge, equal in zip(bars, equals):
                            self.assertLess(abs(edge - equal), 0.5)

    # The middle pieces of the bar runs, which stand in a line beside their plain character,
    # as -- beside -.
    BESIDE_PLAIN: ClassVar = {"hyphen.mid": "hyphen", "equal.mid": "equal",
                              "underscore.mid": "underscore"}
    # Known exceptions, by format and piece, at these sizes. ttfautohint and FreeType's light
    # autohinter hint each glyph by its own outline: they place ='s upper bar from its wobbly
    # top edge and the straight piece's from its foot, a row higher, and -'s bar, whose foot
    # slopes from 227 to 235, a row over the piece's.
    off_plain_rows: ClassVar = {"ttf": {"hyphen.mid": {13, 14, 15}, "equal.mid": {22, 23, 32, 36}}}

    def test_pieces_stand_on_their_plain_characters_rows(self):
        # FreeType's CFF hinter snaps one edge of a stem to the grid, so a piece rounds as
        # its plain character does where it has the same stems: -- stood a row under - at 11
        # and 24 px while it kept its profile's stem, 231-310, and - its own, 235-311.
        for ext in FORMATS:
            known = self.off_plain_rows.get(ext, {})
            for hinting, flag in HINTING.items():
                off = run_freetype(PLAIN_ROWS, font_file(self.style, ext),
                                   json.dumps(self.BESIDE_PLAIN), flag)
                off = {piece: sizes for piece, sizes in off.items()
                       if set(sizes) - known.get(piece, set())}
                with self.subTest(ext=ext, hinting=hinting):
                    self.assertEqual(off, {})


class OtfHintTest(unittest.TestCase):
    """The OpenType fonts' own hints, which FreeType's CFF hinter reads under light and native
    hinting alike. The TrueType fonts' hints are ttfautohint's, which hints each glyph by its
    own outline. Skips without uvx."""

    style = "Regular"
    # Pictures drawn at one height, which stand side by side in a status line or a task list.
    # ☑'s tick rises past the box, so it is left out.
    PICTURE_ROWS = ("⏸⏵⏹⏺", "■□☐☒", "◼◻")

    @classmethod
    def setUpClass(cls):
        require_uvx()
        require_current_build((cls.style,))

    def test_every_hinted_glyph_masks_in_a_stem(self):
        # FontForge wrote the glyphs built from a turned or scaled reference with hint masks
        # that set none of their stems, so ) ] } ∀ ∃ ⏹ ◼ and 12 more went unhinted.
        self.assertEqual(run_freetype(UNMASKED, font_file(self.style, "otf")), [])

    def test_turned_brackets_stand_on_their_pairs_rows(self):
        # ) ] } are ( [ { turned, and the CFF hinter snaps one edge of each stem: FontForge
        # hinted the italic ( at its foot alone and ) at its top alone, and the two stood on
        # different rows at 7 of 20 sizes from 8 to 36 px.
        pairs = json.dumps(["()", "[]", "{}"])
        self.assertEqual(run_freetype(PAIR_ROWS, font_file(self.style, "otf"), pairs), {})

    def test_pictures_of_a_row_share_its_pixel_rows(self):
        # Each picture rounded by its own stems: ⏵ ⏸ ⏺ ended on different rows at 10 of 20
        # sizes from 8 to 36 px, ■ and ☐ at 8.
        rows = json.dumps(self.PICTURE_ROWS, ensure_ascii=False)
        self.assertEqual(run_freetype(PICTURE_ROWS, font_file(self.style, "otf"), rows), {})


class ItalicOtfHintTest(OtfHintTest):
    style = "Italic"


class BoldOtfHintTest(OtfHintTest):
    style = "Bold"


class GlyphBoxTest(unittest.TestCase):
    """In the TTF each glyph's box is its points' box, as tools that recompute it find it: the
    Nerd Fonts patcher does, so a box FontForge wrote a unit off gave the two builds different
    extents (hb-shape --show-extents). Skips without uvx."""

    style = "Regular"

    @classmethod
    def setUpClass(cls):
        require_uvx()
        require_current_build((cls.style,))

    def test_boxes_are_their_points_boxes(self):
        self.assertEqual(run_freetype(BOXES, font_file(self.style, "ttf")), {})


class ItalicGlyphBoxTest(GlyphBoxTest):
    style = "Italic"


class BoldGlyphBoxTest(GlyphBoxTest):
    style = "Bold"


class ItalicLigatureSeamTest(LigatureSeamTest):
    style = "Italic"


class BoldLigatureSeamTest(LigatureSeamTest):
    style = "Bold"
    white_floor = 0.71875
    # Known exception: the TTF's ≠ at 11 px, whose upper bar ttfautohint rounds a row under
    # ='s; a longer slash leaves it there, a shorter one brings the foot back into the zone.
    off_equals_rows: ClassVar = {
        "ttf": {**LigatureSeamTest.off_equals_rows["ttf"], "notequal": {11}}}
    # Known exception: the TTF's == at 12 px, for a cause not found.
    off_plain_rows: ClassVar = {"ttf": {"equal.mid": {12}}}


class GreekRowTest(unittest.TestCase):
    """Under FreeType's light and native hinting, Greek's tops and feet stand on the Latin
    letters' rows at text sizes. The autohinter, and ttfautohint after it, scale each script so
    its x-height zone lands on a pixel, and snap each top and foot to its script's zones:
    Greek's must be Latin's, or a Greek capital stands a row over H, and a Greek foot a row
    under it. Up to 24 px every top within half a pixel of a zone snaps to it; larger, a
    letter's own height shows, as Latin r's does at 36. The OpenType fonts' own hints share
    one set of zones, so there a letter's height decides: ι and τ stood under the x-height
    zone and a row under x. Skips without uvx."""

    style = "Regular"
    # Each Greek letter by the Latin letter whose row its top shares: H for the capitals, O for
    # the round ones, d for the ascenders; x for the x-height letters, o for the round ones.
    TOPS: ClassVar = {**dict.fromkeys("ΑΒΓΔΕΖΗΙΚΛΜΝΞΠΡΣΤΥΦΧΨ", "H"), **dict.fromkeys("ΘΟΩ", "O"),
                      **dict.fromkeys("βδζθλξ", "d"), **dict.fromkeys("γικμνπρτυχψ", "x"),
                      **dict.fromkeys("αεηοσςφω", "o")}
    # Each Greek letter that stands on the baseline: every Latin one's foot, round or flat,
    # shares H's row at these sizes.
    FEET = dict.fromkeys("ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαδεθικλνοπστυω", "H")

    @classmethod
    def setUpClass(cls):
        require_uvx()
        require_current_build((cls.style,))

    def test_greek_stands_on_the_latin_rows(self):
        rows = json.dumps({"top": self.TOPS, "foot": self.FEET}, ensure_ascii=False)
        for ext in FORMATS:
            for hinting, flag in HINTING.items():
                off = run_freetype(GREEK_ROWS, font_file(self.style, ext), flag, rows)
                with self.subTest(ext=ext, hinting=hinting):
                    self.assertEqual(off, {})


class ItalicGreekRowTest(GreekRowTest):
    style = "Italic"


class BoldGreekRowTest(GreekRowTest):
    style = "Bold"


class MarkShapingTest(unittest.TestCase):
    """Combining marks in shaped text: composed where the font has the letter, and otherwise
    placed on the glyph before them."""

    style = "Regular"
    slant = 0     # how far ink at a height moves per unit above the math axis
    rounding = 0  # how far a placed mark may miss its cell through rounding

    @classmethod
    def setUpClass(cls):
        require_current_build((cls.style,))
        cls.fonts = FONTS[cls.style]
        cls.sfd = sfd = fontforge.open(str(STYLES[cls.style]))
        # Not the soft hyphen: shapers skip a default ignorable, and a mark after one goes on
        # the character before it.
        cls.bases = [chr(g.unicode) for g in sfd.glyphs() if g.unicode >= 0
                     and unicodedata.category(chr(g.unicode)) not in ("Mn", "Cf")]
        cls.names = {g.unicode: g.glyphname for g in sfd.glyphs() if g.unicode >= 0}

    def test_marks_land_on_the_glyph_before_them(self):
        # Inside its cell, above or below: a mark after a glyph without anchors would land on
        # the next cell. Each base and its mark make one cluster, two characters long and one
        # cell wide, whether they compose or not. The italic's cell is sheared: ink at a
        # height y may lie left of it below the axis and right of it above, by (y - AXIS)
        # times the slant. Over a picture the italic keeps upright, a mark may stand over the
        # upright cell instead.
        for font in self.fonts:
            for mark in (0x301, 0x326):
                with self.subTest(font=font.name, mark=f"U+{mark:04X}"):
                    text = "".join(base + chr(mark) for base in self.bases)
                    outside = {}
                    for cluster, name, (x0, y0, x1, y1) in placed(font, text):
                        cell = cluster // 2 * ADVANCE
                        lean0, lean1 = (y0 - AXIS) * self.slant, (y1 - AXIS) * self.slant
                        if self.slant and encoded_style(ord(self.bases[cluster // 2])) == UPRIGHT:
                            lean0, lean1 = min(lean0, 0), max(lean1, 0)
                        left = cell + lean0 - self.rounding
                        right = cell + ADVANCE + lean1 + self.rounding
                        if name == self.names[mark] and (x0 < left or x1 > right):
                            outside[self.bases[cluster // 2]] = (round(x0 - cell),
                                                                 round(x1 - cell))
                    self.assertEqual(outside, {})

    def test_a_shaped_mark_keeps_its_clearance(self):
        # A mark above a lowercase letter the font has no precomposed form of lands through the
        # anchors, and keeps the clearance the precomposed letters' marks keep. The bold grows
        # the letter up and the mark down, so its marks must rise with its accents. Not over the
        # bold's circumflex stacks: the bold raises their accent further, clear of the
        # circumflex, than the anchor it carries over allows for, and no language sets a third
        # mark above them.
        stacks = CIRCUMFLEX_STACKS if self.style == "Bold" else ""
        lower = [base for base in self.bases
                 if unicodedata.category(base) == "Ll" and base not in stacks]
        pairs = set()
        for font in self.fonts:
            for mark in (code for code in MARKS if is_top(code)):
                pen, clusters = 0, {}
                for g in shaped(font, "".join(base + chr(mark) for base in lower)):
                    clusters.setdefault(g["cl"], []).append((g["g"], pen + g["dx"], g["dy"]))
                    pen += g["ax"]
                for parts in clusters.values():
                    if len(parts) == 2:  # else composed into the precomposed letter
                        (letter, x, y), (name, mx, my) = parts
                        pairs.add((letter, name, mx - x, my - y))
        close = {}
        for letter, name, dx, dy in pairs:
            mark, rest = geo.moved(ink(self.sfd, name), dx, dy), ink(self.sfd, letter)
            (a0, b0, a1, b1), (c0, d0, c1, d1) = mark.boundingBox(), rest.boundingBox()
            if math.hypot(max(c0 - a1, a0 - c1, 0), max(d0 - b1, b0 - d1, 0)) >= MARK_CLEARANCE:
                continue  # outlines are never closer than their boxes
            if (white := gap(mark, rest)) < MARK_CLEARANCE:
                close[letter, name] = round(white)
        self.assertEqual(close, {})

    def test_circumflex_stacks_compose(self):
        # Typed as a letter, a circumflex and an acute or grave, the stack composes into the
        # precomposed letter, which stands the accent beside the circumflex. Without one, the
        # shaper composes the letter with the circumflex and centres the accent over it.
        for font in self.fonts:
            for char in CIRCUMFLEX_STACKS:
                for text in (char, unicodedata.normalize("NFD", char)):
                    with self.subTest(font=font.name, text=ascii(text)):
                        self.assertEqual([g["g"] for g in shaped(font, text)],
                                         [self.names[ord(char)]])

    def test_stacked_marks_stay_apart(self):
        # Two marks above, or two below, one over the other without touching. Canonical order
        # puts the cedilla (class 202) before the comma below (220).
        for font in self.fonts:
            for text in ("x\u0308\u0301", "x\u0327\u0326"):
                with self.subTest(font=font.name, text=ascii(text)):
                    [_, (_, _, (_, low0, _, high0)), (_, _, (_, low1, _, high1))] = \
                        placed(font, text)
                    self.assertTrue(low1 > high0 or high1 < low0)

    def test_marks_stack_one_gap_apart(self):
        # Each mark above hangs from its own foot over the mark under it, so it stands as far
        # over it as any other mark would. x has no precomposed form with the dieresis.
        for font in self.fonts:
            gaps = {}
            for mark in (code for code in MARKS if is_top(code)):
                [_, (_, _, (_, _, _, top)), (_, _, (_, foot, _, _))] = \
                    placed(font, "x\u0308" + chr(mark))
                gaps[f"U+{mark:04X}"] = foot - top
            with self.subTest(font=font.name):
                # The two anchors are each rounded to units.
                self.assertLessEqual(max(gaps.values()) - min(gaps.values()), 2 * ROUNDING, gaps)

    def test_i_and_j_lose_their_dot_under_a_mark_above(self):
        for font in self.fonts:
            with self.subTest(font=font.name):
                self.assertEqual([name for name, _, _ in shape(font, "i\u030C j\u030C i\u0326")],
                                 ["dotlessi", "uni030C", "space", "dotlessj", "uni030C",
                                  "space", "i", "uni0326"])


class ItalicMarkShapingTest(MarkShapingTest):
    style = "Italic"
    slant = SLANT
    rounding = 2  # a sheared outline's points and its anchors are each rounded to units


class BoldMarkShapingTest(MarkShapingTest):
    style = "Bold"


class SanitizerTest(NerdBuilds, unittest.TestCase):
    """Every built font passes ots, which rejects a font whose tables break the spec's rules
    before a browser loads it. A Nerd Fonts build older than the SFDs is skipped by name, as in
    NerdFontTest. Skips without uvx."""

    @classmethod
    def setUpClass(cls):
        require_uvx()
        require_current_build()
        nerd, cls.stale = nerd_fonts()
        cls.fonts = [font for fonts in FONTS.values() for font in fonts] + nerd

    def test_fonts_pass_the_sanitizer(self):
        for font in self.fonts:
            with self.subTest(font=font.name):
                result = sanitize(font)
                self.assertEqual(result.returncode, 0, result.stderr)


class NerdFontTest(NerdBuilds, unittest.TestCase):
    """The Nerd Fonts builds keep our box drawing, block elements, Braille, Powerline symbols
    and ❮ ❯ ❰ ❱.

    The patcher swaps in its own box set unless the font has all of U+2500–U+259F, its own
    Braille unless --careful finds all of U+2800–U+28FF, its own Powerline symbols where
    --careful doesn't find ours, and fills U+276C–U+2771 (❬ ❭ ❮ ❯ ❰ ❱) only where the font has
    no glyph.
    """

    def test_patched_fonts_keep_the_zero_widths(self):
        # But in the Mono variant, where the patcher gives every glyph one advance on purpose.
        sfd = fontforge.open(str(SFD))
        marks = {g.glyphname for g in sfd.glyphs() if takes_no_cell(g.unicode)}
        for nerd in self.fonts:
            with self.subTest(font=nerd.name):
                widths = advances(nerd)
                advance = ADVANCE if "NerdFontMono-" in nerd.name else 0
                self.assertEqual({name: widths[name] for name in marks},
                                 dict.fromkeys(marks, advance))

    def test_patched_fonts_keep_our_line_box(self):
        for nerd in self.fonts:
            with self.subTest(font=nerd.name):
                self.assertEqual(set(line_boxes(nerd).values()), {(LINE_TOP, LINE_BOTTOM, 0)})

    def test_patched_fonts_keep_our_tables(self):
        # The patcher saves through FontForge, which brings back the Mac name records and the
        # Mac Roman cmap subtable; tools/nerd_tables.py drops them again, as generate.py does.
        for nerd in self.fonts:
            with self.subTest(font=nerd.name):
                self.assertNotIn(sfnt.MAC, name_platforms(nerd))
                self.assertNotIn(sfnt.MAC_ROMAN, cmap_encodings(nerd))

    def test_patched_fonts_name_their_release(self):
        # As the plain fonts' unique ID does; the patcher's names only its own version, so
        # every release of a style would share one.
        releases = {}
        for style, path in STYLES.items():
            sfd = fontforge.open(str(path))
            releases[style] = f"{font_version(sfd.version)};{sfd.os2_vendor}"
            sfd.close()
        for nerd in self.fonts:
            with self.subTest(font=nerd.name):
                names = english_names(nerd)
                self.assertEqual(names[3], f"{releases[style_of(nerd)]};{names[6]}")

    def test_patched_fonts_keep_our_glyphs(self):
        text = "".join(chr(code) for code in [*range(0x2500, 0x25A0), *range(0x2800, 0x2900),
                                              *range(0xE0A0, 0xE0A3), *range(0xE0B0, 0xE0B4)])
        text += "❮❯❰❱"
        plain = {(style, font.suffix): font for style, fonts in FONTS.items() for font in fonts}
        for nerd in self.fonts:
            with self.subTest(font=nerd.name):
                self.assertEqual(shape(nerd, text),
                                 shape(plain[style_of(nerd), nerd.suffix], text))


class ReleaseZipTest(unittest.TestCase):
    """The zips ./build.sh --release makes hold the fonts of this version and nothing else.

    The Nerd Fonts zip takes everything build/nerd/ holds, so a Mono or Propo variant left
    there, or any stray file, would ship. A zip of another version or older than the SFDs
    says nothing about the font as it is now, so the class skips.
    """

    @classmethod
    def setUpClass(cls):
        cls.version = sfd_version(SFD)
        cls.plain = ROOT / "dist" / f"ComicCaret-{cls.version}.zip"
        cls.nerd = ROOT / "dist" / f"ComicCaretNerdFont-{cls.version}.zip"
        newest = newest_sfd()
        for zip_path in (cls.plain, cls.nerd):
            if not zip_path.exists():
                raise unittest.SkipTest(f"no {zip_path.name}; build it with ./build.sh --release")
            if zip_path.stat().st_mtime <= newest:
                raise unittest.SkipTest(f"{zip_path.name} is older than the SFDs")

    @staticmethod
    def fonts(prefix):
        return {f"{prefix}-{style}.{ext}" for style in STYLES for ext in FORMATS}

    def test_the_plain_zip_holds_the_fonts_and_the_license(self):
        with zipfile.ZipFile(self.plain) as zf:
            self.assertEqual(sorted(zf.namelist()),
                             sorted(self.fonts("ComicCaret") | {"LICENSE.md"}))

    def test_the_nerd_zip_holds_only_the_default_variant(self):
        with zipfile.ZipFile(self.nerd) as zf:
            self.assertEqual(sorted(zf.namelist()),
                             sorted(self.fonts("ComicCaretNerdFont")
                                    | {"ICON-LICENSES.txt", "LICENSE.md"}))

    def test_every_font_is_of_this_version(self):
        for zip_path in (self.plain, self.nerd):
            with zipfile.ZipFile(zip_path) as zf, tempfile.TemporaryDirectory() as tmp:
                for name in zf.namelist():
                    if name.endswith((".otf", ".ttf")):
                        with self.subTest(zip=zip_path.name, font=name):
                            font = pathlib.Path(zf.extract(name, tmp))
                            # The Nerd Fonts patcher appends ";Nerd Fonts X.Y.Z" to the version.
                            release = english_names(font)[5].split(";")[0]
                            self.assertEqual(release, f"Version {font_version(self.version)}")

    def test_the_license_is_the_repositorys(self):
        for zip_path in (self.plain, self.nerd):
            with self.subTest(zip=zip_path.name), zipfile.ZipFile(zip_path) as zf:
                self.assertEqual(zf.read("LICENSE.md"), (ROOT / "LICENSE.md").read_bytes())


if __name__ == "__main__":
    unittest.main()
