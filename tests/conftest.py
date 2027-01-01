# ABOUTME: Shared fixtures: the simulated usbmuxd with one trusted iPhone, and an isolated home directory.
# ABOUTME: Simulator failures are raised at teardown, so an unexpected request never passes unnoticed.
import plistlib
import secrets
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from simulator import SimulatedIPhone, SimulatedNetwork, SimulatedUsbmuxd


def use_home(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(directory))
    monkeypatch.setenv("USERPROFILE", str(directory))  # the home directory on Windows
    monkeypatch.setenv("XDG_DATA_HOME", str(directory / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(directory / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(directory / "cache"))
    monkeypatch.setenv("XDG_STATE_HOME", str(directory / "state"))


@pytest.fixture(scope="session", autouse=True)
def no_real_home(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Both programs move folders in the home directory when they start, so no test can use the real one."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        use_home(tmp_path_factory.mktemp("no-real-home"), monkeypatch)
        yield


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "home"
    directory.mkdir()
    use_home(directory, monkeypatch)
    return directory


@pytest.fixture
def usbmuxd(home: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimulatedUsbmuxd]:
    # Not in tmp_path: a Unix socket path has a limit of about 108 characters, and tmp_path can be longer.
    short = None if sys.platform == "win32" else "/tmp"  # noqa: S108
    with tempfile.TemporaryDirectory(prefix="mux-", dir=short) as directory:
        server = SimulatedUsbmuxd(Path(directory) / "socket")
        monkeypatch.setenv("USBMUXD_SOCKET_ADDRESS", server.address)
        yield server
        server.close()
    assert server.errors == []


@pytest.fixture
def iphone(tmp_path: Path, usbmuxd: SimulatedUsbmuxd) -> SimulatedIPhone:
    device = SimulatedIPhone(tmp_path)
    usbmuxd.devices.append(device)
    return device


@pytest.fixture
def wifi_iphone(tmp_path: Path, usbmuxd: SimulatedUsbmuxd) -> Iterator[tuple[SimulatedIPhone, str]]:
    """A device that is paired but not attached, and its address on the network."""
    device = SimulatedIPhone(tmp_path, udid="00008110-00FF00FF00FF00FF")
    usbmuxd.pair_records[device.udid] = plistlib.dumps({"HostID": "host", "SystemBUID": "buid", "EscrowBag": b"e"})
    # A random address, so tests in parallel processes do not use the same ports.
    address = f"127.{secrets.randbelow(200) + 20}.{secrets.randbelow(256)}.{secrets.randbelow(254) + 1}"
    network = SimulatedNetwork(device, address)
    yield device, address
    network.close()
    assert network.errors == []
