"""The lines, words and pictures of a PDF page, each with its place, so one part of an existing sheet can move.

    sheet = pdfmarks.Sheet(pdfpage.load("set.pdf", page=11))
    sheet.marks                       # every line, fill, word and picture, in sheet points from the top left
    page = sheet.edited(edits)        # the same page with those marks changed (a pdfpage.VectorPage)

A CAD program writes every wall line, dimension and number as its own object in the PDF. So a wall on
someone else's sheet can be moved the way CAD's STRETCH moves it: line ends inside a box move, line ends
outside stay, and the lines keep the architect's own weights, colors and fonts. Nothing is hidden under
white, and an old number is gone from the file, not only covered.

An edit replaces only the bytes of the marks it changes. Every other byte of the page's drawing stays as it
was, so what is outside the change cannot shift. Drawings inside a nested form (how the CrossBeam page
download wraps a sheet) are read and changed where they are.

Standard library only. It reads marks and moves them; it never decides what a mark means.
"""
from __future__ import annotations

import hashlib
import math
import re
import zlib
from dataclasses import dataclass, field
from functools import cached_property

from .pdfpage import Name, PageError, Raw, Ref, VectorPage, _literal, parse

IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
#: Two words are one phrase when the gap between them is under this share of the text size.
PHRASE_GAP = 0.65

_TOKEN = re.compile(rb"[\x00\t\n\x0c\r ]+|%[^\r\n]*|([+-]?(?:\d+\.?\d*|\.\d+)(?![^\x00\t\n\x0c\r ()<>\[\]{}/%]))"
                    rb"|(/[^\x00\t\n\x0c\r ()<>\[\]{}/%]*)|([^\x00\t\n\x0c\r ()<>\[\]{}/%]+)")
_PATH = {b"m": 2, b"l": 2, b"c": 6, b"v": 4, b"y": 4, b"re": 4, b"h": 0}
_PAINT = {b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*", b"n"}
_STROKES = {b"S", b"s", b"B", b"B*", b"b", b"b*"}
_GLYPHS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
           "eight": "8", "nine": "9", "quotesingle": "'", "quotedbl": '"', "hyphen": "-", "minus": "-", "space": " ",
           "period": ".", "comma": ",", "slash": "/", "colon": ":", "parenleft": "(", "parenright": ")", "plus": "+",
           "quoteright": "\u2019", "quotedblright": "\u201d", "multiply": "\u00d7", "ampersand": "&", "at": "@",
           "numbersign": "#", "percent": "%", "equal": "=", "degree": "\u00b0", "underscore": "_"}


def mul(a, b):
    """Matrix a, then matrix b."""
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


def apply(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def invert(m):
    det = m[0] * m[3] - m[1] * m[2]
    if abs(det) < 1e-15:
        raise PageError("the sheet draws something with no size")
    a, b, c, d = m[3] / det, -m[1] / det, -m[2] / det, m[0] / det
    return a, b, c, d, -(m[4] * a + m[5] * c), -(m[4] * b + m[5] * d)


def size_of(m) -> float:
    return abs(m[0] * m[3] - m[1] * m[2]) ** 0.5


def _n(v: float) -> bytes:
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return b"0" if s in ("", "-0") else s.encode()


def _cat(*parts) -> bytes:
    return b" ".join(p if isinstance(p, bytes) else _n(p) for p in parts)


# ------------------------------------------------------------------ fonts

class Font:
    """Codes to characters and back, and widths, for one font of the page."""

    def __init__(self, obj: dict, page: "Sheet"):
        self.name = (page.resolve(obj.get(b"BaseFont")) or Name(b"?")).b.decode("latin-1")
        self.two = page.resolve(obj.get(b"Subtype")) == Name(b"Type0")
        self.char: dict[int, str] = {}
        self.w: dict[int, float] = {}
        self.default = 1000.0 if self.two else 0.0
        self.readable = True
        try:
            self._read(obj, page)
        except (AttributeError, KeyError, TypeError, ValueError, IndexError):
            self.readable = False
        self.code: dict[str, int] = {}
        for code, ch in sorted(self.char.items()):
            self.code.setdefault(ch, code)

    def _read(self, obj, page):
        number = lambda v: float(page.resolve(v).b)
        if self.two:
            d = page.resolve(page.resolve(obj[b"DescendantFonts"])[0])
            self.default = number(d[b"DW"]) if b"DW" in d else 1000.0
            w, i = page.resolve(d.get(b"W")) or [], 0
            while i < len(w):
                first, second = int(number(w[i])), page.resolve(w[i + 1])
                if isinstance(second, list):
                    for j, v in enumerate(second):
                        self.w[first + j] = number(v)
                    i += 2
                else:
                    for c in range(first, int(number(w[i + 1])) + 1):
                        self.w[c] = number(w[i + 2])
                    i += 3
        elif b"Widths" in obj:
            first = int(number(obj[b"FirstChar"]))
            self.w = {first + i: number(v) for i, v in enumerate(page.resolve(obj[b"Widths"]))}
            encoding = page.resolve(obj.get(b"Encoding"))
            for code, width in self.w.items():
                if width:
                    self.char[code] = bytes([code]).decode("cp1252", "replace")
            if isinstance(encoding, dict):
                code = 0
                for v in page.resolve(encoding.get(b"Differences")) or []:
                    if isinstance(v, Name):
                        name = v.b.decode("latin-1")
                        self.char[code] = _GLYPHS.get(name, name if len(name) == 1 else "\ufffd")
                        code += 1
                    else:
                        code = int(number(v))
        else:                                                 # one of the 14 fonts every viewer has
            from . import textmetrics as tm
            for code in range(32, 256):
                ch = bytes([code]).decode("cp1252", "replace")
                self.char[code], self.w[code] = ch, tm.text_width(ch, 1000.0, "Bold" in self.name) if ch in tm._W else 556
        if b"ToUnicode" in obj:
            self._cmap(page.stream(obj[b"ToUnicode"]))

    def _cmap(self, data: bytes):
        text = lambda h: bytes.fromhex(h.decode()).decode("utf-16-be", "replace")
        for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
            for a, b in re.findall(rb"<\s*(\w+)\s*>\s*<\s*(\w+)\s*>", block):
                self.char[int(a, 16)] = text(b)
        for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
            for a, b, c in re.findall(rb"<\s*(\w+)\s*>\s*<\s*(\w+)\s*>\s*(<[^>]*>|\[[^\]]*\])", block):
                lo, hi = int(a, 16), int(b, 16)
                if c[:1] == b"[":
                    for i, v in enumerate(re.findall(rb"<\s*(\w+)\s*>", c)):
                        self.char[lo + i] = text(v)
                else:
                    start = text(re.sub(rb"\W", b"", c))
                    for i in range(min(hi - lo, 65535) + 1):
                        self.char[lo + i] = start[:-1] + chr(ord(start[-1]) + i)

    def codes(self, raw: bytes) -> list[int]:
        return [int.from_bytes(raw[i:i + 2], "big") for i in range(0, len(raw), 2)] if self.two else list(raw)

    def width(self, codes) -> float:
        """Advance in text space units, before spacing."""
        return sum(self.w.get(c, self.default) for c in codes) / 1000

    def lacks(self, text: str) -> str:
        """The characters of text this font has no shape for."""
        return "".join(sorted({c for c in text if c not in self.code or not (self.w.get(self.code[c], self.default))}))

    def encode(self, text: str) -> list[int]:
        return [self.code[c] for c in text]

    def hexed(self, codes) -> bytes:
        return b"<" + b"".join(b"%04X" % c if self.two else b"%02X" % c for c in codes) + b">"


def _string(raw: bytes) -> bytes:
    """The bytes a PDF string token stands for."""
    if raw[:1] == b"<":
        h = re.sub(rb"[^0-9A-Fa-f]", b"", raw)
        return bytes.fromhex((h + b"0" * (len(h) % 2)).decode())
    out, i, body = bytearray(), 0, raw[1:-1]
    plain = {0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}
    while i < len(body):
        c = body[i]
        if c == 0x5C and i + 1 < len(body):
            i += 1
            c = body[i]
            if 0x30 <= c <= 0x37:
                m = re.match(rb"[0-7]{1,3}", body[i:i + 3])
                out.append(int(m.group(), 8) & 255)
                i += len(m.group())
                continue
            if c in b"\r\n":
                i += 2 if body[i:i + 2] == b"\r\n" else 1
                continue
            c = plain.get(c, c)
        out.append(c)
        i += 1
    return bytes(out)


# ------------------------------------------------------------------ marks

@dataclass
class Mark:
    """One thing the page draws. Places are sheet points from the top left; `lines` are its straight parts."""
    kind: str                   # line | fill | clip | word | picture
    where: tuple                # (which drawing stream, first byte, byte after the last)
    pts: list                   # the points that place it (a word: its start and its end)
    pen: tuple = ()             # (color, line weight in points)
    ctm: tuple = IDENTITY       # from the stream's own numbers to the sheet
    path: list = field(default_factory=list)       # [(operator, numbers)] of a line, fill or clip
    paint: bytes = b""
    text: str = ""
    show: "Show | None" = None
    span: tuple = ()            # a word: (first, after the last) of show.items
    size: float = 0.0
    turn: tuple = (1.0, 0.0)    # a word: the way it reads

    @cached_property                # a mark is never changed, only replaced; both are asked for millions of times
    def box(self):
        xs, ys = [p[0] for p in self.pts], [p[1] for p in self.pts]
        return min(xs), min(ys), max(xs), max(ys)

    @cached_property
    def lines(self):
        """[(x0, y0, x1, y1)] every straight part."""
        out, at, first = [], None, None
        i = 0
        for op, nums in self.path:
            n = 2 if op == b"re" else len(nums) // 2
            pts = self.pts[i:i + n]
            i += n
            if op == b"m":
                at = first = pts[0]
            elif op == b"l" and at:
                out.append((*at, *pts[0]))
                at = pts[0]
            elif op == b"re":
                (a, b), (c, d) = pts
                out += [(a, b, c, b), (c, b, c, d), (c, d, a, d), (a, d, a, b)]
            elif op == b"h" and at and first:
                out.append((*at, *first))
                at = first
            elif pts:
                at = pts[-1]
        if self.paint in (b"s", b"b", b"b*") and at and first and at != first:
            out.append((*at, *first))
        return out


@dataclass
class Show:
    """One text operator: its characters and spaces, and the text state it prints with."""
    where: tuple
    font: Font
    key: bytes
    size: float
    items: list                 # (code or None, advance): None is a space the operator adds between characters
    tlm: tuple                  # text line matrix
    shift: float                # how far along the line it starts
    ctm: tuple
    rise: float
    spacing: tuple              # (character, word, horizontal scale)
    sets: bool = False          # the operator is ", which also sets that spacing for what follows


# ------------------------------------------------------------------ the page

class Sheet:
    """A VectorPage read into marks."""

    def __init__(self, vp: VectorPage):
        self.vp = vp
        self.width, self.height = vp.width, vp.height
        self.marks: list[Mark] = []
        self.streams: dict = {}         # None is the page itself; a number is a form object
        self.used: dict = {}
        self.fonts: dict = {}
        self.unread: list[str] = []
        base = mul(vp.upright, (1, 0, 0, -1, 0, vp.height))
        try:
            self._run(None, _inflate(vp.content), vp.resources, base, 0)
        except PageError:
            raise
        except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError) as exc:
            raise PageError(f"this page's drawing cannot be read ({type(exc).__name__}: {exc})") from None

    # -------- looking things up in the page's own objects

    def resolve(self, value):
        seen = 0
        while isinstance(value, Ref) and seen < 32:
            value = self.vp.objects.get(value.num, (None, None))[0]
            seen += 1
        return None if isinstance(value, Raw) and value.b == b"null" else value

    def stream(self, ref) -> bytes:
        d, raw = self.vp.objects[ref.num]
        return self._unpack(d, raw)

    def _unpack(self, d, raw) -> bytes:
        f = self.resolve(d.get(b"Filter"))
        names = [self.resolve(v).b for v in f] if isinstance(f, list) else [f.b] if f else []
        if any(n not in (b"FlateDecode", b"Fl") for n in names) or (names and self.resolve(d.get(b"DecodeParms"))):
            raise PageError("part of the sheet's drawing is packed in a way the kit does not read")
        for _ in names:
            raw = _inflate(raw)
        return raw

    def _font(self, resources, key: bytes) -> Font | None:
        fonts = self.resolve(resources.get(b"Font")) or {}
        obj = self.resolve(fonts.get(key))
        if not isinstance(obj, dict):
            return None
        if id(obj) not in self.fonts:
            self.fonts[id(obj)] = Font(obj, self)
        return self.fonts[id(obj)]

    # -------- reading

    def _run(self, key, data: bytes, resources: dict, base, depth):
        self.streams[key] = data
        self.used[key] = self.used.get(key, 0) + 1
        ctm, stack = base, []
        stroke, fill, weight = (0.0,), (0.0,), 1.0
        font = fkey = None
        size, lead, char, word, scale, rise = 0.0, 0.0, 0.0, 0.0, 1.0, 0.0
        tlm, along = IDENTITY, 0.0
        path, pts, start, clip = [], [], 0, False
        args: list = []             # numbers as floats, everything else as raw bytes
        first = None                # where the current operator's operands start
        pos, n = 0, len(data)
        match = _TOKEN.match
        while pos < n:
            m = match(data, pos)
            if m is None:
                c = data[pos]
                begin = pos
                if c == 0x28:
                    pos = _literal(data, pos)
                elif c == 0x3C and data[pos + 1:pos + 2] != b"<":
                    pos = data.index(b">", pos) + 1
                elif c in b"[<":
                    _, pos = parse(data, pos)
                else:                                          # a stray bracket: skip it as a viewer does
                    pos += 1
                    continue
                first = begin if first is None else first
                args.append(data[begin:pos])
                continue
            begin, pos = m.span()
            number, name, op = m.groups()
            if number is not None:
                first = begin if first is None else first
                args.append(float(number))
                continue
            if name is not None:
                first = begin if first is None else first
                args.append(name)
                continue
            if op is None:
                continue
            at = begin if first is None else first
            first, a, args = None, args, []
            if op in _PATH:
                if not path:
                    start = at
                k = _PATH[op]
                v = a[-k:] if k else []
                path.append((op, v))
                if op == b"re":
                    pts += [apply(ctm, v[0], v[1]), apply(ctm, v[0] + v[2], v[1] + v[3])]
                else:
                    pts += [apply(ctm, v[i], v[i + 1]) for i in range(0, k, 2)]
            elif op in _PAINT:
                if path:
                    kind = "clip" if clip or op == b"n" else "line" if op in _STROKES else "fill"
                    pen = (stroke if kind == "line" else fill, round(weight * size_of(ctm), 3))
                    self.marks.append(Mark(kind, (key, start, pos), pts, pen, ctm, path, op))
                path, pts, clip = [], [], False
            elif op in (b"W", b"W*"):
                clip = True
            elif op == b"q":
                stack.append((ctm, stroke, fill, weight, font, fkey, size, lead, char, word, scale, rise))
            elif op == b"Q":
                if stack:
                    ctm, stroke, fill, weight, font, fkey, size, lead, char, word, scale, rise = stack.pop()
            elif op == b"cm":
                ctm = mul(tuple(a[-6:]), ctm)
            elif op in (b"RG", b"G", b"K", b"SC", b"SCN"):
                stroke = tuple(v for v in a if isinstance(v, float))
            elif op in (b"rg", b"g", b"k", b"sc", b"scn"):
                fill = tuple(v for v in a if isinstance(v, float))
            elif op == b"w":
                weight = a[-1]
            elif op == b"BT":
                tlm, along = IDENTITY, 0.0
            elif op == b"Tf":
                fkey, size = a[0][1:], a[1]
                font = self._font(resources, fkey)
            elif op == b"TL":
                lead = a[-1]
            elif op == b"Tc":
                char = a[-1]
            elif op == b"Tw":
                word = a[-1]
            elif op == b"Tz":
                scale = a[-1] / 100
            elif op == b"Ts":
                rise = a[-1]
            elif op == b"Tm":
                tlm, along = tuple(a[-6:]), 0.0
            elif op in (b"Td", b"TD"):
                if op == b"TD":
                    lead = -a[1]
                tlm, along = mul((1, 0, 0, 1, a[0], a[1]), tlm), 0.0
            elif op == b"T*":
                tlm, along = mul((1, 0, 0, 1, 0, -lead), tlm), 0.0
            elif op in (b"Tj", b"TJ", b"'", b'"'):
                if op in (b"'", b'"'):
                    if op == b'"':
                        word, char = a[0], a[1]
                    tlm, along = mul((1, 0, 0, 1, 0, -lead), tlm), 0.0
                if font is not None:
                    show = Show((key, at, pos), font, fkey, size, [], tlm, along, ctm, rise, (char, word, scale), op == b'"')
                    along += self._show(show, a[-1], op)
            elif op == b"Do":
                self._do(a[0][1:], (key, at, pos), resources, ctm, depth)
            elif op == b"BI":
                m2 = re.compile(rb"ID[\x00\t\n\x0c\r ].*?[\x00\t\n\x0c\r ]EI(?=[\x00\t\n\x0c\r ])", re.S).search(data, pos)
                if not m2:
                    raise PageError("a small picture inside the sheet's drawing never ends")
                pos = m2.end()
                self._picture((key, at, pos), ctm, b"")

    def _show(self, show: Show, raw: bytes, op: bytes) -> float:
        char, word, scale = show.spacing
        size, font = show.size, show.font
        parts = parse(raw, 0)[0] if op == b"TJ" else [Raw(raw)]
        items = show.items
        for part in parts:
            if part.b[:1] in (b"(", b"<"):
                for code in font.codes(_string(part.b)):
                    adv = (font.w.get(code, font.default) / 1000 * size + char + (word if code == 32 and not font.two else 0))
                    items.append((code, adv * scale))
            else:
                items.append((None, -float(part.b) / 1000 * size * scale))
        m = mul(show.tlm, show.ctm)
        length = (m[0] ** 2 + m[1] ** 2) ** 0.5
        if not length or not items:
            return sum(adv for _, adv in items)
        height = abs(size) * (m[2] ** 2 + m[3] ** 2) ** 0.5
        gap = PHRASE_GAP * height / length
        x, begin, start_x, end_x = show.shift, None, 0.0, 0.0
        text = ""

        def close(stop):
            nonlocal begin, text
            if begin is not None and text.strip():
                a, b = apply(m, start_x, show.rise), apply(m, end_x, show.rise)
                self.marks.append(Mark("word", show.where, [a, b], (), show.ctm, text=text, show=show,
                                       span=(begin, stop), size=height, turn=(m[0] / length, m[1] / length)))
            begin, text = None, ""

        for i, (code, adv) in enumerate(items):
            if code is None:
                if adv > gap:
                    close(i)
            else:
                if begin is None:
                    begin, start_x = i, x
                text += font.char.get(code, "\ufffd")
                end_x = x + adv
            x += adv
        close(len(items))
        return x - show.shift

    def _picture(self, where, ctm, name):
        self.marks.append(Mark("picture", where, [apply(ctm, x, y) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))], (), ctm,
                               text=name.decode("latin-1")))

    def _do(self, name, where, resources, ctm, depth):
        ref = (self.resolve(resources.get(b"XObject")) or {}).get(name)
        d = self.resolve(ref)
        if not isinstance(d, dict):
            return
        if self.resolve(d.get(b"Subtype")) == Name(b"Image"):
            self._picture(where, ctm, name)
            return
        if depth > 12 or not isinstance(ref, Ref):
            return
        try:
            data = self.stream(ref)
        except PageError as err:
            self.unread.append(str(err))
            return
        m = self.resolve(d.get(b"Matrix"))
        inner = tuple(float(self.resolve(v).b) for v in m) if m else IDENTITY
        self._run(ref.num, data, self.resolve(d.get(b"Resources")) or resources, mul(inner, ctm), depth + 1)

    # -------- phrases

    @property
    def words(self) -> list[Mark]:
        return [m for m in self.marks if m.kind == "word"]

    def phrases(self) -> list["Phrase"]:
        """Words that read on as one: a number an exporter printed letter by letter is one phrase again."""
        out: list[Phrase] = []
        ends: dict = {}
        for w in self.words:
            (x0, y0), (x1, y1) = w.pts
            style = (round(w.size, 1), round(w.turn[0], 2), round(w.turn[1], 2))
            found = None
            for p in ends.get(style, [])[-6:]:
                ex, ey = p.words[-1].pts[1]
                dx, dy = x0 - ex, y0 - ey
                on = dx * w.turn[0] + dy * w.turn[1]
                off = abs(-dx * w.turn[1] + dy * w.turn[0])
                if off < 0.12 * w.size and -0.3 * w.size < on < PHRASE_GAP * w.size:
                    found = p
                    if on > 0.18 * w.size and not p.text.endswith(" ") and not w.text.startswith(" "):
                        p.text += " "
            if found is None:
                found = Phrase([], "")
                out.append(found)
                ends.setdefault(style, []).append(found)
            found.words.append(w)
            found.text += w.text
        return out

    # -------- changing

    def edited(self, edits: list[tuple]) -> VectorPage:
        """The page with [(where, new bytes)] put in. `where` is a mark's own place in its stream."""
        by: dict = {}
        for (key, a, b), new in edits:
            by.setdefault(key, []).append((a, b, new))
        content, objects = self.vp.content, dict(self.vp.objects)
        for key, changes in by.items():
            if self.used[key] > 1:
                raise PageError("this part of the sheet is a block the page draws more than once, so a change would "
                                "show in every copy")
            data, out, at = self.streams[key], [], 0
            for a, b, new in sorted(changes):
                if a < at:
                    raise PageError("two changes touch the same mark")
                out += [data[at:a], new]
                at = b
            packed = zlib.compress(b"".join(out + [data[at:]]), 6)
            if key is None:
                content = packed
            else:
                d = {k: v for k, v in objects[key][0].items() if k != b"DecodeParms"}
                d[b"Filter"] = Name(b"FlateDecode")
                objects[key] = (d, packed)
        sha = hashlib.sha256(repr((self.vp.sha256, edits)).encode()).hexdigest()
        return VectorPage(self.vp.box, content, self.vp.resources, objects, sha, self.vp.turn)


@dataclass
class Phrase:
    words: list
    text: str

    @property
    def pts(self):
        return [self.words[0].pts[0], self.words[-1].pts[1]]

    @property
    def size(self):
        return self.words[0].size

    @property
    def turn(self):
        return self.words[0].turn

    @property
    def mid(self):
        """The middle of the printed letters."""
        (x0, y0), (x1, y1) = self.pts
        up = 0.35 * self.size
        return (x0 + x1) / 2 + self.turn[1] * up, (y0 + y1) / 2 - self.turn[0] * up

    @property
    def box(self):
        (x0, y0), (x1, y1) = self.pts
        tx, ty = self.turn
        up, down = 0.75 * self.size, 0.2 * self.size
        c = [(x + ty * u, y - tx * u) for x, y in ((x0, y0), (x1, y1)) for u in (up, -down)]
        return min(p[0] for p in c), min(p[1] for p in c), max(p[0] for p in c), max(p[1] for p in c)


def _inflate(data: bytes) -> bytes:
    try:
        return zlib.decompress(data)
    except zlib.error:
        return zlib.decompressobj().decompress(data)


# ------------------------------------------------------------------ new bytes for a changed mark

def path_bytes(mark: Mark, pts: list) -> bytes:
    """The mark's own line or fill, with its points put at pts (sheet points)."""
    back = invert(mark.ctm)
    out, i = [], 0
    for op, nums in mark.path:
        if op == b"re":
            (x0, y0), (x1, y1) = apply(back, *pts[i]), apply(back, *pts[i + 1])
            out.append(_cat(x0, y0, x1 - x0, y1 - y0, op))
            i += 2
            continue
        k = len(nums) // 2
        # a point that did not move keeps the number it had
        v = []
        for j in range(k):
            v += apply(back, *pts[i + j]) if pts[i + j] != mark.pts[i + j] else nums[2 * j:2 * j + 2]
        out.append(_cat(*v, op))
        i += k
    return b"\n".join(out + [mark.paint])


def segment_bytes(mark: Mark, segments: list) -> bytes:
    """The mark drawn as these straight pieces instead (sheet points)."""
    back = invert(mark.ctm)
    out = []
    for x0, y0, x1, y1 in segments:
        out += [_cat(*apply(back, x0, y0), b"m"), _cat(*apply(back, x1, y1), b"l")]
    return b"\n".join(out + [b"S" if out else b"n"])


def show_bytes(show: Show, changes: list, copies: list = ()) -> bytes:
    """The text operator with some of its characters taken out, moved or changed.

    changes: [((first, last), new text or None to keep the characters, (dx, dy) on the sheet, centered)].
    The characters left keep their places, and so does whatever text comes after. copies, in the same form: these are
    printed as well, and what they are copied from stays.
    """
    m, (char, word, scale) = show.tlm, show.spacing
    out, extra = [], []
    items = show.items
    x = show.shift
    kern = lambda adv: _n(-adv * 1000 / (show.size * scale)) if show.size and scale else b"0"
    taken = {i for (a, b), *_ in changes for i in range(a, b)}
    place = {}
    for i, (code, adv) in enumerate(items):
        place[i] = x
        x += adv
        if i in taken or code is None:
            out.append(kern(adv))
        else:
            out.append(show.font.hexed([code]))
    place[len(items)] = x
    back = invert(show.ctm)
    for (a, b), text, (dx, dy), centered in (*changes, *copies):
        ux, uy = back[0] * dx + back[2] * dy, back[1] * dx + back[3] * dy
        if text is None:
            body = [kern(adv) if code is None else show.font.hexed([code]) for code, adv in items[a:b]]
            begin = place[a]
        else:
            codes = show.font.encode(text)
            width = sum((show.font.w.get(c, show.font.default) / 1000 * show.size + char
                         + (word if c == 32 and not show.font.two else 0)) * scale for c in codes)
            body = [show.font.hexed(codes)]
            begin = place[a] + ((place[b] - place[a] - width) / 2 if centered else 0)
        if not body or text == "":
            continue
        t = mul((1, 0, 0, 1, begin, 0), m)
        extra += [_cat(*t[:4], t[4] + ux, t[5] + uy, b"Tm"), b"[" + b" ".join(body) + b"] TJ"]
    # Back to the line's own matrix, then past what was printed, so the next operator starts where it did.
    start = mul((1, 0, 0, 1, show.shift, 0), m)
    own = [_cat(*start, b"Tm"), b"[" + b" ".join(out) + b"] TJ"] if len(taken) < len(items) else []
    spacing = [_cat(word, b"Tw"), _cat(char, b"Tc")] if show.sets else []
    return b"\n".join(spacing + own + extra + [_cat(*m, b"Tm"), b"[" + kern(x) + b"] TJ"])


def tile_bytes(mark: Mark, tiles: list, here: Mark | None = None, tilt: float = 0.0) -> bytes:
    """Draw pieces of the picture again: [(from box, to box)] in sheet points, each piece cut to its new box.

    here: the mark whose place in the stream these bytes take, when that is another one. tilt: a crooked scan's
    boxes lie turned by this much (radians), each about its own middle."""
    back = invert((here or mark).ctm)
    c, s = math.cos(tilt), math.sin(tilt)
    out = []
    for a, b in tiles:
        ax, ay, bx, by = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        hw, hh = (b[2] - b[0]) / 2, (b[3] - b[1]) / 2
        corners = [apply(back, bx + x * c - y * s, by + x * s + y * c) for x, y in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]
        square = [_cat(*corners[0], b"m")] + [_cat(*p, b"l") for p in corners[1:]]
        clip = [b"1 1 1 rg", *square, b"h f", *square, b"h W n"]        # paper first: a picture can be see-through
        # picture square to sheet, then the piece's own turn, stretch and shift, then back to the stream's numbers
        move = mul((1, 0, 0, 1, -ax, -ay), (c, -s, s, c, 0, 0))
        move = mul(mul(move, ((b[2] - b[0]) / (a[2] - a[0]), 0, 0, (b[3] - b[1]) / (a[3] - a[1]), 0, 0)), (c, s, -s, c, bx, by))
        whole = mul(mul(mark.ctm, move), back)
        out += [b"q", *clip, _cat(*(b"%.10f" % v for v in whole), b"cm"), b"/" + mark.text.encode("latin-1") + b" Do", b"Q"]
    return b"\n".join(out)


def paper_bytes(here: Mark, b, tilt: float = 0.0, color=(1, 1, 1)) -> bytes:
    """A box of one color, drawn at `here`'s place in the stream."""
    back = invert(here.ctm)
    c, s = math.cos(tilt), math.sin(tilt)
    out = [b"q", _cat(*color, b"rg")]
    x, y, hw, hh = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, (b[2] - b[0]) / 2, (b[3] - b[1]) / 2
    for i, (u, v) in enumerate(((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))):
        out.append(_cat(*apply(back, x + u * c - v * s, y + u * s + v * c), b"l" if i else b"m"))
    return b"\n".join(out + [b"h f Q"])
