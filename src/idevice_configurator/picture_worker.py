# ABOUTME: The process that decodes one picture from the standard input and writes a small copy to the output.
# ABOUTME: It limits its own memory and time first, because a small file can ask for a very large picture.
import io
import sys

import pillow_heif  # pyright: ignore[reportMissingTypeStubs]
from PIL import Image, ImageOps

if sys.platform == "win32":
    from idevice_configurator import windows_job
else:
    import resource

FORMATS = ("JPEG", "PNG", "GIF", "WEBP", "TIFF", "BMP", "HEIF")
PIXELS = 120_000_000  # the largest photos of an iPhone have 48 million
MEMORY = 4 * 1024**3  # address space, of which the threads of the decoder reserve much and use little
SECONDS = 20


def limit() -> None:
    """Windows can limit the memory and the time, but it has no limit for the size of written files."""
    if sys.platform == "win32":
        windows_job.limit_this_process(MEMORY, SECONDS)
        return
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def convert(content: bytes, edge: int) -> bytes:
    pillow_heif.register_heif_opener()  # pyright: ignore[reportUnknownMemberType]
    output = io.BytesIO()
    with Image.open(io.BytesIO(content), formats=FORMATS) as picture:
        if picture.width * picture.height > PIXELS:
            raise ValueError("The picture is too large.")
        picture.thumbnail((edge, edge))
        turned = ImageOps.exif_transpose(picture)
        if turned.has_transparency_data:
            turned.convert("RGBA").save(output, "PNG")
        else:
            turned.convert("RGB").save(output, "JPEG", quality=85)
    return output.getvalue()


if __name__ == "__main__":
    limit()
    sys.stdout.buffer.write(convert(sys.stdin.buffer.read(), int(sys.argv[1])))
