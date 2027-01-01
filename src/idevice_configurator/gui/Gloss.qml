// ABOUTME: A capsule of colored glass: brighter at the top, with a thin rim.
// ABOUTME: The main buttons and the selected tab have it.
import QtQuick

Rectangle {
    id: gloss

    radius: height / 2
    border.width: 1
    border.color: Qt.rgba(1, 1, 1, 0.35)

    Rectangle {
        anchors.fill: parent
        anchors.margins: 1
        radius: Math.max(0, gloss.radius - 1)
        gradient: Gradient {
            // Weak, because white text lies on it.
            GradientStop { position: 0; color: Qt.rgba(1, 1, 1, 0.16) }
            GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0.02) }
            GradientStop { position: 1; color: "transparent" }
        }
    }
}
