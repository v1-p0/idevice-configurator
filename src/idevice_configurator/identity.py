# ABOUTME: Supervision identities: the certificate and private key that control supervised devices.
# ABOUTME: Each one is a PEM file, readable only by its owner, in the user's data directory.
import os
import re
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.x509.oid import NameOID
from pymobiledevice3.ca import create_keybag_file

from idevice_configurator import private_files
from idevice_configurator.errors import DAMAGED_CERTIFICATE, SupervisorError

NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class Identity:
    name: str
    organization: str
    path: Path


def directory() -> Path:
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(data_home) / "idevice-configurator/identities"


def _path(name: str) -> Path:
    if not NAME_PATTERN.fullmatch(name):
        raise SupervisorError(f"Invalid identity name {name!r}: use letters, digits, '.', '_' and '-'.")
    return directory() / f"{name}.pem"


def create(name: str, organization: str) -> Identity:
    path = _path(name)
    if not organization.strip():
        raise SupervisorError("The name of the organization is empty.")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # The file exists with private permissions before the library writes the key into it.
    try:
        os.close(private_files.create(path))
    except FileExistsError as error:
        raise SupervisorError(f"Identity {name!r} already exists: {path}") from error
    try:
        create_keybag_file(path, organization)
    except BaseException as error:
        path.unlink()
        if isinstance(error, ValueError):
            raise SupervisorError("The name of the organization is longer than 64 bytes or not valid text.") from error
        raise
    return load(name)


def load(name: str) -> Identity:
    path = _path(name)
    if not path.is_file():
        raise SupervisorError(f"Identity {name!r} does not exist. Create it with 'identity create'.")
    try:
        certificate = x509.load_pem_x509_certificate(path.read_bytes())
        organization = certificate.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    except (*DAMAGED_CERTIFICATE, IndexError) as error:
        raise SupervisorError(f"The file of an identity is damaged: {path}") from error
    return Identity(name, str(organization), path)


def describe(name: str) -> str:
    """The certificate of an identity in two lines, without its key."""
    certificate = x509.load_pem_x509_certificate(load(name).path.read_bytes())
    fingerprint = certificate.fingerprint(hashes.SHA256()).hex()
    return f"Certificate until {certificate.not_valid_after_utc:%Y-%m-%d}\nSHA-256 {fingerprint}"


def list_all() -> list[Identity]:
    files = [path for path in sorted(directory().glob("*.pem")) if path.is_file()]
    return [load(path.stem) for path in files if NAME_PATTERN.fullmatch(path.stem)]
