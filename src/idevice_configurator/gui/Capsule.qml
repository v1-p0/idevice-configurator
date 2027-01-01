// ABOUTME: A colored glass capsule that lies behind the selected one of several items in a column.
// ABOUTME: It flows to a new item like a drop: its front edge is faster than its back edge.
import QtQuick

Item {
    id: capsule

    property Item target
    // After the first layout. Before that the capsule jumps, so it does not fly in from the corner.
    property bool settled: false
    property bool forward: true
    readonly property real goalStart: target ? target.y : 0
    readonly property real goalEnd: target ? target.y + target.height : 0
    property real start: goalStart
    property real end: goalEnd

    onGoalStartChanged: forward = goalStart > start
    onTargetChanged: if (target && target.height > 0) Qt.callLater(() => capsule.settled = true)

    y: start
    height: end - start
    x: target ? target.x : 0
    width: target ? target.width : 0

    Behavior on start {
        enabled: capsule.settled
        NumberAnimation { duration: capsule.forward ? Theme.normal * 1.6 : Theme.normal; easing.type: Easing.OutCubic }
    }
    Behavior on end {
        enabled: capsule.settled
        NumberAnimation { duration: capsule.forward ? Theme.normal : Theme.normal * 1.6; easing.type: Easing.OutCubic }
    }

    Gloss {
        anchors.fill: parent
        // While the capsule is long, its ends keep the shape that they have at rest.
        radius: capsule.target ? capsule.target.height / 2 : 0
        color: Theme.accent
    }
}
