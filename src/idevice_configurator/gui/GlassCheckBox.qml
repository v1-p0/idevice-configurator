// ABOUTME: A check box with a label. The mark uses the accent color.
// ABOUTME: Its label can have a second line with details.
import QtQuick
import QtQuick.Controls.Basic

CheckBox {
    id: box

    property string detail

    contentItem: Item {
        implicitWidth: label.implicitWidth + labels.x
        implicitHeight: labels.implicitHeight
        Column {
            id: labels
            x: box.indicator.width + 8
            width: parent.width - x
            anchors.verticalCenter: parent.verticalCenter
            PlainLabel { id: label; width: parent.width; elide: Text.ElideRight; text: box.text }
            PlainLabel {
                width: parent.width
                visible: text !== ""
                elide: Text.ElideRight
                font.pixelSize: 11
                color: Theme.secondaryText
                text: box.detail
            }
        }
    }
    indicator: Rectangle {
        implicitWidth: 22
        implicitHeight: 22
        y: (box.height - height) / 2
        radius: 7
        color: box.checked ? Theme.accent : Theme.track
        border.width: box.visualFocus ? 2 : 0
        border.color: Theme.text

        Behavior on color { ColorAnimation { duration: Theme.quick } }

        Icon {
            objectName: "checkMark"
            anchors.centerIn: parent
            symbol: "check"
            color: "white"
            opacity: box.checked ? 1 : 0
            scale: box.checked ? 1 : 0.3

            Behavior on opacity { NumberAnimation { duration: Theme.quick } }
            Behavior on scale {
                NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack; easing.overshoot: 2.5 }
            }
        }
    }
}
