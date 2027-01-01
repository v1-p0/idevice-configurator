# ABOUTME: Unit tests for the export file formats: CSV, HTML, vCard, iCalendar and JSON Lines.
# ABOUTME: Records hold text from strangers, so each format must keep that text inert.
import csv
import io

import pytest

from idevice_configurator.errors import SupervisorError
from idevice_configurator.formats import render

MESSAGE = {"date": "2001-01-01T00:00:00+00:00", "chat": "Family", "sender": "Jana", "text": "Hi", "files": ["A/b.jpg"]}


def rows(records: list[dict[str, object]]) -> list[list[str]]:
    return list(csv.reader(io.StringIO(render("messages", records, ".csv").decode("utf-8-sig"))))


def test_csv_has_a_header_and_joins_lists() -> None:
    assert rows([{**MESSAGE, "files": ["a", "b"]}]) == [list(MESSAGE), [*list(MESSAGE.values())[:4], "a\nb"]]


@pytest.mark.parametrize("text", ["=cmd()", "@SUM(1)", "+cmd|x", "-1+cmd|x", "\t=1"])
def test_csv_text_never_starts_a_formula(text: str) -> None:
    assert rows([{"text": text}])[1] == ["'" + text]


@pytest.mark.parametrize("text", ["+420 111 222", "-5", "plain"])
def test_csv_keeps_numbers_and_plain_text(text: str) -> None:
    assert rows([{"text": text}])[1] == [text]


def test_html_escapes_every_value_and_has_a_strict_policy() -> None:
    page = render("messages", [{**MESSAGE, "text": "<img src=x>", "chat": "<b>"}], ".html").decode()
    assert "<img" not in page
    assert "&lt;img src=x&gt;" in page
    assert "<b>" not in page
    assert "default-src 'none'" in page


def test_a_message_without_a_date_shows_only_its_sender() -> None:
    page = render("messages", [{**MESSAGE, "date": None}], ".html").decode()
    assert '<div class="meta">Jana</div>' in page


def test_vcard_escapes_text_and_splits_no_line() -> None:
    person = {
        "first_name": "Jana;X",
        "last_name": "Nová\nNOTE:evil",
        "organization": None,
        "phones": ["+420111"],
        "emails": ["j@example.com"],
    }
    lines = render("contacts", [person], ".vcf").decode().split("\r\n")
    assert "N:Nová\\nNOTE:evil;Jana\\;X;;;" in lines
    assert "TEL:+420111" in lines
    assert not any(line.startswith("NOTE") for line in lines)


def test_calendar_file_has_timed_and_all_day_events() -> None:
    event = {
        "start": "2001-01-01T00:00:00+00:00",
        "end": "2001-01-01T01:00:00+00:00",
        "all_day": False,
        "calendar": "Home",
        "title": "Dentist, again",
        "location": None,
        "notes": None,
    }
    text = render("calendar", [event, {**event, "all_day": True, "end": "2001-01-01T23:59:59+00:00"}], ".ics").decode()
    assert "DTSTART:20010101T000000Z" in text
    assert "SUMMARY:Dentist\\, again" in text
    assert "DTSTART;VALUE=DATE:20010101" in text
    assert "DTEND;VALUE=DATE:20010102" in text


@pytest.mark.parametrize(("kind", "suffix"), [("messages", ".vcf"), ("contacts", ".ics"), ("messages", ".xlsx")])
def test_a_format_that_does_not_fit_is_refused(kind: str, suffix: str) -> None:
    with pytest.raises(SupervisorError, match=r"\.csv"):
        render(kind, [], suffix)
