// ABOUTME: Lines with technical information at the end of a panel. They show only while the nerd stats are on.
// ABOUTME: A private value is hidden until a click.
import QtQuick
import QtQuick.Layouts

GridLayout {
    id: block

    required property QtObject nerd
    // Each line has a name, a key, a value, and `private`.
    required property var lines
    // The private values that the user made visible, by key.
    property var revealed: ({})

    Layout.fillWidth: true
    Layout.topMargin: 6
    visible: nerd.shown && lines.length > 0
    columns: 1
    columnSpacing: 24
    rowSpacing: 3
    // The lines of another device must not be visible because of a click on this one.
    onLinesChanged: if (lines.length === 0) revealed = {}
    onVisibleChanged: if (!visible) revealed = {}

    component Line: PlainLabel {
        elide: Text.ElideRight
        font.pixelSize: 11
        font.features: { "tnum": 1 }
    }

    Repeater {
        model: block.visible ? block.lines : []

        RowLayout {
            id: row

            required property var modelData
            readonly property bool hidden: modelData.private && !block.revealed[modelData.key]

            Layout.fillWidth: true
            // Both columns have the same width.
            Layout.preferredWidth: 1
            spacing: 8
            Line {
                Layout.preferredWidth: 150
                Layout.maximumWidth: 150
                color: Theme.secondaryText
                text: row.modelData.name
            }
            Line {
                objectName: "fact-" + row.modelData.key
                Layout.fillWidth: true
                color: row.hidden ? Theme.secondaryText : Theme.text
                text: row.hidden ? "Hidden. Click to show." : row.modelData.value
                Accessible.role: row.hidden ? Accessible.Button : Accessible.StaticText
                Accessible.name: text
                TapHandler {
                    enabled: row.hidden
                    onTapped: block.revealed = Object.assign({}, block.revealed, { [row.modelData.key]: true })
                }
            }
        }
    }
}
