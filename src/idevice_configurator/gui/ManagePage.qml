// ABOUTME: The page that manages a device: configuration profiles, the supervision identity, supervise and erase.
// ABOUTME: Each kind of profile has its own dialog. The selected identity installs without a prompt.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject nerd
    required property QtObject manage
    required property Item backdrop
    required property GlassDialog confirmation
    required property TypedConfirmation typedConfirmation
    readonly property bool available: controller.device.name !== undefined && !controller.busy

    spacing: 16

    FileDialog {
        id: profileDialog
        title: "Choose a configuration profile"
        nameFilters: ["Profiles (*.mobileconfig)"]
        onAccepted: page.manage.installFile(selectedFile)
    }

    FileDialog {
        id: wallpaperDialog
        title: "Choose a picture for the lock screen and the home screen"
        nameFilters: ["Pictures (*.png *.jpg *.jpeg)"]
        onAccepted: page.manage.setWallpaper(selectedFile)
    }

    FileDialog {
        id: provisioningFile
        title: "Choose a provisioning profile"
        nameFilters: ["Provisioning profiles (*.mobileprovision)"]
        onAccepted: { page.manage.installProvisioning(selectedFile); provisioningDialog.open(); }
    }

    GlassDialog {
        id: provisioningDialog
        objectName: "provisioningDialog"
        heading: "Provisioning profiles"
        explanation: "The device needs them to open apps that a developer or a company signed."
        acceptText: "Add a file…"
        cancelText: "Close"
        acceptable: page.available
        width: 460
        onAccepted: provisioningFile.open()

        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: 220
            clip: true
            ScrollBar.vertical: ScrollBar {}
            model: page.manage.provisioning
            EmptyHint {
                visible: page.available && page.manage.provisioning.length === 0
                text: "No provisioning profiles are installed."
            }
            delegate: RowLayout {
                id: item

                required property var modelData

                width: ListView.view.width - 12
                ColumnLayout {
                    spacing: 0
                    PlainLabel { Layout.fillWidth: true; elide: Text.ElideRight; text: item.modelData.name }
                    NerdLine {
                        objectName: "technical-" + item.modelData.uuid
                        Layout.fillWidth: true
                        nerd: page.nerd
                        text: item.modelData.uuid
                    }
                }
                PlainLabel { color: Theme.secondaryText; font.pixelSize: 11; text: item.modelData.expires }
                GlassButton {
                    objectName: "removeProvisioning-" + item.modelData.uuid
                    implicitHeight: 30
                    text: "Remove"
                    enabled: page.available
                    onClicked: page.confirmation.askDestructive(
                        "Remove the profile " + item.modelData.name + "?", "Apps that need it do not open after this.",
                        "Remove", () => page.manage.removeProvisioning(item.modelData.uuid))
                }
            }
        }
    }

    GlassDialog {
        id: wifiDialog
        objectName: "wifiDialog"
        heading: "Wi-Fi network"
        acceptText: "Install"
        acceptable: ssid.text !== ""
        onAccepted: page.manage.installWifi(ssid.text, wifiPassword.text, hidden.checked)
        onClosed: wifiPassword.clear()

        GlassField { id: ssid; objectName: "ssid"; Layout.fillWidth: true; placeholderText: "Name of the network" }
        GlassField {
            id: wifiPassword
            objectName: "wifiPassword"
            Layout.fillWidth: true
            echoMode: TextInput.Password
            placeholderText: "Password, or nothing for an open network"
        }
        GlassCheckBox { id: hidden; text: "The network does not show its name" }
    }

    GlassDialog {
        id: kioskDialog
        objectName: "kioskDialog"
        heading: "Lock the device to one app"
        explanation: "The device must be supervised. Remove the profile to unlock it."
        acceptText: "Install"
        acceptable: kioskApp.text.trim() !== ""
        onAccepted: page.manage.installKiosk(kioskApp.text.trim())

        GlassField {
            id: kioskApp
            objectName: "kioskApp"
            Layout.fillWidth: true
            placeholderText: "Identifier, for example com.apple.mobilesafari"
        }
    }

    GlassDialog {
        id: restrictionsDialog
        objectName: "restrictionsDialog"
        property var chosen: []

        heading: "Restrictions"
        explanation: "Select what to forbid or to force. Many restrictions need a supervised device."
        acceptText: "Install"
        acceptable: chosen.length > 0
        width: 460
        onAccepted: page.manage.installRestrictions(chosen)
        onClosed: { chosen = []; restrictionSearch.clear(); }

        GlassField {
            id: restrictionSearch
            objectName: "restrictionSearch"
            Layout.fillWidth: true
            placeholderText: "Search"
        }
        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: 260
            clip: true
            ScrollBar.vertical: ScrollBar {}
            model: page.manage.restrictions.filter(
                item => (item.label + " " + item.key).toLowerCase().includes(restrictionSearch.text.toLowerCase()))
            delegate: GlassCheckBox {
                required property var modelData
                objectName: "restriction-" + modelData.key
                width: ListView.view.width - 12
                text: modelData.label
                detail: modelData.key
                checked: restrictionsDialog.chosen.includes(modelData.key)
                onToggled: restrictionsDialog.chosen = checked
                    ? [...restrictionsDialog.chosen, modelData.key]
                    : restrictionsDialog.chosen.filter(key => key !== modelData.key)
            }
        }
    }

    GlassDialog {
        id: identityDialog
        objectName: "identityDialog"
        heading: "New identity"
        explanation: "An identity is a private key. It controls each device that you supervise with it."
        acceptText: "Create"
        acceptable: identityName.text !== "" && organization.text.trim() !== ""
        onAccepted: page.manage.createIdentity(identityName.text, organization.text.trim())

        GlassField {
            id: identityName
            objectName: "identityName"
            Layout.fillWidth: true
            placeholderText: "Name, for example school"
        }
        GlassField {
            id: organization
            objectName: "organization"
            Layout.fillWidth: true
            placeholderText: "Organization that the device shows"
        }
    }

    Panel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        backdrop: page.backdrop
        padding: 0

        GlassList {
            id: profiles
            anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
            upperBar: profileBar
            lowerBar: profileActions
            model: page.manage.profiles
            EmptyHint {
                visible: page.manage.loaded && page.manage.profiles.length === 0
                text: "No profiles are installed."
                symbol: "shield-check"
            }
            delegate: RowLayout {
                id: row

                required property var modelData

                width: ListView.view.width - 12
                ColumnLayout {
                    spacing: 0
                    PlainLabel {
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        text: row.modelData.name + "  " + row.modelData.identifier
                    }
                    NerdLine {
                        objectName: "technical-" + row.modelData.identifier
                        Layout.fillWidth: true
                        nerd: page.nerd
                        text: [row.modelData.organization, row.modelData.uuid].filter(part => part !== "").join(" · ")
                    }
                }
                GlassButton {
                    objectName: "removeProfile-" + row.modelData.identifier
                    implicitHeight: 30
                    text: "Remove"
                    enabled: page.available
                    onClicked: page.confirmation.askDestructive(
                        "Remove the profile " + row.modelData.name + "?", "", "Remove",
                        () => page.manage.removeProfile(row.modelData.identifier))
                }
            }
        }
        EdgeBar {
            id: profileBar
            objectName: "profileBar"

            RowLayout {
                anchors { left: parent.left; right: parent.right }
                spacing: 8
                Heading { text: "Configuration profiles"; symbol: "shield-check"; Layout.fillWidth: true }
                GlassButton {
                    objectName: "loadProfiles"
                    text: "Reload"
                    symbol: "refresh-cw"
                    display: AbstractButton.IconOnly
                    enabled: page.available
                    onClicked: page.manage.load()
                }
            }
        }
        EdgeBar {
            id: profileActions
            objectName: "profileActions"
            atBottom: true

            Flow {
                anchors { left: parent.left; right: parent.right }
                spacing: 8
                GlassButton { text: "From a file…"; symbol: "file"; enabled: page.available; onClicked: profileDialog.open() }
                GlassButton {
                    objectName: "buildWifi"
                    text: "Wi-Fi…"
                    symbol: "wifi"
                    enabled: page.available
                    onClicked: wifiDialog.open()
                }
                GlassButton {
                    objectName: "buildKiosk"
                    text: "Single app…"
                    symbol: "smartphone"
                    enabled: page.available
                    onClicked: kioskDialog.open()
                }
                GlassButton {
                    objectName: "buildRestrictions"
                    text: "Restrictions…"
                    symbol: "lock"
                    enabled: page.available
                    onClicked: restrictionsDialog.open()
                }
                GlassButton {
                    objectName: "showProvisioning"
                    text: "Provisioning…"
                    symbol: "cpu"
                    enabled: page.available
                    onClicked: { page.manage.loadProvisioning(); provisioningDialog.open(); }
                }
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 12

            Heading { text: "Supervision"; symbol: "key" }
            RowLayout {
                spacing: 8
                PlainLabel { text: "Identity"; color: Theme.secondaryText }
                GlassMenu {
                    objectName: "identity"
                    Layout.fillWidth: true
                    model: ["None: approve profiles on the device", ...page.manage.identities]
                    currentIndex: page.manage.identities.indexOf(page.manage.identity) + 1
                    onActivated: index => page.manage.selectIdentity(index > 0 ? page.manage.identities[index - 1] : "")
                }
                GlassButton { objectName: "newIdentity"; text: "New…"; symbol: "plus"; onClicked: identityDialog.open() }
            }
            NerdLine {
                objectName: "identityFacts"
                Layout.fillWidth: true
                nerd: page.nerd
                text: page.manage.identityFacts
            }
            RowLayout {
                spacing: 8
                PlainLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: Theme.secondaryText
                    text: "iOS accepts supervision only while an erased device shows the Hello screen."
                }
                GlassButton {
                    objectName: "wallpaper"
                    text: "Wallpaper…"
                    symbol: "image"
                    enabled: page.available && page.manage.identity !== ""
                    onClicked: wallpaperDialog.open()
                }
                GlassButton {
                    objectName: "supervise"
                    text: "Supervise"
                    symbol: "shield-check"
                    enabled: page.available && page.manage.identity !== ""
                    onClicked: {
                        const udid = page.controller.udid;
                        page.confirmation.ask(
                            "Supervise the device with " + page.manage.identity + "?",
                            "If the device is not activated, this sends its identifiers to Apple.",
                            "Supervise", () => page.manage.supervise(udid));
                    }
                }
                GlassButton {
                    objectName: "erase"
                    text: "Erase…"
                    symbol: "eraser"
                    destructive: true
                    enabled: page.available
                    onClicked: {
                        const udid = page.controller.udid;
                        page.typedConfirmation.askName(
                            "Erase the device?", "This deletes all its content and settings. Make a backup first.",
                            "Erase", page.controller.device.name, () => page.manage.erase(udid));
                    }
                }
            }
            RowLayout {
                spacing: 8
                PlainLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: Theme.secondaryText
                    text: "A saved unlock token can remove a forgotten passcode. Save it while no passcode is set."
                }
                GlassButton {
                    objectName: "saveToken"
                    text: "Save token"
                    symbol: "key"
                    enabled: page.available && page.manage.identity !== ""
                    onClicked: {
                        const udid = page.controller.udid;
                        page.confirmation.ask(
                            "Save an unlock token on this computer?",
                            "A person who has the token and the identity can remove the passcode of the device.",
                            "Save", () => page.manage.saveToken(udid));
                    }
                }
                GlassButton {
                    objectName: "clearPasscode"
                    text: "Clear passcode…"
                    symbol: "lock-open"
                    destructive: true
                    enabled: page.available && page.manage.identity !== ""
                    onClicked: {
                        const udid = page.controller.udid;
                        page.typedConfirmation.askName(
                            "Remove the passcode?", "After this, anyone who holds the device can open it.",
                            "Remove", page.controller.device.name, () => page.manage.clearPasscode(udid));
                    }
                }
            }
        }
    }
}
