// ABOUTME: The page that shows and exports messages, contacts and other records from a saved backup.
// ABOUTME: An encrypted backup asks for its password each time, because the app does not keep it.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject nerd
    required property QtObject viewer
    required property Item backdrop
    // The kind, its name and its icon.
    readonly property var kinds: [
        ["messages", "Messages", "message-circle"],
        ["whatsapp", "WhatsApp", "message-square-text"],
        ["contacts", "Contacts", "contact"],
        ["calls", "Calls", "phone"],
        ["voicemail", "Voicemail", "voicemail"],
        ["voice-memos", "Voice Memos", "mic"],
        ["notes", "Notes", "sticky-note"],
        ["calendar", "Calendar", "calendar"],
        ["reminders", "Reminders", "list-todo"],
        ["wallet", "Wallet", "wallet"],
        ["safari-history", "Safari history", "rotate-ccw-clock"],
        ["safari-bookmarks", "Safari bookmarks", "bookmark"],
        ["files", "All files", "folders"]
    ]
    readonly property bool available: menu.count > 0 && !controller.busy

    spacing: 16

    function withPassword(button: string, action: var): void {
        passwordDialog.askFor(controller.savedBackups[controller.backupIndex].encrypted, button, action);
    }

    component DayField: GlassField {
        implicitWidth: 130
        enabled: page.available
        placeholderText: "2026-12-31"
        inputMethodHints: Qt.ImhDate
        maximumLength: 10
    }

    PasswordDialog { id: passwordDialog; objectName: "passwordDialog" }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 14

            Heading { text: "Saved backup"; symbol: "database" }
            BackupMenu { id: menu; controller: page.controller }

            Flow {
                Layout.fillWidth: true
                spacing: 8
                Repeater {
                    model: page.kinds
                    GlassButton {
                        required property var modelData
                        objectName: "kind-" + modelData[0]
                        text: modelData[1]
                        symbol: modelData[2]
                        // The records need the height of the other two rows.
                        display: page.viewer.loaded && !highlighted ? AbstractButton.IconOnly
                                                                    : AbstractButton.TextBesideIcon
                        highlighted: selection.value === modelData[0]
                        enabled: page.available
                        onClicked: selection.value = modelData[0]
                    }
                }
            }

            RowLayout {
                spacing: 8
                QtObject { id: selection; property string value: "messages" }
                GlassMenu {
                    id: suffix
                    objectName: "format"
                    implicitWidth: 165
                    readonly property var formats: selection.value === "files"
                        ? [] : page.controller.exportFormats(selection.value)
                    enabled: page.available && selection.value !== "files"
                    model: formats.map(format => format.name)
                }
                GlassCheckBox {
                    id: files
                    objectName: "withFiles"
                    Layout.fillWidth: true
                    enabled: page.available && selection.value !== "files"
                    text: "Include photos and recordings"
                }
                GlassButton {
                    objectName: "export"
                    text: "Export"
                    enabled: page.available && selection.value !== "files"
                    onClicked: page.withPassword("Export", password => page.controller.exportRecords(
                        selection.value, password, suffix.formats[suffix.currentIndex].suffix, files.checked,
                        oneChat.offered && oneChat.checked ? page.viewer.groups[page.viewer.group] : "",
                        days.offered ? firstDay.text : "", days.offered ? lastDay.text : ""))
                }
                GlassButton {
                    objectName: "view"
                    text: "View"
                    highlighted: true
                    enabled: page.available
                    onClicked: page.withPassword("View", password => {
                        records.clearSearch();
                        contacts.clearSearch();
                        page.viewer.load(selection.value, password);
                    })
                }
            }
            RowLayout {
                id: days
                readonly property bool offered: page.controller.exportHasDays(selection.value)
                visible: offered
                spacing: 8
                PlainLabel { text: "Export from" }
                DayField { id: firstDay; objectName: "firstDay" }
                PlainLabel { text: "to" }
                DayField { id: lastDay; objectName: "lastDay" }
                GlassCheckBox {
                    id: oneChat
                    readonly property bool offered: page.viewer.kind === selection.value && page.viewer.groups.length > 0
                    objectName: "oneChat"
                    Layout.fillWidth: true
                    Layout.leftMargin: 8
                    opacity: offered ? 1 : 0
                    enabled: page.available && offered
                    text: "Only the selected chat"
                }
            }
            NerdLine {
                objectName: "recordFacts"
                Layout.fillWidth: true
                nerd: page.nerd
                text: page.viewer.facts
            }
            PlainLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.secondaryText
                visible: !page.viewer.loaded
                text: "Exports go to “iPhone Exports” in your home folder. They are not encrypted."
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: page.viewer.loaded
        backdrop: page.backdrop
        padding: 0

        RecordView {
            id: records
            anchors.fill: parent
            visible: page.viewer.kind !== "contacts"
            viewer: page.viewer
            available: page.available
            onCopyRequested: index => page.withPassword("Copy", password => page.viewer.copyFiles(index, password))
        }
        ContactsView {
            id: contacts
            anchors.fill: parent
            visible: page.viewer.kind === "contacts"
            viewer: page.viewer
        }
    }

    Item { Layout.fillHeight: true; visible: !page.viewer.loaded }
}
