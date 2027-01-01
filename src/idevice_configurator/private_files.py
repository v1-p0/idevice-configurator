# ABOUTME: Writes files that only the owner can read, and that appear only when they are complete.
# ABOUTME: A failed write, for example on a full disk, leaves the earlier file as it was.
import os
import secrets
import sys
from pathlib import Path

if sys.platform == "win32":
    from idevice_configurator import windows_files


def create(path: Path) -> int:
    """A descriptor for writing to a new file that only the owner can read. An existing file is an error."""
    if sys.platform == "win32":
        return windows_files.create(path)
    return os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)


def replace(path: Path, content: bytes) -> None:
    """Write `content` to `path`, in the place of an earlier file."""
    path = path.resolve()  # a link stays a link
    try:
        _replace(path, content)
    except OSError as error:  # it can name the temporary file, which says nothing to the user
        raise OSError(error.errno, error.strerror, str(path)) from error


def _replace(path: Path, content: bytes) -> None:
    partial = path.with_name(f".partial-{secrets.token_hex(8)}")
    descriptor = create(partial)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(content)
        partial.replace(path)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
