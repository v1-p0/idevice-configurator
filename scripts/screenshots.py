# ABOUTME: Makes the pictures in docs/images: the real window with the simulated iPhone of the tests.
# ABOUTME: Usage: uv run scripts/screenshots.py. It needs a graphics card and opens no window.
import os
import sys
import tempfile
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "docs/images"
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tests/gui")]


def use_home(home: Path) -> None:
    """Before Qt or the app reads the environment. The app must not see the data of the user."""
    os.environ.update({"HOME": str(home), "QT_QPA_PLATFORM": "offscreen", "LC_ALL": "C.UTF-8"})
    for name in ("DATA", "CONFIG", "STATE", "CACHE"):
        os.environ[f"XDG_{name}_HOME"] = str(home / name.lower())
    os.environ.pop("QT_QPA_PLATFORMTHEME", None)
    # Off screen, Qt selects the software renderer, which cannot draw the glass.
    os.environ.update({"QT_QUICK_BACKEND": "rhi", "QSG_RHI_BACKEND": "opengl", "QT_SCALE_FACTOR": "2"})


def fill_blueprint() -> None:
    from idevice_configurator import blueprints
    from idevice_configurator.editor import Profile

    blueprints.create("School")
    contents = {
        "Classroom Wi-Fi": ("wi-fi", {"SSID_STR": "Classroom"}),
        "Passcode": ("passcode", {"minLength": "8"}),
        "Restrictions": ("restrictions", {"allowCamera": "false", "allowAppInstallation": "false"}),
    }
    for title, (kind, values) in contents.items():
        profile = Profile.create(title)
        number = profile.add(kind)
        for key, value in values.items():
            profile.set(number, key, value)
        blueprints.new_profile_path("School", title).write_bytes(profile.dump())


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="screens-") as folder:
        home = Path(folder)
        use_home(home)

        from driver import Driver, shows, wait_until
        from PySide6.QtQuick import QQuickItemGrabResult, QSGRendererInterface
        from PySide6.QtTest import QSignalSpy, QTest
        from simulator import SimulatedIPhone, SimulatedUsbmuxd

        from idevice_configurator.gui.profile_editor import section_path
        from idevice_configurator.gui.window import Window, create_application

        server = SimulatedUsbmuxd(home / "socket")
        os.environ["USBMUXD_SOCKET_ADDRESS"] = server.address
        iphone = SimulatedIPhone(home)
        iphone.values.update({"DeviceName": "Classroom iPhone", "SerialNumber": "K7XQ2M9LPV"})
        iphone.cloud_configuration = {"IsSupervised": True, "OrganizationName": "Example School"}
        server.devices.append(iphone)
        fill_blueprint()

        application = create_application(["screenshots"])
        window = Window()
        driver = Driver(window)

        def save(name: str) -> None:
            QTest.qWait(1500)  # the end of the animations
            # Not grabWindow(): off screen, the surface has the size of the window without the scale factor.
            result = cast(QQuickItemGrabResult, driver.root.contentItem().grabToImage())
            ready = QSignalSpy(result.ready)
            if not ready.wait(5000) or not result.image().save(str(IMAGES / f"{name}.webp"), quality=90):
                raise SystemExit(f"Cannot write {name}.webp")

        wait_until(lambda: driver.text("deviceName") == "Classroom iPhone", "the device")
        wait_until(shows(driver, "Photos  40.0 GB"), "the storage")
        if driver.root.rendererInterface().graphicsApi() == QSGRendererInterface.GraphicsApi.Software:
            raise SystemExit("Qt cannot use the graphics card, so the pictures would not show the glass")
        save("overview")
        driver.open("Blueprints")
        driver.wait_idle()
        save("blueprints")
        driver.click("edit-Restrictions.mobileconfig")
        wait_until(lambda: driver.item("addSettings").isVisible(), "the editor")
        window.editor.selectPart(1)
        window.editor.toggle(section_path("Apps and App Store"))
        save("profile-editor")
        window.close()
        server.close()
        del application


if __name__ == "__main__":
    main()
