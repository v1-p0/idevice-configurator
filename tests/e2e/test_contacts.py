# ABOUTME: End-to-end tests that add contacts from a vCard file to the simulated iPhone.
# ABOUTME: The simulator speaks the sync protocol, and keeps the records that the command sends.
import datetime
import json
from pathlib import Path

from commands import run
from simulator import SimulatedIPhone
from system import is_private

ENTITY = "com.apple.syncservices.RecordEntityName"
CARDS = """BEGIN:VCARD
VERSION:3.0
N:Doe;Jane;;;
BDAY:1990-04-15
TEL;TYPE=CELL:+1 (555) 1
EMAIL;TYPE=HOME:jane@example.com
ADR;TYPE=WORK:;;Main 1;Brno;;60200;Czechia
END:VCARD
BEGIN:VCARD
VERSION:3.0
FN:Acme
ORG:Acme
END:VCARD
"""


def test_contacts_are_added_only_one_time(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    file = tmp_path / "people.vcf"
    file.write_text(CARDS)
    assert "Added 2 contacts." in run("contacts", "add", file).stderr
    records = [{key: value for key, value in record.items() if key != ENTITY} for record in iphone.contacts.values()]
    assert [record[ENTITY] for record in iphone.contacts.values()] == [
        f"com.apple.contacts.{name}"
        for name in ("Contact", "Phone Number", "Email Address", "Street Address", "Contact")
    ]
    assert records == [
        {
            "first name": "Jane",
            "last name": "Doe",
            "display as company": "person",
            "birthday": datetime.datetime(1990, 4, 15, 12),
        },
        {"contact": ["0"], "type": "mobile", "value": "+1 (555) 1"},
        {"contact": ["0"], "type": "home", "value": "jane@example.com"},
        {
            "contact": ["0"],
            "type": "work",
            "street": "Main 1",
            "city": "Brno",
            "postal code": "60200",
            "country": "Czechia",
        },
        {"company name": "Acme", "display as company": "company"},
    ]

    file.write_text(CARDS.replace("+1 (555) 1", "+15551") + "BEGIN:VCARD\nFN:Third\nEND:VCARD\n")
    assert "Added 1 contact. 2 contacts already exist." in run("contacts", "add", file).stderr
    assert len(iphone.contacts) == 6


def test_a_refusal_of_the_device_is_reported(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    file = tmp_path / "people.vcf"
    file.write_text(CARDS)
    iphone.contacts_refusal = "Contacts are managed elsewhere"
    assert "Contacts are managed elsewhere" in run("contacts", "add", file, code=1).stderr
    assert iphone.contacts == {}


def test_a_file_without_contacts_changes_nothing(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    file = tmp_path / "people.vcf"
    file.write_text("hello")
    assert "vCard" in run("contacts", "add", file, code=1).stderr
    assert iphone.contacts == {}


def test_contacts_are_saved_without_a_backup(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    file = tmp_path / "people.vcf"
    file.write_text(CARDS)
    run("contacts", "add", file)
    saved = tmp_path / "saved.vcf"
    assert "Saved 2 contacts." in run("contacts", "save", saved).stderr
    assert "TEL:+1 (555) 1" in saved.read_text(encoding="utf-8")
    assert is_private(saved)
    lines = tmp_path / "saved.jsonl"
    run("contacts", "save", lines)
    assert [json.loads(line)["organization"] for line in lines.read_text(encoding="utf-8").splitlines()] == ["", "Acme"]
    assert "already exists" in run("contacts", "save", saved, code=1).stderr
    assert len(iphone.contacts) == 5
