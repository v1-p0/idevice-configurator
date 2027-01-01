# ABOUTME: Finds, downloads and installs a newer iOS, and checks first what can leave a device in recovery mode.
# ABOUTME: Experimental: the installation was never tested on a real device. It runs in ios_update_worker.py.
import asyncio
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import urllib.request
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatchcase
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.parse import quote

from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.usbmux import list_devices

from idevice_configurator import device, device_tools
from idevice_configurator.backup_reader import read_plist
from idevice_configurator.backups import Progress, ignore_progress
from idevice_configurator.checks import Check, check_backup, failed, failures, passed, version_key
from idevice_configurator.device import Target
from idevice_configurator.errors import SupervisorError

if sys.platform != "win32":
    import grp

# The list also has the checksum of each file. The files come from Apple, and the device accepts only Apple's signature.
CATALOG = "https://api.ipsw.me/v4/device/{}?type=ipsw"
DOWNLOADS = "https://updates.cdn-apple.com/"
WORKER = [sys.executable, "-I", "-m", "idevice_configurator.ios_update_worker"]
SECONDS_UNTIL_INSTALL = 600
CHUNK = 1024 * 1024
SPARE_SPACE = 2_000_000_000
BATTERY_PERCENT = 50
RULE_FOLDERS = ("/etc/udev/rules.d", "/run/udev/rules.d", "/usr/local/lib/udev/rules.d", "/usr/lib/udev/rules.d")
RECOVERY_PRODUCT = "1281"
LEAVE_HINT = 'If its screen shows a cable and a computer, use "Leave recovery mode".'

Stage = Callable[[str], None]


def ignore_stage(stage: str) -> None:
    del stage


@dataclass(frozen=True)
class Firmware:
    version: str
    build: str
    size: int
    url: str
    sha256: str

    @property
    def name(self) -> str:
        return self.url.rsplit("/", 1)[-1]


def cache() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "idevice-configurator"


def find(product: str, current: str) -> Firmware | None:
    """The newest iOS for this model that Apple still signs, if it is newer than `current`. Sends only the model."""
    try:
        with urllib.request.urlopen(CATALOG.format(quote(product)), timeout=30) as answer:  # noqa: S310
            entries: list[dict[str, Any]] = json.load(answer)["firmwares"]
        signed = [
            Firmware(e["version"], e["buildid"], int(e["filesize"]), e["url"], e["sha256sum"].lower())
            for e in entries
            if e["signed"]
        ]
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise SupervisorError("The list of iOS versions has an unknown format.") from error
    installed = version_key(current) or ()
    newer = [(key, item) for item in signed if (key := version_key(item.version)) and key > installed]
    if not newer:
        return None
    _, newest = max(newer, key=lambda pair: pair[0])
    if not newest.url.startswith(DOWNLOADS) or not re.fullmatch(r"[\w.,-]+\.ipsw", newest.name):
        raise SupervisorError(f"The file for iOS {newest.version} is not a download of Apple.")
    return newest


def _percentages(progress: Progress, size: int) -> Progress:
    last = -1

    def report(done: int) -> None:
        nonlocal last
        if (percent := min(100 * done // max(size, 1), 100)) > last:
            last = percent
            progress(percent)

    return report


def _fetch(firmware: Firmware, part: Path, progress: Progress, stop: threading.Event) -> None:
    """Continue a part of the file that is already there."""
    done = part.stat().st_size if part.exists() else 0
    if done == firmware.size:
        return
    if done > firmware.size:
        done = 0
    report = _percentages(progress, firmware.size)
    request = urllib.request.Request(firmware.url, headers={"Range": f"bytes={done}-"} if done else {})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310
            if answer.status != 206:
                done = 0
            with part.open("ab" if done else "wb") as file:
                while not stop.is_set() and done <= firmware.size and (chunk := answer.read(CHUNK)):
                    file.write(chunk)
                    done += len(chunk)
                    report(done)
    except HTTPException as error:
        raise SupervisorError("The download stopped. Start it again to continue it.") from error
    if done < firmware.size and not stop.is_set():
        raise SupervisorError("The download stopped. Start it again to continue it.")


def _is_intact(firmware: Firmware, path: Path, stop: threading.Event) -> bool:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while not stop.is_set() and (chunk := file.read(CHUNK)):
            digest.update(chunk)
    return digest.hexdigest() == firmware.sha256


async def _in_thread[T](work: Callable[[threading.Event], T]) -> T:
    """A thread cannot be cancelled, so tell it to stop, and wait until it has closed its file."""
    stop = threading.Event()
    task = asyncio.create_task(asyncio.to_thread(work, stop))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        stop.set()
        await asyncio.wait([task])
        raise


async def verify(firmware: Firmware, path: Path) -> None:
    if not await _in_thread(lambda stop: _is_intact(firmware, path, stop)):
        path.unlink()
        raise SupervisorError("The file with iOS was damaged, so it was deleted. Download it again.")


async def download(firmware: Firmware, folder: Path, progress: Progress = ignore_progress) -> Path:
    """Download into `folder`, or use the file that is there. Its checksum must match in both cases."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / firmware.name
    if path.exists():
        await verify(firmware, path)
        return path
    part = path.with_name(path.name + ".part")
    present = part.stat().st_size if part.exists() else 0
    if shutil.disk_usage(folder).free < firmware.size - present + SPARE_SPACE:
        raise SupervisorError(f"The download needs {(firmware.size + SPARE_SPACE) / 1e9:.0f} GB in {folder}.")
    await _in_thread(lambda stop: _fetch(firmware, part, progress, stop))
    await verify(firmware, part)
    return part.rename(path)


def _may_write(rule: str, name: str) -> bool:
    if sys.platform == "win32":  # it has no udev rules
        return False
    if 'TAG+="uaccess"' in rule and name < "73":  # systemd gives the access in its rule 73
        return True
    mode = re.search(r'MODE:?="(\d+)"', rule)
    bits = int(mode[1], 8) if mode else 0
    if bits & 0o006 == 0o006:
        return True
    group = re.search(r'GROUP:?="([^"]+)"', rule)
    if not group or bits & 0o060 != 0o060:
        return False
    with suppress(KeyError):
        return grp.getgrnam(group[1]).gr_gid in os.getgroups()
    return False


def recovery_allowed(folders: Iterable[str | Path] = RULE_FOLDERS) -> bool:
    """If this user can talk to a device in recovery mode. Without a udev rule the device would stay in that mode."""
    if sys.platform == "win32":  # nobody tried an update there
        return False
    if sys.platform != "linux" or os.geteuid() == 0:
        return True
    for path in (path for folder in folders for path in Path(folder).glob("*.rules")):
        with suppress(OSError):
            for rule in path.read_text(errors="replace").replace("\\\n", "").splitlines():
                products = re.search(r'ATTRS?\{idProduct\}=="([^"]+)"', rule)
                if (
                    not rule.lstrip().startswith("#")
                    and re.search(r'ATTRS?\{idVendor\}=="05ac"', rule)
                    and (not products or any(fnmatchcase(RECOVERY_PRODUCT, item) for item in products[1].split("|")))
                    and _may_write(rule, path.name)
                ):
                    return True
    return False


def _check_own_backup(backup: Path) -> list[Check]:
    if not (backup / "Manifest.db").is_file():
        return [failed("There is no backup of this device. Make a backup first.")]
    taken = read_plist(backup / "Info.plist").get("Last Backup Date")
    if not isinstance(taken, datetime) or datetime.now(UTC) - taken.replace(tzinfo=UTC) > timedelta(days=1):
        return [failed("The backup of this device is older than a day. Make a new one."), *check_backup(backup)]
    return [passed("The backup of this device is from the last 24 hours."), *check_backup(backup)]


async def check(lockdown: LockdownClient, directory: Path) -> list[Check]:
    """What must be right before the device leaves its normal mode. `directory` has the backups."""
    udid = str(lockdown.udid)
    cable = any(item.serial == udid and item.connection_type == "USB" for item in await list_devices())
    level = (await device_tools.battery(lockdown))["level_percent"] or 0
    return [
        passed("The device is connected by USB.")
        if cable
        else failed("Connect the device by USB. Wi-Fi is not enough."),
        passed(f"The battery has {level} %.")
        if level >= BATTERY_PERCENT
        else failed(f"The battery has only {level} %. Charge it to {BATTERY_PERCENT} %."),
        passed("This computer can control a device in recovery mode.")
        if recovery_allowed()
        else failed("This computer cannot control a device in recovery mode. docs/devices.md has the udev rule."),
        *_check_own_backup(directory / udid),
    ]


async def _run_worker(arguments: list[str], log: Path, stage: Stage, progress: Progress) -> None:
    """Stop the worker only while iOS is still whole. An installation has no time limit."""
    log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with log.open("wb") as errors:
        process = await asyncio.create_subprocess_exec(
            *WORKER, *arguments, stdout=asyncio.subprocess.PIPE, stderr=errors, start_new_session=True
        )
    assert process.stdout is not None  # noqa: S101
    problem = ""
    try:
        async with asyncio.timeout(SECONDS_UNTIL_INSTALL) as limit:
            async for line in process.stdout:
                message: dict[str, Any] = json.loads(line)
                if "stage" in message:
                    stage(message["stage"])
                if "percent" in message:
                    progress(message["percent"])
                if message.get("installing"):
                    limit.reschedule(None)
                problem = message.get("error", problem)
            await process.wait()
    except TimeoutError:
        process.kill()
        await process.communicate()  # also closes the pipe, unlike wait()
        raise SupervisorError(f"The device did not come back in time. {LEAVE_HINT}") from None
    if process.returncode != 0:
        raise SupervisorError(problem or f"The program for the update stopped. Its log is {log}.")


async def install(
    udid: str, path: Path, log: Path, stage: Stage = ignore_stage, progress: Progress = ignore_progress
) -> None:
    """Install the file and keep the data of the device. The caller must do the checks first."""
    work = asyncio.create_task(_run_worker(["install", udid, str(path)], log, stage, progress))
    # Half an installation leaves a device that does not start, so also the end of the app waits for it.
    while not work.done():
        with suppress(asyncio.CancelledError):
            await asyncio.wait([work])
    work.result()


async def leave_recovery(log: Path) -> None:
    await _run_worker(["leave"], log, ignore_stage, ignore_progress)


async def look(target: Target, directory: Path) -> tuple[Firmware | None, list[Check]]:
    """The newer iOS for a device, and the checks. Without a newer iOS there are no checks."""
    async with device.connect(target.udid, host=target.host) as lockdown:
        values = lockdown.all_values
        firmware = await asyncio.to_thread(find, values["ProductType"], values["ProductVersion"])
        return firmware, await check(lockdown, directory) if firmware else []


async def prepare(target: Target, firmware: Firmware, directory: Path) -> Path:
    """Check again, because the device can change after the checks that the user saw. Gives the file to install."""
    async with device.connect(target.udid, host=target.host) as lockdown:
        problems = failures(await check(lockdown, directory))
    if problems:
        raise SupervisorError(f"Nothing was changed. {problems}")
    path = cache() / firmware.name
    if not path.is_file():
        raise SupervisorError(f"Nothing was changed. Download iOS {firmware.version} first.")
    await verify(firmware, path)
    return path
