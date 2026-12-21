"""Strip private metadata (GPS, camera, dates, author, XMP/IPTC…) from images, losslessly.

The pixels are never re-encoded: JPEG segments, PNG chunks, WebP chunks and GIF extension
blocks that carry metadata are dropped and everything else is copied byte for byte, so the
clean image looks exactly like the original. Colour profiles are kept (they are not
personal) and a JPEG's EXIF rotation survives as a tiny EXIF block holding only that tag,
so the photo is not shown sideways.

Supported: JPEG, PNG, WebP, GIF; BMP has no metadata and is copied as is.
"""

from __future__ import annotations

import re
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, Field

from core.permissions import PermissionLevel, PermissionManager
from tools.registry import BaseTool, ToolResult

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".jfif", ".png", ".webp", ".gif", ".bmp"}
OFFICE_SUFFIXES = {".docx", ".xlsx", ".pptx"}
# iPhone photos. Their metadata cannot be dropped without re-encoding, so the clean copy is
# re-encoded at high quality (needs the optional pillow-heif package).
HEIC_SUFFIXES = {".heic", ".heif"}
DOCUMENT_SUFFIXES = {".pdf", *OFFICE_SUFFIXES}
SUPPORTED_SUFFIXES = IMAGE_SUFFIXES | DOCUMENT_SUFFIXES | HEIC_SUFFIXES

# What was found, in the order it is reported (most sensitive first).
CATEGORIES = (
    "gps",
    "camera",
    "serial",
    "author",
    "date",
    "software",
    "description",
    "thumbnail",
    "xmp",
    "iptc",
    "comment",
    "company",
    "revisions",
    "other",
)


class UnsupportedImage(ValueError):
    """The file is not an image format this cleaner understands."""


@dataclass
class CleanedImage:
    source: Path
    output: Path
    found: list[str] = field(default_factory=list)  # CATEGORIES present in the original
    bytes_removed: int = 0


# ----- EXIF (TIFF structure) ---------------------------------------------------------

_IFD0_TAGS = {
    0x010F: "camera",  # Make
    0x0110: "camera",  # Model
    0x0131: "software",
    0x0132: "date",
    0x013B: "author",  # Artist
    0x8298: "author",  # Copyright
    0x010E: "description",
    0x9C9B: "description",  # XPTitle
    0x9C9C: "comment",  # XPComment
    0x9C9D: "author",  # XPAuthor
    0x9C9E: "description",  # XPKeywords
    0x9C9F: "description",  # XPSubject
    0x02BC: "xmp",  # XMP packet inside TIFF
    0x83BB: "iptc",
}
_EXIF_IFD_TAGS = {
    0x9003: "date",  # DateTimeOriginal
    0x9004: "date",  # DateTimeDigitized
    0x927C: "camera",  # MakerNote
    0x9286: "comment",  # UserComment
    0xA430: "author",  # CameraOwnerName
    0xA431: "serial",  # BodySerialNumber
    0xA433: "camera",  # LensMake
    0xA434: "camera",  # LensModel
    0xA435: "serial",  # LensSerialNumber
    0xA420: "serial",  # ImageUniqueID
}
_ORIENTATION = 0x0112


def _read_ifd(tiff: bytes, offset: int, endian: str) -> tuple[dict[int, tuple[int, int, int]], int]:
    """Entries ``{tag: (type, count, value_or_offset)}`` and the next IFD's offset."""
    (count,) = struct.unpack_from(endian + "H", tiff, offset)
    entries: dict[int, tuple[int, int, int]] = {}
    for i in range(count):
        tag, typ, n, value = struct.unpack_from(endian + "HHII", tiff, offset + 2 + 12 * i)
        if typ == 3 and n == 1:  # SHORT stored in the first two bytes of the value field
            (value,) = struct.unpack_from(endian + "H", tiff, offset + 2 + 12 * i + 8)
        entries[tag] = (typ, n, value)
    (next_ifd,) = struct.unpack_from(endian + "I", tiff, offset + 2 + 12 * count)
    return entries, next_ifd


def parse_exif(tiff: bytes) -> tuple[set[str], int]:
    """Categories in a TIFF-structured EXIF block, and its orientation (1 when absent)."""
    found: set[str] = set()
    orientation = 1
    try:
        if tiff[:2] == b"II":
            endian = "<"
        elif tiff[:2] == b"MM":
            endian = ">"
        else:
            return {"other"}, 1
        (ifd0,) = struct.unpack_from(endian + "I", tiff, 4)
        entries, next_ifd = _read_ifd(tiff, ifd0, endian)
        found.update(cat for tag, cat in _IFD0_TAGS.items() if tag in entries)
        if _ORIENTATION in entries:
            orientation = entries[_ORIENTATION][2] if 1 <= entries[_ORIENTATION][2] <= 8 else 1
        if next_ifd:
            found.add("thumbnail")
        if 0x8769 in entries:
            exif_entries, _ = _read_ifd(tiff, entries[0x8769][2], endian)
            found.update(cat for tag, cat in _EXIF_IFD_TAGS.items() if tag in exif_entries)
        if 0x8825 in entries:
            gps_entries, _ = _read_ifd(tiff, entries[0x8825][2], endian)
            if gps_entries:
                found.add("gps")
    except (struct.error, IndexError):
        found.add("other")
    if not found and len(tiff) > 8:
        # An EXIF block with only harmless tags (size, resolution…) is still removed.
        found.add("other")
    return found, orientation


def orientation_only_exif(orientation: int) -> bytes:
    """A minimal EXIF payload (``Exif\\0\\0`` + TIFF) holding just the rotation tag."""
    return (
        b"Exif\x00\x00MM\x00\x2a"
        + struct.pack(">I", 8)
        + struct.pack(">H", 1)
        + struct.pack(">HHIHH", _ORIENTATION, 3, 1, orientation, 0)
        + struct.pack(">I", 0)
    )


def _is_orientation_only(tiff: bytes) -> bool:
    try:
        endian = "<" if tiff[:2] == b"II" else ">"
        (ifd0,) = struct.unpack_from(endian + "I", tiff, 4)
        entries, next_ifd = _read_ifd(tiff, ifd0, endian)
    except (struct.error, IndexError):
        return False
    return set(entries) == {_ORIENTATION} and not next_ifd


# ----- JPEG ----------------------------------------------------------------------------

_STANDALONE = {0x01, 0xD8, *range(0xD0, 0xD8)}


def _clean_jpeg(data: bytes) -> tuple[bytes, set[str]]:
    if data[:2] != b"\xff\xd8":
        raise UnsupportedImage("not a JPEG")
    out = bytearray(b"\xff\xd8")
    found: set[str] = set()
    orientation = 1
    insert_at = len(out)  # the orientation-only EXIF goes right after SOI
    i = 2
    n = len(data)
    while i < n:
        if data[i] != 0xFF:
            raise UnsupportedImage("damaged JPEG")
        while i < n and data[i] == 0xFF:  # fill bytes
            i += 1
        if i >= n:
            break
        marker = data[i]
        i += 1
        if marker == 0xD9:  # EOI: anything after it (MPF previews, phone trailers) is dropped
            out += b"\xff\xd9"
            break
        if marker in _STANDALONE:
            out += bytes((0xFF, marker))
            continue
        (length,) = struct.unpack_from(">H", data, i)
        segment = data[i + 2 : i + length]
        whole = bytes((0xFF, marker)) + data[i : i + length]
        i += length
        keep = True
        if marker == 0xE0:  # APP0: keep JFIF, drop JFXX (embedded thumbnail)
            keep = segment.startswith(b"JFIF\x00")
            if not keep:
                found.add("thumbnail")
        elif marker == 0xE1:  # APP1: EXIF or XMP
            keep = False
            if segment.startswith(b"Exif\x00\x00"):
                tiff = segment[6:]
                if _is_orientation_only(tiff):
                    _, orientation = parse_exif(tiff)
                else:
                    cats, orientation = parse_exif(tiff)
                    found.update(cats)
            elif b"adobe" in segment[:64].lower() or b"xmp" in segment[:64].lower():
                found.add("xmp")
            else:
                found.add("other")
        elif marker == 0xE2:  # APP2: keep the ICC colour profile, drop MPF/FlashPix
            keep = segment.startswith(b"ICC_PROFILE\x00")
            if not keep:
                found.add("thumbnail" if segment.startswith(b"MPF\x00") else "other")
        elif marker == 0xED:  # APP13: Photoshop / IPTC
            keep = False
            found.add("iptc")
        elif marker == 0xEE:  # APP14 Adobe: colour transform, needed for CMYK files
            keep = True
        elif 0xE3 <= marker <= 0xEF:
            keep = False
            found.add("other")
        elif marker == 0xFE:  # COM
            keep = False
            found.add("comment")
        if keep:
            out += whole
        if marker == 0xDA:  # SOS: copy the entropy-coded scan up to the next real marker
            start = i
            while i < n - 1:
                if (
                    data[i] == 0xFF
                    and data[i + 1] != 0x00
                    and not (0xD0 <= data[i + 1] <= 0xD7)
                    and data[i + 1] != 0xFF
                ):
                    break
                i += 1
            else:
                i = n
            out += data[start:i]
    if orientation != 1:
        payload = orientation_only_exif(orientation)
        segment = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
        out[insert_at:insert_at] = segment
    return bytes(out), found


# ----- PNG -----------------------------------------------------------------------------

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Chunks needed to show the image correctly (incl. APNG animation and colour info).
_PNG_KEEP = {
    b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP",
    b"sBIT", b"pHYs", b"bKGD", b"hIST", b"acTL", b"fcTL", b"fdAT", b"cICP", b"mDCv", b"cLLi",
}  # fmt: skip


def _clean_png(data: bytes) -> tuple[bytes, set[str]]:
    if not data.startswith(_PNG_SIGNATURE):
        raise UnsupportedImage("not a PNG")
    out = bytearray(_PNG_SIGNATURE)
    found: set[str] = set()
    i = len(_PNG_SIGNATURE)
    while i + 8 <= len(data):
        (length,) = struct.unpack_from(">I", data, i)
        kind = data[i + 4 : i + 8]
        body = data[i + 8 : i + 8 + length]
        chunk = data[i : i + 12 + length]
        i += 12 + length
        if kind in _PNG_KEEP:
            out += chunk
        elif kind == b"eXIf":
            cats, _ = parse_exif(body)
            found.update(cats)
        elif kind in (b"tEXt", b"zTXt", b"iTXt"):
            keyword = body.split(b"\x00", 1)[0].lower()
            if b"xmp" in keyword:
                found.add("xmp")
            elif keyword in (b"author", b"copyright"):
                found.add("author")
            elif keyword in (b"creation time", b"date:create", b"date:modify"):
                found.add("date")
            elif keyword == b"software":
                found.add("software")
            elif keyword in (b"description", b"title", b"comment"):
                found.add("description")
            else:
                found.add("other")
        elif kind == b"tIME":
            found.add("date")
        else:
            found.add("other")
        if kind == b"IEND":
            break
    return bytes(out), found


# ----- WebP ----------------------------------------------------------------------------


def _clean_webp(data: bytes) -> tuple[bytes, set[str]]:
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise UnsupportedImage("not a WebP")
    chunks = bytearray()
    found: set[str] = set()
    i = 12
    while i + 8 <= len(data):
        kind = data[i : i + 4]
        (size,) = struct.unpack_from("<I", data, i + 4)
        padded = size + (size & 1)
        body = data[i + 8 : i + 8 + size]
        chunk = bytearray(data[i : i + 8 + padded])
        i += 8 + padded
        if kind == b"EXIF":
            cats, _ = parse_exif(body[6:] if body.startswith(b"Exif\x00\x00") else body)
            found.update(cats)
            continue
        if kind == b"XMP ":
            found.add("xmp")
            continue
        if kind == b"VP8X" and len(chunk) > 8:
            chunk[8] &= ~0x0C & 0xFF  # clear the "has EXIF" (0x08) and "has XMP" (0x04) flags
        chunks += chunk
    return b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WEBP" + bytes(chunks), found


# ----- GIF -----------------------------------------------------------------------------

_GIF_KEEP_APPS = (b"NETSCAPE2.0", b"ANIMEXTS1.0")  # animation looping


def _sub_blocks_end(data: bytes, i: int) -> int:
    while data[i] != 0:
        i += data[i] + 1
    return i + 1


def _clean_gif(data: bytes) -> tuple[bytes, set[str]]:
    if data[:6] not in (b"GIF87a", b"GIF89a"):
        raise UnsupportedImage("not a GIF")
    flags = data[10]
    i = 13 + (3 * (2 ** ((flags & 0x07) + 1)) if flags & 0x80 else 0)
    out = bytearray(data[:i])
    found: set[str] = set()
    while i < len(data):
        block = data[i]
        if block == 0x3B:  # trailer
            out.append(0x3B)
            break
        if block == 0x21:  # extension
            label = data[i + 1]
            end = _sub_blocks_end(data, i + 2)
            keep = True
            if label == 0xFE:
                keep = False
                found.add("comment")
            elif label == 0xFF:
                app = data[i + 3 : i + 3 + data[i + 2]]
                keep = app in _GIF_KEEP_APPS
                if not keep:
                    found.add("xmp" if app.startswith(b"XMP") else "other")
            if keep:
                out += data[i:end]
            i = end
        elif block == 0x2C:  # image descriptor (+ local colour table) and its LZW data
            local = data[i + 9]
            table = 3 * (2 ** ((local & 0x07) + 1)) if local & 0x80 else 0
            end = _sub_blocks_end(data, i + 10 + table + 1)
            out += data[i:end]
            i = end
        else:
            raise UnsupportedImage("damaged GIF")
    return bytes(out), found


# ----- HEIC / HEIF (iPhone) -------------------------------------------------------------

HEIC_QUALITY = 95


def heic_available() -> bool:
    try:
        import pillow_heif  # noqa: F401
    except ImportError:
        return False
    return True


def _heic_metadata(data: bytes) -> set[str]:
    import pillow_heif

    found: set[str] = set()
    image = pillow_heif.open_heif(data)
    exif = image.info.get("exif")
    if exif:
        start = max(exif.find(b"MM", 0, 16), exif.find(b"II", 0, 16))  # skip the "Exif\0\0" header
        cats, _ = parse_exif(exif[start:]) if start >= 0 else ({"other"}, 1)
        found |= cats or {"other"}
    if image.info.get("xmp"):
        found.add("xmp")
    if image.info.get("metadata"):
        found.add("other")
    if getattr(image, "thumbnails", None):
        found.add("thumbnail")
    return found


def _clean_heic(data: bytes) -> tuple[bytes, set[str]]:
    if not heic_available():
        raise UnsupportedImage("HEIC needs the pillow-heif package (pip install pillow-heif)")
    import io

    import pillow_heif
    from PIL import Image, ImageOps

    try:
        found = _heic_metadata(data)
        pillow_heif.register_heif_opener()
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source)  # keep it upright once EXIF is gone
            image.info.pop("exif", None)
            image.info.pop("xmp", None)
            out = io.BytesIO()
            image.save(out, format="HEIF", quality=HEIC_QUALITY, exif=None, xmp=None, save_all=False)
        return out.getvalue(), found
    except UnsupportedImage:
        raise
    except Exception as exc:
        raise UnsupportedImage(f"damaged HEIC ({exc.__class__.__name__})") from exc


# ----- PDF ------------------------------------------------------------------------------


def _clean_pdf(data: bytes) -> tuple[bytes, set[str]]:
    """Drop the document info (author, creator, dates…) and XMP from a PDF."""
    import io

    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise UnsupportedImage("encrypted PDF")
        found: set[str] = set()
        info: dict = dict(reader.metadata or {})
        for key in info:
            name = str(key).lower()
            if name in ("/author",):
                found.add("author")
            elif name in ("/creationdate", "/moddate"):
                found.add("date")
            elif name in ("/creator", "/producer"):
                found.add("software")
            elif name in ("/title", "/subject", "/keywords"):
                found.add("description")
            elif info[key]:
                found.add("other")
        writer = PdfWriter(clone_from=reader)
        root = writer._root_object
        if NameObject("/Metadata") in root:
            del root[NameObject("/Metadata")]
            found.add("xmp")
        for page in writer.pages:
            for key in ("/Metadata", "/PieceInfo"):
                if NameObject(key) in page:
                    del page[NameObject(key)]
                    found.add("xmp" if key == "/Metadata" else "software")
        writer.metadata = None
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue(), found
    except UnsupportedImage:
        raise
    except Exception as exc:  # pypdf raises many kinds of errors for damaged files
        raise UnsupportedImage(f"damaged PDF ({exc.__class__.__name__})") from exc


def _pdf_metadata(data: bytes) -> set[str]:
    import io

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    found = {"other" for value in (reader.metadata or {}).values() if value}
    root = reader.trailer["/Root"].get_object()
    if "/Metadata" in root:  # type: ignore[operator]
        found.add("xmp")
    return found


# ----- Office (docx / xlsx / pptx) ---------------------------------------------------------

_CORE_EMPTY = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
    'xmlns:dcmitype="http://purl.org/dc/dcmitype/" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"></cp:coreProperties>'
)
_CORE_FIELDS = {
    "creator": "author",
    "lastModifiedBy": "author",
    "created": "date",
    "modified": "date",
    "lastPrinted": "date",
    "revision": "revisions",
    "title": "description",
    "subject": "description",
    "description": "description",
    "keywords": "description",
    "category": "description",
}
_APP_PRIVATE = ("Company", "Manager", "Template", "TotalTime", "HyperlinkBase")
# Names of people in comments and tracked changes (w:author="…", w:initials="…").
_AUTHOR_ATTR = re.compile(rb'\b(w:author|w:initials|author|w15:userId)="[^"]*"')
_AUTHOR_SET = re.compile(rb'\b(w:author|w:initials|author|w15:userId)="[^"]+"')


def _clean_office(data: bytes) -> tuple[bytes, set[str]]:
    import io
    import zipfile

    found: set[str] = set()
    try:
        source = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UnsupportedImage("damaged Office file") from exc
    out = io.BytesIO()
    with source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            body = source.read(item.filename)
            name = item.filename
            if name == "docProps/core.xml":
                text = body.decode("utf-8", "replace")
                for tag, category in _CORE_FIELDS.items():
                    if re.search(rf"<[\w]+:{tag}\b[^>]*>[^<]+<", text):
                        found.add(category)
                body = _CORE_EMPTY.encode("utf-8")
            elif name == "docProps/app.xml":
                text = body.decode("utf-8", "replace")
                for tag in _APP_PRIVATE:
                    pattern = rf"<{tag}>[^<]*</{tag}>"
                    value = re.search(rf"<{tag}>([^<]+)</{tag}>", text)
                    if value and not (tag == "TotalTime" and value.group(1).strip() == "0"):
                        found.add("company" if tag in ("Company", "Manager") else "other")
                    text = re.sub(
                        pattern, f"<{tag}></{tag}>" if tag != "TotalTime" else "<TotalTime>0</TotalTime>", text
                    )
                body = text.encode("utf-8")
            elif name == "docProps/custom.xml":
                if b"<property" in body:
                    found.add("other")
                body = re.sub(rb"<property\b.*?</property>", b"", body, flags=re.DOTALL)
            elif name.endswith(".xml") and _AUTHOR_SET.search(body):
                found.add("author")
                body = _AUTHOR_ATTR.sub(lambda m: m.group(1) + b'=""', body)
            if name.startswith("docProps/thumbnail"):
                found.add("thumbnail")
                continue  # a picture of the first page: dropped with its references below
            if name == "_rels/.rels":
                body = re.sub(rb"<Relationship\b[^>]*docProps/thumbnail[^>]*/>", b"", body)
            elif name == "[Content_Types].xml":
                body = re.sub(rb"<Override\b[^>]*/docProps/thumbnail[^>]*/>", b"", body)
            info = zipfile.ZipInfo(item.filename, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = item.external_attr
            target.writestr(info, body)
    return out.getvalue(), found


# ----- public API ----------------------------------------------------------------------


def clean_bytes(data: bytes, suffix: str = "") -> tuple[bytes, set[str]]:
    """Return the file without metadata and the categories that were in it."""
    if data[:5] == b"%PDF-":
        return _clean_pdf(data)
    if suffix.lower() in HEIC_SUFFIXES or data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypmsf1"):
        return _clean_heic(data)
    if data[:4] == b"PK\x03\x04" and suffix.lower() in OFFICE_SUFFIXES:
        return _clean_office(data)
    try:
        if data[:2] == b"\xff\xd8":
            return _clean_jpeg(data)
        if data.startswith(_PNG_SIGNATURE):
            return _clean_png(data)
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return _clean_webp(data)
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return _clean_gif(data)
        if data[:2] == b"BM":
            return data, set()
    except (struct.error, IndexError) as exc:
        raise UnsupportedImage("damaged image") from exc
    raise UnsupportedImage("unsupported format")


def remaining_metadata(data: bytes, suffix: str = "") -> set[str]:
    """Categories still present (empty for a clean file)."""
    if data[:5] == b"%PDF-":
        return _pdf_metadata(data)
    if suffix.lower() in HEIC_SUFFIXES:
        return _heic_metadata(data) - {"thumbnail"}
    return clean_bytes(data, suffix)[1]


def _unique_path(folder: Path, stem: str, suffix: str) -> Path:
    path = folder / f"{stem}{suffix}"
    counter = 2
    while path.exists():
        path = folder / f"{stem} ({counter}){suffix}"
        counter += 1
    return path


def clean_image(source: Path, out_dir: Path, *, name: str | None = None) -> CleanedImage:
    """Write a metadata-free copy of ``source`` into ``out_dir`` (the original is untouched).

    ``name`` overrides the file name used for the copy (e.g. the original name of an
    attachment). The copy is verified before it is reported clean.
    """
    data = source.read_bytes()
    clean, found = clean_bytes(data, source.suffix)
    if remaining_metadata(clean, source.suffix):
        raise UnsupportedImage("could not remove everything")
    out_dir.mkdir(parents=True, exist_ok=True)
    base = Path(name or source.name)
    output = _unique_path(out_dir, f"{base.stem}_limpa", base.suffix.lower() or source.suffix.lower())
    output.write_bytes(clean)
    ordered = [cat for cat in CATEGORIES if cat in found]
    return CleanedImage(source=source, output=output, found=ordered, bytes_removed=len(data) - len(clean))


def png_crc(kind: bytes, body: bytes) -> bytes:
    """CRC of a PNG chunk (used by the tests to build sample files)."""
    return struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


# ----- "tira os metadados" ------------------------------------------------------------

_TARGET = re.compile(r"meta ?dad|metadata|\bexif\b", re.IGNORECASE)
_LOCATION = re.compile(r"\bgps\b|geolocaliz|geotag|localiza[cç][aã]o|\blocation\b", re.IGNORECASE)
_REMOVE = re.compile(
    r"\b(?:remov\w*|tir(?:a|e|ar|ando)|apag\w*|limp\w*|exclu\w*|delet\w*|strip\w*|clean\w*|wipe|scrub|erase)\b"
    r"|\bsem\b|\bwithout\b",
    re.IGNORECASE,
)


def wants_metadata_clean(text: str) -> bool:
    """Whether a message sent with images asks to strip their metadata.

    "metadados"/"EXIF" alone is enough; GPS/location needs a removal verb, so "where was
    this photo taken?" still goes to the vision model.
    """
    return bool(_TARGET.search(text) or (_LOCATION.search(text) and _REMOVE.search(text)))


# ----- attachments: remember the full-size original ---------------------------------

ORIGIN_SUFFIX = ".source"


def remember_origin(copy: str | Path, original: str | Path) -> None:
    """Note beside an attachment copy which file it came from."""
    try:
        Path(f"{copy}{ORIGIN_SUFFIX}").write_text(str(Path(original).resolve()), encoding="utf-8")
    except OSError:
        pass


def origin_of(copy: str | Path) -> tuple[Path, str]:
    """The original of an attachment (or the copy itself, e.g. a pasted image) and its name."""
    try:
        original = Path(Path(f"{copy}{ORIGIN_SUFFIX}").read_text(encoding="utf-8").strip())
        if original.is_file():
            return original, original.name
    except OSError:
        pass
    return Path(copy), Path(copy).name


# ----- the tool ------------------------------------------------------------------------


class CleanImageMetadataArgs(BaseModel):
    paths: list[str] = Field(
        default_factory=list,
        description=(
            "Full paths of the files to clean. Leave empty (and no folder) to clean the files the "
            "user attached to their last message."
        ),
    )
    folder: str | None = Field(
        default=None,
        description="Optional: clean every supported file directly inside this folder.",
    )


class CleanImageMetadataTool(BaseTool):
    name = "clean_image_metadata"
    description = (
        "Removes private metadata from photos (GPS location, camera model and serial, dates, "
        "author, XMP/IPTC) and from PDF, Word, Excel and PowerPoint files (author, company, "
        "dates, revision history, comment authors) so the user can share them safely. Saves a "
        "clean copy in the clean-files folder; the original is never changed. Use it when the "
        "user asks to remove/clean metadata, EXIF or location from files, or a whole folder."
    )
    args_schema = CleanImageMetadataArgs
    permission_level = PermissionLevel.FS_READ

    def __init__(
        self,
        output_dir: Callable[[], Path],
        attached_images: Callable[[], list[tuple[Path, str]]] | None = None,
    ) -> None:
        self._output_dir = output_dir
        # (file to read, original name) of the images attached to the latest user message.
        self._attached_images = attached_images or (lambda: [])

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, CleanImageMetadataArgs)
        targets: list[tuple[Path, str]] = []
        problems: list[dict[str, str]] = []
        if args.folder:
            folder_path = Path(args.folder).expanduser()
            if not permissions.is_path_authorized(folder_path) or not folder_path.is_dir():
                problems.append(
                    {"name": folder_path.name or str(folder_path), "error": "folder not found or not authorized"}
                )
            else:
                targets.extend(
                    (path, path.name)
                    for path in sorted(folder_path.iterdir())
                    if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
                )
        if args.paths:
            for raw in args.paths:
                path = Path(raw).expanduser()
                # A path the model typed must be inside the folders the user authorized
                # (attached images, below, were picked by the user and need no check).
                if not permissions.is_path_authorized(path):
                    problems.append({"name": path.name, "error": "outside the authorized folders"})
                    continue
                targets.append((path, path.name))
        elif not args.folder:
            targets = self._attached_images()
        if not targets and not problems:
            msg = "No image to clean: ask the user to attach the photos or give their full path."
            return ToolResult(tool_name=self.name, success=False, summary=msg, error=msg)

        folder = self._output_dir()
        cleaned: list[CleanedImage] = []
        for path, name in targets:
            if not path.is_file():
                problems.append({"name": name, "error": "file not found"})
                continue
            if path.suffix.lower() not in SUPPORTED_SUFFIXES:
                problems.append(
                    {"name": name, "error": "unsupported format (JPG, PNG, WebP, GIF, PDF, Word, Excel, PowerPoint)"}
                )
                continue
            try:
                cleaned.append(clean_image(path, folder, name=name))
            except (UnsupportedImage, OSError) as exc:
                problems.append({"name": name, "error": str(exc)})

        found = [cat for cat in CATEGORIES if any(cat in item.found for item in cleaned)]
        if cleaned:
            removed = ", ".join(found) or "nothing (already clean)"
            summary = f"Cleaned {len(cleaned)} image(s) into {folder}. Removed: {removed}."
        else:
            summary = "No image could be cleaned."
        return ToolResult(
            tool_name=self.name,
            success=bool(cleaned),
            summary=summary,
            data={
                "folder": str(folder),
                "clean_images": [str(item.output) for item in cleaned],
                "items": [
                    {"name": item.output.name, "path": str(item.output), "removed": item.found} for item in cleaned
                ],
                "removed": found,
                "problems": problems,
            },
            error=None if cleaned else "; ".join(f"{p['name']}: {p['error']}" for p in problems) or None,
        )
