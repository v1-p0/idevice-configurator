# ABOUTME: Puts photos, Live Photos, videos and screenshots with dates and thumbnails on the simulated iPhone.
# ABOUTME: The folders and the names of the thumbnails are those of a real iPhone with iOS 27.
import os
from datetime import datetime
from pathlib import Path


def add(media: Path, name: str, taken: datetime, content: bytes = b"photo", thumbnail: bytes = b"") -> Path:
    file = media / "DCIM" / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    os.utime(file, (taken.timestamp(), taken.timestamp()))
    if thumbnail:
        folder = media / "PhotoData/Thumbnails/V2/DCIM" / name
        folder.mkdir(parents=True)
        (folder / "5005.JPG").write_bytes(thumbnail)
    return file


def fill(media: Path, thumbnail: bytes = b"") -> None:
    """A Live Photo with an edit, a video, a screenshot and a photo, from newest to oldest."""
    live = datetime(2026, 12, 24, 18, 0)
    add(media, "101APPLE/IMG_0004.HEIC", live, b"still", thumbnail)
    add(media, "101APPLE/IMG_0004.MOV", live, b"motion")
    add(media, "101APPLE/IMG_0004.AAE", live, b"edit")
    add(media, "101APPLE/IMG_0003.MOV", datetime(2026, 12, 1, 0, 0), b"video", thumbnail)
    add(media, "100APPLE/IMG_0002.PNG", datetime(2026, 11, 30, 23, 59), b"screen", thumbnail)
    add(media, "100APPLE/IMG_0001.JPG", datetime(2025, 7, 1, 12, 0), b"old", thumbnail)
