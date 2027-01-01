# ABOUTME: Checks the animations: they end in the right place, stop at rest, and the desktop can switch them off.
# ABOUTME: It reads positions from the real window while the animations run.
import pytest
from driver import Driver, wait_until
from PySide6.QtCore import QObject, QPointF
from PySide6.QtQuick import QQuickItem
from simulator import SimulatedIPhone


def top(item: QQuickItem) -> float:
    return item.mapToScene(QPointF(0, 0)).y()


def is_under(capsule: QQuickItem, tab: QQuickItem) -> bool:
    return abs(top(capsule) - top(tab)) < 1 and abs(capsule.height() - tab.height()) < 1


def test_the_capsule_flows_to_the_selected_tab(driver: Driver) -> None:
    capsule = driver.item("tabCapsule")
    wait_until(lambda: is_under(capsule, driver.item("page-Overview")), "the capsule at the first tab")
    start, tallest = top(capsule), driver.item("page-Tools").height()
    positions: list[float] = []

    def arrived() -> bool:
        nonlocal tallest
        positions.append(top(capsule))
        tallest = max(tallest, capsule.height())
        return is_under(capsule, driver.item("page-Tools"))

    driver.click("page-Tools")
    wait_until(arrived, "the capsule at the last tab")
    assert any(start + 5 < position < positions[-1] - 5 for position in positions)
    # The front moves faster than the back, so the capsule is longer on its way.
    assert tallest > driver.item("page-Tools").height() + 20
    driver.click("page-Backup")
    wait_until(lambda: is_under(capsule, driver.item("page-Backup")), "the way back")


def test_the_capsule_follows_a_change_of_the_window(driver: Driver) -> None:
    driver.open("Blueprints")
    driver.root.setHeight(driver.root.minimumHeight())
    wait_until(lambda: is_under(driver.item("tabCapsule"), driver.item("page-Blueprints")), "the capsule")


def test_a_page_fades_in_and_is_then_opaque(driver: Driver) -> None:
    pages = driver.item("pages")
    wait_until(lambda: pages.opacity() == 1, "the first page")
    values: list[float] = []
    driver.click("page-Backup")
    wait_until(lambda: values.append(pages.opacity()) or (min(values) < 1 and values[-1] == 1), "the page")


def test_a_dialog_grows_and_is_then_in_its_final_size(iphone: SimulatedIPhone, driver: Driver) -> None:
    del iphone
    driver.click("restart")
    dialog = driver.root.findChild(QObject, "confirmation")
    assert dialog is not None
    wait_until(lambda: dialog.property("opacity") == 1 and dialog.property("scale") == 1, "the dialog")
    driver.click("confirmationCancel")
    wait_until(lambda: not dialog.property("visible"), "the end of the dialog")


@pytest.mark.parametrize("page", ["Overview", "Blueprints"])
def test_nothing_is_animated_at_rest(driver: Driver, page: str) -> None:
    """An animation without an end keeps the graphics card awake."""
    driver.open(page)
    driver.wait_idle()
    wait_until(lambda: driver.item("pages").opacity() == 1, "the page")

    def running() -> list[str]:
        found = driver.root.findChildren(QObject)
        kinds = ("Animation", "Animator")
        return [
            item.metaObject().className()
            for item in found
            if item.metaObject().className().endswith(kinds) and item.property("running")
        ]

    wait_until(lambda: running() == [], "the end of all animations")


def test_the_desktop_can_switch_the_motion_off(driver: Driver) -> None:
    driver.root.setProperty("reducedMotion", True)
    capsule = driver.item("tabCapsule")
    wait_until(lambda: is_under(capsule, driver.item("page-Overview")), "the capsule at the first tab")
    positions: set[int] = set()
    driver.click("page-Tools")
    wait_until(lambda: positions.add(round(top(capsule))) or is_under(capsule, driver.item("page-Tools")), "the tab")
    assert len(positions) <= 2
    assert driver.item("pages").opacity() == 1
