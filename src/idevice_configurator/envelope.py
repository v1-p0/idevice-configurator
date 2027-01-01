# ABOUTME: Takes the content out of a signed file (a CMS message, also called PKCS #7).
# ABOUTME: It does not check the signature, so the content can be from anyone.
from typing import Annotated

from cryptography import x509
from cryptography.hazmat import asn1

from idevice_configurator.errors import SupervisorError

SIGNED_DATA = x509.ObjectIdentifier("1.2.840.113549.1.7.2")
# A CMS message starts with an ASN.1 sequence.
STARTS = (b"\x30", b"-----BEGIN PKCS7")
UNREADABLE = "The file is signed, but it is damaged, or its signature has a form that this tool cannot read."


@asn1.sequence
class _Message:
    kind: x509.ObjectIdentifier
    # The version, the algorithms, the content, the certificates and the signatures. Not all signers sort the sets
    # as DER requires, so only the content is decoded further.
    parts: Annotated[list[asn1.TLV], asn1.Explicit(0)]


@asn1.sequence
class _Content:
    kind: x509.ObjectIdentifier
    data: Annotated[bytes, asn1.Explicit(0)]


def is_signed(data: bytes) -> bool:
    return data.startswith(STARTS)


def content(data: bytes) -> bytes:
    """The content of a signed file, without a check of the signature."""
    try:
        message = asn1.decode_der(_Message, data)
        if message.kind != SIGNED_DATA:
            raise SupervisorError(UNREADABLE)
        return message.parts[2].parse(_Content).data
    except (ValueError, IndexError) as error:
        raise SupervisorError(UNREADABLE) from error
