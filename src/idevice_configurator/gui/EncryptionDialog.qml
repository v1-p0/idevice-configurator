// ABOUTME: Switches the encryption of new backups on or off. The pages Backup and Move open it.
// ABOUTME: The fields are cleared when the dialog closes, because the app does not keep passwords.
import QtQuick
import QtQuick.Layouts

GlassDialog {
    id: dialog

    required property QtObject controller
    required property QtObject care
    readonly property bool encrypted: controller.device.name !== undefined && controller.device.encrypted

    heading: encrypted ? "Stop the encryption of backups" : "Encrypt the backups"
    explanation: encrypted
        ? "Enter the current backup password. Later backups are not encrypted."
        : "Keep the password. Without it nobody can read or restore the backups."
    acceptText: encrypted ? "Stop" : "Encrypt"
    acceptable: newPassword.text !== "" && (encrypted || newPassword.text === repeatedPassword.text)
    onAccepted: encrypted ? care.changePassword(newPassword.text, "") : care.changePassword("", newPassword.text)
    onClosed: { newPassword.clear(); repeatedPassword.clear(); }

    GlassField {
        id: newPassword
        objectName: "newPassword"
        Layout.fillWidth: true
        echoMode: TextInput.Password
        placeholderText: "Password"
    }
    GlassField {
        id: repeatedPassword
        objectName: "repeatedPassword"
        Layout.fillWidth: true
        visible: !dialog.encrypted
        echoMode: TextInput.Password
        placeholderText: "Repeat the password"
    }
}
