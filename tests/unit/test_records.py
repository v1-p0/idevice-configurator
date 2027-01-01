# ABOUTME: Unit tests for the records of the Apple apps and WhatsApp in a backup.
# ABOUTME: The database layouts follow the parsers of iLEAPP, because Apple does not document them.
from pathlib import Path
from typing import Any

import pytest
from backup_factory import NOTE_TEXT, app_files, create_backup

from idevice_configurator.backup_reader import Backup
from idevice_configurator.errors import SupervisorError
from idevice_configurator.exports import READERS


def read(tmp_path: Path, kind: str) -> list[dict[str, Any]]:
    with Backup.open(create_backup(tmp_path / "b", app_files(), "secret"), "secret") as backup:
        return list(READERS[kind](backup))


def test_whatsapp_messages_name_the_sender_and_the_media(tmp_path: Path) -> None:
    first, photo, group = read(tmp_path, "whatsapp")
    assert first == {
        "date": "2001-01-01T00:00:00+00:00",
        "chat": "Jana",
        "sender": "+420111222333",
        "text": "Ahoj",
        "files": [],
    }
    assert photo["sender"] == "me"
    assert photo["files"] == ["AppDomainGroup-group.net.whatsapp.WhatsApp.shared/Message/Media/1@s.whatsapp.net/a.jpg"]
    assert (group["chat"], group["sender"]) == ("Family", "Petr")


def test_notes_have_their_whole_text_and_locked_notes_are_marked(tmp_path: Path) -> None:
    note, locked = read(tmp_path, "notes")
    assert note == {
        "created": "2001-01-01T00:00:00+00:00",
        "modified": "2001-01-01T00:01:00+00:00",
        "folder": "Private",
        "title": "Shopping",
        "text": NOTE_TEXT,
        "locked": False,
    }
    assert (locked["title"], locked["text"], locked["locked"]) == ("Secret", None, True)


def test_recordings_name_their_audio_file(tmp_path: Path) -> None:
    (voicemail,) = read(tmp_path, "voicemail")
    assert voicemail["date"] == "2001-01-01T00:00:00+00:00"
    assert voicemail["files"] == ["HomeDomain/Library/Voicemail/7.amr"]


def test_voice_memos_have_a_title(tmp_path: Path) -> None:
    (memo,) = read(tmp_path, "voice-memos")
    assert memo["title"] == "Idea"
    assert memo["files"] == ["AppDomainGroup-group.com.apple.VoiceMemos.shared/Recordings/20250101 100000.m4a"]


def test_safari_history_and_bookmarks(tmp_path: Path) -> None:
    (visit,) = read(tmp_path / "1", "safari-history")
    assert visit == {"date": "2001-01-01T00:00:00+00:00", "title": "Example", "url": "https://example.com/"}
    (bookmark,) = read(tmp_path / "2", "safari-bookmarks")
    assert bookmark == {"folder": "Work", "title": "Example", "url": "https://example.com/"}


def test_calendar_events(tmp_path: Path) -> None:
    dentist, holiday = read(tmp_path, "calendar")
    assert dentist["end"] == "2001-01-01T01:00:00+00:00"
    assert (dentist["calendar"], dentist["location"], dentist["all_day"]) == ("Home", "Prague, Old Town", False)
    assert holiday["all_day"] is True


@pytest.mark.parametrize("kind", sorted(READERS))
def test_a_backup_without_the_data_says_so(tmp_path: Path, kind: str) -> None:
    with (
        Backup.open(create_backup(tmp_path / "b", []), "") as backup,
        pytest.raises(SupervisorError, match="The backup has no"),
    ):
        list(READERS[kind](backup))
