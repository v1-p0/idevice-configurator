// ABOUTME: The page with the apps that the user installed on the device.
// ABOUTME: An app that shares its documents has a button that opens them on the page for files.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "sizes.js" as Sizes

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject apps
    required property QtObject files
    required property QtObject nerd
    required property Item backdrop
    required property QtObject care
    required property GlassDialog confirmation
    required property TypedConfirmation typedConfirmation
    readonly property bool available: controller.device.name !== undefined && !controller.busy

    function total(app: var): real {
        const size = apps.sizes[app.identifier];
        return size ? size.app + size.data : 0;
    }

    // The apps come sorted by name.
    function shown(): var {
        const found = apps.items.filter(app => app.name.toLowerCase().includes(search.text.toLowerCase()));
        return order.currentIndex === 1 ? found.sort((one, other) => total(other) - total(one)) : found;
    }

    signal documentsRequested(string identifier)

    PasswordDialog { id: restorePassword; objectName: "restoreAppPassword" }
    // Not visible: it gives the name of the backup that a restore uses.
    BackupMenu { id: backups; objectName: "appBackup"; visible: false; controller: page.controller }

    FileDialog {
        id: fileDialog
        title: "Choose a signed app"
        nameFilters: ["Apps (*.ipa)"]
        onAccepted: page.apps.install(selectedFile)
    }

    GlassDialog {
        id: storeDialog
        objectName: "storeDialog"
        heading: "App Store"
        // The status line of the window is behind this dialog, so errors are shown here too.
        explanation: page.controller.message
            || "This uses the program ipatool. Sign in one time in a terminal: ipatool auth login --email ADDRESS"
        acceptText: "Done"
        cancelText: ""
        width: 500

        RowLayout {
            spacing: 8
            GlassField {
                id: storeSearch
                objectName: "storeSearch"
                Layout.fillWidth: true
                placeholderText: "Search"
                onAccepted: if (searchStore.enabled) searchStore.clicked()
            }
            GlassButton {
                id: searchStore
                objectName: "searchStore"
                text: "Search"
                symbol: "search"
                enabled: page.available && storeSearch.text.trim() !== ""
                onClicked: page.apps.searchStore(storeSearch.text.trim())
            }
        }
        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: 280
            clip: true
            ScrollBar.vertical: ScrollBar {}
            model: page.apps.found
            delegate: RowLayout {
                id: result

                required property var modelData

                width: ListView.view.width - 12
                height: 44
                ColumnLayout {
                    spacing: 0
                    PlainLabel { Layout.fillWidth: true; elide: Text.ElideRight; text: result.modelData.name }
                    PlainLabel {
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        font.pixelSize: 11
                        color: Theme.secondaryText
                        text: result.modelData.identifier + "  " + result.modelData.version
                    }
                }
                GlassButton {
                    objectName: "get-" + result.modelData.identifier
                    implicitHeight: 30
                    text: result.modelData.price > 0 ? "Not free" : "Install"
                    enabled: page.available && !(result.modelData.price > 0)
                    onClicked: page.confirmation.ask(
                        "Install " + result.modelData.name + "?",
                        "This adds the app to the Apple Account that ipatool uses, and saves its file in iPhone Exports.",
                        "Install", () => page.apps.installFromStore(result.modelData.identifier))
                }
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        backdrop: page.backdrop
        padding: 0

        GlassList {
            id: rows
            objectName: "appList"
            anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
            upperBar: appBar
            spacing: 4
            EmptyHint {
                parent: rows
                objectName: "appsEmpty"
                symbol: "layout-grid"
                visible: page.apps.loaded && rows.count === 0
                text: page.apps.items.length === 0 ? "No apps are installed." : "No app matches the search."
            }
            model: page.shown()
            delegate: Item {
                id: row

                required property var modelData

                width: ListView.view.width - 12
                height: page.nerd.shown ? 60 : 44

                NerdLine {
                    readonly property var size: page.apps.sizes[row.modelData.identifier]

                    objectName: "technical-" + row.modelData.identifier
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 41 }
                    nerd: page.nerd
                    text: [row.modelData.technical, size ? "app " + Sizes.exact(size.app) : "",
                           size ? "data " + Sizes.exact(size.data) : ""].filter(part => part !== "").join(" · ")
                }
                RowLayout {
                    anchors { left: parent.left; right: parent.right; top: parent.top }
                    height: 44
                    Rectangle {
                        Layout.preferredWidth: 32
                        Layout.preferredHeight: 32
                        Layout.rightMargin: 4
                        radius: 8
                        color: row.modelData.icon === "" ? Theme.track : "transparent"
                        PlainLabel {
                            anchors.centerIn: parent
                            visible: row.modelData.icon === ""
                            font.weight: Font.DemiBold
                            text: row.modelData.name.charAt(0).toUpperCase()
                        }
                        Image {
                            objectName: "icon-" + row.modelData.identifier
                            anchors.fill: parent
                            fillMode: Image.PreserveAspectFit
                            source: row.modelData.icon
                        }
                    }
                    ColumnLayout {
                        spacing: 0
                        PlainLabel { Layout.fillWidth: true; elide: Text.ElideRight; text: row.modelData.name }
                        PlainLabel {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            font.pixelSize: 11
                            color: Theme.secondaryText
                            text: row.modelData.identifier + "  " + row.modelData.version
                        }
                    }
                    GlassButton {
                        objectName: "documents-" + row.modelData.identifier
                        text: "Documents"
                        symbol: "folder"
                        visible: row.modelData.documents
                        enabled: page.available
                        onClicked: page.documentsRequested(row.modelData.identifier)
                    }
                    ColumnLayout {
                        readonly property var size: page.apps.sizes[row.modelData.identifier]
                        Layout.preferredWidth: 78
                        Layout.maximumWidth: 78
                        spacing: 0
                        visible: size !== undefined
                        PlainLabel {
                            objectName: "size-" + row.modelData.identifier
                            Layout.alignment: Qt.AlignRight
                            text: Sizes.text(page.total(row.modelData))
                        }
                        PlainLabel {
                            Layout.alignment: Qt.AlignRight
                            font.pixelSize: 11
                            color: Theme.secondaryText
                            text: parent.size ? "data " + Sizes.text(parent.size.data) : ""
                        }
                    }
                    GlassButton {
                        objectName: "restoreApp-" + row.modelData.identifier
                        text: "Restore data…"
                        symbol: "upload"
                        display: AbstractButton.IconOnly
                        enabled: page.available && backups.count > 0
                        onClicked: {
                            const udid = page.controller.udid;
                            const app = row.modelData.identifier;
                            const backup = page.controller.savedBackups[page.controller.backupIndex];
                            page.typedConfirmation.askName(
                                "Restore the data of " + row.modelData.name + "?",
                                "It replaces the data of the app with the data in: " + backups.selected, "Restore",
                                page.controller.device.name,
                                () => restorePassword.askFor(
                                    backup.encrypted, "Restore",
                                    password => page.care.restore(udid, backup.identifier, password, app)));
                        }
                    }
                    GlassButton {
                        objectName: "remove-" + row.modelData.identifier
                        text: "Remove"
                        symbol: "trash"
                        display: AbstractButton.IconOnly
                        enabled: page.available
                        onClicked: page.confirmation.askDestructive(
                            "Remove " + row.modelData.name + "?", "This also deletes the data of the app on the device.",
                            "Remove", () => page.apps.uninstall(row.modelData.identifier))
                    }
                }
                FileDrop {
                    objectName: "dropOn-" + row.modelData.identifier
                    enabled: page.available
                    refused: !row.modelData.documents
                    onDroppedFiles: files => refused
                        ? page.apps.explainNoDocuments(row.modelData.name)
                        : page.files.pushToApp(row.modelData.identifier, row.modelData.name, files)
                }
            }
        }
        EdgeBar {
            id: appBar
            objectName: "appBar"

            RowLayout {
                anchors { left: parent.left; right: parent.right }
                spacing: 8
                Heading { text: "Apps"; symbol: "layout-grid"; Layout.fillWidth: true }
                GlassField {
                    id: search
                    objectName: "appSearch"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 80
                    Layout.maximumWidth: 180
                    placeholderText: "Search"
                }
                GlassMenu {
                    id: order
                    objectName: "appOrder"
                    implicitWidth: 100
                    Accessible.name: "Sort by"
                    model: ["Name", "Size"]
                }
                GlassButton { text: "Install…"; symbol: "plus"; enabled: page.available; onClicked: fileDialog.open() }
                GlassButton {
                    objectName: "showStore"
                    text: "App Store…"
                    symbol: "shopping-bag"
                    enabled: page.available
                    onClicked: storeDialog.open()
                }
                GlassButton {
                    objectName: "loadApps"
                    text: "Reload"
                    symbol: "refresh-cw"
                    display: AbstractButton.IconOnly
                    enabled: page.available
                    onClicked: page.apps.load()
                }
            }
        }
    }
}
