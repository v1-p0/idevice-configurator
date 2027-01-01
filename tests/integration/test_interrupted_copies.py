# ABOUTME: Integration tests of copies that fail before their end, against the simulated device and a full disk.
# ABOUTME: An incomplete file must not stay, because it looks complete and blocks the next try.
import tempfile
from pathlib import Path
from typing import Any

import pytest
from backup_factory import app_files, create_backup
from full_disk import full_disk
from pymobiledevice3.exceptions import PyMobileDevice3Exception
from pymobiledevice3.services.afc import AfcService
from simulator import SimulatedIPhone
from system import NO_SUCH_FILE, other_file_system

from idevice_configurator import device, device_files, device_tools, exports, identity, passcode, supervision
from idevice_configurator.backup_reader import Backup
from idevice_configurator.errors import SupervisorError
from idevice_configurator.gui import features


@pytest.mark.parametrize("source", ["DCIM/a.heic", "DCIM", "DCIM/"])
async def test_a_failed_copy_from_the_device_can_be_repeated(
    iphone: SimulatedIPhone, tmp_path: Path, source: str
) -> None:
    (iphone.media / "DCIM").mkdir()
    (iphone.media / "DCIM/a.heic").write_bytes(b"photo")
    iphone.unreadable = {"a.heic"}
    folder = tmp_path / "copies"
    async with device.connect() as lockdown, device_files.open_files(lockdown, None) as afc:
        with pytest.raises(PyMobileDevice3Exception):
            await device_files.pull(afc, source, folder)
        assert list(folder.iterdir()) == []
        iphone.unreadable = set()
        target = await device_files.pull(afc, source, folder)
    assert target == folder / Path(source).name
    (copy,) = folder.rglob("*.heic")
    assert copy.read_bytes() == b"photo"
    assert [path.name for path in folder.iterdir()] == [target.name]


def test_a_failed_export_leaves_no_file(tmp_path: Path) -> None:
    with full_disk(), pytest.raises(OSError, match="too large"):
        exports.write_new_private_file(tmp_path / "messages.csv", b"many messages")
    assert list(tmp_path.iterdir()) == []


async def test_a_failed_write_keeps_the_earlier_token_and_no_part_of_the_other(
    iphone: SimulatedIPhone, home: Path
) -> None:
    supervisor = identity.create("home", "Home")
    async with device.connect() as lockdown:
        await supervision.supervise(lockdown, supervisor)
        token = await passcode.save_token(lockdown, supervisor)
        iphone.unlock_token = b"another token"
        with full_disk(), pytest.raises(OSError, match="too large"):
            await passcode.save_token(lockdown, supervisor)
    assert list(token.parent.iterdir()) == [token]
    assert token.read_bytes() == b"unlock-token"
    assert token.is_relative_to(home)


def test_a_failed_export_of_files_can_be_repeated(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "b", app_files())
    output, files = tmp_path / "chat.jsonl", tmp_path / "files"
    (files / "AppDomainGroup-group.net.whatsapp.WhatsApp.shared").mkdir(parents=True)
    blocker = files / "AppDomainGroup-group.net.whatsapp.WhatsApp.shared/Message"
    blocker.write_text("a file where a folder must be")
    with pytest.raises(OSError, match=r"exists|directory"):
        exports.export(backup, "", "whatsapp", output, files)
    blocker.unlink()
    assert exports.export(backup, "", "whatsapp", output, files, replace=True).copied == 1


def test_a_failed_extract_leaves_no_cut_file(tmp_path: Path) -> None:
    directory = create_backup(tmp_path / "b", app_files())
    with (
        Backup.open(directory, "") as backup,
        full_disk(),
        pytest.raises(OSError, match="too large"),
    ):
        backup.extract(tmp_path / "out", "MediaDomain")
    assert not [path for path in (tmp_path / "out").rglob("*") if path.is_file()]


async def test_a_folder_on_another_file_system_gets_the_files(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    (iphone.media / "DCIM").mkdir()
    (iphone.media / "DCIM/a.heic").write_bytes(b"photo")
    shared = other_file_system(tmp_path)
    if shared is None:
        pytest.skip("this computer has only one file system")
    with tempfile.TemporaryDirectory(dir=shared) as other:
        (tmp_path / "DCIM").symlink_to(other)
        async with device.connect() as lockdown, device_files.open_files(lockdown, None) as afc:
            await device_files.pull(afc, "/DCIM", tmp_path, replace=True)
        assert [(path.name, path.read_bytes()) for path in Path(other).iterdir()] == [("a.heic", b"photo")]


async def test_a_file_that_appears_during_the_copy_is_not_replaced(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (iphone.media / "a.heic").write_bytes(b"photo")
    copy = AfcService.pull

    async def slow_copy(self: AfcService, *arguments: Any, **options: Any) -> None:
        await copy(self, *arguments, **options)
        (tmp_path / "a.heic").write_bytes(b"mine")

    monkeypatch.setattr(AfcService, "pull", slow_copy)
    async with device.connect() as lockdown, device_files.open_files(lockdown, None) as afc:
        with pytest.raises(SupervisorError, match="already exists"):
            await device_files.pull(afc, "/a.heic", tmp_path)
    assert (tmp_path / "a.heic").read_bytes() == b"mine"


async def test_a_failed_copy_to_the_device_can_be_repeated(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    folder = tmp_path / "songs"
    folder.mkdir()
    (folder / "a").write_bytes(b"first")
    (folder / "b").symlink_to(folder / "missing")
    async with device.connect() as lockdown, device_files.open_files(lockdown, None) as afc:
        with pytest.raises(OSError, match=NO_SUCH_FILE):
            await device_files.push(afc, folder, "/")
        assert not (iphone.media / "songs").exists()
        (folder / "b").unlink()
        await device_files.push(afc, folder, "/")
    assert (iphone.media / "songs/a").read_bytes() == b"first"


@pytest.mark.parametrize("password", ["", "secret"])
def test_an_attachment_that_cannot_be_read_does_not_stop_the_export(tmp_path: Path, password: str) -> None:
    directory = create_backup(tmp_path / "b", app_files(), password)
    output, files = tmp_path / "chat.jsonl", tmp_path / "files"
    whole = exports.export(directory, password, "whatsapp", output, files)
    (copy,) = [path for path in files.rglob("*") if path.is_file()]
    domain, _, path = copy.relative_to(files).as_posix().partition("/")
    with Backup.open(directory, password) as backup:
        (file_id,) = backup.manifest.execute(
            "SELECT fileID FROM Files WHERE domain = ? AND relativePath = ?", (domain, path)
        ).fetchone()
    blob = directory / file_id[:2] / file_id
    if password:
        blob.write_bytes(b"cut")
    else:
        blob.unlink()
    output, files = tmp_path / "again.jsonl", tmp_path / "others"
    result = exports.export(directory, password, "whatsapp", output, files)
    assert (result.records, result.copied, result.missing) == (whole.records, 0, whole.missing)
    assert result.damaged == (f"{domain}/{path}",)
    assert output.is_file()


async def test_a_failed_copy_of_the_layout_leaves_no_cut_file(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    file = tmp_path / "home-screen.plist"
    with full_disk(), pytest.raises(OSError, match="too large"):
        await features.save_home_screen(device.Target(iphone.udid), file)
    assert not file.exists()


async def test_a_full_disk_stops_the_copy_of_the_crash_reports(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    (iphone.crashes / "app.ips").write_bytes(b"a long report" * 1000)
    async with device.connect() as lockdown:
        # The simulated device also writes a small report.
        with full_disk(1000), pytest.raises(OSError, match="too large"):
            await device_tools.pull_crashes(lockdown, tmp_path / "out")
    assert [*(tmp_path / "out").iterdir()] == []


async def test_a_crash_report_that_disappears_is_named(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    (iphone.crashes / "good.ips").write_bytes(b"report")
    (iphone.crashes / "gone.ips").symlink_to(tmp_path / "absent")  # it is in the list, but it has no details
    async with device.connect() as lockdown:
        assert await device_tools.pull_crashes(lockdown, tmp_path / "out") == ["/gone.ips"]
    assert (tmp_path / "out/good.ips").read_bytes() == b"report"
