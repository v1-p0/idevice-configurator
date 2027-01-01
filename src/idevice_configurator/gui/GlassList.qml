// ABOUTME: A list that fills its panel and passes under the bars of the panel, like a list on iOS.
// ABOUTME: At rest the first and the last row are clear of the bars. Under them the rows blur and fade.
import QtQuick
import QtQuick.Controls.Basic

ListView {
    id: list

    // The bars over the list. Without a bar the list fades only at the edge of the panel.
    property Item upperBar: null
    property Item lowerBar: null

    topMargin: upperBar ? upperBar.height : 20
    bottomMargin: lowerBar ? lowerBar.height : 20
    clip: true

    ScrollBar.vertical: ScrollBar {
        topPadding: list.topMargin
        bottomPadding: list.bottomMargin
    }

    layer.enabled: Theme.shaders && contentHeight + topMargin + bottomMargin > height
    layer.mipmap: true
    layer.effect: ShaderEffect {
        readonly property real upper: list.topMargin
        readonly property real lower: list.bottomMargin
        readonly property size size: Qt.size(width, height)

        fragmentShader: "edge.frag.qsb"
    }
}
