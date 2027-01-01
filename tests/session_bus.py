# ABOUTME: Starts a private D-Bus session bus for a test, with or without the desktop portal.
# ABOUTME: So the result does not depend on the desktop of the computer that runs the tests.
import subprocess
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

PORTAL = "org.freedesktop.portal.Desktop"
CONFIGURATION = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:path={socket}</listen>
  <servicedir>{services}</servicedir>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


@contextmanager
def session_bus(folder: Path, *, portal: bool) -> Generator[str]:
    """The address of a bus at `folder`/bus. With `portal`, the bus can start a portal, but the portal never works."""
    services = folder / "services"
    services.mkdir()
    if portal:
        (services / f"{PORTAL}.service").write_text(f"[D-BUS Service]\nName={PORTAL}\nExec=/bin/false\n")
    configuration = folder / "bus.conf"
    configuration.write_text(CONFIGURATION.format(socket=folder / "bus", services=services))
    command = ["dbus-daemon", "--nofork", "--print-address=1", f"--config-file={configuration}"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, encoding="utf-8") as process:
        assert process.stdout is not None
        try:
            # The line comes when the bus accepts connections.
            assert process.stdout.readline().startswith("unix:path=")
            yield f"unix:path={folder / 'bus'}"
        finally:
            process.terminate()
