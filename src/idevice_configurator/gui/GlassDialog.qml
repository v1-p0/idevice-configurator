// ABOUTME: A dialog with a title, optional text, content and two buttons.
// ABOUTME: `ask()` shows it and calls the given function if the user accepts.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Dialog {
    id: dialog

    property string heading
    property string explanation
    property string acceptText: "OK"
    // Without this text the dialog has only one button.
    property string cancelText: "Cancel"
    property bool destructive: false
    property bool acceptable: true
    property var action: null
    default property alias content: fields.data

    function ask(title: string, text: string, button: string, whenAccepted: var): void {
        heading = title;
        explanation = text;
        acceptText = button;
        action = whenAccepted;
        destructive = false;
        open();
    }

    // The same, with a red button.
    function askDestructive(title: string, text: string, button: string, whenAccepted: var): void {
        ask(title, text, button, whenAccepted);
        destructive = true;
    }

    anchors.centerIn: parent
    width: 380
    padding: 24
    modal: true
    // The dialog takes the keys from its first frame. `opened` comes only after the animation, so a dialog
    // prepares its fields in onAboutToShow.
    focus: true
    onAccepted: {
        if (action)
            action();
    }

    enter: GrowIn {}
    exit: ShrinkOut {}
    Overlay.modal: Rectangle {
        color: Qt.rgba(0, 0, 0, 0.3)
        // Qt sets the opacity to 1 when the dialog opens, and to 0 when it closes.
        Behavior on opacity { NumberAnimation { duration: Theme.quick } }
    }
    background: DialogGlass {}
    contentItem: ColumnLayout {
        spacing: 16

        Heading {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: dialog.heading
        }
        PlainLabel {
            Layout.fillWidth: true
            visible: text !== ""
            wrapMode: Text.Wrap
            color: Theme.secondaryText
            text: dialog.explanation
        }
        ColumnLayout { id: fields; Layout.fillWidth: true; Layout.fillHeight: true }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            GlassButton {
                objectName: dialog.objectName + "Cancel"
                visible: text !== ""
                text: dialog.cancelText
                onClicked: dialog.reject()
            }
            GlassButton {
                objectName: dialog.objectName + "Accept"
                text: dialog.acceptText
                highlighted: true
                destructive: dialog.destructive
                enabled: dialog.acceptable
                onClicked: dialog.accept()
            }
        }
    }
}
