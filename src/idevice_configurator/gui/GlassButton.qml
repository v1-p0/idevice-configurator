// ABOUTME: A button in the shape of a capsule. The main action of a panel sets `highlighted`.
// ABOUTME: `symbol` adds an icon. The button gets brighter under the pointer, and springs back after a click.
import QtQuick
import QtQuick.Controls.Basic

Button {
    id: button

    // Red, for an action that deletes or replaces data.
    property bool destructive: false
    property int alignment: Text.AlignHCenter
    property string symbol
    // Then the text is the tooltip, and the name for a screen reader.
    readonly property bool iconOnly: display === AbstractButton.IconOnly
    // False if something else marks the selected button, for example a Capsule behind it.
    property bool filled: true
    readonly property color main: destructive ? Theme.negative : Theme.accent

    implicitHeight: 36
    leftPadding: iconOnly ? (implicitHeight - 16) / 2 : 18
    rightPadding: leftPadding
    opacity: enabled ? 1 : 0.45
    scale: down ? 0.94 : 1

    Behavior on scale {
        NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack; easing.overshoot: 3 }
    }
    Behavior on opacity { NumberAnimation { duration: Theme.quick } }

    Accessible.name: text
    ToolTip.text: text
    ToolTip.delay: 600
    ToolTip.visible: iconOnly && hovered

    contentItem: SymbolLabel {
        text: button.iconOnly ? "" : button.text
        symbol: button.symbol
        color: button.highlighted ? "white" : button.destructive ? Theme.negativeText : Theme.text
        font.weight: Font.Medium
        horizontalAlignment: button.alignment
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight

        Behavior on color { ColorAnimation { duration: Theme.quick } }
    }
    background: Rectangle {
        radius: height / 2
        color: {
            if (button.highlighted && !button.filled)
                return "transparent";
            if (button.highlighted)
                return button.hovered ? Qt.lighter(button.main, 1.1) : button.main;
            if (button.flat && !button.hovered)
                return "transparent";
            return button.hovered ? Theme.controlHovered : Theme.control;
        }
        border.width: button.visualFocus ? 2 : button.flat || button.highlighted ? 0 : 1
        border.color: button.visualFocus ? Theme.text : Theme.rim

        Behavior on color { ColorAnimation { duration: Theme.quick } }

        Gloss {
            anchors.fill: parent
            anchors.margins: button.visualFocus ? 2 : 0
            visible: button.highlighted && button.filled
            color: "transparent"
        }
    }
}
