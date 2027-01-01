# ABOUTME: Drives the selection, new folders and names on the page Files, and drops and sizes on the page Apps.
# ABOUTME: Native file dialogs cannot be clicked, so the copies call the slot that the dialog calls.
from pathlib import Path

import pytest
from driver import Driver, drop, shows, wait_until
from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from simulator import SimulatedIPhone

from idevice_configurator.gui.window import Window

NAMES = ("a.txt", "b.txt", "c.txt")


@pytest.fixture
def folder(driver: Driver, iphone: SimulatedIPhone) -> Path:
    """The page shows a folder with a folder and three files."""
    folder = iphone.media / "Mine"
    (folder / "Inner").mkdir(parents=True)
    for name in NAMES:
        (folder / name).write_text(name)
    driver.open("Files")
    driver.click("file-Mine")
    wait_until(shows(driver, "a.txt"), "the files")
    return folder


def click_with(driver: Driver, key: Qt.KeyboardModifier, name: str) -> None:
    driver.wait_idle()
    item = driver.item(name)
    center = item.mapToScene(item.boundingRect().center()).toPoint()
    QTest.mouseClick(driver.root, Qt.MouseButton.LeftButton, key, center)


def test_several_files_are_selected_and_copied(
    driver: Driver, window: Window, folder: Path, iphone: SimulatedIPhone, tmp_path: Path
) -> None:
    driver.click("file-a.txt")
    click_with(driver, Qt.KeyboardModifier.ShiftModifier, "file-c.txt")
    wait_until(lambda: driver.text("selectedFiles") == "3 selected, 15 B", "the range")
    click_with(driver, Qt.KeyboardModifier.ControlModifier, "file-Inner")
    driver.click("select-b.txt")
    wait_until(lambda: window.files.property("selected") == ["Inner", "a.txt", "c.txt"], "the selection")
    copies = tmp_path / "copies"
    window.files.pullSelected(QUrl.fromLocalFile(copies))
    wait_until(lambda: "Copied 3 items" in driver.text("message"), "the copy")
    assert {path.name for path in copies.iterdir()} == {"Inner", "a.txt", "c.txt"}
    assert window.files.property("selected") == []


def test_nothing_is_copied_if_one_file_is_already_there(
    driver: Driver, window: Window, folder: Path, tmp_path: Path
) -> None:
    (tmp_path / "b.txt").write_text("mine")
    driver.click("file-a.txt")
    driver.click("file-b.txt")
    window.files.pullSelected(QUrl.fromLocalFile(tmp_path))
    wait_until(lambda: "b.txt already exists" in driver.text("message"), "the refusal")
    assert not (tmp_path / "a.txt").exists()
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "mine"


def test_several_files_are_deleted_after_a_confirmation(driver: Driver, folder: Path) -> None:
    driver.click("select-a.txt")
    driver.click("select-c.txt")
    driver.click("deleteSelected")
    wait_until(shows(driver, "This deletes on the device: a.txt, c.txt. You cannot undo this."), "the names")
    assert (folder / "a.txt").exists()
    driver.confirm()
    wait_until(lambda: {path.name for path in folder.iterdir()} == {"Inner", "b.txt"}, "the deletion")


def test_the_folders_of_ios_cannot_be_deleted_or_renamed(
    driver: Driver, window: Window, iphone: SimulatedIPhone
) -> None:
    for name in ("DCIM", "Mine"):
        (iphone.media / name).mkdir()
    driver.open("Files")
    driver.click("select-DCIM")
    driver.click("select-Mine")
    driver.click("deleteSelected")
    driver.confirm()
    wait_until(lambda: "iOS needs the folder /DCIM" in driver.text("message"), "the refusal")
    assert (iphone.media / "Mine").exists()
    window.controller.show("")
    window.files.rename("DCIM", "Other")
    wait_until(lambda: "iOS needs the folder /DCIM" in driver.text("message"), "the other refusal")
    assert (iphone.media / "DCIM").exists()


def test_a_folder_is_made_and_renamed(driver: Driver, folder: Path) -> None:
    driver.click("newFolder")
    assert driver.item("nameDialogAccept").property("enabled") is False
    driver.fill("nameField", "a/b")
    assert driver.item("nameDialogAccept").property("enabled") is False
    driver.fill("nameField", "Letters")
    driver.click("nameDialogAccept")
    wait_until(lambda: (folder / "Letters").is_dir(), "the folder")
    wait_until(shows(driver, "Letters"), "the folder in the list")
    driver.click("rename-Letters")
    wait_until(lambda: driver.text("nameField") == "Letters", "the old name")
    driver.fill("nameField", "Post")
    driver.click("nameDialogAccept")
    wait_until(lambda: (folder / "Post").is_dir() and not (folder / "Letters").exists(), "the new name")


def test_a_new_name_does_not_replace_a_file(driver: Driver, folder: Path) -> None:
    driver.click("rename-a.txt")
    driver.fill("nameField", "b.txt")
    driver.click("nameDialogAccept")
    wait_until(lambda: "already has /Mine/b.txt" in driver.text("message"), "the refusal")
    assert (folder / "a.txt").exists()
    assert (folder / "b.txt").read_text(encoding="utf-8") == "b.txt"


def test_a_dropped_file_replaces_another_only_after_a_confirmation(
    driver: Driver, folder: Path, tmp_path: Path
) -> None:
    for name in ("a.txt", "new.txt"):
        (tmp_path / name).write_text("other")
    driver.wait_idle()
    drop(driver, "fileList", tmp_path / "a.txt", tmp_path / "new.txt")
    wait_until(shows(driver, "Replace a.txt?"), "the question")
    assert (folder / "a.txt").read_text(encoding="utf-8") == "a.txt"
    assert not (folder / "new.txt").exists()
    driver.confirm()
    wait_until(lambda: (folder / "new.txt").exists(), "the copy")
    wait_until(lambda: "Copied 2 items" in driver.text("message"), "the message")
    assert (folder / "a.txt").read_text(encoding="utf-8") == "other"


def test_a_file_is_dropped_on_an_app(driver: Driver, iphone: SimulatedIPhone, tmp_path: Path) -> None:
    iphone.apps["com.example.notes"]["UIFileSharingEnabled"] = True
    iphone.apps["com.example.other"] = {"CFBundleDisplayName": "Other", "ApplicationType": "User"}
    file = tmp_path / "note.txt"
    file.write_text("hi")
    driver.open("Apps")
    wait_until(shows(driver, "Notes Example"), "the apps")
    driver.wait_idle()
    drop(driver, "dropOn-com.example.other", file)
    wait_until(lambda: "Other does not share its documents" in driver.text("message"), "the reason")
    drop(driver, "dropOn-com.example.notes", file)
    wait_until(lambda: "Copied 1 item to Notes Example" in driver.text("message"), "the copy")
    assert (iphone.containers / "com.example.notes/Documents/note.txt").read_text(encoding="utf-8") == "hi"


def test_apps_are_sorted_by_their_size(driver: Driver, iphone: SimulatedIPhone) -> None:
    iphone.apps["com.example.other"] = {
        "CFBundleDisplayName": "Other",
        "ApplicationType": "User",
        "StaticDiskUsage": 3_000_000_000,
        "DynamicDiskUsage": 0,
    }

    def top(identifier: str) -> float:
        return driver.item(f"dropOn-{identifier}").mapToScene(driver.item("appList").position()).y()

    driver.open("Apps")
    wait_until(shows(driver, "2.0 GB"), "the size of the app and its data")
    wait_until(shows(driver, "data 500.0 MB"), "the size of the data")
    assert top("com.example.notes") < top("com.example.other")
    driver.item("appOrder").setProperty("currentIndex", 1)
    wait_until(lambda: top("com.example.other") < top("com.example.notes"), "the order by size")
