# ABOUTME: Blueprints: named sets of profiles, apps, a wallpaper and a home screen layout, to set up devices alike.
# ABOUTME: Each one is a private folder with copies of the files. The folder has no other description.
import os
import re
import secrets
import shutil
import tempfile
import zipfile
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.services.installation_proxy import InstallationProxyService

from idevice_configurator import device_tools, identity, private_files, supervision
from idevice_configurator.editor import Profile
from idevice_configurator.errors import REPORTED, SupervisorError, describe

ItemKind = Literal["app", "home screen", "wallpaper", "profile"]

FOLDERS: dict[ItemKind, str] = {"app": "apps", "home screen": ".", "wallpaper": ".", "profile": "profiles"}
HOME_SCREEN = "home-screen.plist"
PICTURES = (".png", ".jpg", ".jpeg")
SUFFIXES: dict[str, ItemKind] = {
    ".mobileconfig": "profile",
    ".ipa": "app",
    ".plist": "home screen",
    **dict.fromkeys(PICTURES, "wallpaper"),
}


@dataclass(frozen=True)
class Item:
    kind: ItemKind
    path: Path


def directory() -> Path:
    return identity.directory().with_name("blueprints")


def _folder(name: str) -> Path:
    if not identity.NAME_PATTERN.fullmatch(name):
        raise SupervisorError(f"Invalid blueprint name {name!r}: use letters, digits, '.', '_' and '-'.")
    return directory() / name


def _existing(name: str) -> Path:
    folder = _folder(name)
    if not folder.is_dir():
        raise SupervisorError(f"Blueprint {name!r} does not exist.")
    return folder


def names() -> list[str]:
    found = [path.name for path in directory().glob("*") if path.is_dir()]
    return sorted((name for name in found if identity.NAME_PATTERN.fullmatch(name)), key=str.casefold)


def create(name: str) -> Path:
    folder = _folder(name)
    folder.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError as error:
        raise SupervisorError(f"Blueprint {name!r} already exists.") from error
    return folder


def delete(name: str) -> None:
    shutil.rmtree(_existing(name))


def items(name: str) -> list[Item]:
    """The content, in the order in which a device gets it.

    Profiles are last, because their restrictions can block the other steps. The lock to one app is the very last.
    """
    folder = _existing(name)
    found = [
        Item(kind, path)
        for kind, subfolder in FOLDERS.items()
        for path in sorted((folder / subfolder).glob("*"), key=lambda path: path.name.casefold())
        if path.is_file() and not path.name.startswith(".") and SUFFIXES.get(path.suffix.lower()) == kind
    ]
    return sorted(found, key=lambda item: item.kind == "profile" and _locks_to_one_app(item.path))


def _editable(path: Path) -> Profile | None:
    """The content of a profile, or nothing if it cannot be read here. The device can still accept that one."""
    try:
        return Profile.load(path.read_bytes(), signed=True)
    except SupervisorError:
        return None


def _locks_to_one_app(path: Path) -> bool:
    profile = _editable(path)
    return profile is not None and any(part.kind == "app-lock" for part in profile.parts())


def _check_file(kind: ItemKind, file: Path) -> None:
    if kind == "app":
        if not zipfile.is_zipfile(file):
            raise SupervisorError(f"{file.name} is not an app (.ipa).")
        return
    content = file.read_bytes()
    match kind:
        case "profile":
            # The device can read more forms of signatures than this tool.
            if not content.startswith(b"\x30"):
                Profile.load(content)
        case "home screen":
            device_tools.read_layout(content)
        case "wallpaper":
            supervision.require_picture(content)


def add(name: str, file: Path) -> Item:
    """Copy a file into the blueprint. The suffix says what it is. A blueprint has one wallpaper and one layout."""
    folder = _existing(name)
    suffix = file.suffix.lower()
    kind = SUFFIXES.get(suffix)
    if kind is None or file.name.startswith("."):
        raise SupervisorError(f"{file.name}: a blueprint accepts only {', '.join(SUFFIXES)} files.")
    _check_file(kind, file)
    if kind in ("app", "profile"):
        target = folder / FOLDERS[kind] / file.name
        if target.exists():
            raise SupervisorError(f"{file.name} is already in the blueprint.")
        target.parent.mkdir(exist_ok=True, mode=0o700)
    else:
        target = folder / (HOME_SCREEN if kind == "home screen" else f"wallpaper{suffix}")
    _copy(file, target)
    for item in items(name):
        if item.kind == kind == "wallpaper" and item.path != target:
            item.path.unlink()
    return Item(kind, target)


def _copy(file: Path, target: Path) -> None:
    """The copy appears only when it is complete, and only the owner can read it."""
    temporary = target.with_name(f".copy-{secrets.token_hex(8)}")
    descriptor = private_files.create(temporary)
    try:
        with os.fdopen(descriptor, "wb") as output, file.open("rb") as source:
            shutil.copyfileobj(source, output)
        temporary.replace(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def add_home_screen(name: str, content: bytes) -> None:
    """Keep a layout that was read from a device. It replaces the earlier one."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / HOME_SCREEN
        file.write_bytes(content)
        add(name, file)


def new_profile_path(name: str, title: str) -> Path:
    """A free path in the blueprint for a profile with this title."""
    folder = _existing(name) / FOLDERS["profile"]
    folder.mkdir(exist_ok=True, mode=0o700)
    stem = re.sub(r"[^\w-]+", "-", title).strip("-")[:80]
    stem = stem.encode()[:200].decode(errors="ignore") or "profile"  # file systems allow at most 255 bytes
    stems = [stem, *(f"{stem}-{number}" for number in range(2, 1000))]
    return next(path for path in (folder / f"{stem}.mobileconfig" for stem in stems) if not path.exists())


def find(name: str, item: str) -> Item:
    found = next((candidate for candidate in items(name) if candidate.path.name == item), None)
    if found is None:
        raise SupervisorError(f"{item} is not in the blueprint {name!r}.")
    return found


def remove(name: str, item: str) -> None:
    find(name, item).path.unlink()


def check(name: str, supervisor: identity.Identity | None) -> list[Item]:
    """The steps, or an error if one of them cannot work. So a device is not left with half of them."""
    steps = items(name)
    if not steps:
        raise SupervisorError(f"Blueprint {name!r} is empty.")
    kinds = Counter(item.kind for item in steps)
    if supervisor is None and kinds["wallpaper"]:
        raise SupervisorError("The wallpaper needs an identity, because only the supervisor can set it.")
    if supervisor is None and kinds["profile"] > 1:
        raise SupervisorError(
            "Without an identity a device accepts only one profile at a time. "
            "Use an identity, or put all the settings into one profile."
        )
    owners: dict[str, str] = {}
    for path in (item.path for item in steps if item.kind == "profile"):
        if (profile := _editable(path)) is None:
            continue
        if problems := profile.problems():
            raise SupervisorError(f"{path.name}: {' '.join(problems)}")
        identifier = str(profile.settings(0)["PayloadIdentifier"])
        if other := owners.get(identifier):
            raise SupervisorError(f"{other} and {path.name} have the same identifier, so one replaces the other.")
        owners[identifier] = path.name
    return steps


async def _install_app(lockdown: LockdownClient, path: Path) -> None:
    async with InstallationProxyService(lockdown) as service:
        await service.install_from_local(path)


async def apply(
    lockdown: LockdownClient, name: str, supervisor: identity.Identity | None, report: Callable[[str], None]
) -> None:
    """Do all the steps on one device. A failed step does not stop the others, but the end is an error."""
    steps = check(name, supervisor)
    if supervisor is not None:
        await supervision.check_supervisor(lockdown, supervisor)
    failed: list[str] = []
    for item in steps:
        report(f"{item.kind.capitalize()}: {item.path.name}")
        try:
            await _step(lockdown, item, supervisor)
        except REPORTED as error:
            report(f"error: {describe(error)}")
            failed.append(f"{item.path.name} ({describe(error)})")
    if failed:
        raise SupervisorError(f"{len(failed)} of {len(steps)} steps failed: {', '.join(failed)}")


def _step(lockdown: LockdownClient, item: Item, supervisor: identity.Identity | None) -> Awaitable[None]:
    if item.kind == "app":
        return _install_app(lockdown, item.path)
    content = item.path.read_bytes()
    if item.kind == "home screen":
        return device_tools.restore_home_screen(lockdown, content)
    if item.kind == "wallpaper" and supervisor is not None:
        return supervision.set_wallpaper(lockdown, content, "both", supervisor)
    return supervision.install_profile(lockdown, content, supervisor)
