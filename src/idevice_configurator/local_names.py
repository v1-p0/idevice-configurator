# ABOUTME: Makes names from a device or a backup valid as names of files on this computer.
# ABOUTME: Windows gives some characters and names a special meaning. Linux allows each name of iOS.
import ntpath
import re
import sys

SPECIAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]|[. ]\Z')


def for_windows(name: str) -> str:
    """One part of a path. The special characters become their numbers, as in a web address."""
    if name in (".", ".."):  # the caller must check these
        return name
    name = SPECIAL.sub(lambda match: f"%{ord(match[0]):02X}", name)
    return f"%{ord(name[0]):02X}{name[1:]}" if name and ntpath.isreserved(name) else name


def local(name: str) -> str:
    """The name for a file on this computer. `name` is one part of a path."""
    return for_windows(name) if sys.platform == "win32" else name
