// ABOUTME: The page about the device: storage, battery, serial number, name and power.
// ABOUTME: It shows nothing until the controller has read a device.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: page

    required property QtObject controller
    required property QtObject overview
    required property QtObject nerd
    required property Item backdrop
    required property GlassDialog confirmation
    readonly property bool ready: controller.device.name !== undefined
    readonly property var battery: ready ? controller.device.battery : ({})
    readonly property bool available: ready && !controller.busy

    // Until the device has counted the types, all of the used space is one part.
    readonly property var storageParts: {
        if (!ready || !(controller.device.capacity > 0))
            return [];
        const used = Math.max(0, controller.device.capacity - controller.device.available);
        if (overview.types.photos === undefined)
            return [{ name: "Used", bytes: used }];
        const photos = Math.min(used, overview.types.photos);
        const apps = Math.min(used - photos, overview.types.apps);
        return [
            { name: "Photos", bytes: photos }, { name: "Apps", bytes: apps },
            { name: "Other", bytes: used - photos - apps }
        ];
    }

    spacing: 16
    onVisibleChanged: nerd.watchOverview(visible)
    Component.onCompleted: nerd.watchOverview(visible)

    component Fact: RowLayout {
        property string name
        property string value

        visible: value !== ""
        PlainLabel { text: parent.name; color: Theme.secondaryText; Layout.preferredWidth: 150 }
        PlainLabel { text: parent.value; Layout.fillWidth: true; elide: Text.ElideRight }
    }

    component Amount: PlainLabel {
        font.pixelSize: 30
        font.weight: Font.Bold
    }

    RowLayout {
        spacing: 16
        Layout.fillHeight: false
        // Both cards have the same width.
        uniformCellSizes: true

        Panel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            backdrop: page.backdrop

            ColumnLayout {
                anchors.fill: parent
                spacing: 6

                Heading { text: "Storage"; symbol: "hard-drive" }
                Amount {
                    objectName: "free"
                    text: page.ready ? bar.gigabytes(page.controller.device.available) : "–"
                }
                PlainLabel {
                    objectName: "storage"
                    color: Theme.secondaryText
                    text: page.ready ? "free now of " + bar.gigabytes(page.controller.device.capacity) : ""
                }
                StorageBar {
                    id: bar
                    Layout.fillWidth: true
                    capacity: page.ready ? page.controller.device.capacity : 0
                    free: page.ready ? page.controller.device.available : 0
                    parts: page.storageParts
                }
                PlainLabel {
                    Layout.fillWidth: true
                    visible: page.ready
                    wrapMode: Text.WordWrap
                    font.pixelSize: 11
                    color: Theme.secondaryText
                    text: "iOS can free more space when it needs it, so Settings can show a higher number."
                }
                NerdBlock { objectName: "storageFacts"; nerd: page.nerd; lines: page.nerd.facts.storage }
                Item { Layout.fillHeight: true }
            }
        }
        Panel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            backdrop: page.backdrop

            ColumnLayout {
                id: charge

                readonly property int level: page.battery.level_percent ?? 0

                anchors.fill: parent
                spacing: 6

                Heading { text: "Battery"; symbol: "zap" }
                Amount {
                    objectName: "charge"
                    text: page.battery.level_percent !== undefined ? charge.level + " %" : "–"
                }
                Meter {
                    objectName: "chargeBar"
                    Layout.fillWidth: true
                    part: charge.level / 100
                    fill: charge.level > 20 ? Theme.positive : Theme.negative
                }
                PlainLabel {
                    objectName: "charging"
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    color: Theme.secondaryText
                    text: page.battery.level_percent === undefined ? ""
                        : !page.battery.charging ? "Not charging"
                        : page.battery.charger_watts ? "Charging with " + page.battery.charger_watts + " W" : "Charging"
                }
                Fact {
                    objectName: "batteryHealth"
                    name: "Battery health"
                    value: page.battery.health_percent ? page.battery.health_percent + " %" : ""
                }
                Fact { name: "Charge cycles"; value: page.battery.cycle_count ? String(page.battery.cycle_count) : "" }
                Fact {
                    objectName: "temperature"
                    name: "Battery temperature"
                    value: page.battery.temperature_celsius ? page.battery.temperature_celsius.toFixed(1) + " °C" : ""
                }
                NerdBlock { objectName: "batteryFacts"; nerd: page.nerd; lines: page.nerd.facts.battery }
                Item { Layout.fillHeight: true }
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        visible: page.nerd.shown && page.nerd.facts.display.length + page.nerd.facts.parts.length > 0
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 6

            Heading { text: "Display and parts"; symbol: "cpu" }
            NerdBlock { objectName: "displayFacts"; nerd: page.nerd; lines: page.nerd.facts.display; columns: 2 }
            NerdBlock { objectName: "partFacts"; nerd: page.nerd; lines: page.nerd.facts.parts; columns: 2 }
        }
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 4

            Heading { text: "Details"; symbol: "info" }
            Fact { objectName: "modelCode"; name: "Model"; value: page.ready ? page.controller.device.model : "" }
            Fact { name: "Serial number"; value: page.ready ? page.controller.device.serial : "" }
            Fact { name: "UDID"; value: page.controller.udid }
            Fact { name: "Network address"; value: page.ready && page.controller.device.host || "" }
            NerdBlock { objectName: "systemFacts"; nerd: page.nerd; lines: page.nerd.facts.system; columns: 2 }
        }
    }

    Panel {
        Layout.fillWidth: true
        backdrop: page.backdrop

        ColumnLayout {
            anchors.fill: parent
            spacing: 12

            Heading { text: "Actions"; symbol: "settings" }
            RowLayout {
                spacing: 8
                GlassField {
                    id: newName
                    objectName: "newName"
                    // Gets smaller in a narrow window, so all buttons fit.
                    Layout.fillWidth: true
                    Layout.minimumWidth: 100
                    Layout.preferredWidth: 180
                    Layout.maximumWidth: 180
                    placeholderText: "New name"
                    enabled: page.available
                    onAccepted: rename.clicked()
                }
                GlassButton {
                    id: rename
                    objectName: "rename"
                    text: "Rename"
                    enabled: page.available && newName.text.trim() !== ""
                    onClicked: {
                        page.controller.rename(newName.text);
                        newName.clear();
                    }
                }
                Item { Layout.fillWidth: true }
                GlassButton {
                    objectName: "wifi"
                    text: page.ready && page.controller.device.wifi ? "Stop Wi-Fi" : "Allow Wi-Fi"
                    symbol: "wifi"
                    enabled: page.available
                    onClicked: page.controller.allowWifi(!page.controller.device.wifi)
                }
                GlassButton {
                    objectName: "restart"
                    text: "Restart"
                    symbol: "rotate-cw"
                    enabled: page.available
                    onClicked: page.confirmation.ask("Restart the device?", "", "Restart",
                                                     () => page.controller.power("Restart"))
                }
                GlassButton {
                    text: "Switch off"
                    symbol: "power"
                    enabled: page.available
                    onClicked: page.confirmation.ask("Switch the device off?", "", "Switch off",
                                                     () => page.controller.power("Shutdown"))
                }
            }
        }
    }

    Item { Layout.fillHeight: true }
}
