# ABOUTME: The checks before the backup of an old device is restored to a new one.
# ABOUTME: It only reads values. The restore itself is in backups.py.
import asyncio
from pathlib import Path

from pymobiledevice3.exceptions import MissingValueError
from pymobiledevice3.lockdown import LockdownClient

from idevice_configurator import backups, device_tools
from idevice_configurator.backup_reader import read_plist
from idevice_configurator.checks import Check, check_backup, failed, failures, passed, version_key, warning
from idevice_configurator.errors import SupervisorError


def _size(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def _check_device(udid: str, backup: Path) -> Check:
    # A copy of an older version has its date after the identifier.
    if backup.name.split(" ")[0].replace("-", "") == udid.replace("-", ""):
        return failed("This is the old device. Connect the new one and select it.")
    return passed("This is not the device in the backup.")


def _check_version(current: str, backup: Path) -> Check:
    old = str(read_plist(backup / "Info.plist").get("Product Version", ""))
    old_key, current_key = version_key(old), version_key(current)
    if old_key is None or current_key is None:
        return warning("The backup does not say its iOS version. iOS refuses a backup from a later version.")
    if current_key < old_key:
        return failed(f"The backup is from iOS {old}, and the device has iOS {current}. Update the device first.")
    return passed(f"iOS {current} accepts the backup from iOS {old}.")


async def _check_find_my(lockdown: LockdownClient) -> Check:
    try:
        on = await lockdown.get_value("com.apple.fmip", "IsAssociated")
    except MissingValueError:
        on = None
    if on is None:
        return warning("The device does not say if Find My is on. iOS refuses a restore while it is on.")
    if on:
        return failed("Find My is on. Switch it off in Settings on the device: your name, Find My.")
    return passed("Find My is off.")


async def _check_space(lockdown: LockdownClient, backup: Path) -> Check:
    storage = await lockdown.get_value(domain="com.apple.disk_usage")
    size = await asyncio.to_thread(_size, backup)
    if size > storage.get("TotalDataCapacity", 0):
        return failed(f"The backup is larger than the device: {size / 1e9:.1f} GB.")
    # Not a failure: the restore replaces data, and iOS can free more space than it reports.
    if size > device_tools.free_space(storage):
        return warning(f"The backup has {size / 1e9:.1f} GB. That is more than the free space of the device.")
    return passed("The backup fits on the device.")


async def check(lockdown: LockdownClient, backup: Path) -> list[Check]:
    if await lockdown.get_value(key="ActivationState") == "Unactivated":
        activated = failed("The device is not activated. Do the first steps on its screen, then check again.")
    else:
        activated = passed("The device is activated.")
    return [
        _check_device(str(lockdown.udid), backup),
        activated,
        _check_version(str(lockdown.all_values.get("ProductVersion", "")), backup),
        await _check_find_my(lockdown),
        await _check_space(lockdown, backup),
        *check_backup(backup),
    ]


async def restore(
    lockdown: LockdownClient, backup: Path, password: str, *, progress: backups.Progress = backups.ignore_progress
) -> None:
    """Check again, because the device can change after the checks that the user saw. Then restore."""
    if problems := failures(await check(lockdown, backup)):
        raise SupervisorError(f"Nothing was changed. {problems}")
    await backups.restore(lockdown, backup.parent, backup.name, password, progress=progress)
