# ABOUTME: Simulates a full disk for the tests: writes fail after a few bytes. On Linux, the system makes the error.
# ABOUTME: The limit applies to this process only, so it does not work for commands in another process.
import builtins
import errno
import io
import os
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

import pytest

if sys.platform != "win32":
    import resource


class SmallFile(io.FileIO):
    """Windows has no limit for the size of files, so there this file refuses to grow."""

    limit = 0

    def write(self, data: Any) -> int:
        if self.tell() + len(data) > self.limit:
            raise OSError(errno.EFBIG, os.strerror(errno.EFBIG))
        return super().write(data)


def _with_small_files(open_file: Callable[..., Any], size: int) -> Callable[..., Any]:
    def opened(file: Any, mode: str = "r", *arguments: Any, **options: Any) -> Any:
        if mode != "wb":
            return open_file(file, mode, *arguments, **options)
        small = SmallFile(file, mode)
        small.limit = size
        return io.BufferedWriter(small)

    return opened


@contextmanager
def full_disk(size: int = 4) -> Generator[None]:
    """No file can become larger than `size` bytes."""
    if sys.platform == "win32":
        with pytest.MonkeyPatch.context() as patch:
            for module, name in ((builtins, "open"), (io, "open"), (os, "fdopen")):
                patch.setattr(module, name, _with_small_files(getattr(module, name), size))
            yield
        return
    limits = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, limits[1]))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limits)
