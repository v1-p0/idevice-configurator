# ABOUTME: Reads and copies the photos of the simulated iPhone through the real connection.
# ABOUTME: A copy must never replace or hide another photo that has the same name.
from datetime import datetime
from pathlib import Path

import photo_library
import pytest
from simulator import SimulatedIPhone

from idevice_configurator import device, device_files, photos
from idevice_configurator.errors import SupervisorError


async def copy(names: set[str], destination: Path) -> photos.Copied:
    async with device.connect() as lockdown, device_files.open_files(lockdown, None) as afc:
        chosen = [photo for photo in await photos.find(afc) if photo.name in names]
        assert len(chosen) >= len(names)
        return await photos.copy(afc, chosen, destination)


async def test_the_newest_photo_is_first_and_has_all_its_files(iphone: SimulatedIPhone) -> None:
    photo_library.fill(iphone.media, b"small picture")
    (iphone.media / "DCIM/.MISC").mkdir()
    async with device.connect() as lockdown, device_files.open_files(lockdown, None) as afc:
        found = await photos.find(afc)
        assert [(photo.name, photo.kind) for photo in found] == [
            ("IMG_0004.HEIC", "live"),
            ("IMG_0003.MOV", "video"),
            ("IMG_0002.PNG", "screenshot"),
            ("IMG_0001.JPG", "photo"),
        ]
        assert found[0].taken == datetime(2026, 12, 24, 18, 0)
        assert found[0].size == len(b"still" + b"motion" + b"edit")
        assert await photos.thumbnail(afc, found[0].path) == b"small picture"


async def test_a_device_without_photos_or_thumbnails(iphone: SimulatedIPhone) -> None:
    async with device.connect() as lockdown, device_files.open_files(lockdown, None) as afc:
        assert await photos.find(afc) == []
        photo_library.fill(iphone.media)
        assert await photos.thumbnail(afc, "/DCIM/101APPLE/IMG_0004.HEIC") == b""


async def test_a_second_copy_leaves_the_files_that_are_there(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    photo_library.fill(iphone.media)
    out = tmp_path / "out"
    assert await copy({"IMG_0004.HEIC"}, out) == (3, 0, [])
    assert {path.name: path.read_bytes() for path in out.iterdir()} == {
        "IMG_0004.HEIC": b"still",
        "IMG_0004.MOV": b"motion",
        "IMG_0004.AAE": b"edit",
    }
    assert datetime.fromtimestamp((out / "IMG_0004.HEIC").stat().st_mtime) == datetime(2026, 12, 24, 18, 0)
    assert await copy({"IMG_0004.HEIC", "IMG_0001.JPG"}, out) == (1, 3, [])


async def test_photos_with_the_same_name_are_both_copied(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    photo_library.add(iphone.media, "100APPLE/IMG_1.HEIC", datetime(2026, 1, 1), b"first one")
    photo_library.add(iphone.media, "101APPLE/IMG_1.HEIC", datetime(2026, 2, 1), b"second")
    photo_library.add(iphone.media, "101APPLE/IMG_1.MOV", datetime(2026, 2, 1), b"motion")
    (tmp_path / "IMG_1.MOV").write_bytes(b"a file of the user")
    assert await copy({"IMG_1.HEIC"}, tmp_path) == (3, 0, [])
    contents = {path.name: path.read_bytes() for path in tmp_path.glob("IMG*")}
    # The files of a Live Photo keep a common name.
    assert contents == {
        "IMG_1.MOV": b"a file of the user",
        "IMG_1 (101APPLE).HEIC": b"second",
        "IMG_1 (101APPLE).MOV": b"motion",
        "IMG_1.HEIC": b"first one",
    }


async def test_a_copy_never_replaces_a_file(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    photo_library.add(iphone.media, "100APPLE/IMG_1.HEIC", datetime(2026, 1, 1), b"photo")
    mine = [tmp_path / "IMG_1.HEIC", tmp_path / "IMG_1 (100APPLE).HEIC"]
    for file in mine:
        file.write_bytes(b"not the photo")
    with pytest.raises(SupervisorError, match="already exists"):
        await copy({"IMG_1.HEIC"}, tmp_path)
    assert [file.read_bytes() for file in mine] == [b"not the photo"] * 2


async def test_a_photo_that_the_device_refuses_does_not_stop_the_copy(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    photo_library.fill(iphone.media)
    iphone.unreadable.add("IMG_0003.MOV")
    result = await copy({"IMG_0003.MOV", "IMG_0001.JPG"}, tmp_path)
    assert result == (1, 0, ["/DCIM/101APPLE/IMG_0003.MOV"])
    assert [path.name for path in tmp_path.glob("*IMG*")] == ["IMG_0001.JPG"]
