// ABOUTME: A pane of glass over the backdrop. Put it behind the content of a panel.
// ABOUTME: Without shaders it is a translucent rectangle with a bright border.
import QtQuick

Item {
    id: glass

    // What is behind the glass. It has the properties `light` and `glow`.
    required property Item backdrop
    property real radius: 26
    property color tint: Theme.glass
    // The color without shaders.
    property color plain: tint
    property real blur: 5
    // A larger number makes a smaller picture of the backdrop, which is blurred more and costs less.
    property int coarseness: 1
    readonly property bool drawn: Theme.shaders && visible && backdrop !== null

    Rectangle {
        anchors.fill: parent
        visible: !Theme.shaders
        radius: Math.min(glass.radius, height / 2)
        color: glass.plain
        border.color: Theme.rim
    }

    ShaderEffectSource {
        id: texture
        sourceItem: glass.drawn ? glass.backdrop : null
        textureSize: glass.drawn && glass.coarseness > 1
            ? Qt.size(glass.backdrop.width / glass.coarseness, glass.backdrop.height / glass.coarseness) : Qt.size(0, 0)
        smooth: true
        visible: false
    }

    ShaderEffect {
        readonly property Item backdrop: texture
        readonly property real radius: glass.radius
        readonly property real margin: 28
        readonly property real shadow: Theme.shadow
        readonly property real shine: Theme.shine
        readonly property color tint: glass.tint
        readonly property real blur: glass.blur
        readonly property real glow: glass.backdrop ? glass.backdrop.glow : 0
        readonly property point light: glass.backdrop ? glass.backdrop.light : Qt.point(0, 0)
        readonly property size size: Qt.size(width, height)
        readonly property size sceneSize: glass.backdrop ? Qt.size(glass.backdrop.width, glass.backdrop.height) : Qt.size(1, 1)
        // The sum of all positions, not mapToItem(), because a binding cannot see when mapToItem() changes.
        readonly property point origin: {
            let x = 0;
            let y = 0;
            for (let item = this; item; item = item.parent) {
                x += item.x;
                y += item.y;
            }
            return Qt.point(x, y);
        }

        anchors.fill: parent
        anchors.margins: -margin
        visible: glass.drawn
        fragmentShader: "glass.frag.qsb"
    }
}
