# ABOUTME: Lists, copies and deletes files in the media folder of a device, or in the documents of an app.
# ABOUTME: It replaces files only if the caller asks for it. It never deletes a whole folder that the device needs.
import errno
import posixpath
import shutil
import sys
import tempfile
from collections.abc import AsyncGenerator, Generator, Sequence
from contextlib import asynccontextmanager, contextmanager, suppress
from pathlib import Path
from typing import Any

from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.services.afc import AfcService
from pymobiledevice3.services.house_arrest import HouseArrestService

from idevice_configurator.errors import REPORTED, SupervisorError
from idevice_configurator.local_names import local

APP_ROOT = "/Documents"
# iOS needs these folders at the top of the media folder. Without them, for example, all photos are gone.
SYSTEM_FOLDERS = frozenset(
    (
        "/Books",
        "/DCIM",
        "/MediaAnalysis",
        "/Music",
        "/PhotoData",
        "/Photos",
        "/Podcasts",
        "/Purchases",
        "/Recordings",
        "/iTunes_Control",
    )
)
PARTIAL = ".partial-"  # the start of the name of a folder for a copy that is not complete


@asynccontextmanager
async def open_files(lockdown: LockdownClient, app: str | None) -> AsyncGenerator[AfcService]:
    """The media folder, or the documents of `app`."""
    if app is None:
        service = AfcService(lockdown)
    else:
        service = await HouseArrestService.create(lockdown, app, documents_only=True)
    async with service:
        yield service


async def list_folder(afc: AfcService, path: str) -> list[dict[str, Any]]:
    """The entries with their size and the time of the last change, folders first."""
    entries: list[dict[str, Any]] = []
    for name in await afc.listdir(path):
        details = await afc.stat(posixpath.join(path, name))
        entries.append(
            {
                "name": name,
                "folder": details["st_ifmt"] == "S_IFDIR",
                "size": int(details["st_size"]),
                "changed": f"{details['st_mtime']:%Y-%m-%d %H:%M:%S}",
            }
        )
    return sorted(entries, key=lambda entry: (not entry["folder"], entry["name"].casefold()))


def _is_used(path: Path) -> bool:
    """An empty folder has nothing to lose, and neither has one with only a copy that is not complete."""
    if path.is_dir():
        return any(not entry.name.startswith(PARTIAL) for entry in path.iterdir())
    return path.exists() or path.is_symlink()


def _move(source: Path, target: Path) -> None:
    """Replace the files that are in both places. The other files in `target` stay."""
    if source.is_dir():
        target.mkdir(exist_ok=True)
        for entry in [*source.iterdir()]:
            _move(entry, target / entry.name)
        return
    try:
        source.replace(target)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        # A folder in `target` can be on another file system. There, too, the file appears only when it is complete.
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=PARTIAL) as folder:
            partial = Path(folder, "copy")
            shutil.copy2(source, partial)
            partial.replace(target)


@contextmanager
def staged(folder: Path, target: Path, name: str = "", *, replace: bool = False) -> Generator[Path]:
    """A place in `folder` for a copy. At the end, `name` in it, or all of it, becomes `target`.

    So an interrupted copy does not look like a complete one.
    """

    def check() -> None:
        if not replace and _is_used(target):
            raise SupervisorError(f"{target} already exists.")

    check()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=folder, prefix=PARTIAL) as partial:
        yield Path(partial)
        check()  # again, because a copy can take a long time
        _move(Path(partial, name), target)


def refuse_replacing(source: Path, target: Path) -> None:
    """Stop with an error if a file in the folder `source` is also in the folder `target`."""
    for path in source.rglob("*"):
        other = target / path.relative_to(source)
        if (other.exists() or other.is_symlink()) and not (path.is_dir() and other.is_dir()):
            raise SupervisorError(f"{other} already exists.")


async def _refuse_special_names(afc: AfcService, source: str) -> None:
    """Stop before the copy of a folder that would lose a file. Windows hides the part of a name after a colon."""
    if not await afc.isdir(await afc.resolve_path(source)):
        return
    names = [posixpath.basename(source)]
    async for _, folders, files in afc.walk(source):
        names += folders + files
    if wrong := next((name for name in names if local(name) != name), None):
        raise SupervisorError(f"Windows cannot have the name {wrong}. Copy the files one by one.")


async def pull(afc: AfcService, source: str, folder: Path, *, name: str | None = None, replace: bool = False) -> Path:
    """Copy a file or a folder into the local `folder`, with its own name or with `name`."""
    source = posixpath.normpath(f"/{source.lstrip('/')}")
    original = posixpath.basename(source)  # empty for the whole media folder
    target = folder / (name or local(original))
    place = local(original)
    if sys.platform == "win32":
        await _refuse_special_names(afc, source)
    with staged(folder, target, place, replace=replace) as partial:
        await afc.pull(source, str(partial / place if place != original else partial), progress_bar=False)
    return target


async def pull_to(afc: AfcService, source: str, destination: Path, *, replace: bool = False) -> Path:
    """Copy into `destination` if it or the source is a folder. If not, `destination` is the name of the copy."""
    if destination.is_dir() or await afc.isdir(await afc.resolve_path(source)):
        return await pull(afc, source, destination, replace=replace)
    return await pull(afc, source, destination.parent, name=destination.name, replace=replace)


async def push(afc: AfcService, source: Path, destination: str, *, replace: bool = False) -> None:
    """Copy a local file or folder into a folder on the device, or a file to the path `destination`."""
    if source.name in ("", ".."):  # the current folder and a parent folder have no name of their own
        source = source.resolve(strict=True)
    into_folder = source.is_dir() or (await afc.exists(destination) and await afc.isdir(destination))
    target = posixpath.join(destination, source.name) if into_folder else destination
    existed = await afc.exists(target)
    if existed and not replace:
        raise SupervisorError(f"The device already has {target}.")
    try:
        # For a folder, the library adds the name itself.
        await afc.push(str(source), destination if source.is_dir() else target, progress_bar=False)
    except BaseException:
        # An incomplete copy must not stay. If the device is gone, this is not possible.
        with suppress(*REPORTED):
            if not existed and await afc.exists(target):
                await afc.rm(target)
        raise


async def pull_all(afc: AfcService, sources: Sequence[str], folder: Path) -> None:
    """Copy files and folders into the local `folder`. If one of them is already there, nothing is copied."""
    for source in sources:
        if _is_used(target := folder / posixpath.basename(source)):
            raise SupervisorError(f"{target} already exists.")
    for source in sources:
        await pull(afc, source, folder)


async def existing(afc: AfcService, sources: Sequence[Path], folder: str) -> list[str]:
    """The names of the local files and folders that the device already has in `folder`."""
    return [source.name for source in sources if await afc.exists(posixpath.join(folder, source.name))]


def _changeable(path: str, app: str | None) -> str:
    """The full path of a file or folder that the user can delete or rename."""
    path = posixpath.normpath(f"/{path.lstrip('/')}")
    if path == "/" or (app is not None and path == APP_ROOT):
        folder = "media" if app is None else "documents"
        raise SupervisorError(f"This is the whole {folder} folder. Name a file or folder in it.")
    if app is None and path in SYSTEM_FOLDERS:
        raise SupervisorError(f"iOS needs the folder {path}. Only the files in it can be changed.")
    return path


async def _free_path(afc: AfcService, folder: str, name: str) -> str:
    name = name.strip()
    if name in ("", ".", "..") or "/" in name or "\0" in name:
        raise SupervisorError("A name cannot be empty, and it cannot contain a slash.")
    path = posixpath.join(folder, name)
    if await afc.exists(path):
        raise SupervisorError(f"The device already has {path}.")
    return path


async def make_folder(afc: AfcService, parent: str, name: str) -> None:
    await afc.makedirs(await _free_path(afc, parent, name))


async def rename(afc: AfcService, path: str, name: str, app: str | None) -> None:
    path = _changeable(path, app)
    # The device would replace a file that has the new name.
    await afc.rename(path, await _free_path(afc, posixpath.dirname(path), name))


async def remove(afc: AfcService, paths: Sequence[str], app: str | None) -> None:
    """Delete files and folders. If one of them must stay, nothing is deleted."""
    for path in [_changeable(path, app) for path in paths]:
        await afc.rm(path)
