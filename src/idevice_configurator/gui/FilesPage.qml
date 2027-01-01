// ABOUTME: The page that browses the files on the device and copies them in both directions.
// ABOUTME: It shows the media folder with the photos, or the documents of one app.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "sizes.js" as Sizes

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject files
    required property QtObject nerd
    required property Item backdrop
    required property GlassDialog confirmation
    readonly property bool available: controller.device.name !== undefined && !controller.busy
    // The entry that the next copy is for, or nothing for the selected ones.
    property string chosen
    property var shortList
    readonly property int selectedCount: files.selected.length

    function symbolFor(file: var): string {
        if (file.folder)
            return "folder";
        const symbols = [
            ["image", ["jpg", "jpeg", "png", "heic", "heif", "gif", "webp", "tif", "tiff", "dng"]],
            ["film", ["mov", "mp4", "m4v"]],
            ["file-music", ["mp3", "m4a", "aac", "wav", "caf", "aif", "aiff", "flac"]],
            ["file-text", ["pdf", "txt", "md", "rtf", "doc", "docx", "pages", "csv", "json", "plist", "xml"]],
            ["file-archive", ["zip", "gz", "tar", "7z", "ipa"]]
        ];
        const suffix = file.name.split(".").pop().toLowerCase();
        const found = symbols.find(([, suffixes]) => suffixes.includes(suffix));
        return found ? found[0] : "file";
    }

    FileDialog {
        id: fileDialog
        title: "Choose the files to copy to the device"
        fileMode: FileDialog.OpenFiles
        onAccepted: page.files.push(selectedFiles)
    }
    FolderDialog {
        id: folderDialog
        title: "Choose the folder for the copy"
        onAccepted: page.chosen === "" ? page.files.pullSelected(selectedFolder)
                                       : page.files.pull(page.chosen, selectedFolder)
    }
    GlassDialog {
        id: nameDialog

        // The entry to rename, or nothing for a folder that does not exist yet.
        property string entry

        function askFor(name: string): void {
            entry = name;
            newName.text = name;
            open();
        }

        objectName: "nameDialog"
        heading: entry === "" ? "New folder" : "Rename " + entry
        acceptText: entry === "" ? "Create" : "Rename"
        acceptable: newName.text.trim() !== "" && !newName.text.includes("/") && newName.text !== entry
        onAboutToShow: {
            newName.focus = true;
            newName.selectAll();
        }
        onAccepted: entry === "" ? page.files.makeFolder(newName.text) : page.files.rename(entry, newName.text)

        GlassField {
            id: newName
            objectName: "nameField"
            Layout.fillWidth: true
            placeholderText: "Name"
            onAccepted: if (nameDialog.acceptable) nameDialog.accept()
        }
    }

    Panel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        backdrop: page.backdrop
        padding: 0

        GlassList {
            id: rows
            objectName: "fileList"
            anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
            upperBar: fileBar
            lowerBar: selectionBar.visible ? selectionBar : null
            spacing: 2
            model: page.files.items
            EmptyHint {
                parent: rows
                visible: page.files.loaded && page.files.items.length === 0
                text: "This folder is empty."
                symbol: "folder-open"
            }
            delegate: ItemDelegate {
                id: row

                required property var modelData
                readonly property bool chosen: page.files.selected.includes(modelData.name)

                objectName: "file-" + modelData.name
                width: ListView.view.width - 12
                height: 42
                verticalPadding: 6
                enabled: page.available
                Accessible.name: modelData.name + (chosen ? ", selected" : "")
                onClicked: page.files.activate(modelData.name)
                background: Rectangle {
                    radius: 12
                    color: row.chosen ? Qt.alpha(Theme.accent, 0.25) : row.hovered ? Theme.control : "transparent"
                    border.width: row.visualFocus ? 2 : 0
                    border.color: Theme.accent
                }
                contentItem: RowLayout {
                    spacing: 10
                    GlassCheckBox {
                        objectName: "select-" + row.modelData.name
                        Layout.preferredWidth: 22
                        Accessible.name: "Select " + row.modelData.name
                        checked: row.chosen
                        // The click changes `checked` itself, so the binding must come back.
                        onClicked: {
                            page.files.toggle(row.modelData.name);
                            checked = Qt.binding(() => row.chosen);
                        }
                    }
                    Icon {
                        size: 18
                        symbol: page.symbolFor(row.modelData)
                        color: row.modelData.folder ? Theme.accent : Theme.secondaryText
                    }
                    PlainLabel {
                        Layout.fillWidth: true
                        elide: Text.ElideMiddle
                        font.weight: row.modelData.folder ? Font.DemiBold : Font.Normal
                        text: row.modelData.name
                    }
                    NerdLine {
                        objectName: "technical-" + row.modelData.name
                        nerd: page.nerd
                        text: (row.modelData.folder ? "" : Sizes.exact(row.modelData.size) + " · ") + row.modelData.changed
                    }
                    PlainLabel {
                        visible: !row.modelData.folder
                        color: Theme.secondaryText
                        text: Sizes.text(row.modelData.size)
                    }
                    GlassButton {
                        implicitHeight: 30
                        text: "Copy…"
                        symbol: "download"
                        display: AbstractButton.IconOnly
                        onClicked: {
                            page.chosen = row.modelData.name;
                            folderDialog.open();
                        }
                    }
                    GlassButton {
                        objectName: "rename-" + row.modelData.name
                        implicitHeight: 30
                        text: "Rename…"
                        symbol: "pencil"
                        display: AbstractButton.IconOnly
                        onClicked: nameDialog.askFor(row.modelData.name)
                    }
                    GlassButton {
                        objectName: "delete-" + row.modelData.name
                        implicitHeight: 30
                        text: "Delete"
                        symbol: "trash"
                        display: AbstractButton.IconOnly
                        onClicked: page.confirmation.askDestructive(
                            "Delete " + row.modelData.name + "?",
                            "This deletes it on the device. You cannot undo this.", "Delete",
                            () => page.files.remove(row.modelData.name))
                    }
                }
            }
        }
        EdgeBar {
            id: fileBar
            objectName: "fileBar"

            RowLayout {
                anchors { left: parent.left; right: parent.right }
                spacing: 8
                GlassButton {
                    objectName: "parentFolder"
                    text: "Back"
                    symbol: "chevron-left"
                    enabled: page.available && (!page.files.atTop || page.files.app !== "")
                    onClicked: page.files.atTop ? page.files.openApp("") : page.files.openParent()
                }
                PlainLabel {
                    objectName: "folder"
                    Layout.fillWidth: true
                    elide: Text.ElideMiddle
                    text: (page.files.app ? page.files.app + ": " : "") + page.files.path
                }
                GlassButton {
                    objectName: "pullPhotos"
                    text: "Copy all photos"
                    symbol: "image"
                    visible: page.files.app === ""
                    enabled: page.available
                    onClicked: page.files.pullPhotos()
                }
                GlassButton {
                    objectName: "newFolder"
                    text: "New folder…"
                    symbol: "folder-plus"
                    display: AbstractButton.IconOnly
                    enabled: page.available && page.files.loaded
                    onClicked: nameDialog.askFor("")
                }
                GlassButton { text: "Add files…"; symbol: "plus"; enabled: page.available; onClicked: fileDialog.open() }
                GlassButton {
                    objectName: "loadFiles"
                    text: "Reload"
                    symbol: "refresh-cw"
                    display: AbstractButton.IconOnly
                    enabled: page.available
                    onClicked: page.files.load()
                }
            }
        }
        EdgeBar {
            id: selectionBar
            objectName: "fileSelectionBar"
            atBottom: true
            visible: page.selectedCount > 0

            RowLayout {
                anchors { left: parent.left; right: parent.right }
                spacing: 8
                PlainLabel {
                    objectName: "selectedFiles"
                    Layout.fillWidth: true
                    text: page.selectedCount + " selected"
                          + (page.files.selectedSize > 0 ? ", " + Sizes.text(page.files.selectedSize) : "")
                }
                GlassButton { objectName: "clearFiles"; text: "Clear"; onClicked: page.files.clearSelection() }
                GlassButton {
                    objectName: "deleteSelected"
                    text: "Delete…"
                    symbol: "trash"
                    destructive: true
                    enabled: page.available
                    onClicked: page.confirmation.askDestructive(
                        page.selectedCount === 1 ? "Delete " + page.files.selected[0] + "?"
                                                 : "Delete " + page.selectedCount + " items?",
                        "This deletes on the device: " + page.shortList(page.files.selected) + ". You cannot undo this.",
                        "Delete", () => page.files.removeSelected())
                }
                GlassButton {
                    objectName: "copySelected"
                    text: "Copy…"
                    symbol: "download"
                    highlighted: true
                    enabled: page.available
                    onClicked: {
                        page.chosen = "";
                        folderDialog.open();
                    }
                }
            }
        }
        FileDrop {
            enabled: page.available && page.files.loaded
            onDroppedFiles: files => page.files.push(files)
        }
    }
}
