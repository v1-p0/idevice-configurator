# ABOUTME: Tests that Cancel during the copy of a finished backup waits for the copy, which a thread makes.
# ABOUTME: Without the wait, the next backup could change the files while they are copied.
import threading
from concurrent.futures import Future
from pathlib import Path

import pytest
from backup_factory import create_backup
from simulator import SimulatedIPhone

from idevice_configurator import backups
from idevice_configurator.device import Target
from idevice_configurator.gui.background import Background
from idevice_configurator.gui.controller import back_up


def test_cancel_waits_for_the_copy(iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    create_backup(iphone.backup_source, [])
    copying, go_on = threading.Event(), threading.Event()
    keep_version = backups.keep_version

    def slow_copy(backup: Path, limit: int) -> Path:
        copying.set()
        assert go_on.wait(timeout=10)
        return keep_version(backup, limit)

    monkeypatch.setattr(backups, "keep_version", slow_copy)
    background = Background()
    work = back_up(Target(iphone.udid), tmp_path / "backups", 2, backups.ignore_progress)
    future: Future[Path] = background.submit(work)
    try:
        assert copying.wait(timeout=10)
        background.cancel(future)
        background.cancel(future)
        with pytest.raises(TimeoutError):
            future.result(timeout=0.3)
    finally:
        go_on.set()
    assert future.result(timeout=10) == tmp_path / "backups" / iphone.udid
    background.close()
    assert len(list((tmp_path / "backups").iterdir())) == 2
