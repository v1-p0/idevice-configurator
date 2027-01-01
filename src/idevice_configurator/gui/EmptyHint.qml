// ABOUTME: The text in the middle of a list that has no entries, below an optional large icon.
// ABOUTME: The page decides when it shows, because a list that could not be read is not an empty list.
import QtQuick

PlainLabel {
    id: hint

    property string symbol

    anchors.centerIn: parent
    width: Math.min(implicitWidth, parent.width - 40)
    topPadding: symbol === "" ? 0 : 52
    horizontalAlignment: Text.AlignHCenter
    wrapMode: Text.WordWrap
    color: Theme.secondaryText

    Icon {
        anchors.horizontalCenter: parent.horizontalCenter
        visible: hint.symbol !== ""
        symbol: hint.symbol
        size: 40
        color: hint.color
        opacity: 0.6
    }
}
