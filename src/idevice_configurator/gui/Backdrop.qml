// ABOUTME: The colored background of the window.
// ABOUTME: Without shaders it is a plain gradient of the same colors.
import QtQuick

Rectangle {
    id: backdrop

    // The place of the pointer, and how bright its light is. The panes of glass read them.
    property point light
    property real glow: 0
    // A new number moves the shapes to other places.
    property real phase: 0

    Behavior on phase { NumberAnimation { duration: Theme.slow * 1.6; easing.type: Easing.InOutCubic } }

    gradient: Gradient {
        GradientStop { position: 0; color: Qt.tint(Theme.base, Qt.alpha(Theme.firstOrb, 0.5)) }
        GradientStop { position: 1; color: Qt.tint(Theme.base, Qt.alpha(Theme.thirdOrb, 0.5)) }
    }

    ShaderEffect {
        readonly property size size: Qt.size(width, height)
        readonly property color base: Theme.base
        readonly property color first: Theme.firstOrb
        readonly property color second: Theme.secondOrb
        readonly property color third: Theme.thirdOrb
        readonly property real phase: backdrop.phase

        anchors.fill: parent
        visible: Theme.shaders
        fragmentShader: "backdrop.frag.qsb"
    }
}
