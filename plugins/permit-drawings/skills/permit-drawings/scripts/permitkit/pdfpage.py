"""A page of someone else's PDF, placed like an image: the vector original under a revision.

    vp = pdfpage.load("A-9.pdf")
    page.image(vp, (0, 0, vp.width, vp.height), fit="fill", layer="back")

crossbeam_get_sheet_image with download: true hands out each sheet as a one-page PDF cut
from the city's own plan file: turned upright, cut to what the sheet image shows, at the
printed sheet size, in colour and sharp at any zoom. `permitkit revise` draws its fixes over
that page instead of over a picture of it. The fix boxes are 0-1 fractions of the sheet, so
marks placed while looking at the light sheet views land on the same spots of the original.

The page goes into the revised PDF as a Form XObject drawn into the unit square, the way an
image is, so the PDF writer places it with the same clip and matrix. Its fonts, images and
drawings are copied object by object, byte for byte; only its content stream is unpacked.

`load(path, page=7)` reads page 7 of the person's own plan set instead, turned upright the way
a viewer shows it.

Standard library only. It reads classic and compressed cross-reference tables. An encrypted
file, or one packed in a way it does not know, is refused with a message, never half read. It is
not a general PDF parser.
"""
from __future__ import annotations

import hashlib
import re
import zlib

from .units import num

WHITESPACE = b"\x00\t\n\x0c\r "
DELIMS = b"()<>[]{}/%"


class PageError(ValueError):
    """The file is not a one-page PDF this module can place."""


class Raw:
    """A token kept as written: a number, string, boolean, null or keyword."""

    __slots__ = ("b",)

    def __init__(self, b: bytes):
        self.b = b

    def __repr__(self):
        return f"Raw({self.b!r})"


class Name:
    """A PDF name, kept as written (without the slash)."""

    __slots__ = ("b",)

    def __init__(self, b: bytes):
        self.b = b

    def __eq__(self, other):
        return isinstance(other, Name) and other.b == self.b

    def __hash__(self):
        return hash(self.b)

    def __repr__(self):
        return f"Name({self.b!r})"


class Ref:
    __slots__ = ("num", "gen")

    def __init__(self, num: int, gen: int):
        self.num, self.gen = num, gen

    def __repr__(self):
        return f"Ref({self.num}, {self.gen})"


class _New:
    """A reference to an object being written now, whose number is already the final one."""

    __slots__ = ("num",)

    def __init__(self, num: int):
        self.num = num


# ------------------------------------------------------------------ lexing and parsing

def _skip(data: bytes, pos: int) -> int:
    n = len(data)
    while pos < n:
        c = data[pos]
        if c in WHITESPACE:
            pos += 1
        elif c == 0x25:                                   # % comment to end of line
            while pos < n and data[pos] not in b"\r\n":
                pos += 1
        else:
            break
    return pos


def _word(data: bytes, pos: int) -> tuple[bytes, int]:
    end = pos
    while end < len(data) and data[end] not in WHITESPACE and data[end] not in DELIMS:
        end += 1
    return data[pos:end], end


def _literal(data: bytes, pos: int) -> int:
    """The position after the literal string starting at pos (an open paren)."""
    depth, i = 0, pos
    while i < len(data):
        c = data[i]
        if c == 0x5C:                                      # backslash escapes the next byte
            i += 2
            continue
        if c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise PageError("a string in the PDF never ends")


_INT = re.compile(rb"[+-]?\d+\Z")
_OBJ = re.compile(rb"\s*(\d+)\s+(\d+)\s+obj")


def parse(data: bytes, pos: int):
    """The PDF value at pos and the position after it."""
    pos = _skip(data, pos)
    if pos >= len(data):
        raise PageError("the PDF ends in the middle of an object")
    c = data[pos]
    if data.startswith(b"<<", pos):
        out: dict = {}
        pos += 2
        while True:
            pos = _skip(data, pos)
            if data.startswith(b">>", pos):
                return out, pos + 2
            key, pos = parse(data, pos)
            if not isinstance(key, Name):
                raise PageError("a dictionary key in the PDF is not a name")
            out[key.b], pos = parse(data, pos)
    if c == 0x5B:                                          # [
        out_l: list = []
        pos += 1
        while True:
            pos = _skip(data, pos)
            if data[pos:pos + 1] == b"]":
                return out_l, pos + 1
            value, pos = parse(data, pos)
            out_l.append(value)
    if c == 0x2F:                                          # /
        word, end = _word(data, pos + 1)
        return Name(word), end
    if c == 0x28:                                          # (
        end = _literal(data, pos)
        return Raw(data[pos:end]), end
    if c == 0x3C:                                          # <hex>
        end = data.index(b">", pos) + 1
        return Raw(data[pos:end]), end
    word, end = _word(data, pos)
    if not word:
        raise PageError(f"unexpected byte {data[pos:pos + 1]!r} in the PDF")
    if _INT.match(word):
        # "12 0 R" is a reference: look two tokens ahead.
        p2 = _skip(data, end)
        gen, p3 = _word(data, p2)
        if _INT.match(gen or b"x"):
            p4 = _skip(data, p3)
            r, p5 = _word(data, p4)
            if r == b"R":
                return Ref(int(word), int(gen)), p5
    return Raw(word), end


KEEP = object()


def serialize(value, renumber) -> bytes:
    """Write a parsed value back, each reference renumbered by renumber(num) (None -> null).
    KEEP, or no renumber at all, leaves a reference as it is."""
    if isinstance(value, dict):
        return b"<<" + b"".join(b"/" + k + b" " + serialize(v, renumber) + b" " for k, v in value.items()) + b">>"
    if isinstance(value, list):
        return b"[" + b" ".join(serialize(v, renumber) for v in value) + b"]"
    if isinstance(value, _New):
        return f"{value.num} 0 R".encode()
    if isinstance(value, Ref):
        n = KEEP if renumber is None else renumber(value.num)
        if n is KEEP:
            return f"{value.num} {value.gen} R".encode()
        return b"null" if n is None else f"{n} 0 R".encode()
    if isinstance(value, Name):
        return b"/" + value.b
    return value.b


# ------------------------------------------------------------------ the file

class _Pdf:
    def __init__(self, data: bytes):
        self.data = data
        self.offsets: dict = {}     # byte offset, (object stream, place in it), or None: freed by the newest table
        self.cache: dict[int, tuple] = {}
        self.packs: dict[int, tuple] = {}
        marks = re.findall(rb"startxref\s+(\d+)", data[-1024:])
        if not marks:
            raise PageError("not a PDF (no startxref)")
        self.trailer: dict = {}
        seen = set()
        pos: int | None = int(marks[-1])          # an incremental save adds a later one
        while pos is not None and pos not in seen:
            seen.add(pos)
            pos = self._xref(pos)

    def _xref(self, pos: int) -> int | None:
        data = self.data
        p = _skip(data, pos)
        if not data.startswith(b"xref", p):
            return self._xref_stream(p)
        p += 4
        freed = []                  # a file for old and new readers calls an object free here and names it in XRefStm
        while True:
            p = _skip(data, p)
            if data.startswith(b"trailer", p):
                trailer, _ = parse(data, p + 7)
                hybrid = trailer.get(b"XRefStm")               # a classic table with a compressed one beside it
                if isinstance(hybrid, Raw):
                    self._xref_stream(int(hybrid.b))
                for n in freed:
                    self.offsets.setdefault(n, None)
                return self._trailer(trailer)
            first, p = _word(data, p)
            p = _skip(data, p)
            count, p = _word(data, p)
            try:
                first_n, count_n = int(first), int(count)
            except ValueError:
                raise PageError("the PDF's cross-reference table cannot be read") from None
            for i in range(count_n):
                p = _skip(data, p)
                off, p = _word(data, p)
                p = _skip(data, p)
                _gen, p = _word(data, p)
                p = _skip(data, p)
                kind, p = _word(data, p)
                # the newest table read first wins, a free entry included
                if kind == b"n":
                    self.offsets.setdefault(first_n + i, int(off))
                elif first_n + i not in self.offsets:
                    freed.append(first_n + i)

    def _trailer(self, trailer: dict) -> int | None:
        for k, v in trailer.items():
            self.trailer.setdefault(k, v)
        prev = trailer.get(b"Prev")
        return int(prev.b) if isinstance(prev, Raw) else None

    def _xref_stream(self, pos: int) -> int | None:
        """A cross-reference table kept as a stream (PDF 1.5): rows of (kind, where, which)."""
        m = _OBJ.match(self.data, pos)
        if not m:
            raise PageError("the PDF's cross-reference table cannot be read")
        d, raw = self._read(int(m.group(1)), pos)
        if not isinstance(d, dict) or raw is None:
            raise PageError("the PDF's cross-reference table cannot be read")
        rows = _decode(d, raw, self, "the cross-reference table")
        w = [int(v.b) for v in d[b"W"]]
        index = [int(v.b) for v in d[b"Index"]] if b"Index" in d else [0, int(d[b"Size"].b)]
        at, step = 0, sum(w)
        for first, count in zip(index[::2], index[1::2]):
            for n in range(first, first + count):
                a, b, c = rows[at:at + w[0]], rows[at + w[0]:at + w[0] + w[1]], rows[at + w[0] + w[1]:at + step]
                at += step
                kind, where = int.from_bytes(a, "big") if w[0] else 1, int.from_bytes(b, "big")
                self.offsets.setdefault(n, where if kind == 1 else (where, int.from_bytes(c, "big")) if kind == 2
                                        else None)
        return self._trailer(d)

    def _packed(self, holder: int, num: int) -> tuple:
        """Object num kept inside the object stream `holder`."""
        if holder not in self.packs:
            d, raw = self.get(holder)
            if not isinstance(d, dict) or raw is None:
                raise PageError(f"object {num} is in a stream that is not there")
            data = _decode(d, raw, self, f"object stream {holder}")
            first = int(self.resolve(d[b"First"]).b)
            head = [int(v) for v in data[:first].split()]
            self.packs[holder] = (data, {n: first + off for n, off in zip(head[::2], head[1::2])})
        data, where = self.packs[holder]
        if num not in where:
            return (Raw(b"null"), None)
        return (parse(data, where[num])[0], None)

    def get(self, num: int) -> tuple:
        """(value, stream bytes or None) for object num."""
        if num in self.cache:
            return self.cache[num]
        off = self.offsets.get(num)
        if off is None:
            return (Raw(b"null"), None)
        self.cache[num] = self._packed(off[0], num) if isinstance(off, tuple) else self._read(num, off)
        return self.cache[num]

    def _read(self, num: int, off: int) -> tuple:
        m = _OBJ.match(self.data, off)
        if not m or int(m.group(1)) != num:
            raise PageError(f"object {num} is not where the PDF's table says")
        value, pos = parse(self.data, m.end())
        stream = None
        pos = _skip(self.data, pos)
        if self.data.startswith(b"stream", pos) and isinstance(value, dict):
            pos += 6
            if self.data.startswith(b"\r\n", pos):
                pos += 2
            elif self.data[pos:pos + 1] in (b"\n", b"\r"):
                pos += 1
            length = self.resolve(value.get(b"Length"))
            if not (isinstance(length, Raw) and _INT.match(length.b)):
                raise PageError(f"object {num}'s stream has no length")
            stream = self.data[pos:pos + int(length.b)]
        return value, stream

    def resolve(self, value):
        seen = 0
        while isinstance(value, Ref) and seen < 32:
            value = self.get(value.num)[0]
            seen += 1
        return value


def _name(value) -> bytes | None:
    return value.b if isinstance(value, Name) else None


def _numbers(value, pdf: _Pdf) -> list[float] | None:
    value = pdf.resolve(value)
    if not isinstance(value, list):
        return None
    try:
        return [float(pdf.resolve(v).b) for v in value]
    except (AttributeError, ValueError):
        return None


def _filters(d: dict, pdf: _Pdf) -> list:
    filters = pdf.resolve(d.get(b"Filter"))
    if filters is None or (isinstance(filters, Raw) and filters.b == b"null"):
        return []
    return [_name(pdf.resolve(f)) for f in filters] if isinstance(filters, list) else [_name(filters)]


def _decode(d: dict, data: bytes, pdf: _Pdf, where: str) -> bytes:
    names = _filters(d, pdf)
    parms = pdf.resolve(d.get(b"DecodeParms"))
    parms = parms if isinstance(parms, list) else [parms] * len(names)
    for f, parm in zip(names, parms):
        if f in (b"FlateDecode", b"Fl"):
            try:
                data = zlib.decompress(data)
            except zlib.error:
                data = zlib.decompressobj().decompress(data)       # some writers leave off the checksum
        else:
            raise PageError(f"{where} is packed with {f.decode('latin-1') if f else 'an unknown filter'}, "
                            "which the kit does not read")
        parm = pdf.resolve(parm)
        if isinstance(parm, dict):
            get = lambda key, default: int(pdf.resolve(parm[key]).b) if key in parm else default
            if get(b"Predictor", 1) > 1:
                if get(b"Predictor", 1) < 10 or get(b"BitsPerComponent", 8) != 8:
                    raise PageError(f"{where} uses decode parameters the kit does not read")
                data = _unpredict(data, get(b"Columns", 1) * get(b"Colors", 1), get(b"Colors", 1))
    return data


def _unpredict(data: bytes, width: int, bpp: int) -> bytes:
    """Undo the PNG row filters a Flate stream may use."""
    out, prev = bytearray(), bytearray(width)
    for at in range(0, len(data), width + 1):
        kind, row = data[at], bytearray(data[at + 1:at + 1 + width])
        for i, v in enumerate(row):
            a, b, c = row[i - bpp] if i >= bpp else 0, prev[i], prev[i - bpp] if i >= bpp else 0
            if kind == 1:
                v += a
            elif kind == 2:
                v += b
            elif kind == 3:
                v += (a + b) // 2
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                v += a if pa <= pb and pa <= pc else b if pb <= pc else c
            row[i] = v & 255
        out += row
        prev = row
    return bytes(out)


_STOP = (b"Page", b"Pages", b"Catalog")


class VectorPage:
    """A PDF page ready to place like a raster.Raster (display.Page.image).

    box              the visible box (x0, y0, x1, y1) in the page's own points
    content          the page's drawing operators, Flate-packed
    resources        the page's resource dictionary (parsed)
    objects          {object number: (value, stream bytes or None)} every object the resources reach
    sha256           of the file bytes (and the page number, when one was asked for)
    """

    orientation = 1

    def __init__(self, box: tuple, content: bytes, resources: dict, objects: dict, sha256: str, turn: int = 0):
        self.box, self.content, self.resources, self.objects, self.sha256 = box, content, resources, objects, sha256
        self.picture_sha256 = sha256
        self.turn = turn            # degrees clockwise a viewer turns the page (/Rotate)

    @property
    def width(self) -> float:
        """The visible width in points, turned upright: the printed sheet's."""
        return self.box[3] - self.box[1] if self.turn in (90, 270) else self.box[2] - self.box[0]

    @property
    def height(self) -> float:
        return self.box[2] - self.box[0] if self.turn in (90, 270) else self.box[3] - self.box[1]

    @property
    def upright(self) -> tuple:
        """The matrix from the page's own points to the upright sheet's, origin at its bottom left."""
        x0, y0, x1, y1 = self.box
        return {0: (1, 0, 0, 1, -x0, -y0), 90: (0, -1, 1, 0, -y0, x1),
                180: (-1, 0, 0, -1, x1, y1), 270: (0, 1, -1, 0, y1, -x0)}[self.turn]

    @property
    def display_size(self) -> tuple:
        return (self.width, self.height)


def load(path_or_bytes, page: int | None = None) -> VectorPage:
    """Read one page of a PDF: its only page, or page number `page` (1 is the first). Raises PageError when it
    is not a page the kit can place."""
    try:
        return _load(path_or_bytes, page)
    except PageError:
        raise
    except (ValueError, IndexError, KeyError, TypeError, AttributeError, zlib.error) as err:
        raise PageError(f"the PDF is damaged or cut short ({type(err).__name__}); download it again "
                        "with crossbeam_get_sheet_image download: true") from err


def _pages(pdf: _Pdf) -> list[dict]:
    """Every page of the file, in order, with what it inherits from the page tree."""
    root = pdf.resolve(pdf.trailer.get(b"Root"))
    if not isinstance(root, dict):
        raise PageError("the PDF has no catalog")
    out: list[dict] = []
    todo = [(root.get(b"Pages"), {})]
    seen = set()
    while todo:
        ref, inherited = todo.pop()
        node = pdf.resolve(ref)
        if not isinstance(node, dict) or (isinstance(ref, Ref) and ref.num in seen):
            continue
        if isinstance(ref, Ref):
            seen.add(ref.num)
        inherited = {**inherited, **{k: node[k] for k in (b"Resources", b"MediaBox", b"CropBox", b"Rotate")
                                     if k in node}}
        kids = pdf.resolve(node.get(b"Kids"))
        if _name(pdf.resolve(node.get(b"Type"))) == b"Page" or b"Contents" in node or not isinstance(kids, list):
            out.append({**node, **inherited, "ref": ref})
        else:
            todo.extend((k, inherited) for k in reversed(kids))
    return out


def count_pages(path: str) -> int:
    with open(path, "rb") as fh:
        data = fh.read()
    if not data.startswith(b"%PDF-"):
        raise PageError("not a PDF file")
    pdf = _Pdf(data)
    if pdf.trailer.get(b"Encrypt") is not None:
        raise PageError("the PDF is encrypted")
    return len(_pages(pdf))


def _load(path_or_bytes, page_no: int | None) -> VectorPage:
    data = path_or_bytes
    if isinstance(path_or_bytes, str):
        with open(path_or_bytes, "rb") as fh:
            data = fh.read()
    if not data.startswith(b"%PDF-"):
        raise PageError("not a PDF file")
    pdf = _Pdf(data)
    if pdf.trailer.get(b"Encrypt") is not None:
        raise PageError("the PDF is encrypted")
    pages = _pages(pdf)
    if not pages:
        raise PageError("the PDF has no page")
    told = pdf.resolve((pdf.resolve(pdf.resolve(pdf.trailer.get(b"Root")).get(b"Pages")) or {}).get(b"Count"))
    count = max(len(pages), int(told.b) if isinstance(told, Raw) and _INT.match(told.b) else 0)
    if page_no is None and count > 1:
        raise PageError(f"the PDF has {count} pages; say which one is this sheet (page)")
    if page_no is not None and not 1 <= page_no <= len(pages):
        raise PageError(f"the PDF has {len(pages)} pages, not a page {page_no}")
    page = inherited = pages[(page_no or 1) - 1]

    rotate = pdf.resolve(inherited.get(b"Rotate"))
    turn = int(float(rotate.b)) % 360 if isinstance(rotate, Raw) and rotate.b != b"null" else 0
    if turn % 90:
        raise PageError(f"the page is turned {turn} degrees; only quarter turns can be placed")
    media = _numbers(inherited.get(b"MediaBox"), pdf)
    if not media or len(media) != 4:
        raise PageError("the page has no MediaBox")
    crop = _numbers(inherited.get(b"CropBox"), pdf) or media
    x0, y0 = max(min(media[0], media[2]), min(crop[0], crop[2])), max(min(media[1], media[3]), min(crop[1], crop[3]))
    x1, y1 = min(max(media[0], media[2]), max(crop[0], crop[2])), min(max(media[1], media[3]), max(crop[1], crop[3]))
    if not (x1 > x0 and y1 > y0):
        raise PageError("the page's visible box has no area")

    # Its drawing: one stream or several, run one after the other.
    contents = pdf.resolve(page.get(b"Contents"))
    parts = contents if isinstance(contents, list) else [page.get(b"Contents")] if contents is not None else []
    streams = []
    for part in parts:
        value, stream = pdf.get(part.num) if isinstance(part, Ref) else (None, None)
        if stream is None or not isinstance(value, dict):
            raise PageError("the page's drawing is not a stream")
        streams.append((value, stream))
    if len(streams) == 1 and _filters(streams[0][0], pdf) == [b"FlateDecode"] and streams[0][0].get(b"DecodeParms") is None:
        content = streams[0][1]                   # already packed: copied as it is
    else:
        content = zlib.compress(b"\n".join(_decode(v, st, pdf, "the page's drawing") for v, st in streams), 6)

    resources = pdf.resolve(inherited.get(b"Resources"))
    if resources is not None and not isinstance(resources, dict):
        raise PageError("the page's resources are not a dictionary")
    resources = resources or {}

    # Every object the resources reach, never the page tree itself.
    objects: dict = {}
    todo = [resources]
    while todo:
        value = todo.pop()
        if isinstance(value, Ref):
            if value.num in objects:
                continue
            body, stream = pdf.get(value.num)
            if isinstance(body, dict) and _name(pdf.resolve(body.get(b"Type"))) in _STOP:
                continue
            objects[value.num] = (body, stream)
            todo.append(body)
        elif isinstance(value, dict):
            todo.extend(value.values())
        elif isinstance(value, list):
            todo.extend(value)
    sha = hashlib.sha256(data).hexdigest()
    if page_no is not None:                       # two pages of one file are two originals
        sha = hashlib.sha256(f"{sha} page {page_no}".encode()).hexdigest()
    return VectorPage((x0, y0, x1, y1), content, resources, objects, sha, turn)


def write_form(writer, vp: VectorPage) -> int:
    """Copy the page into writer (pdf._Writer) as a Form XObject drawn in the unit square. Returns its number."""
    numbers = {n: writer.reserve() for n in vp.objects}
    renumber = numbers.get
    for n, (value, stream) in vp.objects.items():
        if stream is None:
            writer.set(numbers[n], serialize(value, renumber))
        else:
            d = dict(value)
            d[b"Length"] = Raw(str(len(stream)).encode())  # the length lives in the copy, not in another object
            writer.set(numbers[n], serialize(d, renumber) + b"\nstream\n" + stream + b"\nendstream")
    x0, y0, x1, y1 = vp.box
    w, h = vp.width, vp.height
    a, b, c, d, e, f = vp.upright
    matrix = " ".join(num(v, 10) for v in (a / w, b / h, c / w, d / h, e / w, f / h))
    head = (f"<< /Type /XObject /Subtype /Form /BBox [{num(x0, 4)} {num(y0, 4)} {num(x1, 4)} {num(y1, 4)}] "
            f"/Matrix [{matrix}] /Resources ").encode()
    head += serialize(vp.resources, renumber)
    head += f" /Length {len(vp.content)} /Filter /FlateDecode >>".encode()
    return writer.add(head + b"\nstream\n" + vp.content + b"\nendstream")


class _Tail:
    """New objects for the end of a PDF that stays as it is. The part of pdf._Writer that write_form uses."""

    def __init__(self, first: int):
        self.first, self.bodies = first, []

    def reserve(self) -> int:
        self.bodies.append(None)
        return self.first + len(self.bodies) - 1

    def set(self, n: int, body: bytes) -> None:
        self.bodies[n - self.first] = body

    def add(self, body: bytes) -> int:
        n = self.reserve()
        self.set(n, body)
        return n


def replace_pages(data: bytes, pages: dict) -> bytes:
    """The same PDF with some pages changed: {page number: (the page as VectorPage, what is drawn over it or None)}.

    The first is `load(data, number)` with its drawing edited. The second is a page of the upright sheet's size. The
    file is saved the way Acrobat saves an edit: every byte of it stays, the changed drawings are added at its end and
    the changed pages point at them. So the other pages, and the stamps, links, bookmarks and layers of every page,
    are the person's own, bit for bit."""
    pdf = _Pdf(data)
    if pdf.trailer.get(b"Encrypt") is not None:
        raise PageError("the PDF is encrypted")
    all_pages = _pages(pdf)
    size = pdf.resolve(pdf.trailer.get(b"Size"))
    tail = _Tail(max([int(size.b) if isinstance(size, Raw) else 0, *(n + 1 for n in pdf.offsets)]))
    changed = {}
    for number, (vp, over) in sorted(pages.items()):
        ref = all_pages[number - 1]["ref"]
        if not isinstance(ref, Ref):
            raise PageError(f"page {number} is not an object of its own")
        numbers = _edited(vp, load(data, number), tail)
        resources = dict(vp.resources)
        body = b"q\n" + zlib.decompress(vp.content) + b"\nQ\n"
        if over is not None:
            form = write_form(tail, over)         # drawn in the unit square, upright
            # unit square -> the upright sheet -> the page's own points: the way back from `upright`
            a, b, c, d, e, f = vp.upright
            back = (d, -b, -c, a, c * f - d * e, b * e - a * f)      # a quarter turn: its determinant is 1
            w, h = vp.width, vp.height
            cm = (w * back[0], w * back[1], h * back[2], h * back[3], back[4], back[5])
            body += b"q " + " ".join(num(v, 6) for v in cm).encode() + b" cm /PermitkitRevision Do Q\n"
            named = resources.get(b"XObject")
            while isinstance(named, Ref):
                named = vp.objects[named.num][0]
            resources[b"XObject"] = {**(named or {}), b"PermitkitRevision": _New(form)}
        packed = zlib.compress(body, 6)
        content = tail.add(f"<< /Length {len(packed)} /Filter /FlateDecode >>\nstream\n".encode() + packed + b"\nendstream")
        node = {k: v for k, v in pdf.resolve(ref).items() if k not in (b"Contents", b"Resources", b"Thumb")}
        changed[ref.num] = (ref.gen, serialize(node, None)[:-2] + f"/Contents {content} 0 R /Resources ".encode()
                            + serialize(resources, lambda n: numbers.get(n, KEEP)) + b" >>")
    out = bytearray(data)
    if not data.endswith(b"\n"):
        out += b"\n"
    offsets = {}
    new = {**changed, **{tail.first + i: (0, body) for i, body in enumerate(tail.bodies)}}
    for n in sorted(new):
        offsets[n] = len(out)
        out += f"{n} {new[n][0]} obj\n".encode() + new[n][1] + b"\nendobj\n"
    start = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    trailer = {k: pdf.trailer[k] for k in (b"Root", b"Info", b"ID") if k in pdf.trailer}
    trailer[b"Prev"] = Raw(str(start).encode())
    here = len(out)
    count = tail.first + len(tail.bodies)
    if data[start:start + 4] == b"xref":
        trailer[b"Size"] = Raw(str(count).encode())
        out += b"xref\n"
        for run in _runs(sorted(offsets)):
            out += f"{run[0]} {len(run)}\n".encode()
            out += b"".join(f"{offsets[n]:010d} {new[n][0]:05d} n \n".encode() for n in run)
        out += b"trailer\n" + serialize(trailer, None) + b"\n"
    else:                                         # a file whose table is a stream gets its new table as one too
        offsets[count] = here
        rows = b"".join(b"\x01" + offsets[n].to_bytes(5, "big") + (new[n][0] if n in new else 0).to_bytes(2, "big")
                        for n in sorted(offsets))
        index = " ".join(f"{run[0]} {len(run)}" for run in _runs(sorted(offsets)))
        trailer.update({b"Type": Name(b"XRef"), b"Size": Raw(str(count + 1).encode()), b"W": parse(b"[1 5 2]", 0)[0],
                        b"Index": parse(f"[{index}]".encode(), 0)[0], b"Length": Raw(str(len(rows)).encode())})
        out += f"{count} 0 obj\n".encode() + serialize(trailer, None) + b"\nstream\n" + rows + b"\nendstream\nendobj\n"
    out += f"startxref\n{here}\n%%EOF\n".encode()
    return bytes(out)


def _edited(vp: VectorPage, was: VectorPage, tail: _Tail) -> dict:
    """Write the page's objects that changed, and those that point at them. Returns their new numbers."""
    same = lambda a, b: a is not None and a[1] == b[1] and serialize(a[0], None) == serialize(b[0], None)
    fresh = {n for n, body in vp.objects.items() if not same(was.objects.get(n), body)}
    points = {n: _refs(body) for n, (body, _) in vp.objects.items()}
    while more := {n for n, to in points.items() if n not in fresh and to & fresh}:
        fresh |= more
    numbers = {n: tail.reserve() for n in sorted(fresh)}
    for n, k in numbers.items():
        value, stream = vp.objects[n]
        if stream is not None:
            value = {**value, b"Length": Raw(str(len(stream)).encode())}
        body = serialize(value, lambda m: numbers.get(m, KEEP))
        tail.set(k, body if stream is None else body + b"\nstream\n" + stream + b"\nendstream")
    return numbers


def _refs(value) -> set:
    """The numbers of the objects a value points at."""
    out, todo = set(), [value]
    while todo:
        v = todo.pop()
        if isinstance(v, Ref):
            out.add(v.num)
        elif isinstance(v, (dict, list)):
            todo.extend(v.values() if isinstance(v, dict) else v)
    return out


def _runs(numbers: list) -> list:
    """Numbers in runs that follow one another."""
    out: list = []
    for n in numbers:
        if out and out[-1][-1] == n - 1:
            out[-1].append(n)
        else:
            out.append([n])
    return out
