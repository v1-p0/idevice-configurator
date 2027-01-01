// ABOUTME: An icon from the folder `icons`, in one color. `symbol` is the name of its file.
// ABOUTME: IconImage colors it without a shader, so it also works with Qt's software renderer.
import QtQuick
import QtQuick.Controls.impl

IconImage {
    property string symbol
    property real size: 16

    objectName: "symbol"
    width: size
    height: size
    sourceSize: Qt.size(size, size)
    color: Theme.text
    source: symbol === "" ? "" : Qt.resolvedUrl("icons/" + symbol + ".svg")
}
