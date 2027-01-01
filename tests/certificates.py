# ABOUTME: Makes certificates for the tests of profiles, and signers with a private key.
# ABOUTME: Each test makes its own keys, so no key is in the repository.
import datetime
from dataclasses import dataclass

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, pkcs7


def certificate() -> x509.Certificate:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test")])
    start = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    builder = x509.CertificateBuilder(name, name, key.public_key(), 1, start, start + datetime.timedelta(days=1))
    return builder.sign(key, hashes.SHA256())


@dataclass(frozen=True)
class Signer:
    """A certificate with its private key, and the authority that issued it."""

    key: ec.EllipticCurvePrivateKey
    certificate: x509.Certificate
    authority: x509.Certificate


def signer(days: int = 30) -> Signer:
    """A signer that is valid for some days from yesterday. A negative number gives an expired one."""
    authority_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    today = datetime.datetime.now(datetime.UTC)
    start, end = today - datetime.timedelta(days=100), today + datetime.timedelta(days=days)
    authority_name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test Authority")])
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test Signer")])
    authority = (
        x509.CertificateBuilder(authority_name, authority_name, authority_key.public_key(), 1, start, end)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(authority_key, hashes.SHA256())
    )
    issued = x509.CertificateBuilder(authority_name, name, key.public_key(), 2, start, end)
    return Signer(key, issued.sign(authority_key, hashes.SHA256()), authority)


def sign(content: bytes, *options: pkcs7.PKCS7Options) -> bytes:
    """The content with a signature around it, as other programs make it."""
    made = signer()
    builder = pkcs7.PKCS7SignatureBuilder().set_data(content).add_signer(made.certificate, made.key, hashes.SHA256())
    builder = builder.add_certificate(made.authority)
    return builder.sign(Encoding.DER, [pkcs7.PKCS7Options.Binary, *options])
