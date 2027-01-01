# ABOUTME: Finds the backups on disk, and makes and restores backups of a connected device.
# ABOUTME: It prints and asks nothing, so any user interface can call it.
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pymobiledevice3.exceptions import LockdownError, PyMobileDevice3Exception
from pymobiledevice3.lockdown_service_provider import LockdownServiceProvider
from pymobiledevice3.services.installation_proxy import InstallationProxyService
from pymobiledevice3.services.mobilebackup2 import Mobilebackup2Service

from idevice_configurator.backup_reader import Backup, app_domains, is_encrypted, read_plist
from idevice_configurator.errors import SupervisorError

Progress = Callable[[int], None]
PARTIAL = ".partial"  # the suffix of a copy that is not complete
LOCKED = "MBErrorDomain/208"  # the library has no exception for this answer, only its text


@dataclass(frozen=True)
class SavedBackup:
    identifier: str
    device_name: str
    encrypted: bool


def find(directory: Path) -> list[SavedBackup]:
    """The backups in `directory`, by identifier. Skips folders that are not a backup or lack its description."""
    try:
        candidates = sorted(directory.iterdir())
    except FileNotFoundError, NotADirectoryError:
        return []
    found: list[SavedBackup] = []
    for path in candidates:
        if path.suffix == PARTIAL:
            continue
        try:
            name = read_plist(path / "Info.plist").get("Device Name", "")
            encrypted = is_encrypted(path)
        except OSError, SupervisorError:
            continue
        if (path / "Manifest.db").is_file():
            found.append(SavedBackup(path.name, str(name), encrypted))
    return found


def ignore_progress(percent: int) -> None:
    del percent


def _whole_percentages(progress: Progress) -> Callable[[Any], None]:
    """The device reports fractions many times per second. Pass on only the changes of the whole number."""
    last: int | None = None

    def report(value: Any) -> None:
        nonlocal last
        if isinstance(value, int | float) and (percent := min(max(int(value), 0), 100)) != last:
            last = percent
            progress(percent)

    return report


async def will_encrypt(lockdown: LockdownServiceProvider) -> bool:
    """Do not start the backup service for this. iOS delays a service that starts often, by about 10 seconds."""
    try:
        return bool(await lockdown.get_value("com.apple.mobile.backup", "WillEncrypt"))
    except LockdownError:
        return False


async def create(
    lockdown: LockdownServiceProvider, directory: Path, *, full: bool = False, progress: Progress = ignore_progress
) -> Path:
    """Back up into `directory`/UDID and return that path. Only the owner can read a new `directory`."""
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    async with Mobilebackup2Service(lockdown) as service:
        try:
            await service.backup(full=full, backup_directory=directory, progress_callback=_whole_percentages(progress))
        except PyMobileDevice3Exception as error:
            if LOCKED not in str(error):
                raise
            raise SupervisorError("The device is locked. Unlock it and enter its passcode when it asks.") from error
    return directory / str(lockdown.udid)


def keep_version(backup: Path, limit: int) -> Path:
    """Copy `backup` to a dated folder next to it, then delete its oldest copies until `limit` remain.

    The copy shares its disk space with the original on file systems that can do that, such as Btrfs.
    """
    version = backup.with_name(f"{backup.name} {datetime.now():%Y-%m-%d %H%M%S}")
    partial = version.with_name(version.name + PARTIAL)
    try:
        backup.copy(partial, preserve_metadata=True)
        partial.rename(version)
    except BaseException:  # also Ctrl+C, because a copy can take minutes and much disk space
        shutil.rmtree(partial, ignore_errors=True)
        raise
    dated = re.compile(re.escape(backup.name) + r" \d{4}-\d\d-\d\d \d{6}")
    versions = sorted(path for path in backup.parent.iterdir() if dated.fullmatch(path.name))
    for old in versions[:-limit]:
        shutil.rmtree(old)
    return version


async def restore(
    lockdown: LockdownServiceProvider,
    directory: Path,
    source: str,
    password: str,
    *,
    progress: Progress = ignore_progress,
) -> None:
    """Restore `directory`/`source` to the device. A wrong password fails before the device is touched."""
    with Backup.open(directory / source, password):
        async with Mobilebackup2Service(lockdown) as service:
            report = _whole_percentages(progress)
            await service.restore(directory, password=password, source=source, progress_callback=report)


async def restore_app(
    lockdown: LockdownServiceProvider,
    directory: Path,
    source: str,
    password: str,
    bundle_identifier: str,
    *,
    progress: Progress = ignore_progress,
) -> None:
    """Restore only the data of one installed app. Everything else on the device stays."""
    async with InstallationProxyService(lockdown) as service:
        app = (await service.get_apps("Any", bundle_identifiers=[bundle_identifier])).get(bundle_identifier)
    if app is None:
        raise SupervisorError(f"{bundle_identifier} is not on the device. Install the app first.")
    # Next to the original, because then the copy can share its disk space, and it has the same protection.
    with tempfile.TemporaryDirectory(dir=directory, prefix=".restore-") as folder:
        with Backup.open(directory / source, password) as backup:
            backup.write_part(
                Path(folder, source), app_domains(backup, bundle_identifier, app.get("GroupContainers", {}))
            )
        async with Mobilebackup2Service(lockdown) as service:
            report = _whole_percentages(progress)
            await service.restore(folder, password=password, source=source, progress_callback=report, skip_apps=True)


async def change_password(lockdown: LockdownServiceProvider, old: str, new: str) -> None:
    """Enable encryption with an empty `old`, or disable it with an empty `new`."""
    async with Mobilebackup2Service(lockdown) as service:
        await service.change_password(old=old, new=new)
