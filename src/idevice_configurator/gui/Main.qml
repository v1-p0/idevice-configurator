// ABOUTME: The main window: the attached devices, the selected device and the pages.
// ABOUTME: It only shows the controller's properties and calls its slots.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ApplicationWindow {
    id: window

    required property QtObject controller
    required property QtObject preview
    required property QtObject overview
    required property QtObject apps
    required property QtObject files
    required property QtObject photos
    required property QtObject tools
    required property QtObject manage
    required property QtObject care
    required property QtObject viewer
    required property QtObject editor
    required property QtObject blueprints
    required property QtObject move
    required property QtObject update
    required property QtObject nerd
    // What the user must know before the work starts. Usually empty.
    required property string startNotice
    readonly property bool ready: controller.device.name !== undefined
    property bool reducedMotion: Application.styleHints.accessibility.motionPreference === Qt.ReducedMotion
    property bool highContrast: Application.styleHints.accessibility.contrastPreference === Qt.HighContrast
    // The glass of the dialogs and the menus shows this.
    readonly property Item scene: sceneItem

    // The first names of a long list, so a dialog fits in the window.
    function shortList(names: var): string {
        const more = names.length - 8;
        return names.slice(0, 8).join(", ") + (more > 0 ? " and " + more + " more" : "");
    }

    visible: true
    width: 980
    height: 800
    minimumWidth: 880
    minimumHeight: 740
    title: "iDevice Configurator"
    color: Theme.base
    palette.accent: Theme.accent

    Binding { target: Theme; property: "still"; value: window.reducedMotion }
    Binding { target: Theme; property: "contrast"; value: window.highContrast }

    Connections {
        target: window.controller
        function onReconnected(): void { pages.show(pages.currentIndex); }
    }
    // The pages Files and Apps both copy files to the device.
    Connections {
        target: window.files
        function onConflict(names: var): void {
            confirmationDialog.askDestructive(
                names.length === 1 ? "Replace " + names[0] + "?" : "Replace " + names.length + " items?",
                "The device already has: " + shortList(names) + ". You cannot undo this.", "Replace",
                () => window.files.replace());
        }
    }
    // Half an installation of iOS leaves a device that does not start.
    onClosing: close => {
        if (window.update.installing) {
            close.accepted = false;
            window.update.explainOpenWindow();
        }
    }

    PicturePreview { preview: window.preview; nerd: window.nerd }
    GlassDialog {
        objectName: "startNotice"
        width: 520
        heading: "Before you continue"
        explanation: window.startNotice
        cancelText: ""
        Component.onCompleted: {
            if (window.startNotice !== "")
                open();
        }
    }
    DetailsDialog { id: detailsDialog; objectName: "detailsDialog"; nerd: window.nerd }
    GlassDialog { id: confirmationDialog; objectName: "confirmation" }
    TypedConfirmation { id: typedConfirmationDialog; objectName: "typedConfirmation" }
    EncryptionDialog {
        id: encryptionDialog
        objectName: "encryptionDialog"
        controller: window.controller
        care: window.care
    }
    GlassDialog {
        id: wirelessDialog
        objectName: "wirelessDialog"
        heading: "Connect by Wi-Fi"
        explanation: "The device must be on the same network. Connect it once by USB before, and use Allow Wi-Fi."
        acceptText: "Connect"
        acceptable: known.count > 0
        onAccepted: window.controller.connectWireless(window.controller.knownDevices[known.currentIndex].udid, address.text)

        GlassMenu {
            id: known
            objectName: "knownDevices"
            Layout.fillWidth: true
            model: window.controller.knownDevices.map(item => `${item.name} (…${item.udid.slice(-6)})`)
        }
        GlassField {
            id: address
            objectName: "address"
            Layout.fillWidth: true
            placeholderText: "Address, or nothing to search"
        }
        GlassCheckBox {
            objectName: "keepAwake"
            Layout.fillWidth: true
            text: "Keep it awake while connected"
            checked: window.controller.keepAwake
            onToggled: window.controller.setKeepAwake(checked)
        }
        PlainLabel {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            font.pixelSize: 11
            color: Theme.secondaryText
            text: "Without this, a locked iPhone leaves the network. It uses more of its battery."
        }
    }

    Item {
        id: sceneItem

        readonly property alias light: scenery.light
        readonly property alias glow: scenery.glow

        anchors.fill: parent

        Backdrop {
            id: scenery
            anchors.fill: parent
            phase: pages.currentIndex
            light: pointer.point.position
            glow: pointer.hovered ? Theme.glow : 0

            Behavior on glow { NumberAnimation { duration: Theme.normal } }
        }
        HoverHandler { id: pointer }

        RowLayout {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 16

            Panel {
                Layout.fillHeight: true
                Layout.preferredWidth: 220
                backdrop: scenery
                padding: 14

                ColumnLayout {
                    anchors.fill: parent
                    spacing: 10

                    RowLayout {
                        Layout.leftMargin: 8
                        Heading { text: "Devices"; Layout.fillWidth: true }
                        GlassButton {
                            objectName: "refresh"
                            text: "Refresh"
                            symbol: "refresh-cw"
                            display: AbstractButton.IconOnly
                            flat: true
                            enabled: !window.controller.busy
                            onClicked: window.controller.refresh()
                        }
                    }

                    // As high as its entries. If there are too many, it scrolls, and the pages keep their place.
                    ListView {
                        objectName: "devices"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.maximumHeight: Math.max(0, count * (52 + spacing) - spacing)
                        Layout.preferredHeight: Layout.maximumHeight
                        clip: true
                        spacing: 4
                        model: window.controller.udids
                        delegate: ItemDelegate {
                            id: device

                            required property string modelData
                            readonly property var known: window.controller.knownDevices.find(item => item.udid === modelData)

                            width: ListView.view.width
                            height: 52
                            enabled: !window.controller.busy
                            highlighted: modelData === window.controller.udid
                            contentItem: RowLayout {
                                spacing: 10
                                PhoneIcon { Layout.preferredHeight: 28; Layout.preferredWidth: 14 }
                                ColumnLayout {
                                    spacing: 0
                                    PlainLabel {
                                        Layout.fillWidth: true
                                        elide: Text.ElideRight
                                        font.weight: device.highlighted ? Font.DemiBold : Font.Normal
                                        text: device.known ? device.known.name : "Unknown device"
                                    }
                                    // Several devices can have the same name.
                                    PlainLabel {
                                        Layout.fillWidth: true
                                        font.pixelSize: 11
                                        color: Theme.secondaryText
                                        text: "…" + device.modelData.slice(-10)
                                    }
                                }
                            }
                            background: Rectangle {
                                radius: 14
                                color: device.highlighted ? Theme.controlHovered
                                : device.hovered ? Theme.control : Qt.alpha(Theme.control, 0)

                            Behavior on color { ColorAnimation { duration: Theme.quick } }

                                border.width: device.visualFocus ? 2 : 0
                                border.color: Theme.accent
                            }
                            onClicked: window.controller.select(modelData)
                        }
                    }

                    Item {
                        Layout.fillWidth: true
                        Layout.topMargin: 8
                        implicitHeight: tabs.implicitHeight

                        Capsule {
                            objectName: "tabCapsule"
                            target: tabButtons.count > 0 ? tabButtons.itemAt(pages.currentIndex) : null
                        }
                        ColumnLayout {
                            id: tabs
                            anchors { left: parent.left; right: parent.right }
                            spacing: 2
                            Repeater {
                                id: tabButtons
                                model: [
                                    ["Overview", "smartphone"], ["Backup", "archive"], ["Data", "database"],
                                    ["Photos", "image"], ["Apps", "layout-grid"], ["Files", "folder"],
                                    ["Manage", "shield-check"], ["Blueprints", "layers"], ["Tools", "wrench"],
                                    ["Move", "arrow-right-left"], ["Update", "circle-arrow-up"]
                                ]
                                GlassButton {
                                    required property var modelData
                                    required property int index

                                    objectName: "page-" + modelData[0]
                                    Layout.fillWidth: true
                                    text: modelData[0]
                                    symbol: modelData[1]
                                    alignment: Text.AlignLeft
                                    flat: true
                                    filled: false
                                    highlighted: pages.currentIndex === index
                                    onClicked: pages.show(index)
                                }
                            }
                        }
                    }

                    Item { Layout.fillHeight: true }

                    GlassButton {
                        objectName: "wireless"
                        Layout.fillWidth: true
                        text: "Connect by Wi-Fi…"
                        symbol: "wifi"
                        enabled: !window.controller.busy && window.controller.knownDevices.length > 0
                        onClicked: wirelessDialog.open()
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 16

                RowLayout {
                    Layout.leftMargin: 8
                    Layout.topMargin: 8
                    Layout.minimumHeight: 84
                    spacing: 18

                    PhoneIcon {
                        Layout.preferredHeight: 80
                        Layout.preferredWidth: 40
                        opacity: window.ready ? 1 : 0.35
                        picture: window.overview.lockScreen
                    }
                    ColumnLayout {
                        spacing: 3
                        PlainLabel {
                            objectName: "deviceName"
                            Layout.fillWidth: true
                            visible: text !== ""
                            elide: Text.ElideRight
                            font.pixelSize: 28
                            font.weight: Font.Bold
                            text: window.ready ? window.controller.device.name : ""
                        }
                        PlainLabel {
                            objectName: "deviceDetails"
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            color: Theme.secondaryText
                            text: {
                                if (window.ready)
                                    return window.controller.device.details;
                                return window.controller.udid || window.controller.busy
                                    ? "" : "No device is attached. Connect it by USB and unlock it.";
                            }
                        }
                        RowLayout {
                            visible: window.ready
                            spacing: 7
                            Rectangle {
                                implicitWidth: 8
                                implicitHeight: 8
                                radius: 4
                                color: window.controller.device.supervised ? Theme.positive : Theme.secondaryText
                            }
                            PlainLabel {
                                objectName: "supervision"
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                color: Theme.secondaryText
                                text: window.ready ? window.controller.device.supervision : ""
                            }
                        }
                    }
                    NerdPanel {
                        Layout.alignment: Qt.AlignTop
                        nerd: window.nerd
                        onDetailsRequested: detailsDialog.open()
                    }
                }

                StackLayout {
                    id: pages
                    objectName: "pages"

                    onCurrentIndexChanged: turn.restart()

                    ParallelAnimation {
                        id: turn
                        NumberAnimation { target: pages; property: "opacity"; from: 0; to: 1; duration: Theme.normal }
                        NumberAnimation {
                            target: lift
                            property: "y"
                            from: 18
                            to: 0
                            duration: Theme.normal * 1.4
                            easing.type: Easing.OutCubic
                        }
                    }
                    transform: Translate { id: lift }

                    // Reading the device takes time, so a page loads its list when it opens for the first time.
                    function show(index: int): void {
                        currentIndex = index;
                        if (index === 3 && !window.photos.loaded)
                            window.photos.load();
                        else if (index === 4 && window.apps.items.length === 0)
                            window.apps.load();
                        else if (index === 5 && window.files.items.length === 0)
                            window.files.load();
                        else if (index === 6 && window.manage.profiles.length === 0)
                            window.manage.load();
                    }

                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    PageArea {
                        id: overviewArea

                        objectName: "overviewArea"
                        OverviewPage {
                            width: overviewArea.pageWidth
                            height: overviewArea.contentHeight
                            controller: window.controller
                            overview: window.overview
                            nerd: window.nerd
                            backdrop: scenery
                            confirmation: confirmationDialog
                        }
                    }
                    PageArea {
                        id: backupArea

                        objectName: "backupArea"
                        BackupPage {
                            width: backupArea.pageWidth
                            height: backupArea.contentHeight
                            controller: window.controller
                            care: window.care
                            nerd: window.nerd
                            backdrop: scenery
                            typedConfirmation: typedConfirmationDialog
                            encryption: encryptionDialog
                        }
                    }
                    DataPage {
                        controller: window.controller
                        viewer: window.viewer
                        nerd: window.nerd
                        backdrop: scenery
                    }
                    PhotosPage {
                        controller: window.controller
                        photos: window.photos
                        nerd: window.nerd
                        backdrop: scenery
                    }
                    AppsPage {
                        nerd: window.nerd
                        controller: window.controller
                        apps: window.apps
                        files: window.files
                        care: window.care
                        backdrop: scenery
                        confirmation: confirmationDialog
                        typedConfirmation: typedConfirmationDialog
                        onDocumentsRequested: identifier => {
                            pages.currentIndex = 5;
                            window.files.openApp(identifier);
                        }
                    }
                    FilesPage {
                        nerd: window.nerd
                        controller: window.controller
                        files: window.files
                        shortList: window.shortList
                        backdrop: scenery
                        confirmation: confirmationDialog
                    }
                    ManagePage {
                        nerd: window.nerd
                        controller: window.controller
                        manage: window.manage
                        backdrop: scenery
                        confirmation: confirmationDialog
                        typedConfirmation: typedConfirmationDialog
                    }
                    BlueprintsPage {
                        nerd: window.nerd
                        controller: window.controller
                        blueprints: window.blueprints
                        editor: window.editor
                        manage: window.manage
                        backdrop: scenery
                        confirmation: confirmationDialog
                    }
                    ToolsPage {
                        nerd: window.nerd
                        controller: window.controller
                        tools: window.tools
                        backdrop: scenery
                        confirmation: confirmationDialog
                    }
                    MovePage {
                        nerd: window.nerd
                        controller: window.controller
                        move: window.move
                        backdrop: scenery
                        typedConfirmation: typedConfirmationDialog
                        encryption: encryptionDialog
                    }
                    UpdatePage {
                        nerd: window.nerd
                        controller: window.controller
                        update: window.update
                        backdrop: scenery
                        typedConfirmation: typedConfirmationDialog
                    }
                }

                Panel {
                    id: message
                    Layout.fillWidth: true
                    backdrop: scenery
                    padding: 12
                    leftPadding: 20
                    rightPadding: 20
                    visible: window.controller.message !== ""
                    onVisibleChanged: if (visible) rise.restart()
                    transform: Translate { id: toast }

                    ParallelAnimation {
                        id: rise
                        NumberAnimation { target: message; property: "opacity"; from: 0; to: 1; duration: Theme.normal }
                        NumberAnimation {
                            target: toast
                            property: "y"
                            from: 40
                            to: 0
                            duration: Theme.normal * 1.4
                            easing.type: Easing.OutBack
                        }
                    }

                    RowLayout {
                        anchors.fill: parent
                        spacing: 10
                        Spinner {
                            objectName: "working"
                            running: window.controller.busy
                        }
                        Rectangle {
                            objectName: "failure"
                            Layout.preferredWidth: 20
                            Layout.preferredHeight: 20
                            radius: 10
                            visible: window.controller.failed
                            color: Theme.negative
                            PlainLabel { anchors.centerIn: parent; text: "!"; color: "white"; font.weight: Font.Bold }
                        }
                        PlainLabel {
                            objectName: "message"
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: window.controller.message
                        }
                    }
                }
            }
        }
    }
}
