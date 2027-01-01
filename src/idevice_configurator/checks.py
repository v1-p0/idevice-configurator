# ABOUTME: The checks before a large change of a device, and the checks of the backup that such a change needs.
# ABOUTME: A failed check stops the change. A value that cannot be read is a warning, never a pass.
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from idevice_configurator.backup_reader import is_encrypted, read_plist


class State(StrEnum):
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"


@dataclass(frozen=True)
class Check:
    state: State
    text: str


def passed(text: str) -> Check:
    return Check(State.PASSED, text)


def warning(text: str) -> Check:
    return Check(State.WARNING, text)


def failed(text: str) -> Check:
    return Check(State.FAILED, text)


def failures(checks: list[Check]) -> str:
    return " ".join(check.text for check in checks if check.state == State.FAILED)


def version_key(version: str) -> tuple[int, ...] | None:
    """For comparison, because as text 18.10 comes before 18.9."""
    parts = version.split(".")
    return tuple(int(part) for part in parts) if all(part.isdecimal() for part in parts) else None


def check_backup(backup: Path) -> list[Check]:
    """If the backup is complete and has all the data."""
    status = backup / "Status.plist"
    state = read_plist(status).get("SnapshotState") if status.is_file() else None
    if state == "finished":
        complete = passed("The backup is complete.")
    elif state is None:
        complete = warning("The backup does not say if it is complete.")
    else:
        complete = failed("The backup is not complete. Make it again.")
    if is_encrypted(backup):
        return [complete, passed("The backup is encrypted, so it has the saved passwords and the Health data.")]
    return [complete, warning("The backup is not encrypted, so it has no saved passwords and no Health data.")]
