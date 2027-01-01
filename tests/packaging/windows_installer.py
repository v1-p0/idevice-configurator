# ABOUTME: End-to-end test of the installer for one user and the MSI in dist/. It installs, uses, replaces and removes
# ABOUTME: the app with each one. Pytest runs it only by name, as administrator. Do not run it where you use the app.
import os
import shutil
import subprocess
import sys
import time
import tomllib
import winreg
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import package_windows
import pytest
from simulator import SimulatedIPhone, SimulatedUsbmuxd
from system import NO_USBMUXD

assert sys.platform == "win32", "This test needs Windows."

ROOT = Path(__file__).parents[2]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
DIST = Path(os.environ.get("IDEVICE_CONFIGURATOR_DIST", ROOT / "dist"))
MSI = DIST / f"idevice-configurator-{VERSION}-windows-x86_64.msi"
SETUP = DIST / f"idevice-configurator-{VERSION}-windows-x86_64-setup.exe"
SHORTCUT = "Microsoft/Windows/Start Menu/Programs/iDevice Configurator.lnk"
SILENT = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
# From before the fixtures change the home directory. Windows derives the folders of a user from it, so with the changed
# one, the packages would use other folders than the ones below.
ENVIRONMENT = dict(os.environ)
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


def msiexec(action: str, package: Path) -> list[str | Path]:
    return ["msiexec", action, package, "/qn", "/norestart"]


@dataclass(frozen=True)
class Package:
    """One of the two packages, and where it puts the app."""

    install_command: list[str | Path]
    remove_command: list[str | Path]
    app: Path
    shortcut: Path
    registry: int
    environment: str

    @property
    def commands(self) -> Path:
        return self.app / "bin"

    def install(self) -> None:
        subprocess.run(self.install_command, env=ENVIRONMENT, check=True, timeout=600)

    def remove(self) -> None:
        subprocess.run(self.remove_command, env=ENVIRONMENT, check=True, timeout=600)

    def path(self) -> list[str]:
        with winreg.OpenKey(self.registry, self.environment) as key:
            try:
                return [folder for folder in str(winreg.QueryValueEx(key, "Path")[0]).split(";") if folder]
            except FileNotFoundError:
                return []

    def installed_versions(self) -> list[str]:
        """What the page "Installed apps" of Windows shows for this app."""
        versions: list[str] = []
        with winreg.CreateKey(self.registry, UNINSTALL) as programs:
            for index in range(winreg.QueryInfoKey(programs)[0]):
                with winreg.OpenKey(programs, winreg.EnumKey(programs, index)) as program:
                    try:
                        if str(winreg.QueryValueEx(program, "DisplayName")[0]).startswith("iDevice Configurator"):
                            versions.append(str(winreg.QueryValueEx(program, "DisplayVersion")[0]))
                    except FileNotFoundError:
                        continue
        return versions

    def run(self, *arguments: str, code: int = 0) -> subprocess.CompletedProcess[str]:
        command = [self.commands / "idevice-configurator.exe", *arguments]
        result = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=60, check=False)
        assert result.returncode == code, result.stdout + result.stderr
        assert "Traceback" not in result.stderr
        return result


ONE_USER_APP = Path(os.environ["LOCALAPPDATA"], "Programs", "idevice-configurator")
ONE_USER = Package(
    install_command=[SETUP, *SILENT],
    remove_command=[ONE_USER_APP / "unins000.exe", *SILENT],
    app=ONE_USER_APP,
    shortcut=Path(os.environ["APPDATA"], SHORTCUT),
    registry=winreg.HKEY_CURRENT_USER,
    environment="Environment",
)
ALL_USERS = Package(
    install_command=msiexec("/i", MSI),
    remove_command=msiexec("/x", MSI),
    app=Path(os.environ["PROGRAMFILES"], "idevice-configurator"),
    shortcut=Path(os.environ["PROGRAMDATA"], SHORTCUT),
    registry=winreg.HKEY_LOCAL_MACHINE,
    environment=r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
)
PACKAGES = {"one-user": ONE_USER, "all-users": ALL_USERS}
PATHS_BEFORE = {package.app: package.path() for package in PACKAGES.values()}


@pytest.fixture(scope="module", autouse=True, params=PACKAGES)
def package(request: pytest.FixtureRequest) -> Iterator[Package]:
    """Installs one package for all the tests, then the other one. The last test removes it."""
    package = PACKAGES[request.param]
    for app in (ONE_USER.app, ALL_USERS.app):
        assert not app.exists(), f"{app} exists. This test would replace and remove that app."
    package.install()
    yield package
    if package.app.exists():  # a test failed before the last one
        package.remove()


def test_the_command_is_on_the_path_and_the_python_of_the_app_is_not(package: Package) -> None:
    folders = [folder for folder in package.path() if "idevice-configurator" in folder]
    assert folders == [str(package.commands)]
    assert sorted(path.name for path in package.commands.iterdir()) == [
        "idevice-configurator-gui.exe",
        "idevice-configurator.exe",
    ]


def test_the_app_brings_its_own_python(package: Package) -> None:
    """Python of the computer that built the installer would also work there, but on no other computer."""
    code = (
        "import sys, idevice_configurator;"
        "print(sys.base_prefix, sys._base_executable, idevice_configurator.__file__, sep='\\n')"
    )
    command = [package.app / "python/python.exe", "-I", "-c", code]
    places = subprocess.run(command, capture_output=True, encoding="utf-8", check=True, timeout=60).stdout.splitlines()
    assert len(places) == 3
    assert all(Path(place).is_relative_to(package.app / "python") for place in places), places


def test_the_command_works(package: Package) -> None:
    assert "usage: idevice-configurator" in package.run("--help").stdout
    assert "wi-fi" in package.run("profile", "kinds").stdout.lower()


def test_the_command_reads_the_device(package: Package, iphone: SimulatedIPhone) -> None:
    assert iphone.udid in package.run("devices").stdout


@pytest.mark.usefixtures("home")
def test_without_the_service_of_apple_the_error_is_clear(package: Package, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USBMUXD_SOCKET_ADDRESS", NO_USBMUXD)
    assert "Apple Devices" in package.run("devices", code=1).stderr


def test_the_app_can_decode_the_pictures_of_an_iphone(package: Package) -> None:
    code = (
        "import pillow_heif, PIL.Image; pillow_heif.register_heif_opener();"
        "print(PIL.Image.registered_extensions()['.heic'])"
    )
    result = subprocess.run(
        [package.app / "python/python.exe", "-I", "-c", code], capture_output=True, check=True, timeout=60
    )
    assert result.stdout.split() == [b"HEIF"]


def test_the_desktop_app_opens_and_reads_the_device(
    package: Package, iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd, monkeypatch: pytest.MonkeyPatch
) -> None:
    del iphone
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("QT_QUICK_BACKEND", "software")
    process = subprocess.Popen(
        [package.commands / "idevice-configurator-gui.exe"], stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        deadline = time.monotonic() + 60
        while "Connect" not in usbmuxd.requests and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
    finally:
        # The command starts Python, so stop both.
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)  # noqa: S607
        output, errors = process.communicate(timeout=10)
    assert "Connect" in usbmuxd.requests, errors
    assert (output, errors) == (b"", b"")


def test_windows_lists_the_app_and_the_start_menu_has_it(package: Package) -> None:
    assert package.installed_versions() == [VERSION]
    assert package.shortcut.is_file()


def test_the_other_package_refuses_to_install_a_second_copy(package: Package) -> None:
    other = ALL_USERS if package is ONE_USER else ONE_USER
    assert subprocess.run(other.install_command, env=ENVIRONMENT, check=False, timeout=600).returncode != 0
    assert not other.app.exists()
    assert other.path() == PATHS_BEFORE[other.app]
    assert "usage: idevice-configurator" in package.run("--help").stdout


def make_old_msi(folder: Path) -> Path:
    """A package with a lower version from the same recipe. It has only a few files, so it is ready in seconds."""
    source = folder / "source"
    for name in ("bin/idevice-configurator-gui.exe", "python/Lib/site-packages/removed_in_this_version.py"):
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_bytes(b"old")
    shutil.copy(ALL_USERS.app / "idevice-configurator.ico", source)
    package_windows.build_msi(package_windows.unpack_wix(folder), "0.0.1", source, folder / "old.msi")
    return folder / "old.msi"


def test_a_new_version_replaces_the_files_of_the_old_one(package: Package, tmp_path: Path) -> None:
    old = package.app / "python/Lib/site-packages/removed_in_this_version.py"
    if package is ALL_USERS:
        old_msi = make_old_msi(tmp_path)
        package.remove()
        subprocess.run(msiexec("/i", old_msi), env=ENVIRONMENT, check=True, timeout=600)
        assert package.installed_versions() == ["0.0.1"]
        assert old.is_file()
    else:
        old.touch()
    package.install()
    assert not old.exists()
    assert package.path().count(str(package.commands)) == 1
    assert package.installed_versions() == [VERSION]
    assert "usage: idevice-configurator" in package.run("--help").stdout


def test_removing_the_app_leaves_nothing(package: Package) -> None:
    package.remove()
    # The uninstaller for one user copies itself to a temporary folder and goes on from there.
    deadline = time.monotonic() + 60
    while package.app.exists() and time.monotonic() < deadline:
        time.sleep(0.2)
    assert not package.app.exists()
    assert not package.shortcut.exists()
    assert package.installed_versions() == []
    assert package.path() == PATHS_BEFORE[package.app]
