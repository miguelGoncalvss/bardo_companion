"""Image metadata cleaner: private data out, pixels untouched, wired into the chat."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from tools.image_metadata import (
    CleanImageMetadataTool,
    UnsupportedImage,
    clean_bytes,
    clean_image,
    origin_of,
    png_crc,
    remaining_metadata,
    remember_origin,
    wants_metadata_clean,
)


def _app() -> QApplication:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    return app


def _encoded(fmt: str) -> bytes:
    _app()
    image = QImage(32, 24, QImage.Format.Format_RGB32)
    for x in range(32):
        for y in range(24):
            image.setPixelColor(x, y, QColor(x * 8, y * 10, 120))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, fmt)  # type: ignore[call-overload]
    return bytes(buffer.data().data())


def _ifd(entries: list[tuple[int, int, int, bytes]], start: int, next_ifd: int = 0) -> tuple[bytes, bytes]:
    """Big-endian IFD at ``start``; values longer than 4 bytes go after it. Returns (ifd, extra)."""
    head = struct.pack(">H", len(entries))
    extra = b""
    extra_at = start + 2 + 12 * len(entries) + 4
    for tag, typ, count, value in entries:
        if len(value) <= 4:
            head += struct.pack(">HHI", tag, typ, count) + value.ljust(4, b"\x00")
        else:
            head += struct.pack(">HHII", tag, typ, count, extra_at + len(extra))
            extra += value
    return head + struct.pack(">I", next_ifd), extra


def _exif_tiff(orientation: int = 6) -> bytes:
    """EXIF with camera, date, owner, serial, GPS and orientation (offsets from TIFF start)."""
    ascii_ = lambda s: s.encode() + b"\x00"  # noqa: E731
    ifd0_entries = [
        (0x010F, 2, 6, ascii_("Apple")),
        (0x0110, 2, 10, ascii_("iPhone 15")),
        (0x0112, 3, 1, struct.pack(">H", orientation)),
        (0x8769, 4, 1, b"PLACEHOLD"[:4]),
        (0x8825, 4, 1, b"PLAC"),
    ]
    # Lay out: header(8) | IFD0 | extra0 | Exif IFD | extra | GPS IFD
    ifd0, extra0 = _ifd(ifd0_entries, 8)
    exif_at = 8 + len(ifd0) + len(extra0)
    exif_ifd, exif_extra = _ifd(
        [(0x9003, 2, 20, ascii_("2026:12:20 10:00:00")), (0xA431, 2, 8, ascii_("SN12345"))], exif_at
    )
    gps_at = exif_at + len(exif_ifd) + len(exif_extra)
    gps_ifd, gps_extra = _ifd([(0x0001, 2, 2, b"S\x00"), (0x0002, 5, 3, b"\x00" * 24)], gps_at)
    # Patch the pointers now that the offsets are known.
    ifd0_entries[3] = (0x8769, 4, 1, struct.pack(">I", exif_at))
    ifd0_entries[4] = (0x8825, 4, 1, struct.pack(">I", gps_at))
    ifd0, extra0 = _ifd(ifd0_entries, 8)
    return b"MM\x00\x2a" + struct.pack(">I", 8) + ifd0 + extra0 + exif_ifd + exif_extra + gps_ifd + gps_extra


def _segment(marker: int, payload: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload


def _scan(jpeg: bytes) -> bytes:
    """Everything from the first SOS on (the compressed pixels)."""
    return jpeg[jpeg.index(b"\xff\xda") :]


def _dirty_jpeg(orientation: int = 6) -> bytes:
    plain = _encoded("JPG")
    extras = (
        _segment(0xE1, b"Exif\x00\x00" + _exif_tiff(orientation))
        + _segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>Miguel</x:xmpmeta>")
        + _segment(0xE2, b"ICC_PROFILE\x00\x01\x01fake-profile")
        + _segment(0xED, b"Photoshop 3.0\x008BIM iptc")
        + _segment(0xFE, b"tirada em casa")
    )
    return plain[:2] + extras + plain[2:] + b"trailing phone data"


def test_jpeg_loses_private_data_but_keeps_pixels_icc_and_rotation() -> None:
    dirty = _dirty_jpeg()
    clean, found = clean_bytes(dirty)

    assert {"gps", "camera", "serial", "date", "xmp", "iptc", "comment"} <= found
    assert remaining_metadata(clean) == set()
    for secret in (b"iPhone", b"SN12345", b"2026:12:20", b"Miguel", b"8BIM", b"tirada", b"trailing"):
        assert secret not in clean
    assert b"ICC_PROFILE" in clean  # colours unchanged
    assert _scan(clean) == _scan(dirty).removesuffix(b"trailing phone data")  # pixels byte for byte
    # The rotation survives as a tiny EXIF block, so the photo is not shown sideways.
    assert b"Exif\x00\x00MM" in clean and struct.pack(">HHIH", 0x0112, 3, 1, 6) in clean
    _app()
    image = QImage()
    assert image.loadFromData(clean)
    assert not image.isNull()


def test_jpeg_without_rotation_gets_no_exif_at_all() -> None:
    clean, _ = clean_bytes(_dirty_jpeg(orientation=1))
    assert b"Exif" not in clean


def test_png_text_and_exif_chunks_are_dropped() -> None:
    plain = _encoded("PNG")
    ihdr_end = 8 + 25

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + png_crc(kind, body)

    extras = (
        chunk(b"tEXt", b"Author\x00Miguel")
        + chunk(b"iTXt", b"XML:com.adobe.xmp\x00\x00\x00\x00\x00<x/>")
        + chunk(b"eXIf", _exif_tiff())
        + chunk(b"tIME", b"\x07\xea\x0c\x14\x0a\x00\x00")
    )
    dirty = plain[:ihdr_end] + extras + plain[ihdr_end:]
    clean, found = clean_bytes(dirty)
    assert {"author", "xmp", "gps", "date"} <= found
    assert clean == plain  # nothing else changed
    assert remaining_metadata(clean) == set()


def test_webp_exif_and_xmp_chunks_and_flags_are_removed() -> None:
    vp8l = b"VP8L" + struct.pack("<I", 5) + b"\x2f\x00\x00\x00\x00\x00"  # odd size → padded
    vp8x = b"VP8X" + struct.pack("<I", 10) + bytes([0x0C]) + b"\x00" * 9
    exif = b"EXIF" + struct.pack("<I", len(_exif_tiff())) + _exif_tiff()
    xmp = b"XMP " + struct.pack("<I", 4) + b"<x/>"
    body = vp8x + vp8l + exif + xmp
    dirty = b"RIFF" + struct.pack("<I", 4 + len(body)) + b"WEBP" + body
    clean, found = clean_bytes(dirty)
    assert {"gps", "xmp"} <= found
    assert b"EXIF" not in clean and b"XMP " not in clean
    assert clean[20] & 0x0C == 0  # VP8X flags cleared
    assert struct.unpack_from("<I", clean, 4)[0] == len(clean) - 8


def test_gif_comments_and_xmp_go_animation_loop_stays() -> None:
    # Qt cannot write GIFs: a 1x1 GIF89a with a 2-colour global table.
    plain = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
    loop = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
    comment = b"\x21\xfe\x05Oi Mi\x00"
    xmp = b"\x21\xff\x0bXMP DataXMP\x04<x/>\x00"
    flags = plain[10]
    header_end = 13 + (3 * (2 ** ((flags & 0x07) + 1)) if flags & 0x80 else 0)
    dirty = plain[:header_end] + loop + comment + xmp + plain[header_end:]
    clean, found = clean_bytes(dirty)
    assert found == {"comment", "xmp"}
    assert b"NETSCAPE2.0" in clean and b"Oi Mi" not in clean and b"XMP Data" not in clean


def test_clean_image_writes_a_new_file_and_never_touches_the_original(tmp_path: Path) -> None:
    source = tmp_path / "Foto da praia.JPG"
    source.write_bytes(_dirty_jpeg())
    before = source.read_bytes()
    first = clean_image(source, tmp_path / "limpas")
    second = clean_image(source, tmp_path / "limpas")
    assert source.read_bytes() == before
    assert first.output.name == "Foto da praia_limpa.jpg"
    assert second.output.name == "Foto da praia_limpa (2).jpg"  # never overwrites
    assert first.found[0] == "gps"  # most sensitive first


def test_unsupported_and_damaged_files_are_refused() -> None:
    with pytest.raises(UnsupportedImage):
        clean_bytes(b"\x00\x00\x00 ftypheic")
    with pytest.raises(UnsupportedImage):
        clean_bytes(b"\xff\xd8\xff\xe1\x00")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tira os metadados", True),
        ("remove o EXIF disso", True),
        ("metadados", True),
        ("apaga a localização dessas fotos", True),
        ("remove the gps please", True),
        ("onde foi tirada essa foto? qual a localização?", False),
        ("descreva esta imagem", False),
    ],
)
def test_metadata_requests_are_recognised(text: str, expected: bool) -> None:
    assert wants_metadata_clean(text) is expected


def test_tool_uses_the_full_size_original_of_an_attachment(tmp_path: Path) -> None:
    from core.permissions import PermissionManager

    original = tmp_path / "IMG_0001.jpg"
    original.write_bytes(_dirty_jpeg())
    copy = tmp_path / "attachments" / "abc.jpg"
    copy.parent.mkdir()
    copy.write_bytes(_encoded("JPG"))
    remember_origin(copy, original)
    assert origin_of(copy) == (original, "IMG_0001.jpg")

    tool = CleanImageMetadataTool(output_dir=lambda: tmp_path / "out", attached_images=lambda: [origin_of(copy)])
    permissions = PermissionManager(db=None)
    result = tool.execute(tool.args_schema(), permissions)
    assert result.success
    assert result.data["clean_images"] == [str(tmp_path / "out" / "IMG_0001_limpa.jpg")]
    assert "gps" in result.data["removed"]

    # A path the model typed outside the authorized folders is refused.
    refused = tool.execute(tool.args_schema(paths=[str(original)]), permissions)
    assert not refused.success and "authorized" in refused.data["problems"][0]["error"]


def test_chat_cleans_attached_photos_and_shows_the_copies(tmp_path: Path) -> None:
    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.attachments import save_attachment
    from interface.components.image_thumb import ImageThumb
    from interface.main_window import MainWindow

    app = _app()
    photo = tmp_path / "praia.jpg"
    photo.write_bytes(_dirty_jpeg())
    store = SettingsStore(path=tmp_path / "settings.json")
    settings = store.load()
    settings.clean_images_directory = str(tmp_path / "imagens_limpas")
    store.save(settings)
    orchestrator = BardoOrchestrator(settings_store=store, db_path=tmp_path / "c.db")
    window = MainWindow(orchestrator)
    page = window._chat_page

    attached = save_attachment(photo, folder=tmp_path / "att")
    assert attached
    page._composer.add_attachment(attached)
    page._composer.input.setPlainText("tira os metadados dessa foto")
    page._on_send_clicked()
    app.processEvents()

    clean = tmp_path / "imagens_limpas" / "praia_limpa.jpg"
    assert clean.is_file() and remaining_metadata(clean.read_bytes()) == set()
    messages = orchestrator.context.active_conversation.messages
    assert [m.role for m in messages[-2:]] == ["user", "assistant"]
    assert "localização (GPS)" in messages[-1].content
    assert messages[-1].sources[0].target == str(clean)
    thumbs = [t for t in page.findChildren(ImageThumb) if t.path == str(clean)]
    assert thumbs, "the clean copy is shown in the chat"
    menu = thumbs[0]._label.build_menu()
    assert menu is not None and len(menu.actions()) == 4
    assert page._worker is None  # answered without the model
    window.close()
    app.processEvents()
