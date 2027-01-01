// ABOUTME: How a dialog or a menu appears: it grows a little past its size and settles.
// ABOUTME: ShrinkOut is the opposite.
import QtQuick

Transition {
    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.quick }
    NumberAnimation {
        property: "scale"
        from: 0.9
        to: 1
        duration: Theme.normal
        easing.type: Easing.OutBack
        easing.overshoot: 1.3
    }
}
