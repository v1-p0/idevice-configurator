// ABOUTME: The page that moves the data of an old device to a new one, one step at a time.
// ABOUTME: Only the last step changes the new device, and only after all checks and the typed name.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject nerd
    required property QtObject move
    required property Item backdrop
    required property TypedConfirmation typedConfirmation
    required property EncryptionDialog encryption
    readonly property bool ready: controller.device.name !== undefined
    readonly property bool available: ready && !controller.busy
    readonly property bool passed: ready && move.passedUdid === controller.udid

    spacing: 16

    component Explanation: PlainLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        color: Theme.secondaryText
    }

    PasswordDialog { id: movePassword; objectName: "movePassword" }

    ExperimentalNote {
        objectName: "moveNote"
        Layout.fillWidth: true
        backdrop: page.backdrop
        text: "Experimental: the restore to a new device was never tested on a real device. "
            + "Keep the old device and its data until you have checked the new one."
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 14

            RowLayout {
                spacing: 18
                Repeater {
                    model: ["Old device", "Backup", "New device", "Restore"]
                    SymbolLabel {
                        required property string modelData
                        required property int index
                        symbol: page.move.step > index ? "check" : ""
                        color: page.move.step === index ? Theme.text : Theme.secondaryText
                        font.weight: page.move.step === index ? Font.Bold : Font.Normal
                        text: (index + 1) + ". " + modelData
                    }
                }
            }

            ColumnLayout {
                visible: page.move.step === 0
                spacing: 12
                Heading { text: "Connect the old device"; symbol: "smartphone" }
                PlainLabel {
                    objectName: "moveOldDevice"
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: page.ready ? "Selected: " + page.controller.device.name
                        : "Connect it by USB, then select it in the list on the left."
                }
                Explanation {
                    visible: page.ready
                    text: page.ready && page.controller.device.encrypted
                        ? "Its backups are encrypted, so saved passwords and Health data also move."
                        : "Its backups are not encrypted. Without encryption, saved passwords and Health data do not move."
                }
                Explanation {
                    text: "These do not move: eSIM, cards in Apple Pay, and Face ID or Touch ID. "
                        + "The new device downloads the apps again from the App Store."
                }
                RowLayout {
                    spacing: 8
                    GlassButton {
                        objectName: "moveSkip"
                        text: "I have a backup"
                        enabled: !page.controller.busy
                        onClicked: page.move.skipOldDevice()
                    }
                    Item { Layout.fillWidth: true }
                    GlassButton {
                        objectName: "moveEncrypt"
                        visible: page.ready && !page.controller.device.encrypted
                        text: "Encrypt…"
                        symbol: "lock"
                        enabled: page.available
                        onClicked: page.encryption.open()
                    }
                    GlassButton {
                        objectName: "moveUseOld"
                        text: "Use this device"
                        highlighted: true
                        enabled: page.available
                        onClicked: page.move.useOldDevice()
                    }
                }
            }

            ColumnLayout {
                visible: page.move.step === 1
                spacing: 12
                Heading { text: "Back up the old device"; symbol: "archive" }
                Explanation {
                    text: page.move.oldUdid === "" ? "Select the backup of the old device."
                        : "Make a new backup, or select an existing one."
                }
                BackupMenu { id: saved; objectName: "moveBackups"; controller: page.controller }
                WorkProgress { controller: page.controller; barName: "moveProgress"; cancelName: "moveCancel" }
                RowLayout {
                    spacing: 8
                    GlassButton {
                        objectName: "moveBack-1"
                        text: "Back"
                        enabled: !page.controller.busy
                        onClicked: page.move.goBack()
                    }
                    Item { Layout.fillWidth: true }
                    GlassButton {
                        objectName: "moveBackUp"
                        visible: page.move.oldUdid !== ""
                        text: "Back up now"
                        symbol: "download"
                        enabled: page.available && page.controller.udid === page.move.oldUdid
                        onClicked: page.controller.backUp(0)
                    }
                    GlassButton {
                        objectName: "moveUseBackup"
                        text: "Use this backup"
                        highlighted: true
                        enabled: saved.count > 0 && !page.controller.busy
                        onClicked: page.move.useBackup()
                    }
                }
            }

            ColumnLayout {
                visible: page.move.step === 2
                spacing: 12
                Heading { text: "Connect the new device"; symbol: "smartphone" }
                PlainLabel {
                    objectName: "moveNewDevice"
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: page.ready ? "Selected: " + page.controller.device.name
                        : "Connect it by USB, then select it in the list on the left."
                }
                Explanation { text: "The backup is from: " + (page.move.saved.device_name ?? "") }
                NerdLine {
                    objectName: "moveFacts"
                    Layout.fillWidth: true
                    nerd: page.nerd
                    text: page.move.facts
                }
                CheckList {
                    objectName: "moveChecks"
                    checks: page.ready && page.move.checkedUdid === page.controller.udid ? page.move.checks : []
                }
                RowLayout {
                    spacing: 8
                    GlassButton {
                        objectName: "moveBack-2"
                        text: "Back"
                        enabled: !page.controller.busy
                        onClicked: page.move.goBack()
                    }
                    Item { Layout.fillWidth: true }
                    GlassButton {
                        objectName: "moveCheck"
                        text: "Check this device"
                        symbol: "list-todo"
                        highlighted: !page.passed
                        enabled: page.available
                        onClicked: page.move.check()
                    }
                    GlassButton {
                        objectName: "moveUseNew"
                        text: "Continue"
                        highlighted: page.passed
                        enabled: page.passed && !page.controller.busy
                        onClicked: page.move.useNewDevice()
                    }
                }
            }

            ColumnLayout {
                visible: page.move.step === 3
                spacing: 12
                Heading { text: "Restore the backup"; symbol: "upload" }
                PlainLabel {
                    objectName: "moveSummary"
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: !page.ready ? "Connect the new device."
                        : !page.passed ? page.controller.device.name + " did not pass the checks. Go back and check it."
                        : "The data in the backup of " + page.move.saved.device_name + " replaces the data on "
                            + page.controller.device.name + "."
                }
                Explanation { text: "Keep the device connected and unlocked. It restarts at the end." }
                WorkProgress { controller: page.controller }
                RowLayout {
                    spacing: 8
                    GlassButton {
                        objectName: "moveBack-3"
                        text: "Back"
                        enabled: !page.controller.busy
                        onClicked: page.move.goBack()
                    }
                    Item { Layout.fillWidth: true }
                    GlassButton {
                        objectName: "moveRestore"
                        text: "Restore…"
                        symbol: "upload"
                        destructive: true
                        enabled: page.passed && !page.controller.busy
                        onClicked: {
                            const udid = page.controller.udid;
                            page.typedConfirmation.askName(
                                "Restore to this device?",
                                "It replaces the data on the device with the backup of "
                                    + page.move.saved.device_name + ". You cannot undo this.", "Restore",
                                page.controller.device.name,
                                () => movePassword.askFor(page.move.saved.encrypted, "Restore",
                                                          password => page.move.restore(udid, password)));
                        }
                    }
                }
            }

            ColumnLayout {
                visible: page.move.step === 4
                spacing: 12
                Heading { text: "Finish on the new device"; symbol: "list-todo" }
                Repeater {
                    model: [
                        "Wait for the restart, connect to Wi-Fi and sign in with the Apple Account.",
                        "Leave the device on Wi-Fi until all apps are there.",
                        "Move the eSIM in Settings, Cellular, or with the help of the operator.",
                        "Add the cards to Wallet again, and set up Face ID or Touch ID.",
                        "Move WhatsApp and authenticator apps with their own instructions.",
                        "Switch Find My on again.",
                        "Erase the old device only after you have checked the new one."
                    ]
                    SymbolLabel {
                        required property string modelData
                        Layout.fillWidth: true
                        symbol: "square"
                        wrapMode: Text.Wrap
                        text: modelData
                    }
                }
                GlassButton {
                    objectName: "moveAgain"
                    Layout.alignment: Qt.AlignRight
                    text: "Move another device"
                    onClicked: page.move.startAgain()
                }
            }
        }
    }

    Item { Layout.fillHeight: true }
}
