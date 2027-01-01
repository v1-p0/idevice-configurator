# ABOUTME: Packages idevice-configurator with its own Python as an installer and an MSI for Windows. Needs only uv.
# ABOUTME: Usage: uv run --no-project scripts/package_windows.py
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
from pathlib import Path

INNO_SETUP = "https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe"
INNO_SETUP_SHA256 = "8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0"
# The terms of the maintenance fee of WiX apply to this download. WIX_TERMS says that the maintainer accepted them.
# Each major version has its own terms, so ask the maintainer before you change it.
WIX = "https://github.com/wixtoolset/wix/releases/download/v7.0.1/wix-cli-x64.msi"
WIX_SHA256 = "93673c89ab33b1fd3f07ad5e609b7cae694bd716b2914259b61a41c02303b64c"
WIX_TERMS = "wix7"
PYTHON = "3.14"
ROOT = Path(__file__).resolve().parents[1]

# Parts that the app never loads, as in packaging/prefix/build-prefix.sh.
UNUSED_PYTHON = (
    "include", "libs", "tcl", "share", "Scripts", "DLLs/_tkinter.pyd", "DLLs/tcl*.dll", "DLLs/tk*.dll",
    "Lib/test", "Lib/idlelib", "Lib/tkinter", "Lib/turtledemo", "Lib/ensurepip",
)  # fmt: skip
UNUSED_QT = (
    "*.exe", "doc", "glue", "include", "lib", "metatypes", "scripts", "typesystems",
    "plugins/designer", "plugins/qmltooling", "plugins/sqldrivers",
)  # fmt: skip

# Runs in the Python of the app. pip has the launcher programs of Windows. A launcher that names Python by a path
# from its own folder works in each folder that a user installs to.
WRITE_COMMANDS = r"""
import sys
from pip._vendor.distlib.scripts import ScriptMaker

maker = ScriptMaker(None, sys.argv[1], add_launchers=True)
maker.variants = {""}
# For the desktop app, distlib writes pythonw.exe itself.
maker.executable = r"<launcher_dir>\..\python\python.exe"
for command, gui in (
    ("idevice-configurator = idevice_configurator.cli:main", False),
    ("idevice-configurator-gui = idevice_configurator.gui:main", True),
):
    maker.make(command, {"interpreter_args": ["-I"], "gui": gui})
"""

# Runs in the Python of the app, which has Qt and Pillow.
WRITE_ICON = """
import io, sys
from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication, QIcon

application = QGuiApplication(["icon", "-platform", "offscreen"])
buffer = QBuffer()
buffer.open(QIODevice.OpenModeFlag.WriteOnly)
assert QIcon(sys.argv[1]).pixmap(256, 256).toImage().save(buffer, "PNG")
sizes = [(size, size) for size in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
Image.open(io.BytesIO(buffer.data().data())).save(sys.argv[2], sizes=sizes)
"""


def run(*command: str | Path, environment: dict[str, str] | None = None) -> str:
    print("+", *(str(part).strip().splitlines()[0] for part in command), flush=True)
    result = subprocess.run(command, stdout=subprocess.PIPE, text=True, check=False, env=environment)  # noqa: S603
    if result.returncode:
        raise SystemExit(f"{result.stdout}\n{command[0]} failed with the status {result.returncode}")
    return result.stdout.strip()


def download(url: str, checksum: str, target: Path) -> Path:
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310
        target.write_bytes(response.read())
    if hashlib.sha256(target.read_bytes()).hexdigest() != checksum:
        raise SystemExit(f"{url} has a wrong checksum")
    return target


def install_inno_setup(folder: Path) -> Path:
    """The compiler, only in this folder. It leaves nothing in Windows."""
    setup = download(INNO_SETUP, INNO_SETUP_SHA256, folder / "innosetup.exe")
    target = folder / "innosetup"
    run(setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER", "/PORTABLE=1", f"/DIR={target}")
    return target / "ISCC.exe"


def unpack_wix(folder: Path) -> Path:
    """The compiler of the MSI, only in this folder. /a unpacks the files and installs nothing."""
    package = download(WIX, WIX_SHA256, folder / "wix.msi")
    target = folder / "wix"
    run("msiexec", "/a", package, "/qn", f"TARGETDIR={target}")
    return next(target.rglob("wix.exe"))


def build_msi(compiler: Path, version: str, source: Path, output: Path) -> None:
    recipe = ROOT / "packaging/windows/idevice-configurator.wxs"
    names = ("-d", f"Version={version}", "-d", f"Source={source}")
    # The other files of WiX, such as the symbols, stay in the temporary folder.
    work = compiler.parent / "work"
    options = ("-arch", "x64", "-dcl", "high", "-pdbtype", "none", "-intermediatefolder", work)
    run(compiler, "build", "-acceptEula", WIX_TERMS, *options, *names, "-out", output, recipe)


def remove(folder: Path, patterns: tuple[str, ...]) -> None:
    for pattern in patterns:
        for path in list(folder.glob(pattern)):
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()


def fill(source: Path, work: Path) -> None:
    """Put the files that the installer copies into the folder `source`."""
    environment = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(work / "python"), "UV_LINK_MODE": "copy"}
    run("uv", "python", "install", "--no-bin", "--no-registry", PYTHON, environment=environment)
    # Without --system, uv finds the virtual environment of a checkout, which works only on this computer.
    find = ("uv", "python", "find", "--system", "--managed-python", "--no-project")
    managed = run(*find, PYTHON, environment=environment)
    app = source / "python"
    shutil.copytree(Path(managed).resolve().parent, app)
    python = app / "python.exe"

    # The locked versions and checksums of uv.lock, and only wheels, so no package runs code here.
    requirements = work / "requirements.txt"
    options = ("--locked", "--no-dev", "--extra", "gui", "--no-emit-project", "--no-header", "--quiet")
    run("uv", "export", "--project", ROOT, *options, "--output-file", requirements)
    run("uv", "build", "--wheel", "--out-dir", work / "wheel", ROOT)
    install = ("uv", "pip", "install", "--python", python, "--break-system-packages", "--no-deps", "--link-mode=copy")
    run(*install, "--require-hashes", "--only-binary", ":all:", "--requirements", requirements)
    run(*install, *(work / "wheel").glob("*.whl"))

    (source / "bin").mkdir()
    run(python, "-I", "-c", WRITE_COMMANDS, source / "bin")
    run(
        python,
        "-I",
        "-c",
        WRITE_ICON,
        ROOT / "src/idevice_configurator/gui/app-icon.svg",
        source / "idevice-configurator.ico",
    )
    shutil.copy(ROOT / "LICENSE", source / "LICENSE.txt")
    for name in ("README.md", "CONTRIBUTING.md", "SECURITY.md"):
        shutil.copy(ROOT / name, source)
    shutil.copytree(ROOT / "docs", source / "docs")

    remove(app, UNUSED_PYTHON)
    remove(app / "Lib/site-packages/PySide6", UNUSED_QT)
    remove(app / "Lib/site-packages", ("win32/test", "win32com/test", "win32comext/*/test", "win32comext/*/demos"))
    # Compile now, so the app starts fast the first time and writes no files that the uninstaller does not know.
    for cache in list(app.rglob("__pycache__")):
        shutil.rmtree(cache)
    run(python, "-I", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", app / "Lib")


def main() -> None:
    if sys.platform != "win32":
        raise SystemExit("This script needs Windows. scripts/package.sh makes the packages for Linux.")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    dist = Path(os.environ.get("IDEVICE_CONFIGURATOR_DIST", ROOT / "dist"))
    with tempfile.TemporaryDirectory(prefix="idevice-configurator-") as folder:
        work = Path(folder)
        source = work / "source"
        source.mkdir()
        fill(source, work)
        size = sum(path.stat().st_size for path in source.rglob("*") if path.is_file())
        print(f"{size / 1e6:.0f} MB before the compression", flush=True)
        compiler = install_inno_setup(work)
        recipe = ROOT / "packaging/windows/idevice-configurator.iss"
        run(compiler, "/Qp", f"/DVersion={version}", f"/DSource={source}", f"/DOutput={dist}", recipe)
        build_msi(unpack_wix(work), version, source, dist / f"idevice-configurator-{version}-windows-x86_64.msi")
    for path in (*dist.glob("*-setup.exe"), *dist.glob("*.msi")):
        print(f"{path}: {path.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
