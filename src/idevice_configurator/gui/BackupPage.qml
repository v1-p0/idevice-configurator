// ABOUTME: The page that makes, schedules and restores backups of the device.
// ABOUTME: The progress and the Cancel button show only while a backup runs.
import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject care
    required property QtObject nerd
    required property Item backdrop
    required property TypedConfirmation typedConfirmation
    required property EncryptionDialog encryption
    readonly property bool ready: controller.device.name !== undefined

    spacing: 16
    onVisibleChanged: nerd.watchBackup(visible)
    Component.onCompleted: nerd.watchBackup(visible)

    FolderDialog {
        id: folderDialog
        title: "Choose the backup folder"
        onAccepted: page.controller.chooseDirectory(selectedFolder)
    }

    function setSchedule(kind: string): void {
        care.setSchedule(kind, startTime.currentText, Number(versions.currentText));
    }

    PasswordDialog { id: restorePassword; objectName: "restorePassword" }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 12

            Heading { text: "Backup"; symbol: "archive" }
            RowLayout {
                spacing: 8
                PlainLabel {
                    objectName: "encryption"
                    Layout.fillWidth: true
                    visible: text !== ""
                    wrapMode: Text.WordWrap
                    color: Theme.secondaryText
                    text: {
                        if (!page.ready)
                            return "";
                        return page.controller.device.encrypted
                            ? "Backups of this device are encrypted."
                            : "Backups of this device are not encrypted, so they lack saved passwords and Health data.";
                    }
                }
                GlassButton {
                    objectName: "changeEncryption"
                    visible: page.ready
                    text: page.ready && page.controller.device.encrypted ? "Stop encryption…" : "Encrypt…"
                    symbol: page.ready && page.controller.device.encrypted ? "lock-open" : "lock"
                    enabled: !page.controller.busy
                    onClicked: page.encryption.open()
                }
            }
            RowLayout {
                spacing: 8
                PlainLabel {
                    Layout.fillWidth: true
                    elide: Text.ElideMiddle
                    text: page.controller.directory
                }
                GlassButton {
                    text: "Choose folder…"
                    symbol: "folder-open"
                    enabled: !page.controller.busy
                    onClicked: folderDialog.open()
                }
            }
            RowLayout {
                spacing: 8
                PlainLabel { text: "Older versions to keep"; color: Theme.secondaryText }
                GlassMenu {
                    id: versions
                    objectName: "versions"
                    implicitWidth: 80
                    model: ["0", "1", "3", "7", "14"]
                }
                Item { Layout.fillWidth: true }
                GlassButton {
                    objectName: "backUp"
                    text: "Back up"
                    symbol: "download"
                    highlighted: true
                    enabled: page.ready && !page.controller.busy
                    onClicked: page.controller.backUp(Number(versions.currentText))
                }
            }
            WorkProgress { controller: page.controller; barName: "progress"; cancelName: "cancel" }
            NerdBlock { objectName: "backupFacts"; nerd: page.nerd; lines: page.nerd.facts.backup; columns: 2 }
        }
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 12

            Heading { text: "Automatic backups"; symbol: "clock" }
            RowLayout {
                spacing: 8
                Repeater {
                    model: [["", "Off"], ["hourly", "Hourly"], ["daily", "Daily"], ["weekly", "Weekly"]]
                    GlassButton {
                        required property var modelData
                        objectName: "schedule-" + modelData[0]
                        text: modelData[1]
                        highlighted: page.care.kind === modelData[0]
                        enabled: !page.controller.busy && (modelData[0] === "" || page.ready)
                        onClicked: {
                            // There is nothing to switch off if no schedule is on.
                            if (modelData[0] !== "" || page.care.schedule !== "")
                                page.setSchedule(modelData[0]);
                        }
                    }
                }
                Item { Layout.fillWidth: true }
                PlainLabel { text: "at"; color: Theme.secondaryText }
                GlassMenu {
                    id: startTime
                    objectName: "startTime"
                    implicitWidth: 100
                    Accessible.name: "Time of the daily and weekly backups"
                    enabled: !page.controller.busy && page.ready
                    model: Array.from({ length: 24 }, (_, hour) => String(hour).padStart(2, "0") + ":00")
                    // In the evening, somebody is probably near the device for its passcode.
                    Component.onCompleted: currentIndex = model.indexOf(page.care.time || "20:00")
                    onActivated: {
                        if (page.care.kind === "daily" || page.care.kind === "weekly")
                            page.setSchedule(page.care.kind);
                    }
                    Connections {
                        target: page.care
                        // If systemd refuses another time, the menu goes back to the one that is on.
                        function onChanged(): void {
                            if (page.care.time !== "")
                                startTime.currentIndex = startTime.model.indexOf(page.care.time);
                        }
                    }
                }
            }
            PlainLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.secondaryText
                text: "A schedule uses this device, the folder and the number of older versions above. "
                    + "A weekly backup starts on Monday. "
                    + "The device can ask for its passcode. Then this computer shows a notification."
            }
            PlainLabel {
                objectName: "lastAutomaticBackup"
                Layout.fillWidth: true
                visible: text !== ""
                wrapMode: Text.WordWrap
                text: page.care.lastBackup
            }
            NerdBlock { objectName: "scheduleFacts"; nerd: page.nerd; lines: page.nerd.facts.schedule }
            Timer {
                interval: 10000
                repeat: true
                running: page.visible
                triggeredOnStart: true
                onTriggered: page.care.refresh()
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 12

            Heading { text: "Restore"; symbol: "rotate-ccw-clock" }
            RowLayout {
                spacing: 8
                BackupMenu { id: saved; objectName: "restoreMenu"; controller: page.controller }
                GlassButton {
                    objectName: "restore"
                    text: "Restore…"
                    symbol: "upload"
                    destructive: true
                    enabled: page.ready && !page.controller.busy && saved.count > 0
                    onClicked: {
                        const udid = page.controller.udid;
                        const backup = page.controller.savedBackups[page.controller.backupIndex];
                        page.typedConfirmation.askName(
                            "Restore this backup to the device?",
                            "It replaces the data on the device with: " + saved.selected, "Restore",
                            page.controller.device.name,
                            () => restorePassword.askFor(
                                backup.encrypted, "Restore",
                                password => page.care.restore(udid, backup.identifier, password, "")));
                    }
                }
            }
        }
    }

    Item { Layout.fillHeight: true }
}
