# ABOUTME: Checks how the files in the camera roll become photos: Live Photos, edits, videos and screenshots.
# ABOUTME: It needs no device, because it works on the paths only.
from datetime import datetime

from idevice_configurator.photos import Photo, formats, group


def test_the_files_of_a_live_photo_are_one_entry() -> None:
    files = ["/DCIM/100APPLE/IMG_1.MOV", "/DCIM/100APPLE/IMG_1.AAE", "/DCIM/100APPLE/IMG_1.HEIC"]
    (entry,) = group(files)
    assert entry == ("live", ("/DCIM/100APPLE/IMG_1.HEIC", "/DCIM/100APPLE/IMG_1.AAE", "/DCIM/100APPLE/IMG_1.MOV"))


def test_the_same_name_in_two_folders_is_two_photos() -> None:
    entries = group(["/DCIM/100APPLE/IMG_1.HEIC", "/DCIM/101APPLE/IMG_1.MOV"])
    assert [kind for kind, _ in entries] == ["photo", "video"]


def test_the_suffix_tells_the_kind_in_any_case() -> None:
    names = {"a.jpg": "photo", "b.PNG": "screenshot", "c.mp4": "video", "d.DNG": "photo"}
    assert [kind for kind, _ in group([f"/DCIM/100APPLE/{name}" for name in names])] == list(names.values())


def test_a_file_that_is_not_a_photo_is_left_out() -> None:
    assert group(["/DCIM/100APPLE/IMG_9.AAE", "/DCIM/100APPLE/notes.txt", "/DCIM/100APPLE/.hidden"]) == []


def test_the_formats_are_counted_with_their_size() -> None:
    taken = datetime(2026, 12, 28)
    live = Photo("live", taken, {"/DCIM/a.HEIC": 10, "/DCIM/a.MOV": 100})
    photos = [live, Photo("photo", taken, {"/DCIM/b.heic": 20})]
    assert formats(photos) == [("MOV", 1, 100), ("HEIC", 2, 30)]
    assert formats([]) == []
