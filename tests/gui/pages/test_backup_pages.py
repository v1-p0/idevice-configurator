# ABOUTME: Drives the view of saved records and the care for backups in the real window.
# ABOUTME: A fake systemctl on PATH takes the calls for automatic backups.
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from backup_factory import NOTE_TEXT, BackupFile, app_files, create_backup, reminder_and_wallet_files, sms_database
from driver import Driver, shows, wait_until
from programs import install_program
from PySide6.QtCore import Q_ARG
from simulator import SimulatedIPhone

from idevice_configurator import automatic
from idevice_configurator.gui.window import Window


def saved_backup(home: Path, driver: Driver, password: str = "") -> None:
    files = [BackupFile("HomeDomain", "Library/SMS/sms.db", sms_database()), *app_files(), *reminder_and_wallet_files()]
    create_backup(home / "iPhone Backups/saved", files, password)
    driver.click("refresh")
    driver.wait_idle()
    driver.open("Data")


def test_messages_are_shown_by_chat_and_searched(driver: Driver, window: Window, home: Path) -> None:
    saved_backup(home, driver)
    driver.click("view")
    wait_until(shows(driver, "Dinner?"), "the newest chat")
    assert window.viewer.property("groups") == ["Family", "+420111222333"]
    driver.click("group-1")
    wait_until(shows(driver, "Hello"), "the other chat")
    driver.fill("recordSearch", "DOBR")
    wait_until(lambda: not shows(driver, "Hello")(), "the search")
    assert window.viewer.property("count") == 1


def test_an_encrypted_backup_asks_for_its_password_to_show_notes(driver: Driver, home: Path) -> None:
    saved_backup(home, driver, "secret")
    driver.click("kind-notes")
    driver.click("view")
    driver.fill("passwordDialogField", "secret")
    driver.click("passwordDialogAccept")
    wait_until(shows(driver, NOTE_TEXT), "the note")


def test_any_file_of_a_backup_is_found_and_copied(driver: Driver, home: Path) -> None:
    saved_backup(home, driver)
    driver.click("kind-files")
    driver.click("view")
    driver.fill("recordSearch", "sms.db")
    wait_until(shows(driver, "Library/SMS/sms.db"), "the files")
    driver.fill("recordSearch", "logo.png")
    wait_until(lambda: not shows(driver, "Library/SMS/sms.db")(), "the search")
    driver.click("copyFiles-0")
    wait_until(lambda: "Copied 1" in driver.text("message"), "the copy")
    (logo,) = (home / "iPhone Exports").rglob("logo.png")
    assert logo.read_bytes() == b"logo"


def test_the_view_is_cleared_when_another_backup_is_selected(driver: Driver, window: Window, home: Path) -> None:
    create_backup(home / "iPhone Backups/another", app_files())
    saved_backup(home, driver)
    driver.click("kind-notes")
    driver.click("view")
    wait_until(lambda: window.viewer.property("count") == 2, "the notes")
    window.controller.selectBackup(1)
    assert window.viewer.property("count") == 0


def test_encryption_is_switched_on_and_off(driver: Driver, iphone: SimulatedIPhone) -> None:
    driver.open("Backup")
    driver.click("changeEncryption")
    driver.fill("newPassword", "one")
    driver.fill("repeatedPassword", "two")
    assert driver.item("encryptionDialogAccept").property("enabled") is False
    driver.fill("repeatedPassword", "one")
    driver.click("encryptionDialogAccept")
    wait_until(lambda: "are encrypted" in driver.text("encryption"), "the encryption")
    driver.click("changeEncryption")
    driver.fill("newPassword", "one")
    driver.click("encryptionDialogAccept")
    wait_until(lambda: "not encrypted" in driver.text("encryption"), "the end of the encryption")
    assert iphone.backup_passwords == [("", "one"), ("one", "")]


def test_a_backup_is_restored_after_the_name_is_typed(driver: Driver, iphone: SimulatedIPhone, home: Path) -> None:
    create_backup(home / "iPhone Backups/saved", app_files())
    driver.click("refresh")
    driver.open("Backup")
    driver.click("restore")
    driver.fill("typedName", "Test iPhone")
    driver.click("typedConfirmationAccept")
    wait_until(lambda: "Restore complete" in driver.text("message"), "the restore")
    assert iphone.restored_manifest == (home / "iPhone Backups/saved/Manifest.plist").read_bytes()


def test_a_schedule_that_systemd_refuses_does_not_show_as_on(
    driver: Driver, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    install_program(folder / "systemctl", "#!/bin/sh\necho refused >&2; exit 1\n")
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    driver.open("Backup")
    driver.click("schedule-daily")
    wait_until(lambda: "refused" in driver.text("message"), "the error")
    assert driver.item("schedule-daily").property("highlighted") is False
    assert driver.item("schedule-").property("highlighted") is True


def test_automatic_backups_are_switched_on_and_off(
    driver: Driver, home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    install_program(folder / "systemctl", "#!/bin/sh\n")
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    driver.open("Backup")
    driver.click("schedule-daily")
    timer = home / "config/systemd/user/idevice-configurator-backup.timer"
    wait_until(lambda: "Automatic backups are on" in driver.text("message"), "the schedule")
    assert "OnCalendar=*-*-* 20:00:00" in timer.read_text(encoding="utf-8")
    assert driver.item("schedule-daily").property("highlighted") is True
    driver.click("schedule-")
    wait_until(lambda: not timer.exists(), "the end of the schedule")


def test_the_time_of_an_automatic_backup_is_selected(
    driver: Driver, home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "bin/systemctl"
    program.parent.mkdir()
    install_program(program, "#!/bin/sh\n")
    monkeypatch.setenv("PATH", f"{program.parent}{os.pathsep}{os.environ['PATH']}")
    timer = home / "config/systemd/user/idevice-configurator-backup.timer"

    def choose(hour: int) -> None:
        """What a click on an entry of the menu does."""
        menu = driver.item("startTime")
        menu.setProperty("currentIndex", hour)
        menu.metaObject().invokeMethod(menu, "activated", Q_ARG(int, hour))

    driver.open("Backup")
    assert driver.item("startTime").property("currentText") == "20:00"
    choose(7)
    assert not timer.exists(), "A time alone does not switch the backups on."
    driver.click("schedule-weekly")
    wait_until(timer.exists, "the schedule")
    assert "OnCalendar=Mon *-*-* 07:00:00" in timer.read_text(encoding="utf-8")
    assert driver.item("schedule-weekly").property("highlighted") is True
    choose(22)
    assert "OnCalendar=Mon *-*-* 22:00:00" in timer.read_text(encoding="utf-8")
    install_program(program, "#!/bin/sh\necho refused >&2; exit 1\n")
    choose(3)
    assert "OnCalendar=Mon *-*-* 22:00:00" in timer.read_text(encoding="utf-8")
    assert driver.item("startTime").property("currentText") == "22:00"
    install_program(program, "#!/bin/sh\n")
    driver.click("schedule-hourly")
    wait_until(lambda: "OnCalendar=hourly" in timer.read_text(encoding="utf-8"), "the hourly schedule")
    choose(5)
    assert "OnCalendar=hourly" in timer.read_text(encoding="utf-8")


def test_the_page_shows_the_last_automatic_backup(
    driver: Driver, window: Window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    install_program(folder / "systemctl", "#!/bin/sh\n")
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    driver.open("Backup")
    assert driver.item("lastAutomaticBackup").property("visible") is False
    driver.click("schedule-daily")
    wait_until(lambda: "Automatic backups are on" in driver.text("message"), "the schedule")
    start = datetime(2026, 12, 28, 20, 0).astimezone()
    automatic.save(automatic.Result(start, start, "No device answers."))
    window.care.refresh()
    text = driver.text("lastAutomaticBackup")
    assert "2026-12-28 20:00" in text
    assert "No device answers." in text
    assert "15 minutes" in text
    automatic.save(automatic.Result(start, start + timedelta(minutes=85)))
    window.care.refresh()
    assert "85 minutes" in driver.text("lastAutomaticBackup")
    automatic.save(automatic.Result(start))
    window.care.refresh()
    assert "started" in driver.text("lastAutomaticBackup")


def test_all_menus_and_the_restore_use_the_same_backup(driver: Driver, iphone: SimulatedIPhone, home: Path) -> None:
    create_backup(home / "iPhone Backups/another", app_files())
    saved_backup(home, driver, "secret")
    for index, name in ((1, "saved"), (0, "another"), (1, "saved")):
        driver.item("savedBackups").setProperty("currentIndex", index)
        driver.item("savedBackups").metaObject().invokeMethod(
            driver.item("savedBackups"), "activated", Q_ARG(int, index)
        )
        for menu in ("savedBackups", "restoreMenu"):
            assert f"({name})" in driver.item(menu).property("contentItem").property("text")
    driver.open("Backup")
    driver.click("restore")
    assert shows(driver, "It replaces the data on the device with: Test iPhone (saved), encrypted")()
    driver.fill("typedName", "Test iPhone")
    driver.click("typedConfirmationAccept")
    driver.fill("restorePasswordField", "secret")
    driver.click("restorePasswordAccept")
    wait_until(lambda: "Restore complete" in driver.text("message"), "the restore")
    assert iphone.restored_manifest == (home / "iPhone Backups/saved/Manifest.plist").read_bytes()


def test_the_data_of_one_app_is_restored(driver: Driver, iphone: SimulatedIPhone, home: Path) -> None:
    create_backup(home / "iPhone Backups/saved", [BackupFile("AppDomain-com.example.notes", "a", b"a")], "secret")
    driver.click("refresh")
    driver.wait_idle()
    driver.open("Apps")
    driver.click("restoreApp-com.example.notes")
    assert shows(driver, "It replaces the data of the app with the data in: Test iPhone (saved), encrypted")()
    driver.fill("typedName", "Test iPhone")
    driver.click("typedConfirmationAccept")
    driver.fill("restoreAppPasswordField", "secret")
    driver.click("restoreAppPasswordAccept")
    wait_until(lambda: "Restore complete" in driver.text("message"), "the restore")
    assert iphone.restore_options is not None
    assert iphone.restore_options["RemoveItemsNotRestored"] is False
