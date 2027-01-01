// ABOUTME: Confirms an action that destroys data. The user must type the name of the device.
// ABOUTME: That prevents a wrong click, and work on the wrong device.
import QtQuick
import QtQuick.Layouts

GlassDialog {
    id: dialog

    property string name

    function askName(title: string, text: string, button: string, deviceName: string, whenAccepted: var): void {
        name = deviceName;
        askDestructive(title, text, button, whenAccepted);
    }

    acceptable: name !== "" && typedName.text === name
    onAboutToShow: typedName.focus = true
    onClosed: typedName.clear()

    PlainLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: "To continue, type the name of the device: " + dialog.name
    }
    GlassField {
        id: typedName
        objectName: "typedName"
        Layout.fillWidth: true
        onAccepted: if (dialog.acceptable) dialog.accept()
    }
}
