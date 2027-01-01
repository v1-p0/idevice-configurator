# ABOUTME: The driver for the tests of the pages: it waits until the window has read the simulated iPhone.
# ABOUTME: It replaces the driver of the folder above, which starts without a device.
import pytest
from driver import Driver, wait_until
from simulator import SimulatedIPhone

from idevice_configurator.gui.window import Window


@pytest.fixture
def driver(iphone: SimulatedIPhone, window: Window) -> Driver:
    del iphone
    driver = Driver(window)
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    return driver
