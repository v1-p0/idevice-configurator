# ABOUTME: Installs shell scripts as stand-ins for outside programs, such as ipatool and notify-send.
# ABOUTME: Windows starts only .exe files by name, so there a small program starts the script with the Bash of Git.
import functools
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LAUNCHER = r"""
using System;
using System.Diagnostics;
using System.Text;

static class Launcher {
    // The rules of CommandLineToArgvW: backslashes count only before a quotation mark.
    static string Quote(string argument) {
        var text = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in argument) {
            if (c == '\\') { slashes++; continue; }
            text.Append('\\', c == '"' ? 2 * slashes + 1 : slashes).Append(c);
            slashes = 0;
        }
        return text.Append('\\', 2 * slashes).Append('"').ToString();
    }

    static int Main(string[] arguments) {
        string self = Process.GetCurrentProcess().MainModule.FileName;
        var line = new StringBuilder(Quote(self.Substring(0, self.Length - 4).Replace('\\', '/')));
        foreach (string argument in arguments) line.Append(' ').Append(Quote(argument));
        var start = new ProcessStartInfo(@"BASH", line.ToString()) { UseShellExecute = false };
        using (var process = Process.Start(start)) { process.WaitForExit(); return process.ExitCode; }
    }
}
"""


@functools.cache
def _launcher() -> Path:
    """Compile the program with the C# compiler that is a part of Windows."""
    bash = shutil.which("bash")
    assert bash, "The tests need Git for Windows, because it has Bash."
    folder = Path(tempfile.mkdtemp(prefix="launcher-"))
    source, program = folder / "launcher.cs", folder / "launcher.exe"
    source.write_text(LAUNCHER.replace("BASH", bash), encoding="utf-8")
    compiler = Path(os.environ["SYSTEMROOT"], "Microsoft.NET/Framework64/v4.0.30319/csc.exe")
    command = [str(compiler), "/nologo", f"/out:{program}", str(source)]
    result = subprocess.run(command, capture_output=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stdout
    return program


def install_program(path: Path, script: str) -> None:
    """Write the script, or replace it. The folder must be on PATH."""
    path.parent.mkdir(exist_ok=True)
    path.write_text(script, encoding="utf-8", newline="\n")
    if sys.platform == "win32":
        shutil.copyfile(_launcher(), path.with_name(f"{path.name}.exe"))
    else:
        path.chmod(0o755)
