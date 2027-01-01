// ABOUTME: Asks what signs a copy of a profile: the selected supervision identity, or a certificate from a file.
// ABOUTME: It forgets the password when it closes. It keeps the names of the files until the app closes.
import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts

GlassDialog {
    id: dialog

    required property QtObject blueprints
    required property string identity
    property string profile
    property url certificate
    property url key
    readonly property bool fromFile: identity === "" || signer.currentIndex === 1

    function openFor(name: string): void {
        profile = name;
        open();
    }
    function fileName(file: url): string {
        return decodeURIComponent(file.toString().split("/").pop());
    }
    // The dialog stays open if the profile is not signed, for example with a wrong password.
    function accept(): void {
        problem.text = blueprints.signProfile(
            profile, fromFile ? certificate : "", fromFile ? key : "", fromFile ? password.text : "");
        if (problem.text === "")
            close();
    }

    heading: "Save a signed copy"
    explanation: "The device shows the signature as verified only if it trusts the certificate."
    acceptText: "Save"
    acceptable: !fromFile || certificate.toString() !== ""
    width: 440
    onAboutToShow: problem.text = ""
    onClosed: password.clear()

    FileDialog {
        id: certificateDialog
        title: "Choose the certificate"
        nameFilters: ["Certificates (*.p12 *.pfx *.pem *.crt *.cer)", "All files (*)"]
        onAccepted: dialog.certificate = selectedFile
    }
    FileDialog {
        id: keyDialog
        title: "Choose the private key"
        nameFilters: ["Private keys (*.pem *.key *.der)", "All files (*)"]
        onAccepted: dialog.key = selectedFile
    }

    GlassMenu {
        id: signer
        objectName: "signer"
        Layout.fillWidth: true
        visible: dialog.identity !== ""
        model: ["Identity " + dialog.identity, "A certificate file"]
    }
    GlassButton {
        objectName: "signCertificate"
        Layout.fillWidth: true
        visible: dialog.fromFile
        text: dialog.certificate.toString() === "" ? "Choose the certificate…" : dialog.fileName(dialog.certificate)
        onClicked: certificateDialog.open()
    }
    RowLayout {
        visible: dialog.fromFile
        GlassButton {
            objectName: "signKey"
            Layout.fillWidth: true
            text: dialog.key.toString() === "" ? "Private key, if it is in another file…" : dialog.fileName(dialog.key)
            onClicked: keyDialog.open()
        }
        GlassButton {
            visible: dialog.key.toString() !== ""
            text: "Clear"
            onClicked: dialog.key = ""
        }
    }
    GlassField {
        id: password
        objectName: "signPassword"
        Layout.fillWidth: true
        visible: dialog.fromFile
        echoMode: TextInput.Password
        placeholderText: "Password, if the key has one"
        onAccepted: if (dialog.acceptable) dialog.accept()
    }
    PlainLabel {
        id: problem
        objectName: "signProblem"
        Layout.fillWidth: true
        visible: text !== ""
        wrapMode: Text.Wrap
        color: Theme.negativeText
    }
}
