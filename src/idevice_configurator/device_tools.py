# ABOUTME: Small tools for a connected device: battery, power, name, log, crash reports, icons and home screen layout.
# ABOUTME: It prints and asks nothing, so any user interface can call it.
import plistlib
import posixpath
from collections.abc import AsyncIterator, Iterable
from contextlib import suppress
from pathlib import Path
from typing import Any, Literal

from pymobiledevice3.exceptions import AfcException, ConnectionTerminatedError, PyMobileDevice3Exception
from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.safe_paths import device_file_path
from pymobiledevice3.services.afc import AfcService
from pymobiledevice3.services.crash_reports import CrashReportsManager
from pymobiledevice3.services.diagnostics import BatteryInfo, DiagnosticsService
from pymobiledevice3.services.installation_proxy import InstallationProxyService
from pymobiledevice3.services.springboard import SpringBoardServicesService
from pymobiledevice3.services.syslog import SYSLOG_LINE_SPLITTER, SyslogService, decode_vis

from idevice_configurator import device_files
from idevice_configurator.errors import DAMAGED_PLIST, SupervisorError


async def battery(lockdown: LockdownClient) -> dict[str, Any]:
    async with DiagnosticsService(lockdown) as service:
        values = await service.get_battery()
    if values is None:
        raise SupervisorError("The device reports no battery.")
    info = BatteryInfo.from_ioregistry(values)
    charger: dict[str, Any] = values.get("AdapterDetails") or {}
    health = None
    if info.design_capacity and info.full_charge_capacity:
        health = round(100 * info.full_charge_capacity / info.design_capacity)
    return {
        "level_percent": info.level,
        "charging": info.is_charging,
        "health_percent": health,
        "cycle_count": info.cycle_count,
        "temperature_celsius": info.temperature,
        # Without a charger the details are missing or have no power.
        "charger_watts": charger.get("Watts") or None,
    }


def model_name(lockdown: LockdownClient) -> str:
    """The name that people know, for example iPhone 13. The library does not have the newest models."""
    return lockdown.display_name or str(lockdown.all_values.get("ProductType", ""))


def free_space(storage: dict[str, Any]) -> int:
    """The bytes that are free now. TotalDataAvailable is much larger, because it counts space that iOS can empty."""
    return int(storage.get("AmountDataAvailable", storage.get("TotalDataAvailable", 0)))


async def storage_types(lockdown: LockdownClient) -> dict[str, int]:
    """The bytes that the photos and the apps with their data use. The device needs some seconds to count them."""
    usage: dict[str, Any] = await lockdown.get_value(domain="com.apple.disk_usage.factory") or {}
    async with InstallationProxyService(lockdown) as service:
        apps = await service.get_apps("User", calculate_sizes=True)
    sizes = [app.get(key) or 0 for app in apps.values() for key in ("StaticDiskUsage", "DynamicDiskUsage")]
    # A device that does not count the photos gives no types at all, or the photos would seem to be something else.
    return {"photos": int(usage["PhotoUsage"]), "apps": sum(sizes)} if "PhotoUsage" in usage else {}


async def lock_screen(lockdown: LockdownClient) -> bytes:
    """A picture of the lock screen as PNG. It is only decoration, so a device that gives none is not an error."""
    with suppress(PyMobileDevice3Exception, KeyError):
        async with SpringBoardServicesService(lockdown) as service:
            return await service.get_wallpaper_preview_image("lockscreen")
    return b""


async def power(lockdown: LockdownClient, action: Literal["Restart", "Shutdown", "Sleep"]) -> None:
    async with DiagnosticsService(lockdown) as service:
        await service.action(action)


async def rename(lockdown: LockdownClient, name: str) -> None:
    if not name.strip():
        raise SupervisorError("The name is empty.")
    await lockdown.set_value(name.strip(), key="DeviceName")


async def log(lockdown: LockdownClient, match: str) -> AsyncIterator[str]:
    """The live log lines that contain `match`. It never ends by itself."""
    async with SyslogService(lockdown) as service:
        rest = b""
        # SyslogService.watch repeats all earlier lines if a chunk ends at the end of a line.
        while chunk := await service.service.recv_any():
            *lines, rest = (rest + chunk).split(SYSLOG_LINE_SPLITTER)
            for line in filter(None, lines):
                text = decode_vis(line).decode(errors="replace")
                if match in text:
                    yield text
    raise ConnectionTerminatedError


async def _pull_reports(afc: AfcService, source: str, target: Path) -> tuple[int, list[str]]:
    """Copy a folder of reports. Returns the number of copies and the paths that the device does not give.

    The library does this too, but it ignores a full disk, and it leaves an empty file for a report that it cannot read.
    """
    copied, unreadable = 0, list[str]()
    try:
        names = await afc.listdir(source)
    except AfcException:
        return 0, [source]
    for name in names:
        path = posixpath.join(source, name)
        copy = device_file_path(target, name)
        try:
            kind = (await afc.stat(path))["st_ifmt"]
            if kind == "S_IFREG":
                await afc.pull(path, str(copy), progress_bar=False)
                copied += 1
        except AfcException:
            copy.unlink(missing_ok=True)
            unreadable.append(path)
            continue
        if kind == "S_IFDIR":
            copy.mkdir()
            more, failed = await _pull_reports(afc, path, copy)
            copied += more
            unreadable += failed
    return copied, unreadable


async def pull_crashes(lockdown: LockdownClient, destination: Path, *, replace: bool = False) -> list[str]:
    """Add the reports to the folder `destination`. Returns the paths of the reports that the device does not give."""
    with device_files.staged(destination, destination, replace=True) as partial:
        async with CrashReportsManager(lockdown) as reports:
            await reports.flush()
            copied, unreadable = await _pull_reports(reports.afc, "/", partial)
        if unreadable and not copied:
            raise SupervisorError("None of the crash reports could be read.")
        if not replace:
            device_files.refuse_replacing(partial, destination)
    return unreadable


def describe_app(app: dict[str, Any]) -> str:
    named = (("build", "CFBundleVersion"), ("needs iOS", "MinimumOSVersion"), ("made with SDK", "DTPlatformVersion"))
    return " · ".join(f"{name} {app[key]}" for name, key in named if app.get(key))


async def icons(lockdown: LockdownClient, identifiers: Iterable[str]) -> dict[str, bytes]:
    """The icons of apps as PNG. Icons are only decoration, so a device that gives none is not an error."""
    found: dict[str, bytes] = {}
    with suppress(PyMobileDevice3Exception):
        async with SpringBoardServicesService(lockdown) as service:
            for identifier in identifiers:
                # The library says that this is always bytes, but it is None for an app without an icon.
                if icon := await service.get_icon_pngdata(identifier):
                    found[identifier] = icon
    return found


async def save_home_screen(lockdown: LockdownClient) -> bytes:
    async with SpringBoardServicesService(lockdown) as service:
        return plistlib.dumps(await service.get_icon_state())


def read_layout(content: bytes) -> list[Any]:
    try:
        layout = plistlib.loads(content)
    except DAMAGED_PLIST as error:
        raise SupervisorError("The file is not a home screen layout.") from error
    if not isinstance(layout, list) or not layout:
        raise SupervisorError("The file is not a home screen layout.")
    return layout  # pyright: ignore[reportUnknownVariableType]


async def restore_home_screen(lockdown: LockdownClient, content: bytes) -> None:
    layout = read_layout(content)
    async with SpringBoardServicesService(lockdown) as service:
        await service.set_icon_state(layout)
