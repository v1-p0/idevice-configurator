# ABOUTME: Unit tests for supervision identities: creation, private permissions, no overwrite, safe names.
# ABOUTME: Losing or leaking an identity means losing or leaking control of the supervised devices.
import base64
import re
from pathlib import Path

import pytest
from certificates import certificate
from cryptography.hazmat.primitives.serialization import Encoding
from system import is_private

from idevice_configurator import identity, signing
from idevice_configurator.editor import Profile
from idevice_configurator.errors import SupervisorError


@pytest.mark.usefixtures("home")
def test_created_identity_is_private_and_names_the_organization() -> None:
    created = identity.create("work", "Example Org")
    assert is_private(created.path)
    assert is_private(created.path.parent)
    assert created.organization == "Example Org"
    assert b"PRIVATE KEY" in created.path.read_bytes()
    assert identity.load("work") == created
    assert identity.list_all() == [created]


@pytest.mark.usefixtures("home")
def test_an_identity_is_described_without_its_key() -> None:
    created = identity.create("work", "Example Org")
    text = identity.describe("work")
    assert re.fullmatch(r"Certificate until \d{4}-\d\d-\d\d\nSHA-256 [0-9a-f]{64}", text)
    key = created.path.read_text(encoding="utf-8").split("PRIVATE KEY-----\n")[1].splitlines()[0]
    assert key not in text


@pytest.mark.usefixtures("home")
def test_existing_identity_is_never_overwritten() -> None:
    before = identity.create("work", "Example Org").path.read_bytes()
    with pytest.raises(SupervisorError, match="already exists"):
        identity.create("work", "Other")
    assert identity.load("work").path.read_bytes() == before


@pytest.mark.usefixtures("home")
@pytest.mark.parametrize("name", ["../evil", "", ".hidden", "a/b"])
def test_names_that_could_leave_the_directory_are_rejected(name: str) -> None:
    with pytest.raises(SupervisorError, match="name"):
        identity.create(name, "Example Org")


def test_missing_identity_is_reported(home: Path) -> None:
    assert identity.list_all() == []
    with pytest.raises(SupervisorError, match="does not exist"):
        identity.load("nope")


def test_a_damaged_identity_is_reported_and_other_files_are_skipped(home: Path) -> None:
    del home
    created = identity.create("school", "School")
    (created.path.parent / "a copy.pem").write_text("x")
    assert [item.name for item in identity.list_all()] == ["school"]
    (created.path.parent / "broken.pem").write_text("x")
    with pytest.raises(SupervisorError, match=r"broken\.pem"):
        identity.list_all()


def certificate_of_version_7() -> bytes:
    """Version 7 does not exist. The version is the first number in a certificate."""
    content = certificate().public_bytes(Encoding.DER)
    assert content.count(b"\xa0\x03\x02\x01\x02") == 1
    return content.replace(b"\xa0\x03\x02\x01\x02", b"\xa0\x03\x02\x01\x07")


@pytest.mark.usefixtures("home")
def test_a_certificate_of_an_unknown_version_is_reported() -> None:
    path = identity.create("odd", "Odd").path
    content = certificate_of_version_7()
    path.write_bytes(b"-----BEGIN CERTIFICATE-----\n" + base64.encodebytes(content) + b"-----END CERTIFICATE-----\n")
    with pytest.raises(SupervisorError, match="damaged"):
        identity.list_all()

    profile = Profile.create("Home")
    number = profile.add("certificate-root")
    with pytest.raises(SupervisorError, match="certificate"):
        profile.set(number, "PayloadContent", content)
    profile.settings(number)["PayloadContent"] = content
    assert len(profile.parts()) == 2
    with pytest.raises(SupervisorError):
        signing.read(path)


@pytest.mark.usefixtures("home")
def test_a_folder_among_the_identities_is_skipped() -> None:
    created = identity.create("school", "School")
    (created.path.parent / "folder.pem").mkdir()
    assert identity.list_all() == [created]


@pytest.mark.usefixtures("home")
def test_an_organization_that_does_not_fit_in_a_certificate_is_refused() -> None:
    with pytest.raises(SupervisorError, match="64"):
        identity.create("long", "x" * 65)
    assert identity.list_all() == []


@pytest.mark.usefixtures("home")
@pytest.mark.parametrize("organization", ["", "  "])
def test_an_organization_without_a_name_is_refused(organization: str) -> None:
    good = identity.create("good", "Acme")
    with pytest.raises(SupervisorError, match="organization"):
        identity.create("bad", organization)
    assert identity.list_all() == [good]


@pytest.mark.usefixtures("home")
def test_the_limit_of_an_organization_is_in_bytes() -> None:
    with pytest.raises(SupervisorError, match="64 bytes"):
        identity.create("long", "ž" * 33)


@pytest.mark.usefixtures("home")
def test_an_organization_with_a_character_that_is_not_valid_is_refused() -> None:
    with pytest.raises(SupervisorError, match="not valid text"):
        identity.create("odd", "a\udcff")
