// ABOUTME: One small line with technical information. It shows only while the nerd stats are on.
// ABOUTME: Lists and bars use it. For lines with a name and a value, use NerdBlock.
import QtQuick

PlainLabel {
    required property QtObject nerd

    visible: nerd.shown && text !== ""
    elide: Text.ElideRight
    font.pixelSize: 11
    font.features: { "tnum": 1 }
    color: Theme.secondaryText
}
