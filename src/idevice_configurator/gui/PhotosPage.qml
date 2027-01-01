// ABOUTME: The page that shows the photos on the device by month, and copies the selected ones.
// ABOUTME: Only the visible rows exist, so only their thumbnails are read from the device.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "sizes.js" as Sizes

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject photos
    required property QtObject nerd
    required property Item backdrop
    readonly property bool available: controller.device.name !== undefined && !controller.busy
    readonly property real gap: 6

    FolderDialog {
        id: folderDialog
        title: "Choose the folder for the copies"
        onAccepted: page.photos.copy(selectedFolder)
    }

    component Cell: AbstractButton {
        id: cell

        required property var modelData
        // The function call has no notification of its own.
        readonly property bool chosen: page.photos.selectedCount > 0 && page.photos.isSelected(modelData.index)
        readonly property string symbol: ({ video: "film", live: "aperture" })[modelData.kind] || "image"

        objectName: "photo-" + modelData.name
        text: modelData.name
        Accessible.name: modelData.name + (chosen ? ", selected" : "")
        onClicked: page.photos.toggle(modelData.index)
        onDoubleClicked: {
            // The first click of the two has changed the selection.
            page.photos.toggle(modelData.index);
            page.photos.enlarge(modelData.index);
        }
        Keys.onReturnPressed: page.photos.enlarge(modelData.index)
        Component.onCompleted: picture.source = page.photos.thumbnail(modelData.index)

        Connections {
            target: page.photos
            function onThumbnailReady(index: int, url: string): void {
                if (index === cell.modelData.index)
                    picture.source = url;
            }
        }

        contentItem: Item {
            Rectangle {
                anchors.fill: parent
                color: Theme.track
                Icon {
                    anchors.centerIn: parent
                    visible: picture.status !== Image.Ready
                    symbol: cell.symbol
                    size: 28
                    color: Theme.secondaryText
                }
            }
            Image {
                id: picture
                objectName: "thumbnail-" + cell.modelData.name
                anchors.fill: parent
                asynchronous: true
                cache: false
                fillMode: Image.PreserveAspectCrop
                clip: true
                opacity: status === Image.Ready ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.quick } }
            }
            Rectangle {
                anchors { left: parent.left; bottom: parent.bottom; margins: 6 }
                visible: picture.status === Image.Ready && (cell.modelData.kind === "video" || cell.modelData.kind === "live")
                width: 24
                height: 24
                radius: 12
                color: Qt.rgba(0, 0, 0, 0.55)
                Icon { anchors.centerIn: parent; symbol: cell.symbol; size: 14; color: "white" }
            }
            Rectangle {
                anchors.fill: parent
                color: cell.chosen ? Qt.alpha(Theme.accent, 0.3) : cell.hovered ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                border.width: cell.chosen ? 3 : cell.visualFocus ? 2 : 0
                border.color: cell.chosen ? Theme.accent : Theme.text
            }
            Rectangle {
                anchors { right: parent.right; top: parent.top; margins: 6 }
                visible: cell.chosen
                width: 24
                height: 24
                radius: 12
                color: Theme.accent
                Icon { anchors.centerIn: parent; symbol: "check"; size: 14; color: "white" }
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

            readonly property int columns: Math.max(1, Math.floor(width / 130))
            readonly property real cell: (width - 12) / columns

            objectName: "photoRows"
            anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
            upperBar: photoBar
            lowerBar: selectionBar.visible ? selectionBar : null
            model: page.photos.rows
            onColumnsChanged: page.photos.setColumns(columns)
            EmptyHint {
                parent: rows
                visible: page.photos.loaded && page.photos.count === 0
                symbol: "image"
                text: page.photos.kind === "All" ? "There are no photos on this device." : "There is nothing of this kind."
            }
            delegate: Item {
                id: row

                required property string month
                required property string title
                required property var cells

                width: ListView.view.width - 12
                height: title === "" ? rows.cell : 48

                RowLayout {
                    anchors.fill: parent
                    visible: row.title !== ""
                    Heading { Layout.fillWidth: true; text: row.title }
                    GlassButton {
                        objectName: row.title === "" ? "" : "month-" + row.month
                        implicitHeight: 30
                        text: page.photos.selectedCount > 0 && page.photos.monthSelected(row.month) ? "Unselect" : "Select"
                        enabled: !page.photos.copying
                        onClicked: page.photos.toggleMonth(row.month)
                    }
                }
                Row {
                    spacing: 0
                    Repeater {
                        model: row.cells
                        Cell {
                            width: rows.cell
                            height: rows.cell
                            padding: page.gap / 2
                            enabled: !page.photos.copying
                        }
                    }
                }
            }
        }
        EdgeBar {
            id: photoBar
            objectName: "photoBar"

            ColumnLayout {
                anchors { left: parent.left; right: parent.right }
                spacing: 6

                RowLayout {
                    spacing: 8
                    Heading { text: "Photos"; symbol: "image" }
                    PlainLabel {
                        objectName: "photoCount"
                        Layout.fillWidth: true
                        Layout.leftMargin: 6
                        elide: Text.ElideRight
                        color: Theme.secondaryText
                        text: !page.photos.loaded ? "" : page.photos.count === 1 ? "1 item" : page.photos.count + " items"
                        HoverHandler { id: countPointer }
                        ToolTip.visible: countPointer.hovered && text !== ""
                        ToolTip.delay: 600
                        ToolTip.text: "Photos that are only in iCloud do not appear."
                    }
                    GlassMenu {
                        objectName: "photoKind"
                        implicitWidth: 150
                        enabled: page.photos.loaded && !page.photos.copying
                        model: page.photos.kinds
                        onCurrentTextChanged: page.photos.filter(currentText)
                    }
                    GlassButton {
                        objectName: "loadPhotos"
                        text: "Reload"
                        symbol: "refresh-cw"
                        display: AbstractButton.IconOnly
                        enabled: page.available
                        onClicked: page.photos.load()
                    }
                }
                NerdLine {
                    objectName: "photoFormats"
                    Layout.fillWidth: true
                    nerd: page.nerd
                    text: page.photos.formats.map(format => format.name + " " + format.number + " ("
                                                            + Sizes.text(format.size) + ")").join(" · ")
                }
            }
        }
        EdgeBar {
            id: selectionBar
            objectName: "selectionBar"
            atBottom: true
            visible: page.photos.selectedCount > 0

            RowLayout {
                anchors { left: parent.left; right: parent.right }
                spacing: 8
                PlainLabel {
                    objectName: "selected"
                    text: page.photos.selectedCount + " selected, " + Sizes.text(page.photos.selectedSize)
                }
                Meter {
                    objectName: "copyProgress"
                    Layout.fillWidth: true
                    Layout.leftMargin: 8
                    opacity: page.photos.copying ? 1 : 0
                    part: page.controller.progress / 100
                }
                GlassButton {
                    objectName: "clearSelection"
                    visible: !page.photos.copying
                    text: "Clear"
                    onClicked: page.photos.clearSelection()
                }
                GlassButton {
                    objectName: "copyPhotos"
                    visible: !page.photos.copying
                    text: "Copy…"
                    symbol: "download"
                    highlighted: true
                    enabled: page.available
                    onClicked: folderDialog.open()
                }
                GlassButton {
                    objectName: "cancelCopy"
                    visible: page.photos.copying
                    text: "Cancel"
                    enabled: page.controller.cancellable
                    onClicked: page.controller.cancel()
                }
            }
        }
    }
}
