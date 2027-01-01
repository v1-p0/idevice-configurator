# ABOUTME: End-to-end tests of `photos pull` with dates: it copies only the photos of that time.
# ABOUTME: The files keep the folders of the camera roll, as without dates.
from pathlib import Path

import photo_library
import pytest
from commands import run
from simulator import SimulatedIPhone


def copied(folder: Path) -> set[str]:
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


@pytest.mark.parametrize(
    ("dates", "names"),
    [
        (("--from", "2026-12-02"), {"101APPLE/IMG_0004.HEIC", "101APPLE/IMG_0004.MOV", "101APPLE/IMG_0004.AAE"}),
        (("--from", "2026-11-30", "--to", "2026-12-01"), {"101APPLE/IMG_0003.MOV", "100APPLE/IMG_0002.PNG"}),
        (("--to", "2025-07-01"), {"100APPLE/IMG_0001.JPG"}),
    ],
)
def test_only_the_photos_of_the_time_are_copied(
    iphone: SimulatedIPhone, tmp_path: Path, dates: tuple[str, ...], names: set[str]
) -> None:
    photo_library.fill(iphone.media)
    run("photos", "pull", tmp_path / "out", *dates)
    assert copied(tmp_path / "out/DCIM") == names


def test_existing_files_need_force_also_with_dates(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    photo_library.fill(iphone.media)
    target = tmp_path / "DCIM/100APPLE/IMG_0001.JPG"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"mine")
    assert "already exists" in run("photos", "pull", tmp_path, "--to", "2025-12-31", code=1).stderr
    assert target.read_bytes() == b"mine"
    run("photos", "pull", tmp_path, "--to", "2025-12-31", "--force")
    assert target.read_bytes() == b"old"


def test_a_time_without_photos_and_a_wrong_date_are_errors(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    photo_library.fill(iphone.media)
    out = tmp_path / "out"
    assert "No photos" in run("photos", "pull", out, "--from", "2027-01-01", code=1).stderr
    assert "2026-12-31" in run("photos", "pull", out, "--from", "31.12.2026", code=2).stderr
    assert not out.exists()
