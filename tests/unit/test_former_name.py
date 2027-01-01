# ABOUTME: Tests of the move of the user's data from the folders of the former name, iphone-supervisor.
# ABOUTME: These folders hold identities and unlock tokens, which nobody can replace, so nothing may be lost or mixed.
from pathlib import Path

import pytest
from system import is_private

from idevice_configurator import former_name, private_files
from idevice_configurator.errors import SupervisorError

PLACES = ("data", "config", "state", "cache")


def test_all_the_folders_move_with_their_content_and_permissions(home: Path) -> None:
    for place in PLACES:
        folder = home / place / "iphone-supervisor/inside"
        folder.mkdir(parents=True, mode=0o700)
        private_files.replace(folder / "file", place.encode())
    assert former_name.move() == []
    for place in PLACES:
        assert [path.name for path in (home / place).iterdir()] == ["idevice-configurator"]
        file = home / place / "idevice-configurator/inside/file"
        assert file.read_bytes() == place.encode()
        assert is_private(file)
        assert is_private(file.parent)
    assert former_name.move() == []


def test_without_former_folders_nothing_appears(home: Path) -> None:
    assert former_name.move() == []
    assert list(home.iterdir()) == []


def test_without_the_variables_the_usual_folders_move(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DATA", "CONFIG", "STATE", "CACHE"):
        monkeypatch.delenv(f"XDG_{name}_HOME")
    places = (".local/share", ".config", ".local/state", ".cache")
    for place in places:
        (home / place / "iphone-supervisor").mkdir(parents=True)
    assert former_name.move() == []
    assert all((home / place / "idevice-configurator").is_dir() for place in places)


def test_two_folders_with_data_are_not_mixed(home: Path) -> None:
    former, current = home / "data/iphone-supervisor", home / "data/idevice-configurator"
    for folder in (former, current):
        folder.mkdir(parents=True)
        (folder / "file").write_text(folder.name)
    notices = former_name.move()
    assert len(notices) == 1
    assert str(former) in notices[0]
    assert str(current) in notices[0]
    assert (former / "file").read_text() == "iphone-supervisor"
    assert (current / "file").read_text() == "idevice-configurator"


def test_a_folder_that_cannot_move_is_an_error(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    former = home / "data/iphone-supervisor"
    former.mkdir(parents=True)

    def refuse(*_: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "rename", refuse)
    with pytest.raises(SupervisorError, match=r"Cannot move .*Permission denied"):
        former_name.move()
    assert former.is_dir()


def test_another_program_can_move_the_folder_at_the_same_time(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    former = home / "data/iphone-supervisor"
    former.mkdir(parents=True)
    rename = Path.rename

    def rename_twice(path: Path, target: Path) -> Path:
        rename(path, target)
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", rename_twice)
    assert former_name.move() == []
    assert (home / "data/idevice-configurator").is_dir()


def test_automatic_backups_of_the_former_name_give_a_notice(home: Path) -> None:
    unit = home / "config/systemd/user/iphone-supervisor-backup.timer"
    link = unit.parent / "timers.target.wants" / unit.name
    link.parent.mkdir(parents=True)
    unit.touch()
    assert former_name.move() == []
    link.symlink_to(unit)
    notices = former_name.move()
    assert len(notices) == 1
    assert "systemctl --user disable --now iphone-supervisor-backup.timer" in notices[0]
    assert "backup schedule" in notices[0]
