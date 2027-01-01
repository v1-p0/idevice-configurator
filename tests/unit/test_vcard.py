# ABOUTME: Unit tests of the vCard reader: versions 2.1 to 4.0, folded lines, escapes, types and damaged files.
# ABOUTME: The files come from other programs, so the reader must accept the usual differences between them.
import pytest

from idevice_configurator import formats, vcard
from idevice_configurator.errors import SupervisorError
from idevice_configurator.vcard import Value


def card(*lines: str) -> bytes:
    return "\r\n".join(["BEGIN:VCARD", *lines, "END:VCARD", ""]).encode()


def test_a_card_is_read() -> None:
    content = card(
        "VERSION:3.0",
        "N:Nová\\, st.;Jana;Marie;Dr.;PhD",
        "FN:Jana Nová",
        "ORG:Acme\\; Inc.;Research",
        "TITLE:Engineer",
        "NICKNAME:Janka",
        "NOTE:first\\nsecond",
        "BDAY:1990-04-15",
        "item1.TEL;type=CELL;type=VOICE;type=pref:+420 111",
        'TEL;TYPE="home,fax":222',
        "EMAIL;TYPE=INTERNET,WORK:jana@example.com",
        "ADR;TYPE=home:;;Main 1;Brno;;60200;Czechia",
    )
    (contact,) = vcard.parse(content)
    assert contact.fields == {
        "last name": "Nová, st.",
        "first name": "Jana",
        "middle name": "Marie",
        "title": "Dr.",
        "suffix": "PhD",
        "company name": "Acme; Inc.",
        "department": "Research",
        "job title": "Engineer",
        "nickname": "Janka",
        "notes": "first\nsecond",
    }
    assert contact.birthday is not None
    assert contact.birthday.isoformat() == "1990-04-15"
    assert contact.phones == [Value("mobile", "+420 111"), Value("home fax", "222")]
    assert contact.emails == [Value("work", "jana@example.com")]
    assert contact.addresses == [
        ("home", {"street": "Main 1", "city": "Brno", "postal code": "60200", "country": "Czechia"})
    ]


def test_a_folded_line_and_a_link_as_number_are_read() -> None:
    content = card("VERSION:4.0", "FN:Long", " Name", "TEL;VALUE=uri;TYPE=work:tel:+1-555")
    (contact,) = vcard.parse(content)
    assert contact.fields == {"first name": "LongName"}
    assert contact.phones == [Value("work", "+1-555")]


def test_version_2_1_uses_quoted_printable_and_bare_types() -> None:
    content = card(
        "VERSION:2.1",
        "N;CHARSET=ISO-8859-1;ENCODING=QUOTED-PRINTABLE:M=FCller;Kar=",
        "l;;;",
        "TEL;CELL:5",
    )
    (contact,) = vcard.parse(content)
    assert contact.fields == {"last name": "Müller", "first name": "Karl"}
    assert contact.phones == [Value("mobile", "5")]


def test_a_birthday_without_a_year_is_left_out() -> None:
    (contact,) = vcard.parse(card("FN:A", "BDAY:--0415"))
    assert contact.birthday is None


def test_a_company_has_no_person_name() -> None:
    (contact,) = vcard.parse(card("N:;;;;", "FN:Acme", "ORG:Acme;"))
    assert contact.fields == {"company name": "Acme"}


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"hello",
        b"\xff\xfe\x00",
        b"BEGIN:VCARD\r\nFN:A\r\n",
        card("VERSION:3.0"),
        card("N;CHARSET=nope;QUOTED-PRINTABLE:=41"),
    ],
)
def test_a_damaged_file_is_reported(content: bytes) -> None:
    with pytest.raises(SupervisorError):
        vcard.parse(content)


def test_exported_contacts_are_read_again() -> None:
    record = {
        "first_name": "Jana; st.",
        "last_name": "Nová",
        "organization": "Acme",
        "phones": ["+420 111"],
        "emails": ["jana@example.com"],
    }
    (contact,) = vcard.parse(formats.render("contacts", [record], ".vcf"))
    assert contact.fields == {"first name": "Jana; st.", "last name": "Nová", "company name": "Acme"}
    assert contact.phones == [Value("other", "+420 111")]
    assert contact.emails == [Value("other", "jana@example.com")]


def test_a_line_separator_in_a_note_starts_no_property() -> None:
    (contact,) = vcard.parse("BEGIN:VCARD\r\nFN:Jana\r\nNOTE:one\u2028TEL:+666\r\nEND:VCARD\r\n".encode())
    assert contact.phones == []
    assert contact.fields["notes"] == "one\u2028TEL:+666"


@pytest.mark.parametrize("charset", ["HEX", "ROT13", "unknown"])
def test_a_charset_that_is_not_for_text_is_reported(charset: str) -> None:
    with pytest.raises(SupervisorError, match="encoding"):
        vcard.parse(f"BEGIN:VCARD\r\nFN;ENCODING=QUOTED-PRINTABLE;CHARSET={charset}:6161\r\nEND:VCARD\r\n".encode())


@pytest.mark.parametrize(("charset", "text"), [("UTF-7", "+2AA-"), ("UNICODE_ESCAPE", "=5Cud800")])
def test_text_that_cannot_be_sent_is_reported(charset: str, text: str) -> None:
    with pytest.raises(SupervisorError, match="encoding"):
        vcard.parse(card(f"FN;ENCODING=QUOTED-PRINTABLE;CHARSET={charset}:{text}"))


def test_folded_lines_of_old_mac_files_are_joined() -> None:
    (contact,) = vcard.parse(b"BEGIN:VCARD\rFN:Jana Nov\r akova\rTEL:+420111\r 222333\rEND:VCARD\r")
    assert contact.fields["first name"] == "Jana Novakova"
    assert contact.phones == [Value("other", "+420111222333")]
