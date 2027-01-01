// ABOUTME: A bar at the top or the bottom of a panel. The rows of a GlassList pass under it.
// ABOUTME: It takes the clicks and the pointer, so nobody can press a button of a row that is under it.
import QtQuick
import QtQuick.Controls.Basic

Pane {
    id: bar

    property bool atBottom: false

    anchors { left: parent.left; right: parent.right }
    anchors.top: atBottom ? undefined : parent.top
    anchors.bottom: atBottom ? parent.bottom : undefined
    padding: 20
    topPadding: atBottom ? 14 : 20
    bottomPadding: atBottom ? 20 : 14
    hoverEnabled: true

    // Without shaders the rows do not fade, so the bar hides them.
    background: Rectangle {
        visible: !Theme.shaders
        color: Theme.popup
        topLeftRadius: bar.atBottom ? 0 : 26
        topRightRadius: topLeftRadius
        bottomLeftRadius: bar.atBottom ? 26 : 0
        bottomRightRadius: bottomLeftRadius
    }
}
