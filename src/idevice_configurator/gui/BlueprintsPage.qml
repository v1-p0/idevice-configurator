// ABOUTME: The page for blueprints: the list of them, the files in the selected one, and applying it to devices.
// ABOUTME: Everything except the last step works without a device.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject nerd
    required property QtObject blueprints
    required property QtObject editor
    required property QtObject manage
    required property Item backdrop
    required property GlassDialog confirmation
    readonly property bool idle: !controller.busy
    readonly property bool chosen: blueprints.name !== ""
    readonly property bool available: controller.device.name !== undefined && idle
    readonly property string identityText: manage.identity !== ""
        ? "Supervised devices get the profiles without a prompt, from the identity " + manage.identity + "."
        : "No identity is selected on the page Manage, so you must approve the profile on the device."

    // Not list<string>: Qt converts the list of the controller to an empty one.
    function confirmApply(udids: var, where: string): void {
        const name = blueprints.name, targets = [...udids];
        confirmation.ask(
            "Apply " + name + " to " + where + "?",
            "This installs its apps and profiles, and replaces the wallpaper and the home screen if it has them. "
                + identityText,
            "Apply", () => page.blueprints.apply(name, targets));
    }

    spacing: 16
    Component.onCompleted: blueprints.load()

    FileDialog {
        id: fileDialog
        title: "Choose profiles, apps, a wallpaper or a home screen layout"
        fileMode: FileDialog.OpenFiles
        nameFilters: ["Files for a blueprint (*.mobileconfig *.ipa *.png *.jpg *.jpeg *.plist)"]
        onAccepted: page.blueprints.addFiles(selectedFiles)
    }

    SignDialog {
        id: signDialog
        objectName: "signDialog"
        blueprints: page.blueprints
        identity: page.manage.identity
    }

    ProfileEditorDialog {
        objectName: "profileEditor"
        editor: page.editor
    }

    GlassDialog {
        id: blueprintDialog
        objectName: "blueprintDialog"
        heading: "New blueprint"
        explanation: "A blueprint is a set of profiles, apps, a wallpaper and a home screen."
        acceptText: "Create"
        acceptable: blueprintName.text !== ""
        onAccepted: page.blueprints.create(blueprintName.text)
        onAboutToShow: blueprintName.focus = true
        onClosed: blueprintName.clear()

        GlassField {
            id: blueprintName
            objectName: "blueprintName"
            Layout.fillWidth: true
            placeholderText: "Name, for example school"
            onAccepted: if (blueprintDialog.acceptable) blueprintDialog.accept()
        }
    }

    GlassDialog {
        id: profileNameDialog
        objectName: "profileNameDialog"
        heading: "New profile"
        acceptText: "Continue"
        acceptable: profileName.text.trim() !== ""
        onAccepted: page.blueprints.newProfile(profileName.text.trim())
        onAboutToShow: profileName.focus = true
        onClosed: profileName.clear()

        GlassField {
            id: profileName
            objectName: "profileName"
            Layout.fillWidth: true
            placeholderText: "Name that the device shows"
            onAccepted: if (profileNameDialog.acceptable) profileNameDialog.accept()
        }
    }

    Panel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        backdrop: page.backdrop
        padding: 0

        GlassList {
            id: files
            objectName: "blueprintFiles"
            anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
            upperBar: blueprintBar
            lowerBar: blueprintActions
            spacing: 12
            FileDrop {
                // Not in the content of the list, which has no height while the list is empty.
                parent: files
                enabled: page.idle && page.chosen
                onDroppedFiles: dropped => page.blueprints.addFiles(dropped)
            }
            model: page.blueprints.items
            EmptyHint {
                parent: files
                visible: page.blueprints.items.length === 0
                symbol: "layers"
                text: page.chosen
                    ? "The blueprint is empty. Create a profile, or add files."
                    : "Create a blueprint to set up several devices in the same way."
            }
            delegate: RowLayout {
                id: item

                required property var modelData
                readonly property bool profile: modelData.kind === "Profile"

                width: ListView.view.width - 12
                spacing: 6
                ColumnLayout {
                    spacing: 0
                    PlainLabel { Layout.fillWidth: true; elide: Text.ElideRight; text: item.modelData.name }
                    PlainLabel { font.pixelSize: 11; color: Theme.secondaryText; text: item.modelData.kind }
                    NerdLine {
                        objectName: "technical-" + item.modelData.name
                        Layout.fillWidth: true
                        nerd: page.nerd
                        text: item.modelData.technical
                    }
                }
                GlassButton {
                    objectName: "edit-" + item.modelData.name
                    implicitHeight: 30
                    visible: item.profile
                    text: "Edit…"
                    symbol: "pencil"
                    enabled: page.idle
                    onClicked: page.blueprints.editProfile(item.modelData.name)
                }
                GlassButton {
                    objectName: "export-" + item.modelData.name
                    implicitHeight: 30
                    visible: item.profile
                    text: "Save a copy"
                    symbol: "copy"
                    display: AbstractButton.IconOnly
                    enabled: page.idle
                    onClicked: page.blueprints.exportProfile(item.modelData.name)
                }
                GlassButton {
                    objectName: "sign-" + item.modelData.name
                    implicitHeight: 30
                    visible: item.profile
                    text: "Save signed…"
                    enabled: page.idle
                    onClicked: signDialog.openFor(item.modelData.name)
                }
                GlassButton {
                    objectName: "remove-" + item.modelData.name
                    implicitHeight: 30
                    text: "Remove"
                    symbol: "trash"
                    display: AbstractButton.IconOnly
                    enabled: page.idle
                    onClicked: {
                        const name = page.blueprints.name, file = item.modelData.name;
                        page.confirmation.askDestructive(
                            "Remove " + file + " from the blueprint?", "This deletes the copy in the blueprint.",
                            "Remove", () => page.blueprints.removeItem(name, file));
                    }
                }
            }
        }
        EdgeBar {
            id: blueprintBar
            objectName: "blueprintBar"

            RowLayout {
                anchors { left: parent.left; right: parent.right }
                spacing: 8
                Heading { text: "Blueprint"; symbol: "layers" }
                GlassMenu {
                    objectName: "blueprint"
                    Layout.fillWidth: true
                    enabled: page.idle && page.chosen
                    model: page.blueprints.names
                    currentIndex: page.blueprints.names.indexOf(page.blueprints.name)
                    onActivated: index => page.blueprints.select(page.blueprints.names[index])
                }
                GlassButton {
                    objectName: "newBlueprint"
                    text: "New…"
                    symbol: "plus"
                    enabled: page.idle
                    onClicked: blueprintDialog.open()
                }
                GlassButton {
                    objectName: "deleteBlueprint"
                    text: "Delete…"
                    symbol: "trash"
                    destructive: true
                    enabled: page.idle && page.chosen
                    onClicked: {
                        const name = page.blueprints.name;
                        page.confirmation.askDestructive(
                            "Delete the blueprint " + name + "?", "This deletes its copies of the files. Devices keep theirs.",
                            "Delete", () => page.blueprints.remove(name));
                    }
                }
            }
        }
        EdgeBar {
            id: blueprintActions
            objectName: "blueprintActions"
            atBottom: true

            Flow {
                anchors { left: parent.left; right: parent.right }
                spacing: 8
                GlassButton {
                    objectName: "newProfile"
                    text: "New profile…"
                    symbol: "plus"
                    enabled: page.idle && page.chosen
                    onClicked: profileNameDialog.open()
                }
                GlassButton { text: "Add files…"; symbol: "file"; enabled: page.idle && page.chosen; onClicked: fileDialog.open() }
                GlassButton {
                    objectName: "addHomeScreen"
                    text: "Copy the home screen"
                    symbol: "copy"
                    enabled: page.available && page.chosen
                    onClicked: page.blueprints.addHomeScreen()
                }
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        RowLayout {
            anchors.fill: parent
            spacing: 8
            PlainLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.secondaryText
                text: page.identityText
            }
            GlassButton {
                objectName: "applyToAll"
                visible: page.controller.udids.length > 1
                text: "Apply to all…"
                symbol: "check"
                enabled: page.available && page.blueprints.items.length > 0
                onClicked: page.confirmApply(page.controller.udids, page.controller.udids.length + " devices")
            }
            GlassButton {
                objectName: "applyBlueprint"
                text: "Apply…"
                symbol: "check"
                highlighted: true
                enabled: page.available && page.blueprints.items.length > 0
                onClicked: page.confirmApply([page.controller.udid], page.controller.device.name)
            }
        }
    }
}
