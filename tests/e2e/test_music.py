# ABOUTME: End-to-end tests of the copy of the music library, with readable names from the library database.
# ABOUTME: The names come from the device, so the tests include names that try to leave the destination.
from pathlib import Path

from backup_factory import changed, music_library
from commands import run
from simulator import SimulatedIPhone


def test_songs_get_names_from_the_library(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    library = iphone.media / "iTunes_Control/iTunes/MediaLibrary.sqlitedb"
    library.parent.mkdir(parents=True)
    library.write_bytes(music_library())
    songs = iphone.media / "iTunes_Control/Music/F01"
    songs.mkdir(parents=True)
    (songs / "ABCD.m4a").write_bytes(b"thunder")
    (songs / "EFGH.mp3").write_bytes(b"untitled")
    out = tmp_path / "out"
    assert "Copied 2 files" in run("music", "pull", out).stderr
    files = {path.relative_to(out).as_posix(): path.read_bytes() for path in out.rglob("*") if path.is_file()}
    assert files == {
        "AC_DC/.._Best of/03 Thunder.m4a": b"thunder",
        "Unknown artist/Unknown album/EFGH.mp3": b"untitled",
    }
    assert "Copied 0 files. 2 files already exist." in run("music", "pull", out).stderr


def test_a_device_without_a_library_is_reported(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    del iphone
    assert "no music library" in run("music", "pull", tmp_path / "out", code=1).stderr


def test_songs_with_the_same_name_are_all_copied(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    library = iphone.media / "iTunes_Control/iTunes/MediaLibrary.sqlitedb"
    library.parent.mkdir(parents=True)
    library.write_bytes(changed(music_library(), "UPDATE item_extra SET title = 'Same', location = item_pid || '.mp3'"))
    library.write_bytes(
        changed(library.read_bytes(), "UPDATE item SET album_pid = NULL, album_artist_pid = NULL, track_number = 1")
    )
    songs = iphone.media / "iTunes_Control/Music/F01"
    songs.mkdir(parents=True)
    for number in range(1, 4):
        (songs / f"{number}.mp3").write_bytes(str(number).encode())
    out = tmp_path / "out"
    run("music", "pull", out)
    copies = {path.name: path.read_bytes() for path in out.rglob("*.mp3")}
    assert copies == {"01 Same (F01 1).mp3": b"1", "01 Same (F01 2).mp3": b"2"}
    assert "Copied 0 files" in run("music", "pull", out).stderr


def test_a_later_song_with_the_same_name_is_copied(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    """The library gives random numbers, so a later song can come before the earlier one."""
    library = iphone.media / "iTunes_Control/iTunes/MediaLibrary.sqlitedb"
    library.parent.mkdir(parents=True)
    same = "UPDATE item_extra SET title = 'Same', location = item_pid || '.mp3' WHERE item_pid = 2"
    before = changed(changed(music_library(), same), "DELETE FROM item WHERE item_pid = 1")
    library.write_bytes(before)
    songs = iphone.media / "iTunes_Control/Music/F01"
    songs.mkdir(parents=True)
    (songs / "2.mp3").write_bytes(b"first")
    out = tmp_path / "out"
    run("music", "pull", out)
    after = changed(before, "INSERT INTO item VALUES (1, 0, 0, 1, 0)")
    library.write_bytes(changed(after, "UPDATE item_extra SET title = 'Same', location = '1.mp3' WHERE item_pid = 1"))
    (songs / "1.mp3").write_bytes(b"second")
    run("music", "pull", out)
    assert {path.read_bytes() for path in out.rglob("*.mp3")} == {b"first", b"second"}


def test_a_song_that_cannot_be_read_leaves_no_partial_file(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    library = iphone.media / "iTunes_Control/iTunes/MediaLibrary.sqlitedb"
    library.parent.mkdir(parents=True)
    library.write_bytes(music_library())
    (iphone.media / "iTunes_Control/Music/F01").mkdir(parents=True)
    (iphone.media / "iTunes_Control/Music/F01/ABCD.m4a").write_bytes(b"thunder")
    iphone.unreadable = {"ABCD.m4a"}
    run("music", "pull", tmp_path / "out", code=1)
    assert not [path for path in (tmp_path / "out").rglob("*") if path.is_file()]


def test_a_file_of_the_user_is_not_used_for_the_copy(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    library = iphone.media / "iTunes_Control/iTunes/MediaLibrary.sqlitedb"
    library.parent.mkdir(parents=True)
    library.write_bytes(music_library())
    songs = iphone.media / "iTunes_Control/Music/F01"
    songs.mkdir(parents=True)
    (songs / "ABCD.m4a").write_bytes(b"thunder")
    (tmp_path / ".partial").write_bytes(b"mine")
    run("music", "pull", tmp_path)
    assert (tmp_path / ".partial").read_bytes() == b"mine"
    assert (tmp_path / "AC_DC/.._Best of/03 Thunder.m4a").read_bytes() == b"thunder"


def test_a_link_at_the_place_of_a_song_does_not_stop_the_copy(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    library = iphone.media / "iTunes_Control/iTunes/MediaLibrary.sqlitedb"
    library.parent.mkdir(parents=True)
    library.write_bytes(music_library())
    songs = iphone.media / "iTunes_Control/Music/F01"
    songs.mkdir(parents=True)
    (songs / "ABCD.m4a").write_bytes(b"thunder")
    (songs / "EFGH.mp3").write_bytes(b"untitled")
    link = tmp_path / "AC_DC/.._Best of/03 Thunder.m4a"
    link.parent.mkdir(parents=True)
    link.symlink_to(tmp_path / "absent")
    assert "Copied 1 file. 1 file already exists." in run("music", "pull", tmp_path).stderr
    assert link.is_symlink()
