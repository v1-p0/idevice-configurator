# ABOUTME: Replaces the standard streams that a caller closed or that do not exist, so that writing never fails.
# ABOUTME: The command-line tool and the desktop app call this first.
import os
import sys


def open_closed_streams() -> None:
    """A caller can close the standard streams. Python then has None for them, or gives their numbers to other files."""
    sys.stdin = sys.stdin or open(os.devnull, encoding="utf-8")  # noqa: SIM115
    sys.stdout = sys.stdout or open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    sys.stderr = sys.stderr or open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
