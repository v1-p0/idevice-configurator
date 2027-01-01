// ABOUTME: A bar that fills up to a part of its width.
// ABOUTME: It starts empty when it gets its first value, so the user sees it fill.
import QtQuick

Rectangle {
    id: meter

    // From 0 to 1.
    property real part: 0
    property real shown: part
    property color fill: Theme.accent

    implicitHeight: 12
    radius: height / 2
    color: Theme.track

    Behavior on shown { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }

    Rectangle {
        width: meter.shown * parent.width
        height: parent.height
        // A narrow bar must not be wider than its value.
        radius: Math.min(width, height) / 2
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.lighter(meter.fill, 1.35) }
            GradientStop { position: 0.6; color: meter.fill }
        }
    }
}
