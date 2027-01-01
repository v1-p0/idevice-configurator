// ABOUTME: The page with the live log, the screen, the crash reports, the music, the contacts and the home screen layout.
// ABOUTME: The log runs beside other work, so it has its own Start and Stop button.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject nerd
    required property QtObject tools
    required property Item backdrop
    required property GlassDialog confirmation
    readonly property bool available: controller.device.name !== undefined && !controller.busy

    spacing: 16

    FileDialog {
        id: layoutDialog
        title: "Choose a saved home screen layout"
        nameFilters: ["Layouts (*.plist)"]
        onAccepted: page.tools.restoreHomeScreen(selectedFile)
    }

    FileDialog {
        id: contactsDialog
        title: "Choose a file with contacts"
        nameFilters: ["Contacts (*.vcf)"]
        onAccepted: page.tools.addContacts(selectedFile)
    }

    GlassDialog {
        id: screenDialog
        objectName: "screenDialog"
        heading: "Screen"
        acceptText: "Save"
        acceptable: page.tools.screen !== ""
        onAccepted: page.tools.saveScreen()
        onClosed: page.tools.stopScreen()

        Image {
            objectName: "screenImage"
            Layout.fillWidth: true
            Layout.preferredHeight: 460
            fillMode: Image.PreserveAspectFit
            // The old picture stays until the next one is ready, so the view does not flicker.
            retainWhileLoading: true
            source: page.tools.screen
        }
        Connections {
            target: page.tools
            function onScreenFailed(): void { screenDialog.close(); }
        }
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 10

            Heading { text: "Copy and save"; symbol: "copy" }
            RowLayout {
                spacing: 8
                PlainLabel { text: "Home screen"; color: Theme.secondaryText }
                GlassButton {
                    objectName: "saveHomeScreen"
                    text: "Save layout"
                    symbol: "download"
                    enabled: page.available
                    onClicked: page.tools.saveHomeScreen()
                }
                GlassButton { text: "Restore…"; symbol: "upload"; enabled: page.available; onClicked: layoutDialog.open() }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                GlassButton {
                    objectName: "addContacts"
                    text: "Add contacts…"
                    symbol: "contact"
                    enabled: page.available
                    onClicked: contactsDialog.open()
                }
                GlassButton {
                    objectName: "saveContacts"
                    text: "Save contacts"
                    symbol: "download"
                    enabled: page.available
                    onClicked: page.tools.saveContacts()
                }
                GlassButton {
                    objectName: "pullMusic"
                    text: "Copy music"
                    symbol: "file-music"
                    enabled: page.available
                    onClicked: page.tools.pullMusic()
                }
                GlassButton {
                    objectName: "pullCrashes"
                    text: "Copy crash reports"
                    symbol: "bug"
                    enabled: page.available
                    onClicked: page.tools.pullCrashes()
                }
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 10

            Heading { text: "Screen"; symbol: "smartphone" }
            RowLayout {
                spacing: 8
                PlainLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: Theme.secondaryText
                    text: "This needs Developer Mode. Prepare the device first, also after each restart."
                }
                GlassButton {
                    objectName: "prepareScreen"
                    text: "Prepare…"
                    symbol: "settings"
                    enabled: page.available
                    onClicked: page.confirmation.ask(
                        "Prepare the device to show its screen?",
                        "This downloads a disk image of Apple for developers from GitHub, and puts it on the device.",
                        "Prepare", () => page.tools.prepareScreen())
                }
                GlassButton {
                    objectName: "showScreen"
                    text: "Show…"
                    symbol: "eye"
                    enabled: page.available && !page.tools.showingScreen
                    onClicked: { page.tools.startScreen(); screenDialog.open(); }
                }
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 10

            RowLayout {
                spacing: 8
                Heading { text: "Live log"; symbol: "scroll-text"; Layout.fillWidth: true }
                GlassField {
                    objectName: "logFilter"
                    Layout.preferredWidth: 180
                    placeholderText: "Filter"
                    onTextChanged: page.tools.filterLog(text)
                }
                GlassButton {
                    objectName: "toggleLog"
                    text: page.tools.logging ? "Stop" : "Start"
                    symbol: page.tools.logging ? "square" : "play"
                    enabled: page.tools.logging || page.available
                    onClicked: page.tools.logging ? page.tools.stopLog() : page.tools.startLog()
                }
            }
            NerdLine {
                objectName: "logFacts"
                Layout.fillWidth: true
                nerd: page.nerd
                text: page.tools.logFacts
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                TextArea {
                    objectName: "log"
                    readOnly: true
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.NoWrap
                    font.family: "monospace"
                    font.pixelSize: 11
                    color: Theme.text
                    text: page.tools.log
                    onTextChanged: cursorPosition = length
                    background: null
                }
            }
        }
    }
}
