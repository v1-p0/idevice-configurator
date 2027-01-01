# ABOUTME: Signs configuration profiles, with a supervision identity or with a certificate from a file.
# ABOUTME: It reads PKCS #12 files, and certificates and keys in PEM or DER form. It never stores a key or a password.
import datetime
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    load_der_private_key,
    load_pem_private_key,
    pkcs7,
    pkcs12,
)

from idevice_configurator.editor import Profile
from idevice_configurator.errors import DAMAGED_CERTIFICATE, SupervisorError
from idevice_configurator.identity import Identity

PEM_KEY = re.compile(rb"-----BEGIN ([A-Z]+ )*PRIVATE KEY-----.*?-----END ([A-Z]+ )*PRIVATE KEY-----", re.DOTALL)
DAMAGED = "The certificate is damaged, or it has an unknown form."
CANNOT_DECRYPT = "The password is wrong, or the file is damaged."

type Key = rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey


class PasswordNeededError(SupervisorError):
    """The private key is encrypted, and there is no password."""


@dataclass(frozen=True)
class Signer:
    certificate: x509.Certificate
    key: Key
    # The certificates of the authorities, so the device can follow them to one that it trusts.
    others: tuple[x509.Certificate, ...] = ()

    @property
    def name(self) -> str:
        names = self.certificate.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
        return str(names[0].value) if names else self.certificate.subject.rfc4514_string()

    @property
    def warning(self) -> str:
        now = datetime.datetime.now(datetime.UTC)
        if now > self.certificate.not_valid_after_utc:
            return f"The certificate expired on {self.certificate.not_valid_after_utc:%Y-%m-%d}."
        if now < self.certificate.not_valid_before_utc:
            return f"The certificate is not valid before {self.certificate.not_valid_before_utc:%Y-%m-%d}."
        return ""


def _load_key(load: Callable[..., object], data: bytes, password: str) -> object:
    try:
        return load(data, password=None)
    except TypeError as error:
        # The library reports an encrypted key in this way.
        if not password:
            raise PasswordNeededError("The private key needs a password.") from error
    except (ValueError, UnsupportedAlgorithm) as error:
        raise SupervisorError("The private key is damaged, or it has an unknown form.") from error
    try:
        return load(data, password=password.encode())
    except (ValueError, UnsupportedAlgorithm) as error:
        raise SupervisorError(CANNOT_DECRYPT) from error


def _read_key(data: bytes, password: str) -> object:
    """The private key in a file, or None if the file has only certificates."""
    if b"-----BEGIN" not in data:
        return _load_key(load_der_private_key, data, password)
    found = PEM_KEY.search(data)
    return _load_key(load_pem_private_key, found.group(), password) if found else None


def _read_bundle(data: bytes, password: str) -> tuple[object, list[x509.Certificate]]:
    # Without a password some programs write no encryption, and others encrypt with an empty password.
    for attempt in (None, b"", *([password.encode()] if password else [])):
        try:
            bundle = pkcs12.load_pkcs12(data, attempt)
        except ValueError:
            continue
        except x509.InvalidVersion as error:
            raise SupervisorError(DAMAGED) from error
        except UnsupportedAlgorithm as error:
            raise SupervisorError("The encryption of the file is too old. Export the certificate again.") from error
        certificates = [bundle.cert, *bundle.additional_certs]
        return bundle.key, [item.certificate for item in certificates if item is not None]
    if password:
        raise SupervisorError(CANNOT_DECRYPT)
    raise PasswordNeededError("The certificate file needs a password.")


def _read_certificates(data: bytes) -> list[x509.Certificate] | None:
    """The certificates in a file, or None if it is not a file with only certificates and PEM keys."""
    try:
        if b"-----BEGIN" in data:
            return x509.load_pem_x509_certificates(data) if b"-----BEGIN CERTIFICATE" in data else []
        return [x509.load_der_x509_certificate(data)]
    except DAMAGED_CERTIFICATE as error:
        if b"-----BEGIN" in data or not isinstance(error, ValueError):
            raise SupervisorError(DAMAGED) from error
        return None


def read(file: Path, key_file: Path | None = None, password: str = "") -> Signer:
    """The certificate and its private key, from one file or from two."""
    data = file.read_bytes()
    certificates = _read_certificates(data)
    key: object = None
    if certificates is None:
        # An ASN.1 sequence, so it can be PKCS #12.
        if not data.startswith(b"\x30"):
            raise SupervisorError("The file is not a certificate. Use a .p12, .pfx, .pem, .crt or .cer file.")
        key, certificates = _read_bundle(data, password)
    elif key_file is None and b"-----BEGIN" in data:
        key = _read_key(data, password)
    if key_file is not None:
        key = _read_key(key_file.read_bytes(), password)
    if not certificates:
        raise SupervisorError("The file has no certificate.")
    if key is None:
        raise SupervisorError("The file has no private key. Give the file with the key too.")
    if not isinstance(key, rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey):
        raise SupervisorError("The type of the key cannot sign a profile. Use an RSA or an elliptic curve (ECDSA) key.")
    try:
        own = next((item for item in certificates if item.public_key() == key.public_key()), None)
        if own is None:
            raise SupervisorError("The private key does not belong to the certificate.")
        signer = Signer(own, key, tuple(item for item in certificates if item != own))
        repr((signer.name, signer.warning))  # the library finds some damage only when it reads these parts
    except DAMAGED_CERTIFICATE as error:
        raise SupervisorError(DAMAGED) from error
    return signer


def from_identity(identity: Identity) -> Signer:
    return read(identity.path)


def sign(content: bytes, signer: Signer) -> bytes:
    """A signed copy of a profile. The device shows who signed it, and refuses the profile if someone changes it."""
    if problems := Profile.load(content).problems():
        raise SupervisorError(" ".join(problems))
    try:
        builder = pkcs7.PKCS7SignatureBuilder().set_data(content)
        builder = builder.add_signer(signer.certificate, signer.key, hashes.SHA256())
        for certificate in signer.others:
            builder = builder.add_certificate(certificate)
        return builder.sign(Encoding.DER, [pkcs7.PKCS7Options.Binary])
    except DAMAGED_CERTIFICATE as error:
        raise SupervisorError(DAMAGED) from error
