# ABOUTME: End-to-end tests of the commands that copy files and photos: they replace a file only with --force.
# ABOUTME: Without it, a wrong destination would destroy a file of the user or on the device.
import os
import subprocess
import sys
from pathlib import Path

import pytest
from backup_factory import app_files, create_backup
from commands import COMMAND, run
from simulator import COLON, SimulatedIPhone

from idevice_configurator import local_names


@pytest.fixture
def media(iphone: SimulatedIPhone) -> Path:
    (iphone.media / "DCIM/100APPLE").mkdir(parents=True)
    (iphone.media / "DCIM/100APPLE/a.heic").write_bytes(b"photo")
    return iphone.media


def test_a_local_file_is_replaced_only_with_force(media: Path, tmp_path: Path) -> None:
    target = tmp_path / "a.heic"
    target.write_bytes(b"mine")
    for destination in (target, tmp_path):  # as a file name, and as the folder that has the file
        assert "already exists" in run("files", "pull", "/DCIM/100APPLE/a.heic", destination, code=1).stderr
        assert target.read_bytes() == b"mine"
    run("files", "pull", "/DCIM/100APPLE/a.heic", target, "--force")
    assert target.read_bytes() == b"photo"
    assert media.is_dir()


@pytest.mark.usefixtures("media")
def test_a_file_can_get_another_name(tmp_path: Path) -> None:
    run("files", "pull", "/DCIM/100APPLE/a.heic", tmp_path / "b.heic")
    assert [path.name for path in tmp_path.glob("*.heic")] == ["b.heic"]


@pytest.mark.parametrize("command", [("photos", "pull"), ("files", "pull", "/DCIM"), ("files", "pull", "/")])
def test_a_folder_is_merged_only_with_force(media: Path, tmp_path: Path, command: tuple[str, ...]) -> None:
    out = tmp_path / "out"
    run(*command, out)
    (copy,) = out.rglob("a.heic")
    assert copy.relative_to(out) == Path("DCIM/100APPLE/a.heic")
    copy.write_bytes(b"edited")
    (copy.parent / "mine.txt").write_bytes(b"mine")
    (media / "DCIM/100APPLE/b.heic").write_bytes(b"second")

    assert "already exists" in run(*command, out, code=1).stderr
    assert {path.name for path in copy.parent.iterdir()} == {"a.heic", "mine.txt"}
    assert copy.read_bytes() == b"edited"

    run(*command, out, "--force")
    files = {path.name: path.read_bytes() for path in copy.parent.iterdir()}
    assert files == {"a.heic": b"photo", "b.heic": b"second", "mine.txt": b"mine"}
    assert not list(out.glob(".partial*"))


def test_a_file_on_the_device_is_replaced_only_with_force(media: Path, tmp_path: Path) -> None:
    source = tmp_path / "a.heic"
    source.write_bytes(b"other")
    photo = media / "DCIM/100APPLE/a.heic"
    for destination in ("/DCIM/100APPLE/a.heic", "/DCIM/100APPLE"):
        assert "already has" in run("files", "push", source, destination, code=1).stderr
        assert photo.read_bytes() == b"photo"
    run("files", "push", source, "/DCIM/100APPLE", "--force")
    assert photo.read_bytes() == b"other"


def test_a_folder_on_the_device_is_merged_only_with_force(media: Path, tmp_path: Path) -> None:
    source = tmp_path / "100APPLE"
    source.mkdir()
    (source / "c.heic").write_bytes(b"third")
    assert "already has" in run("files", "push", source, "/DCIM", code=1).stderr
    run("files", "push", source, "/DCIM", "--force")
    assert {path.name for path in (media / "DCIM/100APPLE").iterdir()} == {"a.heic", "c.heic"}


def test_the_current_folder_is_copied_under_its_own_name(
    media: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "holiday"
    source.mkdir()
    (source / "d.heic").write_bytes(b"fourth")
    monkeypatch.chdir(source)
    run("files", "push", ".", "/DCIM")
    assert (media / "DCIM/holiday/d.heic").read_bytes() == b"fourth"


def test_crash_reports_replace_files_only_with_force(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    del iphone
    out = tmp_path / "out"
    run("crashes", "pull", out)
    reports = [path for path in out.rglob("*") if path.is_file()]
    assert reports
    reports[0].write_bytes(b"mine")
    assert "already exists" in run("crashes", "pull", out, code=1).stderr
    assert reports[0].read_bytes() == b"mine"
    run("crashes", "pull", out, "--force")
    assert reports[0].read_bytes() != b"mine"


@pytest.mark.parametrize(
    ("command", "option"),
    [
        (("home-screen", "save", "FILE"), "--force"),
        (("profile", "kiosk", "com.example.app", "--output", "FILE"), "--force"),
        # Here --force names a restriction.
        (("profile", "restrictions", "--deny", "allowCamera", "--output", "FILE"), "--replace"),
    ],
)
def test_a_command_with_one_output_replaces_it_only_with_an_option(
    iphone: SimulatedIPhone, tmp_path: Path, command: tuple[str, ...], option: str
) -> None:
    del iphone
    file = tmp_path / "file"
    words = [str(file) if word == "FILE" else word for word in command]
    file.write_bytes(b"mine")
    assert "already exists" in run(*words, code=1).stderr
    assert file.read_bytes() == b"mine"
    run(*words, option)
    assert b"plist" in file.read_bytes()


def test_an_extract_replaces_files_only_with_force(tmp_path: Path) -> None:
    backup, out = create_backup(tmp_path / "b", app_files()), tmp_path / "out"
    run("backup", "extract", backup, out, "--domain", "MediaDomain")
    run("backup", "extract", backup, out, "--domain", "HomeDomain")  # another part, so nothing is replaced
    (photo,) = out.rglob("dinner.jpg")
    before = photo.read_bytes()
    photo.write_bytes(b"mine")
    others = [path for path in out.rglob("*") if path.is_file() and path != photo]
    others[0].unlink()
    assert "already exists" in run("backup", "extract", backup, out, code=1).stderr
    assert photo.read_bytes() == b"mine"
    assert not others[0].exists()  # the command stops before it writes
    run("backup", "extract", backup, out, "--force")
    assert photo.read_bytes() == before
    assert others[0].exists()


def test_an_export_replaces_files_only_with_force(tmp_path: Path) -> None:
    backup, output, files = create_backup(tmp_path / "b", app_files()), tmp_path / "chat.jsonl", tmp_path / "files"
    command = ("whatsapp", "export", backup, output, "--files", files)
    run(*command)
    (copy,) = [path for path in files.rglob("*") if path.is_file()]
    before = copy.read_bytes()
    copy.write_bytes(b"mine")
    assert "already exists" in run(*command, code=1).stderr
    output.unlink()
    assert "already exists" in run(*command, code=1).stderr
    assert not output.exists()
    assert copy.read_bytes() == b"mine"
    run(*command, "--force")
    run(*command, "--force")
    assert copy.read_bytes() == before
    assert output.stat().st_size


def test_a_path_through_a_link_names_the_file_that_the_system_opens(media: Path, tmp_path: Path) -> None:
    (tmp_path / "real/sub").mkdir(parents=True)
    (tmp_path / "work").mkdir()
    (tmp_path / "work/link").symlink_to(tmp_path / "real/sub")
    (tmp_path / "real/notes.txt").write_bytes(b"wanted")
    (tmp_path / "work/notes.txt").write_bytes(b"other")
    # Linux follows the link before it goes to the parent folder. Windows only shortens the text of the path.
    folder, content = ("work", b"other") if sys.platform == "win32" else ("real", b"wanted")
    run("files", "push", f"{tmp_path}/work/link/../notes.txt", "/")
    assert (media / "notes.txt").read_bytes() == content
    run("files", "push", f"{tmp_path}/work/link/..", "/")
    assert (media / folder / "notes.txt").read_bytes() == content


def test_a_name_that_windows_does_not_allow_loses_no_file(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    folder = iphone.media / "Recordings"
    folder.mkdir()
    (folder / f"12{COLON}30.txt").write_bytes(b"content")
    (tmp_path / "out").mkdir()
    if sys.platform == "win32":
        assert "12:30.txt" in run("files", "pull", "/Recordings", tmp_path / "out", code=1).stderr
        assert [*(tmp_path / "out").iterdir()] == []
    else:
        run("files", "pull", "/Recordings", tmp_path / "out")
        assert (tmp_path / "out/Recordings/12:30.txt").read_bytes() == b"content"
    run("files", "pull", "/Recordings/12:30.txt", tmp_path / "out")
    assert (tmp_path / "out" / local_names.local("12:30.txt")).read_bytes() == b"content"


def test_crash_reports_can_go_into_a_folder_with_other_files(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    del iphone
    (tmp_path / "out").mkdir()
    (tmp_path / "out/.directory").write_bytes(b"mine")
    run("crashes", "pull", tmp_path / "out")
    assert (tmp_path / "out/.directory").read_bytes() == b"mine"
    assert len([path for path in (tmp_path / "out").rglob("*") if path.is_file()]) > 1
    assert not [*(tmp_path / "out").glob(".partial*")]


# Windows can open "absent/..", because it only shortens the text of the path.
@pytest.mark.parametrize("source", ["absent/a", "file/a"] if sys.platform == "win32" else ["absent/..", "file/.."])
def test_a_path_that_the_system_cannot_open_is_not_copied(media: Path, tmp_path: Path, source: str) -> None:
    (tmp_path / "file").write_bytes(b"private")
    before = {*media.rglob("*")}
    error = run("files", "push", f"{tmp_path}/{source}", "/", code=1).stderr
    assert ("cannot find the path" if sys.platform == "win32" else "directory") in error
    assert {*media.rglob("*")} == before


def test_an_output_can_be_a_pipe_or_a_link(tmp_path: Path) -> None:
    command = ("profile", "kiosk", "com.example.app", "--output")
    assert "com.example.app" in run(*command, "/dev/stdout").stdout
    assert "com.example.app" in run(*command, "/dev/stdout", "--force").stdout
    link, file = tmp_path / "link", tmp_path / "file"
    file.write_bytes(b"mine")
    link.symlink_to(file)
    run(*command, link, "--force")
    assert link.is_symlink()
    assert b"com.example.app" in file.read_bytes()


@pytest.mark.usefixtures("media")
def test_a_link_without_a_target_is_replaced_only_with_force(tmp_path: Path) -> None:
    link = tmp_path / "a.heic"
    link.symlink_to(tmp_path / "absent")
    assert "already exists" in run("files", "pull", "/DCIM/100APPLE/a.heic", tmp_path, code=1).stderr
    assert link.is_symlink()


def test_a_crash_report_that_cannot_be_read_leaves_no_file(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    (iphone.crashes / "bad.ips").write_bytes(b"report")
    iphone.unreadable = {"bad.ips"}
    result = run("crashes", "pull", tmp_path / "out")
    assert result.stderr == "Not readable: /bad.ips\n"
    assert not (tmp_path / "out/bad.ips").exists()
    (tmp_path / "out/bad.ips").write_bytes(b"earlier")
    run("crashes", "pull", tmp_path / "out", "--force")
    assert (tmp_path / "out/bad.ips").read_bytes() == b"earlier"
    iphone.unreadable = {path.name for path in iphone.crashes.rglob("*")}
    assert "None of the crash reports" in run("crashes", "pull", tmp_path / "other", code=1).stderr


def test_an_output_to_the_terminal_can_go_to_a_file(tmp_path: Path) -> None:
    file = tmp_path / "all.log"
    file.write_bytes(b"first\n")
    for stream in ("stdout", "stderr", "fd/1"):
        for option in ([], ["--force"]):
            command = [COMMAND, "profile", "kiosk", "com.example.app", "--output", f"/dev/{stream}", *option]
            with file.open("r+b") as output:  # like > in a shell, with other commands before and after
                output.write(b"first\n")
                output.flush()
                subprocess.run(command, stdout=output, stderr=output, check=True)
                output.seek(0, os.SEEK_CUR)
                os.write(output.fileno(), b"last\n")
            content = file.read_bytes()
            assert content.startswith(b"first\n<?xml")
            assert content.endswith(b"</plist>\nlast\n")


def test_the_error_names_the_file_and_not_a_temporary_one(tmp_path: Path) -> None:
    folder = tmp_path / "absent"
    error = run("profile", "kiosk", "com.example.app", "--output", folder / "a.mobileconfig", "--force", code=1).stderr
    assert "a.mobileconfig" in error
    assert ".partial" not in error
