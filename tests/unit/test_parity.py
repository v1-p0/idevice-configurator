# ABOUTME: Compares the desktop app with the command line: each function of the app must have a command.
# ABOUTME: A new slot fails the test until it is in the list here, with its command or the reason why it needs none.
import argparse
import ast
import shlex
from pathlib import Path

import pytest

from idevice_configurator import cli, gui

# The command, or a reason in parentheses for what only a window has.
VIEW = "(only what the window shows: the selection, the scrolling, the open entry)"
ENCRYPTION = "backup encryption"
FUNCTIONS = {
    "Blueprints.addFiles": "blueprint add",
    "Blueprints.addHomeScreen": "blueprint add-home-screen",
    "Blueprints.apply": "blueprint apply --identity --all-devices",
    "Blueprints.create": "blueprint create",
    "Blueprints.editProfile": "profile edit",
    "Blueprints.exportProfile": "blueprint show",
    "Blueprints.load": "blueprint list",
    "Blueprints.newProfile": "profile create",
    "Blueprints.remove": "blueprint delete",
    "Blueprints.removeItem": "blueprint remove",
    "Blueprints.select": "blueprint show",
    "Blueprints.signProfile": "profile sign --identity --certificate --key",
    "Care.changePassword": ENCRYPTION,
    "Care.refresh": "backup status",
    "Care.restore": "backup restore --source --confirm",
    "Care.setSchedule": "backup schedule --every --keep",
    "Controller.allowWifi": "wifi",
    "Controller.backUp": "backup create --keep",
    "Controller.cancel": "(Ctrl+C)",
    "Controller.chooseDirectory": "settings set --backup-folder",
    "Controller.connectWireless": "info --udid --host",
    "Controller.exportFormats": "messages export --help",
    "Controller.exportHasDays": "messages export --help",
    "Controller.exportRecords": "messages export --chat --from --to --files",
    "Controller.loadBackups": "backup list",
    "Controller.poll": "devices",
    "Controller.power": "restart",
    "Controller.refresh": "info",
    "Controller.rename": "rename",
    "Controller.select": "info --udid",
    "Controller.selectBackup": "backup info",
    "Controller.setKeepAwake": "settings set --keep-awake --stay-awake",
    "Apps.explainNoDocuments": "files push --app",
    "Apps.install": "apps install",
    "Apps.installFromStore": "store install --purchase",
    "Apps.load": "apps list --details",
    "Apps.searchStore": "store search",
    "Apps.uninstall": "apps uninstall",
    "Files.activate": VIEW,
    "Files.clearSelection": VIEW,
    "Files.load": "files ls --long",
    "Files.makeFolder": "files mkdir",
    "Files.openApp": "files ls --app",
    "Files.openFolder": "files ls",
    "Files.openParent": "files ls",
    "Files.pull": "files pull",
    "Files.pullPhotos": "photos pull",
    "Files.pullSelected": "files pull",
    "Files.push": "files push",
    "Files.pushToApp": "files push --app",
    "Files.remove": "files rm",
    "Files.removeSelected": "files rm",
    "Files.rename": "files rename",
    "Files.replace": "files push --force",
    "Files.toggle": VIEW,
    "Tools.addContacts": "contacts add",
    "Tools.filterLog": "log --match",
    "Tools.prepareScreen": "screen prepare",
    "Tools.pullCrashes": "crashes pull",
    "Tools.pullMusic": "music pull",
    "Tools.restoreHomeScreen": "home-screen restore",
    "Tools.saveContacts": "contacts save",
    "Tools.saveHomeScreen": "home-screen save",
    "Tools.saveScreen": "screen save",
    "Tools.startLog": "log",
    "Tools.startScreen": "screen watch --every",
    "Tools.stopLog": "(Ctrl+C)",
    "Tools.stopScreen": "(Ctrl+C)",
    "Manage.clearPasscode": "passcode clear --confirm",
    "Manage.createIdentity": "identity create --organization",
    "Manage.erase": "erase --confirm",
    "Manage.installFile": "profile install --identity",
    "Manage.installKiosk": "profile kiosk",
    "Manage.installProvisioning": "provisioning install",
    "Manage.installRestrictions": "profile restrictions --deny --force",
    "Manage.installWifi": "profile wifi --hidden",
    "Manage.load": "profile list",
    "Manage.loadProvisioning": "provisioning list",
    "Manage.removeProfile": "profile remove --identity",
    "Manage.removeProvisioning": "provisioning remove",
    "Manage.saveToken": "passcode save-token",
    "Manage.selectIdentity": "identity show",
    "Manage.setWallpaper": "wallpaper --screen",
    "Manage.supervise": "supervise --activate",
    "Move.check": "move check",
    "Move.goBack": VIEW,
    "Move.restore": "move restore --confirm",
    "Move.skipOldDevice": "move check",
    "Move.startAgain": VIEW,
    "Move.useBackup": "move check",
    "Move.useNewDevice": "move restore",
    "Move.useOldDevice": "backup create",
    "NerdStats.copy": "details",
    "NerdStats.copyAll": "details --private",
    "NerdStats.load": "details",
    "NerdStats.show": "settings set --nerd-stats --stats",
    "NerdStats.watchBackup": "backup info",
    "NerdStats.watchOverview": "battery --watch",
    "Overview.load": "storage",
    "Photos.clearSelection": VIEW,
    "Photos.copy": "photos copy",
    "Photos.enlarge": "photos show",
    "Photos.filter": "photos list --kind",
    "Photos.isSelected": VIEW,
    "Photos.load": "photos list --formats",
    "Photos.monthSelected": VIEW,
    "Photos.setColumns": VIEW,
    "Photos.thumbnail": "photos show",
    "Photos.toggle": VIEW,
    "Photos.toggleMonth": "photos copy --from --to",
    "Preview.close": VIEW,
    "Preview.stop": VIEW,
    "ProfileEditor.addEntry": "profile edit",
    "ProfileEditor.addPart": "profile add",
    "ProfileEditor.checked": "profile show",
    "ProfileEditor.choice": "profile show",
    "ProfileEditor.copyPart": "profile export",
    "ProfileEditor.dropPart": "profile drop",
    "ProfileEditor.duplicatePart": "profile duplicate",
    "ProfileEditor.exportPart": "profile export",
    "ProfileEditor.hasOption": "profile show",
    "ProfileEditor.importChosen": "profile import",
    "ProfileEditor.importFiles": "profile import --kind",
    "ProfileEditor.pastePart": "profile import",
    "ProfileEditor.problem": "profile check",
    "ProfileEditor.raiseEntry": "profile raise",
    "ProfileEditor.raw": "profile export",
    "ProfileEditor.removeEntry": "profile edit",
    "ProfileEditor.renewIdentifiers": "profile renew",
    "ProfileEditor.save": "profile edit",
    "ProfileEditor.selectPart": VIEW,
    "ProfileEditor.setChecked": "profile edit",
    "ProfileEditor.setChoice": "profile edit",
    "ProfileEditor.setFile": "profile edit",
    "ProfileEditor.setOnlySet": "profile show",
    "ProfileEditor.setOption": "profile edit",
    "ProfileEditor.setRaw": "profile edit --raw",
    "ProfileEditor.setSearch": "profile search",
    "ProfileEditor.setText": "profile edit",
    "ProfileEditor.setVersions": "profile check --from-ios --to-ios",
    "ProfileEditor.showResult": VIEW,
    "ProfileEditor.text": "profile show",
    "ProfileEditor.toggle": VIEW,
    "Update.download": "update download",
    "Update.explainOpenWindow": VIEW,
    "Update.install": "update install --confirm",
    "Update.leaveRecovery": "update leave-recovery",
    "Update.look": "update check",
    "Viewer.copyFiles": "backup extract --file",
    "Viewer.enlarge": "backup extract --file",
    "Viewer.load": "messages show",
    "Viewer.picture": "contacts pictures",
    "Viewer.search": "messages show --search",
    "Viewer.selectGroup": "messages show --chat",
    "Viewer.selectPerson": "contacts show --search",
}
# Functions of the app that have a command but no slot of their own.
OTHERS = [
    "apps icon",
    "backup encryption",
    "backup files --search",
    "backup restore-app",
    "backup unschedule",
    "connection --watch",
    "devices --known",
    "messages chats",
    "screen lock-screen",
    "shutdown",
    "whatsapp show",
]


def slots() -> set[str]:
    """The public functions that the QML files can call."""
    found: set[str] = set()
    for file in Path(gui.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ClassDef):
                continue
            for method in node.body:
                if isinstance(method, ast.FunctionDef) and not method.name.startswith("_"):
                    marks = [mark.func for mark in method.decorator_list if isinstance(mark, ast.Call)]
                    if any(isinstance(mark, ast.Name) and mark.id == "Slot" for mark in marks):
                        found.add(f"{node.name}.{method.name}")
    return found


def options(parser: argparse.ArgumentParser) -> set[str]:
    return {option for action in parser._actions for option in action.option_strings}  # pyright: ignore[reportPrivateUsage]


def groups(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:  # pyright: ignore[reportPrivateUsage]
        if isinstance(action, argparse._SubParsersAction):  # pyright: ignore[reportPrivateUsage]
            return dict(action.choices)  # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
    return {}


def test_each_function_of_the_app_is_in_the_list() -> None:
    assert slots() == FUNCTIONS.keys()


@pytest.mark.parametrize(
    "command", sorted({text for text in FUNCTIONS.values() if not text.startswith("(")} | {*OTHERS})
)
def test_the_command_exists(command: str) -> None:
    top = parser = cli.build_parser()
    words = shlex.split(command)
    for word in (word for word in words if not word.startswith("--")):
        assert word in groups(parser), command
        parser = groups(parser)[word]
    assert not groups(parser), f"{command} is only a group"
    assert {word for word in words if word.startswith("--")} <= options(parser) | options(top), command
