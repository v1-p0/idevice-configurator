// ABOUTME: A label with an optional icon to the left of its text. Buttons and titles use it.
// ABOUTME: The icon lies in the left padding, so the label keeps its own size and elides its text.
import QtQuick

PlainLabel {
    id: label

    property string symbol
    property real symbolSize: 16

    leftPadding: symbol === "" ? 0 : symbolSize + (text === "" ? 0 : 7)

    Icon {
        x: label.horizontalAlignment === Text.AlignHCenter
            ? (label.width - label.leftPadding - label.contentWidth) / 2 : 0
        anchors.verticalCenter: parent.verticalCenter
        visible: label.symbol !== ""
        symbol: label.symbol
        size: label.symbolSize
        color: label.color
    }
}
