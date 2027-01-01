# ABOUTME: Unit tests for the names of files from a device or a backup on this computer.
# ABOUTME: iOS allows characters that have a special meaning in a path of Windows.
import sys
from pathlib import Path

import pytest
from backup_factory import BackupFile, create_backup

from idevice_configurator import local_names
from idevice_configurator.backup_reader import Backup


@pytest.mark.parametrize(
    ("name", "windows"),
    [
        ("IMG_0001.JPG", "IMG_0001.JPG"),
        ("Nováková 😀", "Nováková 😀"),
        ("12:30.txt", "12%3A30.txt"),  # a colon starts the name of a hidden stream
        ("..\\..\\evil", "..%5C..%5Cevil"),
        ("a\nb", "a%0Ab"),
        ('<a>|"b"?*', "%3Ca%3E%7C%22b%22%3F%2A"),
        ("dot.", "dot%2E"),  # Windows removes a dot and a space at the end
        ("space ", "space%20"),
        ("nul.txt", "%6Eul.txt"),  # the names of devices
        ("COM1", "%43OM1"),
        ("..", ".."),
        (".", "."),
    ],
)
def test_a_name_becomes_valid_on_windows(name: str, windows: str) -> None:
    assert local_names.for_windows(name) == windows
    assert local_names.local(name) == (windows if sys.platform == "win32" else name)


def test_a_file_of_a_backup_keeps_its_content_under_a_valid_name(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "b", [BackupFile("HomeDomain", "Library/12:30 a.txt", b"content")])
    with Backup.open(backup, "") as opened:
        assert opened.extract(tmp_path / "out", None) == 1
    (file,) = (path for path in (tmp_path / "out").rglob("*") if path.is_file())
    assert file.name == local_names.local("12:30 a.txt")
    assert file.read_bytes() == b"content"
