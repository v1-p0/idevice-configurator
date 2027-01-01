// ABOUTME: A field for one line of text.
// ABOUTME: A border in the accent color marks the keyboard focus.
import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: field

    implicitHeight: 38
    leftPadding: 14
    rightPadding: 14
    color: Theme.text
    placeholderTextColor: Theme.secondaryText
    background: Rectangle {
        radius: 12
        color: Theme.track
        border.width: 2
        border.color: field.activeFocus ? Theme.accent : Qt.alpha(Theme.accent, 0)

        Behavior on border.color { ColorAnimation { duration: Theme.quick } }
    }
}
