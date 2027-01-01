// ABOUTME: How a dialog or a menu disappears.
// ABOUTME: It is faster than GrowIn, because the user already looks at something else.
import QtQuick

Transition {
    NumberAnimation { property: "opacity"; to: 0; duration: Theme.quick }
    NumberAnimation { property: "scale"; to: 0.95; duration: Theme.quick; easing.type: Easing.InCubic }
}
