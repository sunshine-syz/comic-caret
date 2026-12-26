"""Shaping tests for the coding ligatures, run with HarfBuzz against every built font.

Run python3 tools/add_ligatures.py and ./build.sh first; see CLAUDE.md.
"""
import functools
import itertools
import json
import pathlib
import re
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # the tests' shared helpers
import lig_geometry as geo
from add_ligatures import GENERATED, TIGHT_KEEP
from add_marks import MARKS
from helpers import NerdBuilds, SfdTestCase, require_current_build, style_of
from measure import gap, ink, spans_at_x, vertical_edges
from project import (
    ADVANCE,
    BOLD_SFD,
    FORMATS,
    OVERLAP,
    ROUNDING,
    SFD,
    STYLES,
    SYMBOL_SIDE,
    font_file,
    shaped,
)

FONTS = [font_file(style, ext) for style in STYLES for ext in FORMATS]
REGULAR = font_file("Regular", "ttf")


@functools.cache
def shaped_tables(font, calt):
    """{text: hb-shape's glyphs} for every text of LIGATED and PLAIN, shaped with `font` in one
    hb-shape run, a line each: a process for each text takes the suite two minutes longer."""
    texts = [*LIGATED, *PLAIN]
    result = subprocess.run(
        ["hb-shape", "--output-format=json", f"--features={'+' if calt else '-'}calt", str(font)],
        input="\n".join(texts), capture_output=True, text=True, check=True)
    return dict(zip(texts, map(json.loads, result.stdout.splitlines()), strict=True))


def shape(font, text, calt=True):
    """[(glyph name, advance)] for `text` shaped with `font`."""
    if text in LIGATED or text in PLAIN:
        glyphs = shaped_tables(font, calt)[text]
    else:
        glyphs = shaped(font, text, f"--features={'+' if calt else '-'}calt")
    return [(g["g"], g["ax"]) for g in glyphs]


def extents(font, text):
    """[(glyph name, x bearing, y bearing, width, height)] for `text` shaped with `font`."""
    glyphs = shaped(font, text, "--show-extents")
    return [(g["g"], g["xb"], g["yb"], g["w"], g["h"]) for g in glyphs]


def names(font, text, calt=True):
    return [name for name, _ in shape(font, text, calt)]


def seam(layer, x):
    """(y0, y1) of each straight vertical edge at x, where a piece is cut to meet the next."""
    return sorted((y0, y1) for ex, y0, y1 in vertical_edges(layer) if abs(ex - x) < 0.5)


def unmet(edges, other, x, inward, cover):
    """The flat `edges` of one piece that the `other` piece, cut at x, neither repeats edge for
    edge nor meets, just inside its cut (x + inward), with one stroke at both ends. The stroke
    meets an end where its own edge lies level with it, so the edge runs on, or where it
    reaches `cover` past it, so the end is hidden: the inner head of the bold ->> runs on
    level under the shaft and hides its top."""
    def met(end, edge, past):
        return abs(edge - end) <= ROUNDING or past * (edge - end) >= cover

    repeated = seam(other, x)
    spans = spans_at_x(other, x + inward)
    return [(y0, y1) for y0, y1 in edges if (y0, y1) not in repeated
            and not any(met(y0, a, -1) and met(y1, b, 1) for a, b in spans)]


def pieces(first, middle, last, count):
    """A run of `count` glyphs: first, count - 2 middles, last."""
    return [first] + [middle] * (count - 2) + [last]


def hyphens(count, left="hyphen.sta", right="hyphen.end"):
    return pieces(left, "hyphen.mid", right, count)


def equals(count, left="equal.sta", right="equal.end"):
    return pieces(left, "equal.mid", right, count)


# Input -> expected glyph names. Letters and digits are named as themselves or spelled out.
LIGATED = {
    # Runs of three or more - and two or more =
    "---": hyphens(3),
    "------": hyphens(6),
    "|---|": ["bar"] + hyphens(3) + ["bar"],
    "+----+": ["plus"] + hyphens(4) + ["plus"],
    "==": equals(2),
    "====": equals(4),
    "========": equals(8),
    "a==b": ["a"] + equals(2) + ["b"],
    # Arrows, heads at either or both ends
    "->": hyphens(2, right="greater.arrow"),
    "-->": hyphens(3, right="greater.arrow"),
    "--->": hyphens(4, right="greater.arrow"),
    "------->": hyphens(8, right="greater.arrow"),
    "<-": hyphens(2, left="less.arrow"),
    "<--": hyphens(3, left="less.arrow"),
    "<-----": hyphens(6, left="less.arrow"),
    "<->": hyphens(3, "less.arrow", "greater.arrow"),
    "<---->": hyphens(6, "less.arrow", "greater.arrow"),
    "|->": ["bar"] + hyphens(2, right="greater.arrow"),
    "x<-y": ["x"] + hyphens(2, left="less.arrow") + ["y"],
    "=>": equals(2, right="greater.darrow"),
    "==>": equals(3, right="greater.darrow"),
    "====>": equals(5, right="greater.darrow"),
    "<==": equals(3, left="less.darrow"),
    "<====": equals(5, left="less.darrow"),
    "<==>": equals(4, "less.darrow", "greater.darrow"),
    # An arrow's head before a tag: HTML, and JSX's x=><li>. <a> and <A> too: FontForge's
    # feature parser drops the first glyph of a [X-Y] range written without spaces.
    "--><p>": hyphens(3, right="greater.arrow") + ["less", "p", "greater"],
    "--></p>": hyphens(3, right="greater.arrow") + ["less", "slash", "p", "greater"],
    "--><a>": hyphens(3, right="greater.arrow") + ["less", "a", "greater"],
    "--><A>": hyphens(3, right="greater.arrow") + ["less", "A", "greater"],
    "x=><li>": ["x"] + equals(2, right="greater.darrow") + ["less", "l", "i", "greater"],
    "x=><a>": ["x"] + equals(2, right="greater.darrow") + ["less", "a", "greater"],
    # A run or arrow right after a short tag, though >- is otherwise an inward head
    "</p>-->": ["less", "slash", "p", "greater"] + hyphens(3, right="greater.arrow"),
    "</p>--->": ["less", "slash", "p", "greater"] + hyphens(4, right="greater.arrow"),
    "<li>--- item": ["less", "l", "i", "greater"] + hyphens(3) + ["space", "i", "t", "e", "m"],
    "<a>->": ["less", "a", "greater"] + hyphens(2, right="greater.arrow"),
    "<a>->>": ["less", "a", "greater", "hyphen.sta", "greater.shaft", "greater.twohead"],
    "<====>": equals(6, "less.darrow", "greater.darrow"),
    # A - and an = family side by side: each part joins on its own
    "-=>": ["hyphen"] + equals(2, right="greater.darrow"),
    "=->": ["equal"] + hyphens(2, right="greater.arrow"),
    "->=": hyphens(2, right="greater.arrow") + ["equal"],
    # Two heads on a - arrow, drawn in the outer cell, the inner > or < carrying the shaft
    "->>": ["hyphen.sta", "greater.shaft", "greater.twohead"],
    "-->>": hyphens(3, right="greater.shaft") + ["greater.twohead"],
    "<<-": ["less.twohead", "less.shaft", "hyphen.end"],
    "x<<-1": ["x", "less.twohead", "less.shaft", "hyphen.end", "one"],
    "x <<- y": ["x", "space", "less.twohead", "less.shaft", "hyphen.end", "space", "y"],
    # A heredoc written with a space after <<- looks like R's <<- and draws its arrow; the
    # exception in PLAIN covers the delimiter right after the hyphen.
    "cat <<- EOF": ["c", "a", "t", "space", "less.twohead", "less.shaft", "hyphen.end", "space",
                    "E", "O", "F"],
    "<<--": ["less.twohead"] + hyphens(3, left="less.shaft"),
    "<<->>": ["less.twohead"] + hyphens(3, "less.shaft", "greater.shaft") + ["greater.twohead"],
    # >=> <=<: a double arrow with a tail
    ">=>": ["greater.dtail", "equal.mid", "greater.darrow"],
    "f>=>g": ["f", "greater.dtail", "equal.mid", "greater.darrow", "g"],
    "<=<": ["less.darrow", "equal.mid", "less.dtail"],
    # Wave arrows: a > head starts high or low, after whichever the run ends on
    "~~>": ["asciitilde.sta", "asciitilde.mid", "greater.warrow.low"],
    "~~~>": ["asciitilde.sta", "asciitilde.mid", "asciitilde.mid.low", "greater.warrow"],
    "<~": ["less.warrow", "asciitilde.end"],
    "<~~": ["less.warrow", "asciitilde.mid", "asciitilde.end.low"],
    "<~>": ["less.warrow", "asciitilde.mid", "greater.warrow.low"],
    # A run whose > is no head has no < head either, however long: ~~ is drawn as in ~~>=
    "<~~>=": ["less", "asciitilde.sta", "asciitilde.end", "greater", "equal"],
    # HTML comments
    "<!--": ["less.comment", "exclam.comment", "hyphen.sta", "hyphen.end"],
    "<!-- x -->": (["less.comment", "exclam.comment", "hyphen.sta", "hyphen.end", "space", "x",
                    "space"] + hyphens(3, right="greater.arrow")),
    "</p><!--": ["less", "slash", "p", "greater", "less.comment", "exclam.comment", "hyphen.sta",
                 "hyphen.end"],
    "--><!--": (hyphens(3, right="greater.arrow")
                + ["less.comment", "exclam.comment", "hyphen.sta", "hyphen.end"]),
    # A commented-out element: the opener keeps its ligature before the tag, and the arrow
    # closes after it
    "<!--<": ["less.comment", "exclam.comment", "hyphen.sta", "hyphen.end", "less"],
    "<!--<div>-->": (["less.comment", "exclam.comment", "hyphen.sta", "hyphen.end",
                      "less", "d", "i", "v", "greater"] + hyphens(3, right="greater.arrow")),
    # After any other tag only --> joins, and a>--b is plain
    '<!--<p id="x">-->': (["less.comment", "exclam.comment", "hyphen.sta", "hyphen.end",
                           "less", "p", "space", "i", "d", "equal", "quotedbl", "x", "quotedbl",
                           "greater"] + hyphens(3, right="greater.arrow")),
    # != !== :=
    "!=": ["LIG", "exclam_equal.liga"],
    "a!=b": ["a", "LIG", "exclam_equal.liga", "b"],
    "!==": ["LIG", "LIG", "exclam_equal_equal.liga"],
    ":=": ["colon.eq", "equal"],
    "x:=1": ["x", "colon.eq", "equal", "one"],
    # <= >=
    "<=": ["LIG", "less_equal.liga"],
    ">=": ["LIG", "greater_equal.liga"],
    "a<=b": ["a", "LIG", "less_equal.liga", "b"],
    "x >= y": ["x", "space", "LIG", "greater_equal.liga", "space", "y"],
    # Runs of _ # ~
    "___": pieces("underscore.sta", "underscore.mid", "underscore.end", 3),
    "____": pieces("underscore.sta", "underscore.mid", "underscore.end", 4),
    "##": pieces("numbersign.sta", "numbersign.mid", "numbersign.end", 2),
    "#####": pieces("numbersign.sta", "numbersign.mid", "numbersign.end", 5),
    "## Heading": ["numbersign.sta", "numbersign.end", "space", "H", "e", "a", "d", "i", "n", "g"],
    "~~": ["asciitilde.sta", "asciitilde.end"],
    "~~~": ["asciitilde.sta", "asciitilde.mid", "asciitilde.end.low"],
    "~~~~": ["asciitilde.sta", "asciitilde.mid", "asciitilde.mid.low", "asciitilde.end"],
    "~~~~~": ["asciitilde.sta", "asciitilde.mid", "asciitilde.mid.low", "asciitilde.mid",
              "asciitilde.end.low"],
    "~~strike~~": ["asciitilde.sta", "asciitilde.end", "s", "t", "r", "i", "k", "e",
                   "asciitilde.sta", "asciitilde.end"],
    # Pipes and tightened pairs
    "|>": ["LIG", "bar_greater.liga"],
    "<|": ["LIG", "less_bar.liga"],
    "<|>": ["LIG", "LIG", "less_bar_greater.liga"],
    "a <|> b": ["a", "space", "LIG", "LIG", "less_bar_greater.liga", "space", "b"],
    "||": ["bar.tight_r", "bar.tight_l"],
    "a || b": ["a", "space", "bar.tight_r", "bar.tight_l", "space", "b"],
    "::": ["colon.tight_r", "colon.tight_l"],
    "a::b": ["a", "colon.tight_r", "colon.tight_l", "b"],
    "...": ["period.tight_r2", "period", "period.tight_l2"],
    # ... before a space after a name, as in prose, and before a name, as a spread
    "wait... what": ["w", "a", "i", "t", "period.tight_r2", "period", "period.tight_l2",
                     "space", "w", "h", "a", "t"],
    "...rest": ["period.tight_r2", "period", "period.tight_l2", "r", "e", "s", "t"],
    "&&": ["ampersand.tight_r", "ampersand.tight_l"],
    "++": ["plus.tight_r", "plus.tight_l"],
    # A statement's ; is no operator: x++; keeps its pair
    "x++;": ["x", "plus.tight_r", "plus.tight_l", "semicolon"],
    # and ;; after another operator stays as typed, as every pair does
    "i++;;": ["i", "plus.tight_r", "plus.tight_l", "semicolon", "semicolon"],
    # Haskell's index, Kotlin's not-null assertion, the shell's last command, a double not
    "!!": ["exclam.tight_r", "exclam.tight_l"],
    "xs !! 2": ["x", "s", "space", "exclam.tight_r", "exclam.tight_l", "space", "two"],
    "x!!": ["x", "exclam.tight_r", "exclam.tight_l"],
    "x!!.y": ["x", "exclam.tight_r", "exclam.tight_l", "period", "y"],
    "sudo !!": ["s", "u", "d", "o", "space", "exclam.tight_r", "exclam.tight_l"],
    "!!x": ["exclam.tight_r", "exclam.tight_l", "x"],
    # The shell's and OCaml's ;;, and C's endless loop
    ";;": ["semicolon.tight_r", "semicolon.tight_l"],
    "x ;;": ["x", "space", "semicolon.tight_r", "semicolon.tight_l"],
    "for(;;)": ["f", "o", "r", "parenleft", "semicolon.tight_r", "semicolon.tight_l",
                "parenright"],
    "//": ["slash.tight_r", "slash.tight_l"],
    "/*": ["slash.tight_r", "asterisk.tight_l"],
    "*/": ["asterisk.tight_r", "slash.tight_l"],
    "<<": ["less.tight_r", "less.tight_l"],
    ">>": ["greater.tight_r", "greater.tight_l"],
    "a >> b": ["a", "space", "greater.tight_r", "greater.tight_l", "space", "b"],
    # A shift without spaces: a name or a number follows, which never follows closing generics
    "cin>>n": ["c", "i", "n", "greater.tight_r", "greater.tight_l", "n"],
    "x>>1": ["x", "greater.tight_r", "greater.tight_l", "one"],
    "f()>>2": ["f", "parenleft", "parenright", "greater.tight_r", "greater.tight_l", "two"],
    "a << b": ["a", "space", "less.tight_r", "less.tight_l", "space", "b"],
    "x<<1": ["x", "less.tight_r", "less.tight_l", "one"],
    "cout<<x": ["c", "o", "u", "t", "less.tight_r", "less.tight_l", "x"],
    # An Erlang or Elixir binary opens and closes as typed; what it holds still joins
    "<<x::8>>": ["less", "less", "x", "colon.tight_r", "colon.tight_l", "eight", "greater",
                 "greater"],
    "<<H, T/binary>> -> ok": ["less", "less", "H", "comma", "space", "T", "slash", "b", "i", "n",
                              "a", "r", "y", "greater", "greater", "space", "hyphen.sta",
                              "greater.arrow", "space", "o", "k"],
    # A range or a slice, as ..= ..< tighten: a name, a number, a quote or a bracket on either
    # side
    "0..n": ["zero", "period.tight_r", "period.tight_l", "n"],
    "&s[..n]": ["ampersand", "s", "bracketleft", "period.tight_r", "period.tight_l", "n",
                "bracketright"],
    "&s[1..]": ["ampersand", "s", "bracketleft", "one", "period.tight_r", "period.tight_l",
                "bracketright"],
    "&s[..]": ["ampersand", "s", "bracketleft", "period.tight_r", "period.tight_l",
               "bracketright"],
    "[1..]": ["bracketleft", "one", "period.tight_r", "period.tight_l", "bracketright"],
    "'a'..'z'": ["quotesingle", "a", "quotesingle", "period.tight_r", "period.tight_l",
                 "quotesingle", "z", "quotesingle"],
    "Foo { ..x }": ["F", "o", "o", "space", "braceleft", "space", "period.tight_r",
                    "period.tight_l", "x", "space", "braceright"],
    "p()..q": ["p", "parenleft", "parenright", "period.tight_r", "period.tight_l", "q"],
    # A comment opener before the ! or < of a doc comment
    "//!": ["slash.tight_r", "slash.tight_l", "exclam"],
    "/*!": ["slash.tight_r", "asterisk.tight_l", "exclam"],
    "/* c */": ["slash.tight_r", "asterisk.tight_l", "space", "c", "space", "asterisk.tight_r",
                "slash.tight_l"],
    "??": ["question.tight_r", "question.tight_l"],
    "a?.b": ["a", "question.tight_r", "period.tight_l", "b"],
    "a ?: b": ["a", "space", "question.tight_r", "colon.tight_l", "space", "b"],
    "'?:'": ["quotesingle", "question.tight_r", "colon.tight_l", "quotesingle"],
    "(?:a)": ["parenleft", "question.tight_r", "colon.tight_l", "a", "parenright"],
    # === as three bars, as !== draws them
    "===": ["LIG", "LIG", "equal_equal_equal.liga"],
    "a === b": ["a", "space", "LIG", "LIG", "equal_equal_equal.liga", "space", "b"],
    "a===-1": ["a", "LIG", "LIG", "equal_equal_equal.liga", "hyphen", "one"],
    "x===+y": ["x", "LIG", "LIG", "equal_equal_equal.liga", "plus", "y"],
    # A table's border of exactly three = stays one line
    "+===+": ["plus", "equal.sta", "equal.mid", "equal.end", "plus"],
    "|===|": ["bar", "equal.sta", "equal.mid", "equal.end", "bar"],
    # Tightened threes: the outer glyphs move in, twice as far beside the same glyph; /** opens
    # as /* does, its second asterisk moved with the first
    "|||": ["bar.tight_r2", "bar", "bar.tight_l2"],
    "///": ["slash.tight_r2", "slash", "slash.tight_l2"],
    "/**": ["slash.tight_r", "asterisk.tight_l", "asterisk.tight_l"],
    "&&&": ["ampersand.tight_r2", "ampersand", "ampersand.tight_l2"],
    # +++ joins its bars as ++ does: a diff's header, C's a++ + b
    "+++": ["plus.tight_r2", "plus", "plus.tight_l2"],
    "+++ b/f": ["plus.tight_r2", "plus", "plus.tight_l2", "space", "b", "slash", "f"],
    "a+++b": ["a", "plus.tight_r2", "plus", "plus.tight_l2", "b"],
    "<<<": ["less.tight_r2", "less", "less.tight_l2"],
    ">>>": ["greater.tight_r2", "greater", "greater.tight_l2"],
    # Before a space after a space, as an operator or a doctest's prompt, unlike at a line's
    # start
    "a >>> 2": ["a", "space", "greater.tight_r2", "greater", "greater.tight_l2", "space", "two"],
    "    >>> f()": ["space", "space", "space", "space", "greater.tight_r2", "greater",
                    "greater.tight_l2", "space", "f", "parenleft", "parenright"],
    # After an opening bracket: Haskell's sections, a placeholder
    "(>> m)": ["parenleft", "greater.tight_r", "greater.tight_l", "space", "m", "parenright"],
    "(>>> g)": ["parenleft", "greater.tight_r2", "greater", "greater.tight_l2", "space", "g",
                "parenright"],
    "[... ]": ["bracketleft", "period.tight_r2", "period", "period.tight_l2", "space",
               "bracketright"],
    "a>>>0": ["a", "greater.tight_r2", "greater", "greater.tight_l2", "zero"],
    "///<": ["slash.tight_r2", "slash", "slash.tight_l2", "less"],
    "/**<": ["slash.tight_r", "asterisk.tight_l", "asterisk.tight_l", "less"],
    "f <<< g": ["f", "space", "less.tight_r2", "less", "less.tight_l2", "space", "g"],
    "=<<": ["equal.tight_r", "less", "less.tight_l2"],
    "<$>": ["less.tight_r", "dollar", "greater.tight_l"],
    "<=>": ["less.tight_r", "equal", "greater.tight_l"],
    "a <=> b": ["a", "space", "less.tight_r", "equal", "greater.tight_l", "space", "b"],
    "f<*>x": ["f", "less.tight_r", "asterisk", "greater.tight_l", "x"],
    "<+>": ["less.tight_r", "plus", "greater.tight_l"],
    "a <+> b": ["a", "space", "less.tight_r", "plus", "greater.tight_l", "space", "b"],
    "0..<n": ["zero", "period.tight_r2", "period", "less.tight_l", "n"],
    # An assignment tightens its pair or three as it stands alone and keeps its = as typed,
    # whatever follows, as Maple Mono does: x&&=-1 reads as x&&= -1 does. ..= is a range, but
    # it tightens the same way.
    "||=": ["bar.tight_r", "bar.tight_l", "equal"],
    "&&=": ["ampersand.tight_r", "ampersand.tight_l", "equal"],
    "??=": ["question.tight_r", "question.tight_l", "equal"],
    "<<=": ["less.tight_r", "less.tight_l", "equal"],
    ">>=": ["greater.tight_r", "greater.tight_l", "equal"],
    "//=": ["slash.tight_r", "slash.tight_l", "equal"],
    ">>>=": ["greater.tight_r2", "greater", "greater.tight_l2", "equal"],
    "x ??= 1": ["x", "space", "question.tight_r", "question.tight_l", "equal", "space", "one"],
    "m >>= f": ["m", "space", "greater.tight_r", "greater.tight_l", "equal", "space", "f"],
    "m>>=f": ["m", "greater.tight_r", "greater.tight_l", "equal", "f"],
    "a//=b": ["a", "slash.tight_r", "slash.tight_l", "equal", "b"],
    "n //= 2": ["n", "space", "slash.tight_r", "slash.tight_l", "equal", "space", "two"],
    "y >>>= 1": ["y", "space", "greater.tight_r2", "greater", "greater.tight_l2", "equal",
                 "space", "one"],
    "0..=9": ["zero", "period.tight_r", "period.tight_l", "equal", "nine"],
    "x&&=-1": ["x", "ampersand.tight_r", "ampersand.tight_l", "equal", "hyphen", "one"],
    "x||=!ok": ["x", "bar.tight_r", "bar.tight_l", "equal", "exclam", "o", "k"],
    "x??=-1": ["x", "question.tight_r", "question.tight_l", "equal", "hyphen", "one"],
    "x<<=-1": ["x", "less.tight_r", "less.tight_l", "equal", "hyphen", "one"],
    "x>>=-1": ["x", "greater.tight_r", "greater.tight_l", "equal", "hyphen", "one"],
    "x//=-1": ["x", "slash.tight_r", "slash.tight_l", "equal", "hyphen", "one"],
    # :: before a turbofish, a glob, a destructor or a negative step
    "a::<T>": ["a", "colon.tight_r", "colon.tight_l", "less", "T", "greater"],
    # :: after generics close, before a name
    "Box::<u8>::new()": ["B", "o", "x", "colon.tight_r", "colon.tight_l", "less", "u", "eight",
                         "greater", "colon.tight_r", "colon.tight_l", "n", "e", "w", "parenleft",
                         "parenright"],
    "use std::*;": ["u", "s", "e", "space", "s", "t", "d", "colon.tight_r", "colon.tight_l",
                    "asterisk", "semicolon"],
    "Foo::~Foo()": ["F", "o", "o", "colon.tight_r", "colon.tight_l", "asciitilde", "F", "o",
                    "o", "parenleft", "parenright"],
    "a[::-1]": ["a", "bracketleft", "colon.tight_r", "colon.tight_l", "hyphen", "one",
                "bracketright"],
    "x[:, ::-1]": ["x", "bracketleft", "colon", "comma", "space", "colon.tight_r",
                   "colon.tight_l", "hyphen", "one", "bracketright"],
    # ... after the > of a placeholder
    "<FILE>...": ["less", "F", "I", "L", "E", "greater", "period.tight_r2", "period",
                  "period.tight_l2"],
    "cmd <FILE>... [-v]": ["c", "m", "d", "space", "less", "F", "I", "L", "E", "greater",
                           "period.tight_r2", "period", "period.tight_l2", "space",
                           "bracketleft", "hyphen", "v", "bracketright"],
    # A ligature before a sign or a not on an operand, as x==-1 joins as a run
    "x!=-1": ["x", "LIG", "exclam_equal.liga", "hyphen", "one"],
    "x!==-1": ["x", "LIG", "LIG", "exclam_equal_equal.liga", "hyphen", "one"],
    "x:=-1": ["x", "colon.eq", "equal", "hyphen", "one"],
    "x<=-1": ["x", "LIG", "less_equal.liga", "hyphen", "one"],
    "x>=-1": ["x", "LIG", "greater_equal.liga", "hyphen", "one"],
    "a||!b": ["a", "bar.tight_r", "bar.tight_l", "exclam", "b"],
    "a&&!b": ["a", "ampersand.tight_r", "ampersand.tight_l", "exclam", "b"],
    "a&&!(b)": ["a", "ampersand.tight_r", "ampersand.tight_l", "exclam", "parenleft", "b",
                "parenright"],
    "a??-1": ["a", "question.tight_r", "question.tight_l", "hyphen", "one"],
    "a?.-b": ["a", "question.tight_r", "period.tight_l", "hyphen", "b"],
    # and before a dereference, an address, a complement or a decimal point
    "*a!=*b": ["asterisk", "a", "LIG", "exclam_equal.liga", "asterisk", "b"],
    "p&&*q": ["p", "ampersand.tight_r", "ampersand.tight_l", "asterisk", "q"],
    "p||&q": ["p", "bar.tight_r", "bar.tight_l", "ampersand", "q"],
    "a<=~b": ["a", "LIG", "less_equal.liga", "asciitilde", "b"],
    "x>=.5": ["x", "LIG", "greater_equal.liga", "period", "five"],
    # ++ in a name, before the punctuation after it
    "C++.": ["C", "plus.tight_r", "plus.tight_l", "period"],
    "C++: x": ["C", "plus.tight_r", "plus.tight_l", "colon", "space", "x"],
    "C++/x": ["C", "plus.tight_r", "plus.tight_l", "slash", "x"],
    "g++-1": ["g", "plus.tight_r", "plus.tight_l", "hyphen", "one"],
    # Beside a name's _, which is no operator
    "x_!=y": ["x", "underscore", "LIG", "exclam_equal.liga", "y"],
    "n_<=_m": ["n", "underscore", "LIG", "less_equal.liga", "underscore", "m"],
    "n_++": ["n", "underscore", "plus.tight_r", "plus.tight_l"],
    "Foo_::_x": ["F", "o", "o", "underscore", "colon.tight_r", "colon.tight_l", "underscore", "x"],
    "{..._x}": ["braceleft", "period.tight_r2", "period", "period.tight_l2", "underscore", "x",
                "braceright"],
    "a?._b": ["a", "question.tight_r", "period.tight_l", "underscore", "b"],
    # A comment opener before the # of an editor's region or a source map, and after the + or -
    # of a diff's line
    "//#region": ["slash.tight_r", "slash.tight_l", "numbersign", "r", "e", "g", "i", "o", "n"],
    "+// x": ["plus", "slash.tight_r", "slash.tight_l", "space", "x"],
    "-// x": ["hyphen", "slash.tight_r", "slash.tight_l", "space", "x"],
    "+/* x": ["plus", "slash.tight_r", "asterisk.tight_l", "space", "x"],
    "+/// x": ["plus", "slash.tight_r2", "slash", "slash.tight_l2", "space", "x"],
    "-/** x": ["hyphen", "slash.tight_r", "asterisk.tight_l", "asterisk.tight_l", "space", "x"],
    # A comment inside a line opens and closes alike, before a name too
    "/*a*/f": ["slash.tight_r", "asterisk.tight_l", "a", "asterisk.tight_r", "slash.tight_l", "f"],
    "/*b=*/t": ["slash.tight_r", "asterisk.tight_l", "b", "equal", "asterisk.tight_r",
                "slash.tight_l", "t"],
    # and before a number, where what follows the number tells it from a cron step (PLAIN)
    "/*n=*/0,": ["slash.tight_r", "asterisk.tight_l", "n", "equal", "asterisk.tight_r",
                 "slash.tight_l", "zero", "comma"],
    "/*n=*/16)": ["slash.tight_r", "asterisk.tight_l", "n", "equal", "asterisk.tight_r",
                  "slash.tight_l", "one", "six", "parenright"],
    "/*n=*/100": ["slash.tight_r", "asterisk.tight_l", "n", "equal", "asterisk.tight_r",
                  "slash.tight_l", "one", "zero", "zero"],
    "/*#P_*/f": ["slash.tight_r", "asterisk.tight_l", "numbersign", "P", "underscore",
                 "asterisk.tight_r", "slash.tight_l", "f"],
    # A CSS pseudo-element of the nesting selector or of any element
    "&::after": ["ampersand", "colon.tight_r", "colon.tight_l", "a", "f", "t", "e", "r"],
    "*::before": ["asterisk", "colon.tight_r", "colon.tight_l", "b", "e", "f", "o", "r", "e"],
    "&::-moz-x": ["ampersand", "colon.tight_r", "colon.tight_l", "hyphen", "m", "o", "z",
                  "hyphen", "x"],
    # A C++ parameter pack, before the > that closes its list and after & or &&
    "Ts...>": ["T", "s", "period.tight_r2", "period", "period.tight_l2", "greater"],
    "T&&... t": ["T", "ampersand.tight_r", "ampersand.tight_l", "period.tight_r2", "period",
                 "period.tight_l2", "space", "t"],
    "T &&...>": ["T", "space", "ampersand.tight_r", "ampersand.tight_l", "period.tight_r2",
                 "period", "period.tight_l2", "greater"],
    "T &...t": ["T", "space", "ampersand", "period.tight_r2", "period", "period.tight_l2", "t"],
    # A range between braces, and a shift after one
    "${a}..${b}": ["dollar", "braceleft", "a", "braceright", "period.tight_r", "period.tight_l",
                   "dollar", "braceleft", "b", "braceright"],
    "{..}": ["braceleft", "period.tight_r", "period.tight_l", "braceright"],
    "${x}>>f": ["dollar", "braceleft", "x", "braceright", "greater.tight_r", "greater.tight_l",
                "f"],
    "${x}>>$f": ["dollar", "braceleft", "x", "braceright", "greater.tight_r", "greater.tight_l",
                 "dollar", "f"],
    '{ a;}>>"$f"': ["braceleft", "space", "a", "semicolon", "braceright", "greater.tight_r",
                    "greater.tight_l", "quotedbl", "dollar", "f", "quotedbl"],
    "{a}>>{b}": ["braceleft", "a", "braceright", "greater.tight_r", "greater.tight_l",
                 "braceleft", "b", "braceright"],
    "${a}>>>${b}": ["dollar", "braceleft", "a", "braceright", "greater.tight_r2", "greater",
                    "greater.tight_l2", "dollar", "braceleft", "b", "braceright"],
}

# Input that must shape exactly as it does with calt off.
PLAIN = [
    "-", "=", "a-b", "x=y", "- -", "= =",
    # Malformed arrows: a head pointing inward, tripled or in the middle, at any length
    ">-", "-<", "=<", ">==", "==<", "=>=", "=>>", "<<==", ">>==", ">>>==", ">>>=>", ">>>=<", "->>>", "<<<-", "->>-", "-<<",
    "------<", ">------", "=====<", "-->-", "->->", "-><-", "<-<", "<==<", ">=>=", ">==>",
    # A shell heredoc's <<-, whatever letter its delimiter starts with
    "cat <<-EOF", "<<-'EOF'", '<<-"EOF"', "<<-\\EOF", "cat <<-ARGS", "<<-abc",
    # An arrow before a < that opens no tag, and a - after a > that closes no short tag and
    # doesn't start -->
    "-><", "=><", "-><1", "x>-1", "a>--b", "x>->y", "0>--->1",
    # <- before a digit is less than a negative number
    "x<-1", "<-12>",
    # A run of exactly two - or _: an option, a decrement, a comment, a dunder name
    "--", "i--", "--help", "-- note", "<code>--help</code>", "<li>-- item", "__", "__init__",
    "a__b",
    # ! or : before a longer = run, and fixed ligatures touching another operator
    "!===", ":==", "!=!", "!=>", "=!=", "::=",
    "<=-", "=<=", "<>=", "<<>>", "<|>>", "<||>", "-<>",
    # ~ then > before another operator, a two-headed wave arrow too, and Ruby's <<~ heredoc
    "~>>", "~>=", "<~>>", "<~>=", "<<~", "=~", "!~",
    # A lone ~>: it ends fish's prompt in the home directory, and before a version it is
    # Ruby's and Terraform's "at least, within"
    "~>", "a ~> b", "~> ls", "~> 1.0", "~>1.0",
    # >> >>> ... at a line's start before a space: Python's prompts, an email quote, and the
    # .. of a prompt drawn in pieces at the cursor
    ">>> import torch", ">>> ", ">> import", "... pass", "... ", ".. pass", ">> quoted",
    # <>: a React fragment opens with it, and Java's and SQL's read as typed too
    "<>", "return (<>", "<><A />", "new List<>()", "a <> b", "a<>-1",
    # <!-- without its -- run
    "<!-",
    # Lone run characters
    "_", "#", "~", "a_b", "#!", "~/",
    # Pairs and threes touching another operator, and ** (the asterisks would touch)
    "<<<<<<<", ">>>>>>>", "////", "/***", "|||=", "&&&=", "???=", "///=", ">>>>=", ":::", ">....",
    ">::=",
    "https://", "....", "..", "<||", "|>>", "||||", "&&&&", "...=",
    "?..", "??.", "**", "a**b", "/**/", "++++", "+++=", "<+>=", "!!!", "!!=", "!!:p", "a&&!!b",
    ";;;", ";;;;", ";;&",
    # A sign or a not that no operand follows
    "x!=-", "a&&!", "a&&!=b", "x<=--", "a??-=",
    # .. in a path, quoted or not, and Python's relative imports
    "../x", "cd ..", "../..", '"../.."', "'..'", 'cd "$DIR/.."', 'path.join(d, "..")',
    "from .. import", "from ..models import x", "from ... import x", "from ...pkg import x",
    "from .._x import y",
    # .. after another operator: the tail of a longer run, or Dart's cascade after ?
    "....x", "+...x", "x?..y",
    # An Erlang or Elixir binary, and a heredoc, as <<-EOF is: a shell's here-string and PHP's
    # heredoc open with <<<
    "<<1, 2, 3>>", '<<"abc">>', "X = <<1, 2>>", "cat <<EOF", 'tr a b <<<"$x"', "$x = <<<EOT",
    "<<<'EOT'", "<<<$x", "<<<${x}", "tr a b <<<$(f)", "<<<$'a'", "cat <<\\EOF",
    # TypeScript's optional property, where ?: is no operator
    "x?: T", "[K]?: T", "'k'?: T", '"k"?: T',
    # A cron step or a glob in quotes, and a cron step after =
    "'*/5 * *'", "'*/x'", "CRON=*/5 * *", "CRON=*/15 * *", "minute=*/5",
    # The bars of git's diffstat
    "| 3 ++-", "| 4 ++--", "| 4 +++-",
    # A path's glob, a cron step and closing generics, where a pair after or before a name is
    # no operator
    "src/*", "src/**/*.js", "*/5", "Vec<Vec<u8>>", "A<B<C<D>>>", "Box<dyn Fn()>>",
    "Vec<[u8; 4]>>", "A<B<{ x: T }>>;", "f<A<{}>>()", "A<B<C<{}>>>;",
]


class LigatureShapingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_current_build()

    def test_ligated_sequences(self):
        for font in FONTS:
            for text, expected in LIGATED.items():
                with self.subTest(font=font.name, text=text):
                    self.assertEqual(names(font, text), expected)

    def test_plain_sequences(self):
        for font in FONTS:
            for text in PLAIN:
                with self.subTest(font=font.name, text=text):
                    self.assertEqual(names(font, text), names(font, text, calt=False))

    def test_a_mark_after_a_ligature_lands_on_the_glyph_before_it(self):
        # Its middle over that glyph's cell, as tests/test_built.py checks for every glyph with
        # calt off: a mark after a glyph without anchors would land on the next cell. Each text
        # takes the next of the font's marks, so every mark follows some ligature. Not after a
        # letter, which may compose with the mark.
        texts = [text for text in LIGATED if not text[-1].isalpha()]
        for font in FONTS:
            for text, mark in zip(texts, itertools.cycle(chr(code) for code in MARKS)):
                text += mark
                with self.subTest(font=font.name, text=ascii(text)):
                    glyphs = shaped(font, text, "--show-extents")
                    pen = sum(g["ax"] for g in glyphs[:-1])
                    middle = pen + glyphs[-1]["dx"] + glyphs[-1]["xb"] + glyphs[-1]["w"] / 2
                    self.assertTrue(pen - ADVANCE <= middle <= pen, (pen, middle))

    def test_a_mark_keeps_the_ligature_it_follows_from_forming(self):
        # One of each kind: fixed ligatures, a pair, a three, - and = runs and arrows, which
        # their unwinds take back, _ # ~ runs and a wave arrow (lig_runs_unwind), and <!--.
        texts = ["!=\u0302", "===\u0301", "<=\u0301", "|>\u0301", "::\u0301", "...\u0301",
                 "0..\u0301", "->\u0301", "--->\u0301", "->>\u0301", "<-\u0301", "==>\u0303",
                 "<==\u0301", "___\u0301", "###\u0327", "~~~\u0301", "~~>\u0301", "<~~\u0301",
                 "<!--\u0301"]
        for font in FONTS:
            for text in texts:
                with self.subTest(font=font.name, text=ascii(text)):
                    self.assertEqual(names(font, text), names(font, text, calt=False))

    def test_a_wave_run_whose_greater_is_no_head_has_no_heads(self):
        # A > before another operator is no head, so a < before the run is none either, and
        # the run draws as it does alone, whatever its length. Runs of 1 to 5 reach every
        # piece and both ends, with and without a < before them.
        for font in FONTS:
            for count in range(1, 6):
                run = "~" * count
                for before, plain in (("", []), ("<", ["less"])):
                    text = before + run + ">="
                    with self.subTest(font=font.name, text=text):
                        self.assertEqual(names(font, text),
                                         plain + names(font, run) + ["greater", "equal"])

    def test_a_run_right_after_a_short_or_self_closing_tag_joins_as_it_does_alone(self):
        # >- is otherwise an inward head. A short tag opens or closes; the rules cover names of
        # up to 10 letters and digits, enough for HTML's longest (blockquote, figcaption): one
        # name of each length. A tag that closes itself may hold anything before its />.
        elements = ["a", "h1", "div", "code", "table", "button", "article", "fieldset",
                    "plaintext", "blockquote"]
        self_closing = ['<img src="x"/>', "<img alt='x' />", "<Foo bar={1} />",
                        "<custom-element />"]
        for font in FONTS:
            run = names(font, "---")
            tags = [tag for element in elements
                    for tag in (f"<{element}>", f"</{element}>", f"<{element}/>",
                                f"<{element} />")]
            for tag in tags + self_closing:
                with self.subTest(font=font.name, tag=tag):
                    self.assertEqual(names(font, tag + "---"), names(font, tag) + run)

    def test_a_comment_closes_after_a_tag_ending_in_any_character_a_tag_can_end_in(self):
        # A tag's last character before > is a letter or digit, a slash, or a closing quote.
        tags = ["<!--<input disabled>", '<!--<img src="x"/>', '<!--<img alt="x">',
                "<!--<a href='x'>", "<!--<h1>"]
        arrow = hyphens(3, right="greater.arrow")
        for font in FONTS:
            for tag in tags:
                with self.subTest(font=font.name, tag=tag):
                    self.assertEqual(names(font, tag + "-->")[-3:], arrow)

    def test_every_glyph_advances_one_cell(self):
        for font in FONTS:
            for text in [*LIGATED, *PLAIN]:
                with self.subTest(font=font.name, text=text):
                    advances = [advance for _, advance in shape(font, text)]
                    self.assertEqual(advances, [ADVANCE] * len(text))

    def test_a_prompt_drawn_in_pieces_at_the_cursor_looks_as_it_does_whole(self):
        # Python's REPL redraws its line with the cursor at column 0 at each keystroke, and a
        # terminal that shapes the cursor's cell as its own run (Ghostty's default) draws the
        # prompt's first character apart from the rest; the prompt must not change.
        for font in FONTS:
            for first, rest in ((">", ">> x"), (".", ".. x")):
                with self.subTest(font=font.name, text=first + rest):
                    self.assertEqual(names(font, first + rest),
                                     names(font, first) + names(font, rest))

    def test_turning_calt_off_turns_every_ligature_off(self):
        for font in FONTS:
            for text in LIGATED:
                with self.subTest(font=font.name, text=text):
                    generated = [n for n in names(font, text, calt=False) if GENERATED.fullmatch(n)]
                    self.assertEqual(generated, [])

    def test_every_generated_glyph_is_reachable(self):
        with open(SFD, encoding="utf-8") as sfd:
            made = {line.split()[1] for line in sfd
                    if line.startswith("StartChar: ") and GENERATED.fullmatch(line.split()[1])}
        reached = {name for font in FONTS for text in LIGATED for name in names(font, text)}
        self.assertEqual(sorted(made - reached), [])


class SeamTest(SfdTestCase):
    """The pieces of a run meet across each seam. On the regular and the bold: the italic's
    pieces are the regular's sheared about one pivot (tests/test_make_italic.py), so they meet
    as those do; the bold's are the regular's grown by the pen, which can grow two pieces'
    ends apart where they leave the seam at different slants."""

    @classmethod
    def setUpClass(cls):
        require_current_build()
        super().setUpClass()

    def test_joined_pieces_meet_without_a_step(self):
        # A piece that runs on is cut flat at its cell's edge, and the next begins with the
        # same edge or covers it; any step between them shows as a notch in the stroke.
        # A stroke hides an edge's end when it reaches a quarter of a stroke past it, as the
        # inner head of ->> does the shaft's.
        _, y0, _, y1 = self.font["hyphen"].boundingBox()
        cover = (y1 - y0) / 4
        for text in LIGATED:
            for left, right in itertools.pairwise(names(REGULAR, text)):
                with self.subTest(text=text, left=left, right=right):
                    first, second = ink(self.font, left), ink(self.font, right)
                    self.assertEqual(unmet(seam(first, ADVANCE + OVERLAP), second,
                                           -OVERLAP, 1, cover), [])
                    self.assertEqual(unmet(seam(second, -OVERLAP), first,
                                           ADVANCE + OVERLAP, -1, cover), [])


class BoldSeamTest(SeamTest):
    sfd = BOLD_SFD


class TightPairTest(SfdTestCase):
    """A tightened pair keeps at least the white two symbols side by side keep (twice
    SYMBOL_SIDE), so it reads as two characters, not one blot, and a three keeps its pair's
    white. On the regular and the bold, whose pen grows the glyphs toward each other; the
    italic's are the regular's sheared."""
    # A glyph moved in by a pair (name.tight_r, name.tight_l) or a three (name.tight_r2, ...).
    TIGHT = re.compile(rf"({'|'.join(TIGHT_KEEP)})\.tight_[lr]2?")
    # ++'s and +++'s bars join, as Fira Code's and Maple Mono's do
    JOINED = frozenset({("plus.tight_r", "plus.tight_l"), ("plus.tight_r2", "plus"),
                        ("plus", "plus.tight_l2")})

    @classmethod
    def setUpClass(cls):
        require_current_build()
        super().setUpClass()
        cls.whites = {}  # most pairs come up in many texts

    def white(self, left, right):
        """The white between `left` and `right` side by side."""
        if (left, right) not in self.whites:
            self.whites[left, right] = gap(ink(self.font, left),
                                           geo.moved(ink(self.font, right), ADVANCE, 0))
        return self.whites[left, right]

    def test_tightened_glyphs_keep_white_toward_their_neighbours(self):
        for text in LIGATED:
            for left, right in itertools.pairwise(names(REGULAR, text)):
                if (not (self.TIGHT.fullmatch(left) or self.TIGHT.fullmatch(right))
                        or (left, right) in self.JOINED
                        or not len(ink(self.font, left)) or not len(ink(self.font, right))):
                    continue  # no tightened glyph, or a space beside it
                with self.subTest(text=text, left=left, right=right):
                    self.assertGreaterEqual(self.white(left, right), 2 * SYMBOL_SIDE)

    def test_a_three_keeps_its_pairs_white(self):
        # The middle glyph of a three stays in place, so ... reads as tight as .., and /// and
        # &&& as // and &&. Each glyph's offset is rounded to a whole unit. ** stays plain, so
        # an asterisk has no pair.
        shaped = {text: names(REGULAR, text) for text in LIGATED}
        pairs = {name: self.white(f"{name}.tight_r", f"{name}.tight_l") for name in TIGHT_KEEP
                 if any((f"{name}.tight_r", f"{name}.tight_l") in itertools.pairwise(glyphs)
                        for glyphs in shaped.values())}
        for text, glyphs in shaped.items():
            for left, right in itertools.pairwise(glyphs):
                name = left.split(".")[0]
                if (name != right.split(".")[0] or name not in pairs
                        or not (self.TIGHT.fullmatch(left) or self.TIGHT.fullmatch(right))):
                    continue
                with self.subTest(text=text, left=left, right=right):
                    self.assertAlmostEqual(self.white(left, right), pairs[name],
                                           delta=2 * ROUNDING)

    def test_a_doc_comment_opens_as_a_plain_one(self):
        # /** opens every Javadoc and JSDoc comment: its slash keeps /*'s white to the first
        # asterisk, and its asterisks keep a plain **'s.
        opener = self.white(*names(REGULAR, "/*"))
        plain = self.white("asterisk", "asterisk")
        for text in ("/**", "/**<"):
            slash, first, second, *_ = names(REGULAR, text)
            with self.subTest(text=text):
                self.assertAlmostEqual(self.white(slash, first), opener, delta=2 * ROUNDING)
                self.assertAlmostEqual(self.white(first, second), plain, delta=2 * ROUNDING)


class BoldTightPairTest(TightPairTest):
    sfd = BOLD_SFD


class NerdFontTest(NerdBuilds, unittest.TestCase):
    """Nerd Fonts builds keep the ligatures through the patcher.

    The release steps in CLAUDE.md run the Nerd Fonts builds after building the fonts.
    """

    def test_patched_fonts_keep_the_ligatures(self):
        for font in self.fonts:
            for text in ("->", "<====>", "!=", ">=", "~~~", "::"):
                with self.subTest(font=font.name, text=text):
                    self.assertEqual(names(font, text), LIGATED[text])

    def test_patched_fonts_draw_the_current_ligatures(self):
        # Git keeps no mtimes, so compare with the plain fonts, which LigatureShapingTest
        # requires to be current: a stale build still shapes, but draws the old outlines.
        text = " ".join(LIGATED)  # reaches every generated glyph
        plain = {(style_of(font), font.suffix): font for font in FONTS}
        for nerd in self.fonts:
            with self.subTest(font=nerd.name):
                style = style_of(nerd)
                self.assertEqual(extents(nerd, text), extents(plain[style, nerd.suffix], text))


if __name__ == "__main__":
    unittest.main()
