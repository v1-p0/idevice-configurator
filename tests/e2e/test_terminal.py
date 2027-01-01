# ABOUTME: End-to-end tests of the command in a real terminal, and of names that could control the terminal.
# ABOUTME: Names come from devices and backups, so they must not move the cursor or hide text.
import json
import os
import plistlib
import shutil
import sqlite3
import struct
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from backup_factory import BackupFile, app_files, create_backup
from commands import COMMAND, run
from simulator import SimulatedIPhone
from system import in_console

if sys.platform != "win32":
    import fcntl
    import pty
    import termios


def rename(backup: Path, name: str) -> None:
    (backup / "Info.plist").write_bytes(plistlib.dumps({"Device Name": name}, fmt=plistlib.FMT_BINARY))


def test_a_name_cannot_control_the_terminal(tmp_path: Path) -> None:
    rename(create_backup(tmp_path / "phone", []), "evil\x1b[2J\r\nfake\tline\x9b")
    output = run("backup", "list", tmp_path).stdout
    assert output.count("\n") == 1
    assert not set("\x1b\r\x9b") & set(output)
    assert output.split("\t")[1] == "evil [2J  fake line "
    output = run("--json", "backup", "list", tmp_path).stdout
    assert "\x9b" not in output
    assert json.loads(output)[0]["device_name"] == "evil\x1b[2J\r\nfake\tline\x9b"


def test_a_folder_name_that_is_not_utf_8_is_listed(tmp_path: Path) -> None:
    create_backup(tmp_path / "phone\udcff", [])
    assert run("backup", "list", tmp_path).stdout.startswith("phone\\udcff\t")
    assert json.loads(run("--json", "backup", "list", tmp_path).stdout)[0]["identifier"] == "phone\udcff"


@pytest.mark.usefixtures("home")
def test_the_end_of_input_at_a_password_prompt_is_no_crash() -> None:
    if sys.platform == "win32":  # a prompt has no end of input there, but Ctrl+C ends it
        lines = in_console(COMMAND, "backup", "encryption", "enable", keys="\x03", code=130)
        assert "password: " in lines[0] + " "
        assert not any("Traceback" in line for line in lines)
        return
    process, terminal = pty.fork()
    if process == 0:
        os.execv(COMMAND, [COMMAND, "backup", "encryption", "enable"])  # noqa: S606
    output = b""
    try:
        while chunk := os.read(terminal, 4096):
            output += chunk
            if output.endswith(b"password: "):
                os.write(terminal, b"\x04")
    except OSError:  # Linux ends the output of a terminal in this way
        pass
    finally:
        os.close(terminal)
    _, status = os.waitpid(process, 0)
    assert os.waitstatus_to_exitcode(status) == 1
    assert b"No password" in output
    assert b"Traceback" not in output


def test_an_entry_of_the_log_keeps_its_lines_and_tabs(iphone: SimulatedIPhone) -> None:
    iphone.log_lines = ["app: trace\n\tat first\x1b[2J\n\tat second"]
    with subprocess.Popen([COMMAND, "log"], stdout=subprocess.PIPE, encoding="utf-8") as process:
        assert process.stdout is not None
        lines = [process.stdout.readline() for _ in range(3)]
        process.terminate()
    assert lines == ["app: trace\n", "\tat first [2J\n", "\tat second\n"]


def test_the_log_shows_each_entry_once(iphone: SimulatedIPhone) -> None:
    """The entries need several reads. Some reads end at the end of an entry, others in an entry."""
    iphone.log_lines = [f"app: entry {number}" for number in range(1200)]
    with subprocess.Popen([COMMAND, "log"], stdout=subprocess.PIPE, encoding="utf-8") as process:
        assert process.stdout is not None
        lines = [process.stdout.readline().rstrip() for _ in iphone.log_lines]
        process.terminate()
    assert lines == iphone.log_lines


@pytest.mark.parametrize("options", [[], ["--json"]])
@pytest.mark.parametrize("number", [1, 9000])  # less and more than the buffer of the output
def test_a_reader_that_stops_early_is_no_error(tmp_path: Path, number: int, options: list[str]) -> None:
    backup = create_backup(tmp_path / "b", [BackupFile("HomeDomain", f"{index}.txt", b"x") for index in range(number)])
    with subprocess.Popen(
        [COMMAND, *options, "backup", "files", backup], stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as process:
        assert process.stdout is not None
        assert process.stderr is not None
        process.stdout.close()
        assert process.stderr.read() == b""
    assert process.returncode == 141  # as for other tools: 128 and the number of SIGPIPE


@pytest.mark.parametrize("number", [1, 9000])
def test_a_full_disk_for_the_output_is_reported_once(tmp_path: Path, number: int) -> None:
    backup = create_backup(tmp_path / "b", [BackupFile("HomeDomain", f"{index}.txt", b"x") for index in range(number)])
    # Windows has no /dev/full. A file that is open only for reading refuses each write too.
    place, mode = (backup / "Manifest.db", "rb") if sys.platform == "win32" else (Path("/dev/full"), "wb")
    reason = "[Errno 9] Bad file descriptor" if sys.platform == "win32" else "[Errno 28] No space left on device"
    with place.open(mode) as output:
        result = subprocess.run(
            [COMMAND, "backup", "files", backup], stdout=output, stderr=subprocess.PIPE, encoding="utf-8", check=False
        )
    assert result.returncode == 1
    assert result.stderr == f"error: {reason}\n"


def test_a_name_with_a_line_break_cannot_forge_a_message(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "b", app_files())
    with closing(sqlite3.connect(backup / "Manifest.db")) as manifest:
        manifest.execute("UPDATE Files SET relativePath = 'a' || char(10) || 'Exported 999 records.'")
        manifest.commit()
    (tmp_path / "out").mkdir()
    run("backup", "extract", backup, tmp_path / "out", "--domain", "MediaDomain")
    error = run("backup", "extract", backup, tmp_path / "out", "--domain", "MediaDomain", code=1).stderr
    assert "already exists" in error
    assert error.count("\n") == 1


@pytest.mark.parametrize("closed", ["<&-", ">&-", "2>&-", "<&- >&- 2>&-"])
def test_a_closed_stream_is_no_crash(tmp_path: Path, closed: str) -> None:
    backup = create_backup(tmp_path / "b", app_files())
    script = f'"$0" backup extract "$1" "$2" {closed} && "$0" backup files "$1" {closed}'
    shell = shutil.which("bash") if sys.platform == "win32" else "/bin/sh"
    assert shell
    result = subprocess.run(
        [shell, "-c", script, COMMAND, backup, tmp_path / "out"], capture_output=True, encoding="utf-8", check=False
    )
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    assert "Extracted" not in result.stdout


def run_in_terminal(*arguments: object, columns: int = 100) -> list[str]:
    """The lines that the command prints in a terminal of this width."""
    if sys.platform == "win32":
        return in_console(COMMAND, *arguments, columns=columns)
    terminal, output = pty.openpty()
    fcntl.ioctl(output, termios.TIOCSWINSZ, struct.pack("HHHH", 40, columns, 0, 0))
    environment = {name: value for name, value in os.environ.items() if name != "COLUMNS"}
    with subprocess.Popen([COMMAND, *map(str, arguments)], stdout=output, stderr=output, env=environment) as process:
        os.close(output)
        text = b""
        try:
            while chunk := os.read(terminal, 4096):
                text += chunk
        except OSError:  # Linux ends the output of a terminal in this way
            pass
        finally:
            os.close(terminal)
    assert process.returncode == 0, text
    return text.decode().splitlines()


def test_the_kinds_of_settings_fit_the_terminal() -> None:
    lines = run_in_terminal("profile", "kinds")
    piped = run("profile", "kinds").stdout.splitlines()
    assert [line.split()[0] for line in lines] == [line.split("\t")[0] for line in piped]
    assert max(map(len, lines)) <= 100
    assert any(line.endswith("…") for line in lines)
    assert not any("…" in line for line in piped)


def test_each_key_has_its_description_below_it() -> None:
    lines = run_in_terminal("profile", "kinds", "wi-fi")
    piped = run("profile", "kinds", "wi-fi").stdout.splitlines()
    assert [line.split()[0] for line in lines if line[0] != " "] == [line.split("\t")[0] for line in piped]
    assert max(map(len, lines)) <= 100
    assert lines[1].startswith("    If true, the device joins the network automatically.")
    assert lines[1].endswith("…")
    assert not any("…" in line for line in piped)


def test_the_required_keys_are_visible_in_a_narrow_terminal() -> None:
    lines = run_in_terminal("profile", "kinds", "wi-fi", columns=80)
    assert any(line.startswith("EAPClientConfiguration.AcceptEAPTypes") and "required" in line for line in lines)


def test_a_list_in_a_terminal_is_aligned_and_complete(tmp_path: Path) -> None:
    for folder, name in (("a", "Phone"), ("longer", "Tablet " + "x" * 150)):
        rename(create_backup(tmp_path / folder, []), name)
    first, second = run_in_terminal("backup", "list", tmp_path, columns=60)
    assert first.index("Phone") == second.index("Tablet")
    assert "x" * 150 in second


@pytest.mark.usefixtures("home")
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["blueprint", "list"], "No blueprints. Create one with 'blueprint create'.\n"),
        (["identity", "list"], "No identities. Create one with 'identity create'.\n"),
        (["backup", "list", "."], "No backups in this folder.\n"),
    ],
)
def test_an_empty_list_says_so_without_output(
    arguments: list[str], message: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    result = run(*arguments)
    assert (result.stdout, result.stderr) == ("", message)
    result = run("--json", *arguments)
    assert (result.stdout, result.stderr) == ("[]\n", "")


@pytest.mark.usefixtures("usbmuxd")
def test_no_attached_device_says_so() -> None:
    result = run("devices")
    assert (result.stdout, result.stderr) == ("", "No device is attached. Connect it by USB and unlock it.\n")


def test_the_help_names_each_kind_of_record() -> None:
    text = " ".join(run("--help").stdout.split())
    assert "whatsapp export WhatsApp messages" in text
    assert "voice-memos export voice memos" in text
    assert "wallet export Wallet passes" in text
    assert "safari-history export the Safari history" in text
    assert "export the Safari history from a backup" in " ".join(run("safari-history", "--help").stdout.split())
