// ABOUTME: The page that updates iOS with a cable. It is experimental, and says so before each large step.
// ABOUTME: Install stays off until the file is complete and the device has passed all checks.
import QtQuick
import QtQuick.Layouts
import "sizes.js" as Sizes

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject nerd
    required property QtObject update
    required property Item backdrop
    required property TypedConfirmation typedConfirmation
    readonly property bool ready: controller.device.name !== undefined
    readonly property bool available: ready && !controller.busy
    readonly property bool offered: ready && update.udid === controller.udid && update.offer.version !== undefined

    spacing: 16

    ExperimentalNote {
        objectName: "updateNote"
        Layout.fillWidth: true
        backdrop: page.backdrop
        text: "Experimental: the update was never tested on a real device. If it fails, the device can stay in recovery "
            + "mode, and you can need Finder or iTunes, or lose the data. The safe way is on the device: "
            + "Settings, General, Software Update."
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 12

            Heading { text: "Update iOS"; symbol: "circle-arrow-up" }
            PlainLabel {
                objectName: "updateOffer"
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: !page.ready ? "Connect a device by USB."
                    : !page.offered ? page.controller.device.details
                    : "iOS " + page.update.offer.version + " (" + page.update.offer.build + "), "
                        + Sizes.text(page.update.offer.size) + (page.update.downloaded ? ", downloaded" : "")
            }
            PlainLabel {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.secondaryText
                text: "The app sends only the model of the device to the website ipsw.me. The file comes from Apple."
            }
            NerdLine {
                objectName: "updateFacts"
                Layout.fillWidth: true
                nerd: page.nerd
                text: page.offered ? page.update.offer.file + " · " + Sizes.exact(page.update.offer.size)
                                     + "\nSHA-256 " + page.update.offer.sha256 : ""
            }
            CheckList { objectName: "updateChecks"; visible: page.offered; checks: page.offered ? page.update.checks : [] }
            WorkProgress { controller: page.controller; barName: "updateProgress"; cancelName: "updateCancel" }
            RowLayout {
                spacing: 8
                GlassButton {
                    objectName: "lookForUpdate"
                    text: page.offered ? "Check again" : "Look for an update"
                    symbol: "refresh-cw"
                    highlighted: !page.offered
                    enabled: page.available
                    onClicked: page.update.look()
                }
                Item { Layout.fillWidth: true }
                GlassButton {
                    objectName: "downloadUpdate"
                    visible: page.offered && !page.update.downloaded
                    text: "Download"
                    symbol: "download"
                    highlighted: true
                    enabled: page.available
                    onClicked: page.update.download()
                }
                GlassButton {
                    objectName: "installUpdate"
                    visible: page.offered
                    text: "Install…"
                    symbol: "circle-arrow-up"
                    destructive: true
                    enabled: page.available && page.update.ready
                    onClicked: {
                        const udid = page.controller.udid;
                        page.typedConfirmation.askName(
                            "Install iOS " + page.update.offer.version + "?",
                            "This is experimental and can end with a device that you must restore. It takes up to an hour. "
                                + "Do not disconnect the device, and do not let this computer sleep. "
                                + "After the restart, the device can show \"Attempting data recovery\" for a long time.",
                            "Install", page.controller.device.name, () => page.update.install(udid));
                    }
                }
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        RowLayout {
            anchors.fill: parent
            spacing: 12
            PlainLabel {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.secondaryText
                text: "Does the device show a cable and a computer? This restarts it without a change of its data."
            }
            GlassButton {
                objectName: "leaveRecovery"
                text: "Leave recovery mode"
                symbol: "rotate-cw"
                enabled: !page.controller.busy
                onClicked: page.update.leaveRecovery()
            }
        }
    }

    Item { Layout.fillHeight: true }
}
