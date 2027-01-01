# ABOUTME: Makes small copies of pictures that come from strangers, such as the pictures in chats.
# ABOUTME: Another process decodes each one, so a hostile file cannot reach the memory with the backup in it.
import asyncio
import sys

from idevice_configurator.errors import SupervisorError

SUFFIXES = (".heic", ".heif", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".tif", ".tiff", ".bmp")
SECONDS = 20


async def decode(content: bytes, edge: int) -> bytes:
    """The picture as JPEG, or as PNG if it is transparent. Neither side is longer than `edge` pixels."""
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-m",
        "idevice_configurator.picture_worker",
        str(edge),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    result = b""
    try:
        async with asyncio.timeout(SECONDS):
            result, _ = await process.communicate(content)
    except TimeoutError:
        pass
    finally:
        if process.returncode is None:
            process.kill()
            await process.communicate()  # also closes the pipes, unlike wait()
    if process.returncode != 0 or not result:
        raise SupervisorError("The picture cannot be shown. It is damaged or has an unknown format.")
    return result
