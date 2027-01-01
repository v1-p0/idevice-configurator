# ABOUTME: Moves the data of the user from the folders of the former name, iphone-supervisor.
# ABOUTME: Both programs do this before they read any data. It never mixes or replaces folders.
import os
from pathlib import Path

from idevice_configurator.errors import SupervisorError

FORMER = "iphone-supervisor"
CURRENT = "idevice-configurator"
TIMER = f"{FORMER}-backup.timer"


def _place(variable: str, usual: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / usual)


def move() -> list[str]:
    """Give the former folders their current name. Returns what the user must know or do.

    An error stops the program, because without its identities it would look as if they are lost.
    """
    data, config = _place("XDG_DATA_HOME", ".local/share"), _place("XDG_CONFIG_HOME", ".config")
    notices: list[str] = []
    for place in (data, config, _place("XDG_STATE_HOME", ".local/state"), _place("XDG_CACHE_HOME", ".cache")):
        former, current = place / FORMER, place / CURRENT
        if not former.exists():
            continue
        if current.exists():
            # Only the data folder has files that nobody can replace. The other ones need no attention.
            if place == data:
                notices.append(
                    f"There are two folders with identities and tokens. This app uses only {current}. "
                    f"Move the files that you need from {former}, then delete it."
                )
            continue
        try:
            former.rename(current)
        except FileNotFoundError:
            continue  # the other program moved it at the same time
        except OSError as error:
            raise SupervisorError(
                f"Cannot move {former} to {current}: {error.strerror}. Close {FORMER}, or move the folder yourself."
            ) from error
    # systemd makes this link when it switches the timer on.
    if (config / "systemd/user/timers.target.wants" / TIMER).is_symlink():
        notices.append(
            f"The automatic backups still use the former name. Run 'systemctl --user disable --now {TIMER}', "
            "then switch them on again with 'backup schedule'."
        )
    return notices
