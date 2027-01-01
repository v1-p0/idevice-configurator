// ABOUTME: A bar that shows how the storage is used, with one color for each type, and a legend with the sizes.
// ABOUTME: The rest of the bar is the free space. The legend names each part, so the color is not the only sign.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: storage

    // Entries with a name and a number of bytes.
    property var parts: []
    property real capacity: 0
    property real free: 0

    function gigabytes(bytes: real): string {
        return (bytes / 1e9).toFixed(1) + " GB";
    }

    spacing: 10

    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 12
        radius: height / 2
        color: Theme.track

        Repeater {
            model: storage.parts
            Rectangle {
                id: segment

                required property var modelData
                required property int index
                readonly property real before: storage.parts.slice(0, index).reduce((sum, part) => sum + part.bytes, 0)
                readonly property real scaling: storage.capacity > 0 ? parent.width / storage.capacity : 0

                objectName: "storage-" + modelData.name
                x: before * scaling
                // A small gap separates the parts.
                width: Math.max(0, modelData.bytes * scaling - (index < storage.parts.length - 1 ? 2 : 0))
                height: parent.height
                color: Theme.series[index]
                topLeftRadius: index === 0 ? Math.min(width, height) / 2 : 0
                bottomLeftRadius: topLeftRadius
                topRightRadius: index === storage.parts.length - 1 ? Math.min(width, height / 2, 4) : 0
                bottomRightRadius: topRightRadius

                HoverHandler { id: pointer; margin: 6 }
                ToolTip.visible: pointer.hovered
                ToolTip.text: modelData.name + "  " + storage.gigabytes(modelData.bytes)
            }
        }
    }

    Flow {
        Layout.fillWidth: true
        spacing: 12
        visible: storage.capacity > 0
        Repeater {
            model: [...storage.parts, { name: "Free now", bytes: storage.free }]
            Row {
                id: entry

                required property var modelData
                required property int index

                spacing: 6
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 9
                    height: 9
                    radius: 3
                    color: entry.index < storage.parts.length ? Theme.series[entry.index] : Theme.track
                    border.width: entry.index < storage.parts.length ? 0 : 1
                    border.color: Theme.secondaryText
                }
                PlainLabel { text: entry.modelData.name + "  " + storage.gigabytes(entry.modelData.bytes) }
            }
        }
    }
}
