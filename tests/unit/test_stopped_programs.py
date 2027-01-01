# ABOUTME: Tests that the app closes the pipes of an outside program that it stops.
# ABOUTME: An open pipe stays until the garbage collector runs, and Python then reports it at any later place.
import asyncio
import sys
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest

from idevice_configurator import ios_update, pictures, store
from idevice_configurator.errors import SupervisorError

# The second program keeps the pipe open for some seconds after the end of the first one.
# So the pipe is always open when the first program ends, and not only on a slow computer.
PROGRAM = """
import pathlib, subprocess, sys, time
subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(3)"], stdout=sys.stdout)
pathlib.Path(sys.argv[1]).touch()
time.sleep(60)
"""
start_program = asyncio.create_subprocess_exec


@pytest.fixture
def started(tmp_path: Path) -> Path:
    """This file exists when the program runs."""
    return tmp_path / "started"


@pytest.fixture
def processes(monkeypatch: pytest.MonkeyPatch, started: Path) -> list[asyncio.subprocess.Process]:
    """The processes that the app started. Each one runs the program above, in place of the real one."""
    found: list[asyncio.subprocess.Process] = []

    async def start(*_command: str, **options: Any) -> asyncio.subprocess.Process:
        found.append(await start_program(sys.executable, "-I", "-c", PROGRAM, str(started), **options))
        return found[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    return found


def assert_closed(process: asyncio.subprocess.Process) -> None:
    assert process.returncode is not None
    assert process.stdout is not None
    assert process.stdout.at_eof()


@pytest.mark.parametrize("work", [lambda: pictures.decode(b"", 200), lambda: store.search("notes")])
async def test_cancelled_work_closes_the_pipes_of_its_program(
    processes: list[asyncio.subprocess.Process], started: Path, work: Callable[[], Coroutine[Any, Any, object]]
) -> None:
    task = asyncio.create_task(work())
    while not started.exists():
        await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert_closed(processes[0])


async def test_an_update_that_takes_too_long_closes_the_pipe_of_its_program(
    monkeypatch: pytest.MonkeyPatch, processes: list[asyncio.subprocess.Process], tmp_path: Path
) -> None:
    monkeypatch.setattr(ios_update, "SECONDS_UNTIL_INSTALL", 1.5)
    with pytest.raises(SupervisorError, match="did not come back in time"):
        await ios_update.leave_recovery(tmp_path / "log")
    assert_closed(processes[0])
