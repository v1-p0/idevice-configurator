# ABOUTME: Unit tests for the decoder of pictures from strangers: formats, size, rotation and damaged files.
# ABOUTME: Each picture goes through the real separate process.
import io
import struct
import subprocess
import sys
import zlib

import pillow_heif  # pyright: ignore[reportMissingTypeStubs]
import pytest
from PIL import Image

from idevice_configurator import pictures, windows_job
from idevice_configurator.errors import SupervisorError

pillow_heif.register_heif_opener()  # pyright: ignore[reportUnknownMemberType]


def encoded(kind: str, size: tuple[int, int] = (800, 400), mode: str = "RGB", **options: object) -> bytes:
    data = io.BytesIO()
    Image.new(mode, size, "red").save(data, kind, **options)
    return data.getvalue()


@pytest.mark.parametrize("kind", ["HEIF", "JPEG", "PNG", "GIF", "WEBP", "TIFF"])
async def test_pictures_become_small_and_keep_their_shape(kind: str) -> None:
    with Image.open(io.BytesIO(await pictures.decode(encoded(kind), 200))) as small:
        assert small.format == "JPEG"
        assert small.size == (200, 100)
        red, green, blue = small.convert("RGB").crop((50, 50, 51, 51)).tobytes()
    assert red > 240
    assert max(green, blue) < 15


async def test_a_small_picture_does_not_grow() -> None:
    with Image.open(io.BytesIO(await pictures.decode(encoded("PNG", (30, 20)), 200))) as small:
        assert small.size == (30, 20)


async def test_a_photo_is_turned_as_the_camera_was() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # the camera was turned by 90 degrees
    with Image.open(io.BytesIO(await pictures.decode(encoded("JPEG", exif=exif), 200))) as small:
        assert small.size == (100, 200)


async def test_transparent_pictures_stay_transparent() -> None:
    data = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(data, "PNG")
    with Image.open(io.BytesIO(await pictures.decode(data.getvalue(), 200))) as small:
        assert small.convert("RGBA").getpixel((5, 5)) == (0, 0, 0, 0)


def huge_png() -> bytes:
    """A small file that says it has 10,000 million pixels."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", 100_000, 100_000, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b"")


@pytest.mark.parametrize("content", [b"", b"text", encoded("HEIF")[:300], huge_png(), b"%!PS-Adobe-3.0 EPSF-3.0\n"])
async def test_damaged_and_hostile_files_are_an_error(content: bytes) -> None:
    with pytest.raises(SupervisorError, match="cannot be shown"):
        await pictures.decode(content, 200)


async def test_a_decoder_that_takes_too_long_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pictures, "SECONDS", 0)
    with pytest.raises(SupervisorError, match="cannot be shown"):
        await pictures.decode(encoded("PNG"), 200)


def limited(code: str) -> subprocess.CompletedProcess[str]:
    """Runs the code in a process that has the limits of the decoder, with one second of processor time."""
    start = "from idevice_configurator import picture_worker as worker; worker.SECONDS = 1; worker.limit()\n"
    command = [sys.executable, "-I", "-c", start + code]
    return subprocess.run(command, capture_output=True, encoding="utf-8", timeout=30, check=False)


def test_the_decoder_cannot_take_more_memory_than_its_limit() -> None:
    result = limited("print(len(bytearray(2**20)), flush=True); bytearray(worker.MEMORY)")
    assert result.stdout.strip() == str(2**20)
    assert result.returncode == 1
    assert result.stderr.strip().endswith("MemoryError")


def test_the_decoder_cannot_use_the_processor_longer_than_its_limit() -> None:
    result = limited("print('started', flush=True)\nwhile True: pass")
    assert result.stdout.strip() == "started"
    assert result.returncode != 0
    assert result.stderr == ""


def test_the_limits_for_windows_have_the_layout_of_winnt_h() -> None:
    limits = windows_job.limits(memory=4 * 1024**3, seconds=20)
    data = bytes(limits)
    assert len(data) == 144
    assert struct.unpack_from("<q", data, 0) == (200_000_000,)  # PerProcessUserTimeLimit, in units of 100 ns
    assert struct.unpack_from("<I", data, 16) == (0x102,)  # LimitFlags: PROCESS_MEMORY and PROCESS_TIME
    assert struct.unpack_from("<Q", data, 112) == (4 * 1024**3,)  # ProcessMemoryLimit
