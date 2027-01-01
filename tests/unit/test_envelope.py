# ABOUTME: Unit tests for the content of signed files: what comes out, and the reason if nothing can.
# ABOUTME: The signed files come from the cryptography library, with keys that each test makes.
import pytest
from certificates import certificate, sign
from cryptography.hazmat.primitives.serialization import Encoding, pkcs7

from idevice_configurator import envelope
from idevice_configurator.errors import SupervisorError

CONTENT = b"<plist>\r\n\x00content</plist>\n"


def test_the_content_comes_out_unchanged() -> None:
    signed = sign(CONTENT)
    assert envelope.is_signed(signed)
    assert not envelope.is_signed(CONTENT)
    assert envelope.content(signed) == CONTENT


@pytest.mark.parametrize("length", [0, 1, 2, 10, 100, -1])
def test_a_file_that_is_cut_off_is_refused(length: int) -> None:
    with pytest.raises(SupervisorError, match="signed, but it is damaged"):
        envelope.content(sign(CONTENT)[:length])


@pytest.mark.parametrize(
    "data",
    [
        b"\x30\x82\x01\x00signed",
        b"\x30\x00",
        b"\x30\x80\x00\x00",  # a length that is not known at the start, which DER does not have
        b"-----BEGIN PKCS7-----\nMAA=\n-----END PKCS7-----\n",
    ],
)
def test_a_form_that_cannot_be_read_is_refused(data: bytes) -> None:
    with pytest.raises(SupervisorError, match="cannot read"):
        envelope.content(data)


def test_a_signature_without_the_content_is_refused() -> None:
    with pytest.raises(SupervisorError, match="cannot read"):
        envelope.content(sign(CONTENT, pkcs7.PKCS7Options.DetachedSignature))


def test_another_kind_of_file_is_refused() -> None:
    with pytest.raises(SupervisorError, match="cannot read"):
        envelope.content(certificate().public_bytes(Encoding.DER))
