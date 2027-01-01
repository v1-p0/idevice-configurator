// ABOUTME: Asks for the password of an encrypted backup and passes it to the waiting action.
// ABOUTME: The field is cleared when the dialog closes, because the app does not keep passwords.
import QtQuick
import QtQuick.Layouts

GlassDialog {
    id: dialog

    property var run: null

    // Without a password the action runs at once.
    function askFor(encrypted: bool, button: string, whenKnown: var): void {
        if (!encrypted) {
            whenKnown("");
            return;
        }
        acceptText = button;
        run = whenKnown;
        open();
    }

    heading: "Backup password"
    onAboutToShow: password.focus = true
    onAccepted: run(password.text)
    onClosed: password.clear()

    GlassField {
        id: password
        objectName: dialog.objectName + "Field"
        Layout.fillWidth: true
        echoMode: TextInput.Password
        onAccepted: dialog.accept()
    }
}
