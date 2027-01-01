// ABOUTME: The results of the checks before a large change of a device.
// ABOUTME: Each state has its own icon, so nobody needs the colors to tell them apart.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: list

    required property var checks

    spacing: 6

    Repeater {
        model: list.checks
        RowLayout {
            id: check

            required property var modelData

            spacing: 10
            Icon {
                Layout.alignment: Qt.AlignTop
                symbol: ({ passed: "check", warning: "triangle-exclamation-point", failed: "x" })[check.modelData.state]
                color: check.modelData.state === "failed" ? Theme.negativeText
                    : check.modelData.state === "passed" ? Theme.positive : Theme.text
            }
            PlainLabel {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: check.modelData.state === "failed" ? Theme.negativeText : Theme.text
                text: check.modelData.text
            }
        }
    }
}
