"""One page of someone else's PDF, placed like an image: the vector original under a revision.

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

Standard library only. It reads a PDF with a classic cross-reference table (what the
CrossBeam download is). A file whose objects sit in compressed object streams is refused
with a message, never half read. It is not a general PDF parser.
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


def serialize(value, renumber) -> bytes:
    """Write a parsed value back, each reference renumbered by renumber(num) (None -> null)."""
    if isinstance(value, dict):
        return b"<<" + b"".join(b"/" + k + b" " + serialize(v, renumber) + b" " for k, v in value.items()) + b">>"
    if isinstance(value, list):
        return b"[" + b" ".join(serialize(v, renumber) for v in value) + b"]"
    if isinstance(value, Ref):
        n = renumber(value.num)
        return b"null" if n is None else f"{n} 0 R".encode()
    if isinstance(value, Name):
        return b"/" + value.b
    return value.b


# ------------------------------------------------------------------ the file

class _Pdf:
    def __init__(self, data: bytes):
        self.data = data
        self.offsets: dict[int, int | None] = {}   # None: freed by the newest table that names it
        self.cache: dict[int, tuple] = {}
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
            raise PageError("this PDF keeps its objects in compressed object streams, which the kit does not read; "
                            "download the page again with crossbeam_get_sheet_image download: true")
        p += 4
        while True:
            p = _skip(data, p)
            if data.startswith(b"trailer", p):
                trailer, _ = parse(data, p + 7)
                for k, v in trailer.items():
                    self.trailer.setdefault(k, v)
                prev = trailer.get(b"Prev")
                return int(prev.b) if isinstance(prev, Raw) else None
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
                self.offsets.setdefault(first_n + i, int(off) if kind == b"n" else None)

    def get(self, num: int) -> tuple:
        """(value, stream bytes or None) for object num."""
        if num in self.cache:
            return self.cache[num]
        off = self.offsets.get(num)
        if off is None:
            return (Raw(b"null"), None)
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
        self.cache[num] = (value, stream)
        return self.cache[num]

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
    if d.get(b"DecodeParms") is not None and names:
        raise PageError(f"{where} uses decode parameters the kit does not read")
    for f in names:
        if f in (b"FlateDecode", b"Fl"):
            try:
                data = zlib.decompress(data)
            except zlib.error:
                data = zlib.decompressobj().decompress(data)       # some writers leave off the checksum
        else:
            raise PageError(f"{where} is packed with {f.decode('latin-1') if f else 'an unknown filter'}, "
                            "which the kit does not read")
    return data


_STOP = (b"Page", b"Pages", b"Catalog")


class VectorPage:
    """A PDF page ready to place like a raster.Raster (display.Page.image).

    box              the visible box (x0, y0, x1, y1) in the page's own points
    content          the page's drawing operators, Flate-packed
    resources        the page's resource dictionary (parsed)
    objects          {object number: (value, stream bytes or None)} every object the resources reach
    sha256           of the file bytes
    """

    orientation = 1

    def __init__(self, box: tuple, content: bytes, resources: dict, objects: dict, sha256: str):
        self.box, self.content, self.resources, self.objects, self.sha256 = box, content, resources, objects, sha256

    @property
    def width(self) -> float:
        """The visible width in points: the printed sheet's."""
        return self.box[2] - self.box[0]

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1]

    @property
    def display_size(self) -> tuple:
        return (self.width, self.height)


def load(path_or_bytes) -> VectorPage:
    """Read the one page of a PDF. Raises PageError when it is not a one-page PDF the kit can place."""
    try:
        return _load(path_or_bytes)
    except PageError:
        raise
    except (ValueError, IndexError, KeyError, TypeError, AttributeError, zlib.error) as err:
        raise PageError(f"the PDF is damaged or cut short ({type(err).__name__}); download it again "
                        "with crossbeam_get_sheet_image download: true") from err


def _load(path_or_bytes) -> VectorPage:
    data = path_or_bytes
    if isinstance(path_or_bytes, str):
        with open(path_or_bytes, "rb") as fh:
            data = fh.read()
    if not data.startswith(b"%PDF-"):
        raise PageError("not a PDF file")
    pdf = _Pdf(data)
    if pdf.trailer.get(b"Encrypt") is not None:
        raise PageError("the PDF is encrypted")
    root = pdf.resolve(pdf.trailer.get(b"Root"))
    if not isinstance(root, dict):
        raise PageError("the PDF has no catalog")

    # The page and what it inherits from the page tree.
    inherited: dict = {}
    node = pdf.resolve(root.get(b"Pages"))
    page = None
    for _ in range(64):
        if not isinstance(node, dict):
            break
        for key in (b"Resources", b"MediaBox", b"CropBox", b"Rotate"):
            if key in node:
                inherited[key] = node[key]
        if _name(pdf.resolve(node.get(b"Type"))) == b"Page" or b"Contents" in node:
            page = node
            break
        kids = pdf.resolve(node.get(b"Kids"))
        count = pdf.resolve(node.get(b"Count"))
        if isinstance(count, Raw) and count.b != b"1":
            raise PageError(f"the PDF has {count.b.decode('latin-1')} pages; give revise one page per sheet "
                            "(the crossbeam_get_sheet_image download is one page)")
        node = pdf.resolve(kids[0]) if isinstance(kids, list) and kids else None
    if page is None:
        raise PageError("the PDF has no page")

    rotate = pdf.resolve(inherited.get(b"Rotate"))
    if isinstance(rotate, Raw) and rotate.b not in (b"0", b"null") and int(float(rotate.b)) % 360:
        raise PageError("the page is turned with /Rotate; download it again from crossbeam_get_sheet_image, which "
                        "turns it upright")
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
    return VectorPage((x0, y0, x1, y1), content, resources, objects, hashlib.sha256(data).hexdigest())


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
    head = (f"<< /Type /XObject /Subtype /Form /BBox [{num(x0, 4)} {num(y0, 4)} {num(x1, 4)} {num(y1, 4)}] "
            f"/Matrix [{num(1 / w, 10)} 0 0 {num(1 / h, 10)} {num(-x0 / w, 10)} {num(-y0 / h, 10)}] /Resources ").encode()
    head += serialize(vp.resources, renumber)
    head += f" /Length {len(vp.content)} /Filter /FlateDecode >>".encode()
    return writer.add(head + b"\nstream\n" + vp.content + b"\nendstream")
