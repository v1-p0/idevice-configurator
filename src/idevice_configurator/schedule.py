# ABOUTME: Switches automatic backups on and off with a systemd timer of the user.
# ABOUTME: There is one timer. Switching it on again replaces its settings.
import contextlib
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from idevice_configurator import automatic
from idevice_configurator.errors import SupervisorError
from idevice_configurator.private_files import replace

UNIT = "idevice-configurator-backup"

# Status 2 is a wrong command, so the next try would fail too. Status 130 is the usual one after SIGINT.
SERVICE = """[Unit]
Description=Back up an iPhone or iPad
StartLimitIntervalSec=0

[Service]
Type=oneshot
ExecStart={command}
Restart=on-failure
RestartSec={retry}min
RestartPreventExitStatus=2
KillSignal=SIGINT
SuccessExitStatus=130
"""
TIMER = """[Unit]
Description=Back up an iPhone or iPad on a schedule

[Timer]
OnCalendar={every}
Persistent=true

[Install]
WantedBy=timers.target
"""


WEEKLY = "Mon "


def calendar(kind: str, time: str) -> str:
    """The time for `enable`: each day or each Monday at `time`, like 20:00. "hourly" needs no time."""
    return kind if kind in ("", "hourly") else f"{WEEKLY if kind == 'weekly' else ''}*-*-* {time}:00"


def parts(every: str) -> tuple[str, str]:
    """The kind and the full hour of a schedule, or the schedule itself if it is another one from a terminal."""
    if every in ("daily", "weekly"):
        return every, "00:00"
    if match := re.fullmatch(rf"({WEEKLY})?\*-\*-\* (\d\d:00):00", every):
        return "weekly" if match[1] else "daily", match[2]
    return every, ""


def _quoted(argument: str) -> str:
    """One argument for ExecStart. systemd expands % and $, also inside quotes."""
    if "\n" in argument or "\r" in argument:
        raise SupervisorError("A line break is not allowed in the settings of a schedule.")
    try:
        argument.encode()
    except UnicodeEncodeError as error:
        raise SupervisorError("systemd accepts only names in UTF-8. Rename the folder of the backups.") from error
    for character, escaped in (("\\", "\\\\"), ('"', '\\"'), ("%", "%%"), ("$", "$$")):
        argument = argument.replace(character, escaped)
    return f'"{argument}"'


def _units() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd/user"


def _systemctl(*arguments: str) -> None:
    try:
        result = subprocess.run(["systemctl", "--user", *arguments], capture_output=True, text=True, check=False)  # noqa: S603, S607
    except FileNotFoundError as error:
        raise SupervisorError("Automatic backups need systemd.") from error
    if result.returncode:
        raise SupervisorError(f"systemctl failed: {result.stderr.strip()}")


def _switch_on(files: Mapping[Path, bytes]) -> None:
    for file, text in files.items():
        replace(file, text)
    _systemctl("daemon-reload")
    _systemctl("enable", "--now", f"{UNIT}.timer")


def _switch_off() -> None:
    try:
        _systemctl("disable", "--now", f"{UNIT}.timer")
    finally:
        for suffix in ("timer", "service"):
            (_units() / f"{UNIT}.{suffix}").unlink(missing_ok=True)
    _systemctl("daemon-reload")


def _command() -> str:
    """The path of this tool that also works later, when systemd starts it."""
    # An AppImage runs from a temporary mount. The variables can also come from another AppImage, such as a terminal.
    image, mount = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if image and mount and Path(sys.executable).is_relative_to(mount):
        return image
    # The command is next to the one that runs now. For python -m, it is next to Python.
    # A link comes before its target, because on NixOS an update removes the target.
    program = Path(sys.argv[0])
    name = "idevice-configurator.exe" if sys.platform == "win32" else "idevice-configurator"
    places = [path.with_name(name) for path in (program.absolute(), program.resolve(), Path(sys.executable))]
    return str(next((place for place in places if place.is_file()), places[0]))


def enable(arguments: Sequence[str], every: str) -> None:
    """Run this tool with `arguments` on the schedule `every`, in the format of systemd's OnCalendar.

    If systemd refuses it, the schedule from before stays on.
    """
    command = _command()
    service = SERVICE.format(command=" ".join(map(_quoted, [command, *arguments])), retry=automatic.RETRY_MINUTES)
    _quoted(every)
    units = _units()
    units.mkdir(parents=True, exist_ok=True)
    files = {
        units / f"{UNIT}.service": service.encode(),
        units / f"{UNIT}.timer": TIMER.format(every=every).encode(),
    }
    before = {file: file.read_bytes() for file in files if file.exists()}
    try:
        _switch_on(files)
    except SupervisorError, OSError:
        # The first error is the one to report.
        with contextlib.suppress(SupervisorError, OSError):
            if len(before) == len(files):
                _switch_on(before)
            else:
                _switch_off()
        raise


def current() -> str:
    """The schedule that is on, or nothing."""
    try:
        lines = (_units() / f"{UNIT}.timer").read_text(errors="replace").splitlines()
    except FileNotFoundError:
        return ""
    return next((line.removeprefix("OnCalendar=") for line in lines if line.startswith("OnCalendar=")), "")


def state() -> dict[str, str]:
    """What systemd says about the timer and its backup, or nothing if no schedule is on."""
    if not current():
        return {}
    names = {
        f"{UNIT}.timer": {"NextElapseUSecRealtime": "Next start", "LastTriggerUSec": "Last start"},
        f"{UNIT}.service": {"SubState": "Backup service", "NRestarts": "Tries after a problem"},
    }
    found = {"Timer": f"{UNIT}.timer"}
    for unit, properties in names.items():
        command = ["systemctl", "--user", "show", unit, *(f"--property={name}" for name in properties)]
        try:
            lines = subprocess.run(command, capture_output=True, text=True, check=False).stdout.splitlines()  # noqa: S603
        except FileNotFoundError:
            return {}
        values = dict(line.split("=", 1) for line in lines if "=" in line)
        found |= {title: values[name] for name, title in properties.items() if values.get(name)}
    if found.get("Backup service") == "dead":  # the word of systemd for a service that waits for its timer
        found["Backup service"] = "not running"
    return found


def disable() -> None:
    if not (_units() / f"{UNIT}.timer").exists():
        raise SupervisorError("Automatic backups are not switched on.")
    _systemctl("disable", "--now", f"{UNIT}.timer")
    _systemctl("stop", f"{UNIT}.service")  # it can run now, or wait for its next try
    for suffix in ("timer", "service"):
        (_units() / f"{UNIT}.{suffix}").unlink(missing_ok=True)
    _systemctl("daemon-reload")
    automatic.forget()
