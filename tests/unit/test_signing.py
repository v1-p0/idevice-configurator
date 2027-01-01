# ABOUTME: Unit tests for the certificates that sign a profile: the file formats, the passwords and the errors.
# ABOUTME: Each test makes its own keys.
from pathlib import Path

import pytest
from certificates import Signer, signer
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives.serialization import (
    BestAvailableEncryption,
    Encoding,
    NoEncryption,
    PrivateFormat,
    pkcs7,
    pkcs12,
)

from idevice_configurator import signing
from idevice_configurator.editor import Profile
from idevice_configurator.errors import SupervisorError

PHRASE = "a long phrase"


def key_pem(made: Signer, phrase: str = "") -> bytes:
    encryption = BestAvailableEncryption(phrase.encode()) if phrase else NoEncryption()
    return made.key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, encryption)


def bundle(made: Signer, phrase: str = "") -> bytes:
    encryption = BestAvailableEncryption(phrase.encode()) if phrase else NoEncryption()
    return pkcs12.serialize_key_and_certificates(b"x", made.key, made.certificate, [made.authority], encryption)


def profile() -> bytes:
    made = Profile.create("Home")
    made.set(made.add("passcode"), "minLength", "6")
    return made.dump()


def write(folder: Path, name: str, *parts: bytes) -> Path:
    path = folder / name
    path.write_bytes(b"".join(parts))
    return path


@pytest.mark.parametrize("phrase", ["", PHRASE])
@pytest.mark.parametrize("form", ["p12", "one file", "two files", "binary certificate"])
def test_each_form_of_a_certificate_signs(tmp_path: Path, form: str, phrase: str) -> None:
    made = signer()
    own, authority = made.certificate.public_bytes(Encoding.PEM), made.authority.public_bytes(Encoding.PEM)
    key = None
    match form:
        case "p12":
            file = write(tmp_path, "a.p12", bundle(made, phrase))
        case "one file":
            # The order in the file is not important.
            file = write(tmp_path, "a.pem", authority, key_pem(made, phrase), own)
        case "two files":
            file, key = write(tmp_path, "a.pem", own, authority), write(tmp_path, "key.pem", key_pem(made, phrase))
        case _:
            file = write(tmp_path, "a.cer", made.certificate.public_bytes(Encoding.DER))
            key = write(tmp_path, "key.pem", key_pem(made, phrase))
    if phrase:
        with pytest.raises(signing.PasswordNeededError):
            signing.read(file, key)
        with pytest.raises(SupervisorError, match="password is wrong"):
            signing.read(file, key, "wrong")
    # A password that is not necessary does no harm.
    found = signing.read(file, key, phrase or "extra")
    assert found.certificate == made.certificate
    content = profile()
    signed = signing.sign(content, found)
    assert content in signed
    expected = {made.certificate} if form == "binary certificate" else {made.certificate, made.authority}
    assert set(pkcs7.load_der_pkcs7_certificates(signed)) == expected


def test_a_certificate_without_its_key_is_refused(tmp_path: Path) -> None:
    made, other = signer(), signer()
    own = made.certificate.public_bytes(Encoding.PEM)
    file = write(tmp_path, "a.pem", own)
    with pytest.raises(SupervisorError, match="no private key"):
        signing.read(file)
    with pytest.raises(SupervisorError, match="does not belong"):
        signing.read(file, write(tmp_path, "other.pem", key_pem(other)))
    with pytest.raises(SupervisorError, match="no certificate"):
        signing.read(write(tmp_path, "key.pem", key_pem(made)))


@pytest.mark.parametrize("content", [b"", b"text", b"\x30\x03abc", b"-----BEGIN CERTIFICATE-----\nx\n"])
def test_a_file_that_is_no_certificate_is_refused(tmp_path: Path, content: bytes) -> None:
    with pytest.raises(SupervisorError):
        signing.read(write(tmp_path, "a.p12", content), None, "x")


def test_a_key_that_ios_cannot_check_is_refused(tmp_path: Path) -> None:
    key = ed25519.Ed25519PrivateKey.generate()
    pem = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    file = write(tmp_path, "a.pem", signer().certificate.public_bytes(Encoding.PEM))
    with pytest.raises(SupervisorError, match="RSA"):
        signing.read(file, write(tmp_path, "key.pem", pem))


def test_an_expired_certificate_gives_a_warning(tmp_path: Path) -> None:
    assert signing.read(write(tmp_path, "a.p12", bundle(signer()))).warning == ""
    assert "expired" in signing.read(write(tmp_path, "b.p12", bundle(signer(days=-1)))).warning


def test_an_incomplete_profile_is_not_signed(tmp_path: Path) -> None:
    found = signing.read(write(tmp_path, "a.p12", bundle(signer())))
    with pytest.raises(SupervisorError, match="no settings"):
        signing.sign(Profile.create("Home").dump(), found)


def test_a_certificate_with_an_unknown_type_of_key_is_reported(tmp_path: Path) -> None:
    made = signer()
    curve = bytes.fromhex("06072a8648ce3d0201")  # the identifier of elliptic curve keys
    content = made.certificate.public_bytes(Encoding.DER)
    assert content.count(curve) == 1
    file = write(tmp_path, "odd.cer", content.replace(curve, curve[:-1] + b"\x63"))
    with pytest.raises(SupervisorError, match="certificate"):
        signing.read(file, write(tmp_path, "key.pem", key_pem(made)))


def test_a_certificate_with_a_damaged_name_is_reported(tmp_path: Path) -> None:
    made = signer()
    content = made.certificate.public_bytes(Encoding.DER)
    name = b"\x0c\x0bTest Signer"  # the type of the text, and its length
    assert content.count(name) == 1
    file = write(tmp_path, "odd.cer", content.replace(name, b"\x0c\x0b\xff" + name[3:]))
    with pytest.raises(SupervisorError, match="certificate"):
        signing.read(file, write(tmp_path, "key.pem", key_pem(made)))
