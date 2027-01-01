// ABOUTME: The live technical information in the upper right corner, and the switch that shows it.
// ABOUTME: It has the space next to the name of the device, so the pages keep their height.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: corner

    required property QtObject nerd
    signal detailsRequested()

    spacing: 3

    RowLayout {
        Layout.alignment: Qt.AlignRight
        spacing: 6
        GlassButton {
            objectName: "allDetails"
            visible: corner.nerd.shown
            text: "All details…"
            flat: true
            implicitHeight: 30
            onClicked: corner.detailsRequested()
        }
        GlassButton {
            objectName: "nerdStats"
            text: "Nerd stats"
            symbol: "cpu"
            implicitHeight: 30
            highlighted: corner.nerd.shown
            onClicked: corner.nerd.show(!corner.nerd.shown)
        }
    }
    ColumnLayout {
        objectName: "nerdPanel"
        Layout.alignment: Qt.AlignRight
        visible: corner.nerd.shown
        spacing: 1

        component Line: PlainLabel {
            Layout.alignment: Qt.AlignRight
            Layout.maximumWidth: 380
            elide: Text.ElideRight
            font.pixelSize: 11
            font.features: { "tnum": 1 }
            color: Theme.secondaryText
        }

        Line { objectName: "nerdConnection"; text: corner.nerd.connection }
        Line {
            id: address
            property bool revealed: false

            objectName: "nerdAddress"
            visible: corner.nerd.address !== ""
            text: revealed ? corner.nerd.address : "Show the address"
            font.underline: !revealed
            Accessible.role: Accessible.Button
            Accessible.name: text
            TapHandler { onTapped: address.revealed = !address.revealed }
            HoverHandler { cursorShape: Qt.PointingHandCursor }
        }
        Line { objectName: "nerdWork"; text: corner.nerd.work }
    }
}
