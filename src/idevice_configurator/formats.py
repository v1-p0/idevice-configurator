# ABOUTME: Turns exported records into a file format: JSON Lines, CSV, HTML, PDF, vCard or iCalendar.
# ABOUTME: Records hold text from strangers, so each format keeps that text from being read as code.
import csv
import io
import json
import re
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from html import escape
from itertools import groupby
from typing import Any

from idevice_configurator.errors import SupervisorError

Record = dict[str, Any]

STYLE = """
body { font-family: sans-serif; margin: 2em; color: #1d1d1f; }
table { border-collapse: collapse; } th, td { border: 1px solid #ccc; padding: 4px 8px; text-align: left; }
td { white-space: pre-wrap; } .meta { color: #666; font-size: small; } .text { white-space: pre-wrap; }
.message { background: #ececf1; border-radius: 14px; padding: 8px 12px; margin: 6px 25% 6px 0; }
.me { background: #cfe4ff; margin: 6px 0 6px 25%; }
"""


def text_of(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    if isinstance(value, dict):  # the parts of an address
        return ", ".join(str(part) for part in value.values() if part)  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    return "\n".join(map(text_of, value)) if isinstance(value, list) else str(value)  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]


def _json_lines(records: Sequence[Record]) -> str:
    return "".join(json.dumps(record, ensure_ascii=False, default=text_of) + "\n" for record in records)


def _csv_cell(value: Any) -> str:
    """A spreadsheet runs a cell that starts like a formula. An apostrophe makes it plain text."""
    text = text_of(value)
    is_number = re.fullmatch(r"[+-]?[\d\s().-]+", text) is not None
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) and not is_number else text


def _csv(records: Sequence[Record]) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    if records:
        writer.writerow(records[0])
    writer.writerows([_csv_cell(value) for value in record.values()] for record in records)
    return "\ufeff" + output.getvalue()  # Excel reads UTF-8 only with this mark


def _chats(records: Sequence[Record]) -> str:
    def message(record: Record) -> str:
        side = "message me" if record["sender"] == "me" else "message"
        files = "".join(f'<div class="meta">{escape(name)}</div>' for name in record["files"])
        meta = ", ".join(filter(None, (text_of(record["sender"]), text_of(record["date"]))))
        text = f'<div class="text">{escape(text_of(record["text"]))}</div>'
        return f'<div class="{side}"><div class="meta">{escape(meta)}</div>{text}{files}</div>'

    by_chat = sorted(records, key=lambda record: text_of(record["chat"]))
    return "".join(
        f"<h2>{escape(chat)}</h2>" + "".join(map(message, group))
        for chat, group in groupby(by_chat, key=lambda record: text_of(record["chat"]))
    )


def _table(records: Sequence[Record]) -> str:
    def row(tag: str, values: Any) -> str:
        return "<tr>" + "".join(f"<{tag}>{escape(text_of(value))}</{tag}>" for value in values) + "</tr>"

    header = row("th", (name.replace("_", " ").capitalize() for name in records[0])) if records else ""
    return "<table>" + header + "".join(row("td", record.values()) for record in records) + "</table>"


def _html(kind: str, records: Sequence[Record]) -> str:
    title = kind.replace("-", " ").capitalize()
    body = _chats(records) if kind in ("messages", "whatsapp") else _table(records)
    policy = "default-src 'none'; style-src 'unsafe-inline'"
    return (
        f'<!DOCTYPE html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
        f'content="{policy}"><title>{title}</title><style>{STYLE}</style></head>'
        f"<body><h1>{title}</h1>{body}</body></html>\n"
    )


def _pdf(page: str) -> bytes:
    try:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QGuiApplication, QPdfWriter, QTextDocument
    except ImportError as error:
        raise SupervisorError("PDF needs Qt. Run `uv sync --extra gui`, or choose .html.") from error
    # Fonts need an application object. The command line has none, and possibly no display.
    application = QGuiApplication.instance() or QGuiApplication(["idevice-configurator", "-platform", "offscreen"])
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buffer)
    document = QTextDocument()
    document.setHtml(page)
    document.print_(writer)
    del writer, application
    return bytes(buffer.data().data())


def _escaped(value: Any) -> str:
    """The text rules that vCard and iCalendar share."""
    text = text_of(value).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return re.sub(r"\r\n|\r|\n", r"\\n", text)


def _vcards(records: Sequence[Record]) -> str:
    lines: list[str] = []
    for person in records:
        # The contacts that come from a device have fewer details than those from a backup.
        first, middle, last, company, department = (
            _escaped(person.get(key))
            for key in ("first_name", "middle_name", "last_name", "organization", "department")
        )
        name = " ".join(filter(None, (first, middle, last))) or company
        lines += ["BEGIN:VCARD", "VERSION:3.0", f"N:{last};{first};{middle};;", f"FN:{name}"]
        lines += [f"ORG:{company}{f';{department}' if department else ''}"] if company or department else []
        for field, key in (("TITLE", "job_title"), ("NICKNAME", "nickname"), ("BDAY", "birthday"), ("NOTE", "notes")):
            lines += [f"{field}:{_escaped(person[key])}"] if person.get(key) else []
        lines += [f"TEL:{_escaped(phone)}" for phone in person["phones"]]
        lines += [f"EMAIL:{_escaped(email)}" for email in person["emails"]]
        for address in person.get("addresses", []):
            parts = (_escaped(address[key]) for key in ("street", "city", "state", "postal_code", "country"))
            lines.append(f"ADR:;;{';'.join(parts)}")
        lines.append("END:VCARD")
    return "".join(f"{line}\r\n" for line in lines)


def _calendar(records: Sequence[Record]) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//idevice-configurator//EN"]
    for number, event in enumerate(records):
        if not (event["start"] or event["end"]):
            continue  # the format has no events without a date
        start = datetime.fromisoformat(event["start"] or event["end"])
        end = datetime.fromisoformat(event["end"] or event["start"])
        if event["all_day"]:  # the end day is the first day after the event
            after = end + timedelta(days=1) if end.date() < date.max else end
            times = [f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{after:%Y%m%d}"]
        else:
            times = [f"DTSTART:{start:%Y%m%dT%H%M%SZ}", f"DTEND:{end:%Y%m%dT%H%M%SZ}"]
        lines += ["BEGIN:VEVENT", f"UID:{number}-{start:%Y%m%dT%H%M%S}@idevice-configurator"]
        lines += [f"DTSTAMP:{start:%Y%m%dT%H%M%SZ}", *times, f"SUMMARY:{_escaped(event['title'])}"]
        lines += [f"LOCATION:{_escaped(event['location'])}"] if event["location"] else []
        lines += [f"DESCRIPTION:{_escaped(event['notes'])}"] if event["notes"] else []
        lines.append("END:VEVENT")
    return "".join(f"{line}\r\n" for line in [*lines, "END:VCALENDAR"])


def _formats(kind: str) -> dict[str, Callable[[Sequence[Record]], str | bytes]]:
    formats: dict[str, Callable[[Sequence[Record]], str | bytes]] = {
        ".jsonl": _json_lines,
        ".csv": _csv,
        ".html": lambda records: _html(kind, records),
        ".pdf": lambda records: _pdf(_html(kind, records)),
    }
    if kind == "contacts":
        formats[".vcf"] = _vcards
    if kind == "calendar":
        formats[".ics"] = _calendar
    return formats


def suffixes(kind: str) -> list[str]:
    return list(_formats(kind))


def require_format(kind: str, suffix: str) -> None:
    if suffix not in _formats(kind):
        raise SupervisorError(
            f"Cannot export {kind} as {suffix or 'a file without a suffix'}. Use one of: {', '.join(suffixes(kind))}."
        )


def render(kind: str, records: Sequence[Record], suffix: str) -> bytes:
    require_format(kind, suffix)
    content = _formats(kind)[suffix](records)
    return content if isinstance(content, bytes) else content.encode(errors="replace")
