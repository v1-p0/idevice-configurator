# ABOUTME: Finds the photos and videos on a device, with their dates and thumbnails, and copies a part of them.
# ABOUTME: It reads only the files. Photos that are only in iCloud have no file, so it does not find them.
import asyncio
import posixpath
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, NamedTuple

from pymobiledevice3.exceptions import AfcException, AfcFileNotFoundError
from pymobiledevice3.safe_paths import device_file_path
from pymobiledevice3.services.afc import AfcService

from idevice_configurator import device_files
from idevice_configurator.errors import SupervisorError

CAMERA_ROLL = "/DCIM"
THUMBNAILS = "/PhotoData/Thumbnails/V2"
THUMBNAIL_NAME = "5005.JPG"
MUTATIONS = "/PhotoData/Mutations"
RENDERED_NAMES = ("FullSizeRender.heic", "FullSizeRender.jpg")
IMAGES = (".heic", ".heif", ".jpg", ".jpeg", ".dng", ".gif", ".webp", ".tif", ".tiff")
SCREENSHOTS = (".png",)
VIDEOS = (".mov", ".mp4", ".m4v")
EDITS = (".aae",)
# The device answers many requests at the same time. One after the other, the details of all files take much longer.
REQUESTS = 64

KINDS = {
    "All": ("photo", "live", "video", "screenshot"),
    "Photos": ("photo", "live"),
    "Live Photos": ("live",),
    "Videos": ("video",),
    "Screenshots": ("screenshot",),
}


@dataclass(frozen=True, slots=True)
class Photo:
    kind: str  # photo, live, video or screenshot
    taken: datetime
    files: dict[str, int]  # the paths on the device and their sizes, first the file that shows the photo

    @property
    def path(self) -> str:
        return next(iter(self.files))

    @property
    def name(self) -> str:
        return posixpath.basename(self.path)

    @property
    def size(self) -> int:
        return sum(self.files.values())


class Copied(NamedTuple):
    copied: int
    existing: int
    unreadable: list[str]


def _suffix(path: str) -> str:
    return posixpath.splitext(path)[1].lower()


def group(paths: Iterable[str]) -> list[tuple[str, tuple[str, ...]]]:
    """The kind and the files of each photo. A Live Photo is a picture and a video with the same name."""
    order = (*IMAGES, *SCREENSHOTS, *VIDEOS, *EDITS)
    stems: dict[str, list[str]] = {}
    for path in paths:
        if _suffix(path) in order:
            stems.setdefault(posixpath.splitext(path)[0], []).append(path)
    found: list[tuple[str, tuple[str, ...]]] = []
    for files in stems.values():
        suffixes = {_suffix(path) for path in files}
        if suffixes <= {*EDITS}:
            continue
        video, screenshot = not suffixes.isdisjoint(VIDEOS), not suffixes.isdisjoint(SCREENSHOTS)
        picture = screenshot or not suffixes.isdisjoint(IMAGES)
        kind = "live" if video and picture else "video" if video else "screenshot" if screenshot else "photo"
        # The picture comes first. The edits come before the video, because they belong to the picture.
        rank = {suffix: (suffix in VIDEOS and picture, order.index(suffix)) for suffix in suffixes}
        found.append((kind, tuple(sorted(files, key=lambda path: rank[_suffix(path)]))))
    return found


def formats(photos: Iterable[Photo]) -> list[tuple[str, int, int]]:
    """The name, the number and the bytes of each file format, the largest first."""
    found: dict[str, tuple[int, int]] = {}
    for photo in photos:
        for path, size in photo.files.items():
            name = _suffix(path).removeprefix(".").upper()
            number, total = found.get(name, (0, 0))
            found[name] = (number + 1, total + size)
    return sorted(((name, *amounts) for name, amounts in found.items()), key=lambda entry: entry[2], reverse=True)


async def find(afc: AfcService) -> list[Photo]:
    """The photos in the camera roll, the newest first."""
    try:
        folders = [name for name in await afc.listdir(CAMERA_ROLL) if not name.startswith(".")]
    except AfcFileNotFoundError:
        return []
    paths: list[str] = []
    for folder in folders:
        parent = posixpath.join(CAMERA_ROLL, folder)
        if await afc.isdir(parent):
            paths += [posixpath.join(parent, name) for name in await afc.listdir(parent) if not name.startswith(".")]
    entries = group(paths)
    limit = asyncio.Semaphore(REQUESTS)

    async def details(path: str) -> tuple[str, dict[str, Any] | None]:
        async with limit:
            try:
                return path, await afc.stat(path)
            except AfcFileNotFoundError:  # deleted since the device listed it
                return path, None

    known = dict(await asyncio.gather(*(details(path) for _, files in entries for path in files)))
    photos: list[Photo] = []
    for kind, files in entries:
        present = {path: found for path in files if (found := known[path])}
        if files[0] in present:
            sizes = {path: int(found["st_size"]) for path, found in present.items()}
            photos.append(Photo(kind, present[files[0]]["st_birthtime"], sizes))
    return sorted(photos, key=lambda photo: (photo.taken, photo.path), reverse=True)


def between(photos: Iterable[Photo], first: date | None, last: date | None) -> list[Photo]:
    """The photos from the day `first` to the end of the day `last`."""
    return [
        photo
        for photo in photos
        if (first is None or photo.taken.date() >= first) and (last is None or photo.taken.date() <= last)
    ]


async def thumbnail(afc: AfcService, path: str) -> bytes:
    """The small picture that the device made for the file `path`, as JPEG. Empty if there is none."""
    try:
        return await afc.get_file_contents(f"{THUMBNAILS}{path}/{THUMBNAIL_NAME}")
    except AfcException:
        return b""


async def read_picture(afc: AfcService, photo: Photo) -> bytes:
    """The file that shows the photo. For an edited photo, it is the picture that the device made with the edits."""
    if any(_suffix(path) in EDITS for path in photo.files):
        folder = f"{MUTATIONS}{posixpath.splitext(photo.path)[0]}/Adjustments"
        for name in RENDERED_NAMES:
            try:
                return await afc.get_file_contents(f"{folder}/{name}")
            except AfcFileNotFoundError:
                continue
    return await afc.get_file_contents(photo.path)


async def pull(afc: AfcService, photos: Sequence[Photo], destination: Path, *, replace: bool = False) -> None:
    """Copy the photos in the folders of the camera roll, all of them or none."""
    target = destination / CAMERA_ROLL.strip("/")
    with device_files.staged(destination, target, target.name, replace=replace) as partial:
        for path in (path for photo in photos for path in photo.files):
            folder = device_file_path(partial / target.name, posixpath.basename(posixpath.dirname(path)))
            folder.mkdir(parents=True, exist_ok=True)
            await afc.pull(path, str(device_file_path(folder, posixpath.basename(path))), progress_bar=False)


def _is_free(place: Path, size: int) -> bool:
    """Nothing is there, or the copy of an earlier time."""
    if place.is_symlink() or place.exists():
        return place.is_file() and place.stat().st_size == size
    return True


def _place(photo: Photo, destination: Path) -> dict[str, Path]:
    """The local paths for the files of a photo.

    Two folders on the device can have a file with the same name. The second one gets the name of its folder too.
    A file with the same name and size counts as the same photo.
    """
    folder = posixpath.basename(posixpath.dirname(photo.path))
    for addition in ("", f" ({folder})"):
        places: dict[str, Path] = {}
        for path in photo.files:
            stem, suffix = posixpath.splitext(posixpath.basename(path))
            places[path] = device_file_path(destination, f"{stem}{addition}{suffix}")
        if all(_is_free(place, photo.files[path]) for path, place in places.items()):
            return places
    raise SupervisorError(f"{destination / photo.name} already exists, and it is another file.")


async def copy(
    afc: AfcService, photos: Sequence[Photo], destination: Path, progress: Callable[[int], None] = lambda _: None
) -> Copied:
    """Copy the photos directly into `destination`. Files that are already there stay, and nothing is replaced."""
    destination.mkdir(parents=True, exist_ok=True)
    copied = existing = done = 0
    unreadable: list[str] = []
    total = sum(photo.size for photo in photos) or 1
    for photo in photos:
        for path, place in _place(photo, destination).items():
            if place.exists():
                existing += 1
            else:
                try:
                    with device_files.staged(destination, place, place.name) as partial:
                        await afc.pull(path, str(partial / place.name), progress_bar=False)
                    copied += 1
                except AfcException:  # the other photos are still useful
                    unreadable.append(path)
            done += photo.files[path]
            progress(100 * done // total)
    return Copied(copied, existing, unreadable)


def describe_copy(result: Copied, folder: Path) -> str:
    def files(number: int) -> str:
        return "1 file" if number == 1 else f"{number} files"

    were = "was" if result.existing == 1 else "were"
    existing = f" {files(result.existing)} {were} already there." if result.existing else ""
    unreadable = f" The device did not give {files(len(result.unreadable))}." if result.unreadable else ""
    return f"Copied {files(result.copied)}: {folder}.{existing}{unreadable}"
