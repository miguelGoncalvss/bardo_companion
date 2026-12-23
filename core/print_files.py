"""Read how much resin and time a print takes, from the file made for the printer.

Sliced files carry it: Creality ``.cxdlp``/``.cxdlpv4``, Chitubox ``.ctb``/``.cbddlp``, Elegoo
``.goo``, Anycubic ``.pwmo``/``.pm3``… and Prusa ``.sl1``. An ``.stl`` is not sliced yet, so its volume is
measured (solid, no supports) and the time estimated from its height. Only the
numbers are read: nothing in the file is run or changed.
"""

from __future__ import annotations

import re
import struct
import zipfile
import zlib
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

MODEL_SUFFIXES = frozenset({".stl"})
SLICED_SUFFIXES = frozenset(
    {
        ".cxdlp",
        ".cxdlpv4",
        ".goo",
        ".ctb",
        ".cbddlp",
        ".photon",
        ".sl1",
        ".sl1s",
        ".pws",
        ".pw0",
        ".pwx",
        ".pwmo",
        ".pwmx",
        ".pwma",
        ".pwms",
    }
    | {".pwmb", ".pmx2", ".pmsq", ".dlp", ".dl2p", ".pm3", ".pm3m", ".pm3r", ".pm3n", ".pm4n", ".pm4u", ".pm5", ".pm5s"}
    | {".pm7", ".pm7m", ".px6s", ".m5sp"}
)
SUFFIXES = SLICED_SUFFIXES | MODEL_SUFFIXES
MAX_STL_BYTES = 400 * 1024 * 1024

_GOO_MAGIC = b"\x07\x00\x00\x00DLP\x00"
_CTB_MAGIC = (0x12FD0019, 0x12FD0086, 0x12FD0106, 0xFF220810)
_CTB_ENCRYPTED = 0x12FD0107


class PrintFileError(ValueError):
    """``code``: "unknown", "encrypted", "broken" or "large"."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class PrintFile:
    name: str
    ml: float
    minutes: float
    layers: int = 0
    height_mm: float = 0.0
    machine: str = ""
    sliced: bool = True  # False: measured from the model, only an estimate
    picture: bytes = b""  # what the slicer drew of the piece (see _cut_out)


def read_print_file(path: Path, layer_mm: float = 0.05, layer_seconds: float = 8.0) -> PrintFile:
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES:
        raise PrintFileError("unknown")
    try:
        if suffix in MODEL_SUFFIXES:
            found = _stl(path, layer_mm, layer_seconds)
        elif suffix in (".sl1", ".sl1s"):
            found = _sl1(path)
        else:
            found = _binary(path)
    except (struct.error, zipfile.BadZipFile, KeyError, UnicodeDecodeError, ValueError) as exc:
        if isinstance(exc, PrintFileError):
            raise
        raise PrintFileError("broken") from exc
    if found.sliced and not found.minutes and found.layers:  # some slicers do not write it
        found = replace(found, minutes=found.layers * layer_seconds / 60)
    # A header that lies would become a price: refuse what cannot be true.
    if not (0 < found.ml < 20_000 and 0 <= found.minutes < 60 * 24 * 30):
        raise PrintFileError("broken")
    return replace(found, picture=read_picture(path))


# ----- the picture of the piece -------------------------------------------------------------------

MAX_PICTURE = 1200  # pixels a side: more than any printer shows


def read_picture(path: Path) -> bytes:
    """The preview the slicer left in the file, cut out from its background (b"" without one)."""
    try:
        with path.open("rb") as file:
            pixels = _preview(file)
        return _cut_out(pixels) if pixels is not None else b""
    except (struct.error, ValueError, OSError, IndexError):
        return b""  # a quote does not need a picture


def _preview(file) -> np.ndarray | None:
    head = file.read(100)
    if head[4:12] == _GOO_MAGIC:
        return _plain_picture(file, 194 + 116 * 116 * 2 + 2, 290)
    if head[4:12] == b"CXSW3DV2":
        file.seek(13)
        version = struct.unpack(">H", file.read(2))[0]
        _text(file, "ascii")
        start = file.tell()
        if version >= 4:
            return _packed_picture(file, _at(file, start + 40, "<I")[0])
        return _plain_picture(file, start + 6 + 64 + 116 * 116 * 2 + 2, 290)
    if len(head) >= 64 and struct.unpack_from("<I", head)[0] in _CTB_MAGIC:
        return _packed_picture(file, struct.unpack_from("<I", head, 60)[0])
    return None


def _plain_picture(file, offset: int, side: int) -> np.ndarray:
    """Two bytes per pixel: 5 bits of red, 6 of green, 5 of blue."""
    file.seek(offset)
    raw = np.frombuffer(file.read(side * side * 2), dtype=">u2").astype(np.int32).reshape(side, side)
    return np.stack(((raw >> 11) * 255 // 31, (raw >> 5 & 63) * 255 // 63, (raw & 31) * 255 // 31), axis=-1)


def _packed_picture(file, offset: int) -> np.ndarray:
    """Two bytes per colour; its sixth bit says that the next two tell how many more like it."""
    wide, tall, where, size = _at(file, offset, "<4I")
    if not (0 < wide <= MAX_PICTURE and 0 < tall <= MAX_PICTURE and size <= wide * tall * 4):
        raise ValueError("not a picture")
    file.seek(where)
    words = np.frombuffer(file.read(size // 2 * 2), dtype="<u2").tolist()
    colors, times, place = [], [], 0
    while place < len(words):
        word, more = words[place], 0
        place += 1
        if word & 0x20 and place < len(words):
            more = words[place] & 0xFFF
            place += 1
        colors.append(word)
        times.append(1 + more)
    line = np.repeat(np.array(colors, dtype=np.int32), times)
    if line.size < wide * tall:
        raise ValueError("incomplete picture")
    flat = line[: wide * tall].reshape(tall, wide)
    return np.stack([(flat >> shift & 31) * 255 // 31 for shift in (11, 6, 0)], axis=-1)


def _around(values: np.ndarray, side: int) -> np.ndarray:
    """The sum of the square of ``side`` centred on each pixel."""
    padded = np.pad(values.astype(np.float64), side // 2, mode="edge").cumsum(axis=0).cumsum(axis=1)
    total = np.pad(padded, ((1, 0), (1, 0)))
    return total[side:, side:] - total[:-side, side:] - total[side:, :-side] + total[:-side, :-side]


def _body(grey: np.ndarray, drawn: np.ndarray) -> np.ndarray:
    """The piece without its supports: it is smooth, they are a thicket of thin rods."""
    calm = drawn & (np.abs(grey - _around(grey, 3) / 9) < 12)
    cores = _around(calm, 7) >= 39
    cores &= _around(cores, 31) > 160  # and of some size: the feet of the supports are smooth too
    body = drawn & (_around(cores, 9) > 0)
    return body if body.sum() > drawn.sum() * 0.12 else drawn


def _cut_out(pixels: np.ndarray) -> bytes:
    """Without the background, which is whatever colour the corner has.

    In the PNG red says "this is the piece" (and not a support) and green how light it is.
    """
    drawn = np.abs(pixels - pixels[0, 0]).max(axis=-1) > 14
    rows, columns = np.flatnonzero(drawn.any(axis=1)), np.flatnonzero(drawn.any(axis=0))
    if rows.size < 4 or columns.size < 4:
        return b""
    grey = pixels.mean(axis=-1)
    layers = (_body(grey, drawn) * 255, grey.round(), np.zeros_like(grey), drawn * 255)
    picture = np.stack(layers, axis=-1).astype(np.uint8)
    return _png(picture[rows[0] : rows[-1] + 1, columns[0] : columns[-1] + 1])


def _png(pixels: np.ndarray) -> bytes:
    """Red, green, blue and opacity, 8 bits each."""
    tall, wide, _four = pixels.shape

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    lines = np.concatenate((np.zeros((tall, 1), np.uint8), pixels.reshape(tall, wide * 4)), axis=1)
    header = chunk(b"IHDR", struct.pack(">IIBBBBB", wide, tall, 8, 6, 0, 0, 0))
    return b"\x89PNG\r\n\x1a\n" + header + chunk(b"IDAT", zlib.compress(lines.tobytes(), 9)) + chunk(b"IEND", b"")


def _binary(path: Path) -> PrintFile:
    """The format is told by the first bytes, not by the name."""
    with path.open("rb") as file:
        head = file.read(195_477)  # the whole header of a .goo, its two pictures included
        if head[4:12] == _GOO_MAGIC:
            return _goo(path.stem, head)
        if head[4:12] == b"CXSW3DV2":
            return _creality(path.stem, file)
        if head[:8] == b"ANYCUBIC":
            return _anycubic(path.stem, head, file)
        magic = struct.unpack_from("<I", head)[0]
        if magic == _CTB_ENCRYPTED:
            raise PrintFileError("encrypted")
        if magic in _CTB_MAGIC:
            return _ctb(path.stem, head, file)
    raise PrintFileError("unknown")


def _goo(name: str, head: bytes) -> PrintFile:
    layers = struct.unpack_from(">I", head, 195_310)[0]
    layer_mm = struct.unpack_from(">f", head, 195_332)[0]
    seconds, volume, grams = struct.unpack_from(">Iff", head, 195_446)
    # The format says mm³; some slicers write ml. The weight (about 1.1 g per ml) tells which.
    ml = volume / 1000 if grams <= 0 or volume / grams > 100 else volume
    machine = head[92:124].split(b"\0")[0].decode("ascii", "ignore")
    return PrintFile(name, ml, seconds / 60, layers, layers * layer_mm, machine)


def _at(file, offset: int, layout: str) -> tuple:
    file.seek(offset)
    return struct.unpack(layout, file.read(struct.calcsize(layout)))


def _ctb(name: str, head: bytes, file) -> PrintFile:
    height = struct.unpack_from("<f", head, 28)[0]
    layers = struct.unpack_from("<I", head, 68)[0]
    seconds = struct.unpack_from("<I", head, 76)[0]
    parameters = struct.unpack_from("<I", head, 84)[0]
    if not parameters:
        raise PrintFileError("broken")  # the first version of the format does not say the volume
    ml = _at(file, parameters + 20, "<f")[0]
    return PrintFile(name, ml, seconds / 60, layers, height)


def _anycubic(name: str, head: bytes, file) -> PrintFile:
    header, layer_table = struct.unpack_from("<I", head, 20)[0], struct.unpack_from("<I", head, 36)[0]
    body = header + 16  # after the section's name and length
    layer_mm = _at(file, body + 4, "<f")[0]
    ml = _at(file, body + 36, "<f")[0]
    seconds = _at(file, body + 68, "<I")[0]
    layers = _at(file, layer_table + 16, "<I")[0] if layer_table else 0
    return PrintFile(name, ml, seconds / 60, layers, layers * layer_mm)


def _text(file, encoding: str) -> str:
    size = struct.unpack(">I", file.read(4))[0]
    if size > 1024:
        raise PrintFileError("broken")
    return file.read(size).decode(encoding, "ignore").replace("\0", "")


def _creality(name: str, file) -> PrintFile:
    file.seek(13)
    version = struct.unpack(">H", file.read(2))[0]
    machine = _text(file, "ascii")
    if version >= 4:  # like Chitubox's, after its own beginning
        start = file.tell()
        height = _at(file, start + 16, "<f")[0]
        layers, seconds = _at(file, start + 36, "<I")[0], _at(file, start + 44, "<I")[0]
        parameters = _at(file, start + 52, "<I")[0]
        ml = _at(file, parameters + 20, "<f")[0]
        if not seconds:  # HALOT BOX leaves it at zero
            seconds = _creality_seconds(file, start, parameters, layers)
        return PrintFile(name, ml, seconds / 60, layers, height, machine)
    layers, wide, tall = struct.unpack(">3H", file.read(6))
    file.seek(64 + (116 * 116 * 2 + 2) + 2 * (290 * 290 * 2 + 2), 1)  # reserved, then three pictures
    width_mm, height_mm, layer_mm = (float(_text(file, "utf-16-be")) for _ in range(3))
    exposure, rest, first_exposure, first_layers, first_lift, first_speed, lift, speed, retract, _, _ = struct.unpack(
        ">11H", file.read(22)
    )
    file.seek(layers * 4 + 2, 1)
    if version == 3:
        _text(file, "ascii"), _text(file, "ascii")  # the slicer and the resin
        file.seek(22, 1)
    # Neither the resin nor the time is written: both come from what will be drawn and moved.
    lit = sum(_lit_pixels(file) for _ in range(layers))
    ml = lit * (width_mm / wide) * (height_mm / tall) * layer_mm / 1000
    first = min(first_layers, layers)
    seconds = first * (first_exposure + rest + first_lift / max(1, first_speed) + first_lift / max(1, retract))
    seconds += (layers - first) * (exposure / 10 + rest + lift / max(1, speed) + lift / max(1, retract))
    return PrintFile(name, ml, seconds / 60, layers, layers * layer_mm, machine)


def _creality_seconds(file, start: int, parameters: int, layers: int) -> float:
    """Worked out from the light of every layer and how far and fast the plate moves."""
    if not 0 < layers < 100_000:
        raise PrintFileError("broken")
    first_lift, first_speed, lift, speed, retract = _at(file, parameters, "<5f")
    first_layers = _at(file, parameters + 40, "<I")[0]
    # The second, faster stretch of the way up and the slower one on the way down.
    slicer = _at(file, start + 72, "<I")[0]
    first_fast, first_fast_speed, fast, fast_speed, slow, slow_speed, rest_up = _at(file, slicer, "<7f")
    rest_down, rest_lit = _at(file, slicer + 44, "<2f")

    def moving(total: float, pace: float, second: float, second_pace: float) -> float:
        up = ((max(0.0, total - second), pace), (second, second_pace))
        down = ((max(0.0, total - slow), retract), (slow, slow_speed))
        return sum(way / pace * 60 for way, pace in (*up, *down) if way > 0 and pace > 0)

    file.seek(_at(file, start + 32, "<I")[0])
    table = np.frombuffer(file.read(layers * 40), dtype="<f4")
    if table.size != layers * 10:
        raise PrintFileError("broken")
    light = table.reshape(-1, 10)[:, 1:3]  # exposure and rest in the dark, layer by layer
    if not np.isfinite(light).all() or light.min() < 0:
        raise PrintFileError("broken")
    first = min(first_layers, layers)
    return (
        float(light.sum(dtype=np.float64))
        + layers * (rest_up + rest_down + rest_lit)
        + first * moving(first_lift, first_speed, first_fast, first_fast_speed)
        + (layers - first) * moving(lift, speed, fast, fast_speed)
    )


def _lit_pixels(file) -> float:
    """One layer: runs of 6 bytes (from y, to y, at x, how bright)."""
    count = struct.unpack(">4xI", file.read(8))[0]
    raw = file.read(count * 6)
    if len(raw) != count * 6 or len(file.read(2)) != 2:
        raise PrintFileError("broken")
    run = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 6).astype(np.int64)
    start = (run[:, 0] << 5) | (run[:, 1] >> 3)
    end = ((run[:, 1] & 7) << 10) | (run[:, 2] << 2) | (run[:, 3] >> 6)
    return float(((end - start + 1) * run[:, 5]).sum()) / 255


def _sl1(path: Path) -> PrintFile:
    with zipfile.ZipFile(path) as archive:
        if archive.getinfo("config.ini").file_size > 1_000_000:
            raise PrintFileError("broken")
        text = archive.read("config.ini").decode("utf-8")
    values = dict(re.findall(r"^\s*(\w+)\s*=\s*(.*?)\s*$", text, re.MULTILINE))
    layers = int(values.get("numFast", 0)) + int(values.get("numSlow", 0))
    return PrintFile(
        path.stem,
        float(values["usedMaterial"]),
        float(values["printTime"]) / 60,
        layers,
        layers * float(values.get("layerHeight", 0)),
        values.get("printerModel", ""),
    )


def _stl(path: Path, layer_mm: float, layer_seconds: float) -> PrintFile:
    size = path.stat().st_size
    if size > MAX_STL_BYTES:
        raise PrintFileError("large")
    with path.open("rb") as file:
        head = file.read(84)
    count = struct.unpack_from("<I", head, 80)[0] if len(head) == 84 else 0
    if count and size == 84 + count * 50:
        facet = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("extra", "<u2")])
        facets: np.ndarray = np.memmap(path, dtype=facet, mode="r", offset=84, shape=(count,))
    else:
        text = path.read_text("ascii", "ignore")
        numbers = re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", text)
        if not numbers or len(numbers) % 3:
            raise PrintFileError("broken")
        facets = np.zeros(len(numbers) // 3, dtype=[("corners", "<f4", (3, 3))])
        facets["corners"] = np.array(numbers, dtype=np.float32).reshape(-1, 3, 3)
    volume, low, high = 0.0, np.inf, -np.inf
    for start in range(0, len(facets), 100_000):  # in parts: a detailed model has millions of facets
        corners = np.asarray(facets["corners"][start : start + 100_000], dtype=np.float64)
        volume += float(np.einsum("ij,ij->", corners[:, 0], np.cross(corners[:, 1], corners[:, 2]))) / 6
        low, high = min(low, float(corners[..., 2].min())), max(high, float(corners[..., 2].max()))
    height = high - low
    layers = round(height / layer_mm) if layer_mm > 0 else 0
    return PrintFile(path.stem, abs(volume) / 1000, layers * layer_seconds / 60, layers, height, sliced=False)
