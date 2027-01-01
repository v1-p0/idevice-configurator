// ABOUTME: The warning on a page whose main action was never tested on a real device.
// ABOUTME: The page gives the text, because each action has its own risk.
import QtQuick
import QtQuick.Layouts

Panel {
    id: note

    property alias text: label.text

    padding: 14

    RowLayout {
        anchors.fill: parent
        spacing: 12
        Icon { Layout.alignment: Qt.AlignTop; symbol: "triangle-exclamation-point"; size: 20; color: Theme.negativeText }
        PlainLabel { id: label; Layout.fillWidth: true; wrapMode: Text.Wrap }
    }
}
