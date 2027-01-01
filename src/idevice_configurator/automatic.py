# ABOUTME: The backup that the timer starts, while perhaps nobody looks at this computer. The timer is in schedule.py.
# ABOUTME: It finds the device, keeps it awake, asks for the passcode with a notification, and saves its result.
import asyncio
import contextlib
import json
import os
import subprocess
from collections.abc import AsyncGenerator, Callable, Coroutine
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pymobiledevice3.exceptions import ConnectionFailedToUsbmuxdError
from pymobiledevice3.lockdown import LockdownClient

from idevice_configurator import awake, backups, device, private_files, traffic
from idevice_configurator.errors import LOST, REPORTED, SupervisorError, describe

RETRY_MINUTES = 15
# iOS does not say that it waits for the passcode. It only sends nothing, also while it prepares a large backup.
SILENCE_SECONDS = 30 * 60
# The requests to stay awake also move some bytes.
SILENCE_BYTES = 1_000_000
AWAKE_RETRY_SECONDS = 5
# Less than a day, because a daily backup does not start at exactly the same second.
REMIND_AFTER = timedelta(hours=20)


@dataclass(frozen=True)
class Result:
    started: datetime
    ended: datetime | None = None
    problem: str = ""
    notified: datetime | None = None  # the last notification about this due backup
    asked: datetime | None = None  # the last notification that asks for the passcode


def _path() -> Path:
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(state) / "idevice-configurator/automatic-backup.json"


def last() -> Result | None:
    """The last try. A damaged file is the same as no try."""
    try:
        content: dict[str, Any] = dict(json.loads(_path().read_bytes()))
        started, ended, notified, asked = (
            datetime.fromisoformat(content[name]) if content.get(name) else None
            for name in ("started", "ended", "notified", "asked")
        )
    except OSError, ValueError, TypeError:
        return None
    return Result(started, ended, str(content.get("problem", "")), notified, asked) if started else None


def save(result: Result) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    times = {"started": result.started, "ended": result.ended, "notified": result.notified, "asked": result.asked}
    content = {name: time.isoformat() if time else None for name, time in times.items()}
    private_files.replace(path, json.dumps(content | {"problem": result.problem}).encode())


def forget() -> None:
    _path().unlink(missing_ok=True)


def _now() -> datetime:
    return datetime.now().astimezone()


def _notify(title: str, text: str) -> None:
    """Show a notification on the desktop. A computer without a desktop has none, and the backup does not need it."""
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        command = ["notify-send", "--app-name=idevice-configurator", "--icon=phone", title, text]
        subprocess.run(command, capture_output=True, timeout=10, check=False)  # noqa: S603


async def _is_attached(udid: str) -> bool:
    try:
        return udid in await device.attached_udids()
    except ConnectionFailedToUsbmuxdError:  # usbmuxd ends when the last cable is removed
        return False


@asynccontextmanager
async def _connect(udid: str | None, host: str | None) -> AsyncGenerator[LockdownClient]:
    """Prefer a cable, then the saved address. The router can give a device another address, so search it last."""
    async with AsyncExitStack() as stack:
        lockdown = None
        if udid is not None and host is not None and not await _is_attached(udid):
            with contextlib.suppress(SupervisorError, *LOST):
                lockdown = await stack.enter_async_context(device.connect(udid, host=host))
        yield lockdown or await stack.enter_async_context(device.connect(udid))


async def stay_awake(lockdown: LockdownClient) -> None:
    """The other work can continue without this, so a problem here does not end it."""
    while True:
        with contextlib.suppress(*REPORTED):
            await awake.hold(lockdown)
        await asyncio.sleep(AWAKE_RETRY_SECONDS)


async def _end_if_silent() -> None:
    while True:
        before = traffic.total.bytes
        await asyncio.sleep(SILENCE_SECONDS)
        if traffic.total.bytes - before < SILENCE_BYTES:
            minutes = SILENCE_SECONDS // 60
            raise SupervisorError(f"The device sent no data for {minutes} minutes. Perhaps it waits for its passcode.")


async def _create(lockdown: LockdownClient, directory: Path, progress: backups.Progress) -> Path:
    backup = asyncio.create_task(backups.create(lockdown, directory, progress=progress))
    others: list[Coroutine[Any, Any, None]] = [stay_awake(lockdown), _end_if_silent()]
    helpers = [asyncio.create_task(work) for work in others]
    try:
        await asyncio.wait([backup, *helpers], return_when=asyncio.FIRST_COMPLETED)
        if backup.done():
            return backup.result()
        for helper in helpers:
            if helper.done():
                helper.result()
        raise AssertionError("A helper ended without a problem.")
    finally:
        for task in (backup, *helpers):
            task.cancel()
        await asyncio.gather(backup, *helpers, return_exceptions=True)


async def _attempt(
    udid: str | None,
    host: str | None,
    directory: Path,
    progress: backups.Progress,
    ask: Callable[[], None],
    *,
    notify: bool,
) -> Path:
    """`ask` runs when the device is found. `notify` is for a device that is not found."""
    connected = False
    try:
        async with _connect(udid, host) as lockdown:
            connected = True
            ask()
            return await _create(lockdown, directory, progress)
    except REPORTED:
        if notify and not connected:
            text = (
                f"The device does not answer. Unlock it near this computer. The next try is in {RETRY_MINUTES} minutes."
            )
            _notify("A backup is due", text)
        raise


def _is_time(notified: datetime | None, now: datetime) -> bool:
    return notified is None or now - notified > REMIND_AFTER


async def back_up(
    udid: str | None,
    host: str | None,
    directory: Path,
    versions: int = 0,
    progress: backups.Progress = backups.ignore_progress,
) -> Path:
    """Make one try. After a problem, systemd starts the next one.

    All tries of a due backup share one notification that the device does not answer, and one that asks for the
    passcode. The device can answer only at a later try, so the first does not replace the second.
    """
    before, start = last(), _now()
    same = before if before and (before.problem or before.ended is None) else Result(start)
    notify = _is_time(same.notified, start)
    result = Result(start, notified=start if notify else same.notified, asked=same.asked)
    save(result)

    def ask() -> None:
        nonlocal result
        if _is_time(result.asked, start):
            _notify("A backup starts", "Unlock the device and enter its passcode if it asks.")
            result = replace(result, notified=start, asked=start)
            save(result)

    try:
        backup = await _attempt(udid, host, directory, progress, ask, notify=notify)
        if versions:
            backups.keep_version(backup, versions)
    except asyncio.CancelledError:
        save(replace(result, ended=_now(), problem="The backup was stopped."))
        raise
    except REPORTED as error:
        save(replace(result, ended=_now(), problem=describe(error)))
        raise
    save(replace(result, ended=_now()))
    return backup


def describe_last(*, scheduled: bool) -> str:
    """One text about the last try for the user, or nothing."""
    result = last()
    if result is None:
        return ""
    start = f"{result.started:%Y-%m-%d %H:%M}"
    if result.ended is None:
        return f"An automatic backup started: {start}."
    if result.problem:
        again = f" It tries again every {RETRY_MINUTES} minutes." if scheduled else ""
        return f"The last automatic backup failed: {start}. {result.problem}{again}"
    minutes = max(1, round((result.ended - result.started).total_seconds() / 60))
    return f"The last automatic backup is complete: {start}, in {minutes} minute{'' if minutes == 1 else 's'}."
