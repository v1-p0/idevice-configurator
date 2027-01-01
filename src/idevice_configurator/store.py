# ABOUTME: Searches the App Store and downloads apps through the outside program ipatool.
# ABOUTME: The user signs in with ipatool itself, so this tool never sees the password of the Apple Account.
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from idevice_configurator.device_files import staged
from idevice_configurator.errors import SupervisorError
from idevice_configurator.windows_app import hidden_program

RESULTS = 20
SIGN_IN = "Sign in with 'ipatool auth login --email ADDRESS' in a terminal."


async def _start(arguments: list[str], output: int) -> asyncio.subprocess.Process:
    try:
        # Only the user can read the files that it writes, because an app names the account that got it.
        # Windows has no such mask. There, they get the permissions of their folder, which is private.
        umask = -1 if sys.platform == "win32" else 0o077
        return await asyncio.create_subprocess_exec(
            "ipatool", *arguments, stdout=output, umask=umask, creationflags=hidden_program()
        )
    except FileNotFoundError as error:
        raise SupervisorError("Install ipatool to use the App Store: https://github.com/majd/ipatool") from error


async def _finish(process: asyncio.subprocess.Process) -> bytes:
    """The output of the program. If the work is cancelled, the program stops too."""
    try:
        output, _ = await process.communicate()
    finally:
        if process.returncode is None:
            process.terminate()
            await process.communicate()  # also closes the pipe, unlike wait()
    return output or b""


async def _answer(*arguments: str) -> dict[str, Any]:
    """Run ipatool without questions, and return the last line of its JSON output."""
    process = await _start(["--format", "json", "--non-interactive", *arguments], asyncio.subprocess.PIPE)
    lines = (await _finish(process)).splitlines()
    try:
        answer: dict[str, Any] = json.loads(lines[-1])
    except (IndexError, ValueError) as error:
        raise SupervisorError("ipatool gave an unknown answer.") from error
    if process.returncode:
        reason = str(answer.get("error", "unknown error"))
        raise SupervisorError(f"ipatool failed: {reason}. {SIGN_IN}" if "account" in reason else f"ipatool: {reason}")
    return answer


async def search(term: str) -> list[dict[str, Any]]:
    answer = await _answer("search", "--limit", str(RESULTS), "--", term)
    apps: list[dict[str, Any]] = answer.get("apps") or []
    return [
        {
            "identifier": str(app.get("bundleID", "")),
            "name": str(app.get("name", "")),
            "version": str(app.get("version", "")),
            "price": app.get("price", 0),
        }
        for app in apps
    ]


async def download(identifier: str, output: Path, *, purchase: bool, interactive: bool = False) -> None:
    """Download an app as an .ipa file. `purchase` first adds a free app to the account.

    With `interactive`, ipatool can ask for the passphrase of its key store in the terminal.
    """
    arguments = ["download", f"--bundle-identifier={identifier}", *(["--purchase"] if purchase else [])]
    with staged(output.parent, output, output.name) as partial:
        await _download(
            [*arguments, "--output", str((partial / output.name).absolute())],
            partial / output.name,
            interactive=interactive,
        )


async def _download(arguments: list[str], output: Path, *, interactive: bool) -> None:
    if interactive:
        process = await _start(arguments, sys.stderr.fileno())
        await _finish(process)
        if process.returncode:
            raise SupervisorError(f"ipatool could not download the app. If you are not signed in: {SIGN_IN}")
    else:
        await _answer(*arguments)
    if not output.is_file():
        raise SupervisorError("ipatool reported success, but there is no file.")
