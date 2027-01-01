// ABOUTME: The progress bar of the running work, and its Cancel button if the work can be cancelled.
// ABOUTME: It shows only while work runs that reports its progress.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

RowLayout {
    id: work

    required property QtObject controller
    property alias barName: progress.objectName
    property alias cancelName: cancel.objectName

    visible: controller.busy && controller.progress > 0 || controller.cancellable
    spacing: 12
    ProgressBar {
        id: progress
        Layout.fillWidth: true
        to: 100
        value: work.controller.progress
        background: Rectangle { implicitHeight: 8; radius: 4; color: Theme.track }
        contentItem: Item {
            implicitHeight: 8
            Rectangle {
                width: progress.visualPosition * parent.width
                height: parent.height
                radius: height / 2
                color: Theme.accent
                Behavior on width { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
            }
        }
    }
    GlassButton {
        id: cancel
        visible: work.controller.cancellable
        text: "Cancel"
        onClicked: work.controller.cancel()
    }
}
