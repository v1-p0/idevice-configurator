// ABOUTME: The list with all technical details of the device, its backup and the app. It has a search.
// ABOUTME: A private value is hidden until a click, and a copy of the list has it only if the user wants that.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

GlassDialog {
    id: dialog

    required property QtObject nerd
    // The private values that the user made visible, by group and key.
    property var revealed: ({})
    readonly property var rows: {
        const wanted = search.text.trim().toLowerCase();
        // A hidden value does not match, or the search would tell what it is.
        return nerd.details.filter(row => wanted === "" || [row.name, row.key, row.group, isHidden(row) ? "" : row.value]
            .some(text => text.toLowerCase().includes(wanted)));
    }

    function isHidden(row: var): bool {
        return row.private && !revealed[row.group + row.key];
    }

    heading: "All details"
    explanation: nerd.problem
    acceptText: "Close"
    cancelText: ""
    width: Math.min(700, parent ? parent.width - 60 : 700)
    height: parent ? parent.height - 60 : 600
    onAboutToShow: {
        revealed = {};
        search.clear();
        withPrivate.checked = false;
        nerd.load();
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        GlassField {
            id: search
            objectName: "detailSearch"
            Layout.fillWidth: true
            placeholderText: "Search"
        }
        Spinner { running: dialog.nerd.loading }
        GlassButton {
            objectName: "readDetails"
            text: "Read again"
            symbol: "refresh-cw"
            display: AbstractButton.IconOnly
            enabled: !dialog.nerd.loading
            onClicked: dialog.nerd.load()
        }
    }
    ListView {
        id: list
        objectName: "detailList"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: dialog.rows
        ScrollBar.vertical: ScrollBar {}

        delegate: ColumnLayout {
            id: row

            required property var modelData
            required property int index
            readonly property bool hidden: dialog.isHidden(modelData)

            width: ListView.view.width - 14
            spacing: 0
            // Qt makes no sections from a list of JavaScript objects.
            PlainLabel {
                objectName: "group-" + row.modelData.group
                Layout.topMargin: row.index > 0 ? 14 : 0
                Layout.bottomMargin: 4
                visible: row.index === 0 || dialog.rows[row.index - 1]?.group !== row.modelData.group
                font.weight: Font.DemiBold
                text: row.modelData.group
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: 5
                spacing: 10
                ColumnLayout {
                    Layout.preferredWidth: 230
                    Layout.maximumWidth: 230
                    spacing: 0
                    PlainLabel { Layout.fillWidth: true; elide: Text.ElideRight; text: row.modelData.name }
                    PlainLabel {
                        Layout.fillWidth: true
                        visible: row.modelData.key !== row.modelData.name && row.modelData.group !== "Recent actions"
                        elide: Text.ElideRight
                        font.pixelSize: 10
                        color: Theme.secondaryText
                        text: row.modelData.key
                    }
                }
                PlainLabel {
                    objectName: "value-" + row.modelData.key
                    Layout.fillWidth: true
                    wrapMode: Text.WrapAnywhere
                    maximumLineCount: 4
                    elide: Text.ElideRight
                    color: row.hidden ? Theme.secondaryText : Theme.text
                    text: row.hidden ? "Hidden. Click to show." : row.modelData.value
                    TapHandler {
                        enabled: row.hidden
                        onTapped: dialog.revealed = Object.assign({}, dialog.revealed,
                                                                  { [row.modelData.group + row.modelData.key]: true })
                    }
                }
                GlassButton {
                    objectName: "copy-" + row.modelData.key
                    text: "Copy"
                    symbol: "copy"
                    display: AbstractButton.IconOnly
                    flat: true
                    implicitHeight: 28
                    onClicked: dialog.nerd.copy(row.modelData.value)
                }
            }
        }
        EmptyHint {
            visible: list.count === 0 && !dialog.nerd.loading
            text: "Nothing matches."
        }
    }
    RowLayout {
        Layout.fillWidth: true
        GlassCheckBox {
            id: withPrivate
            objectName: "copyPrivate"
            Layout.fillWidth: true
            text: "Also copy private values"
            detail: "For example the serial number, the phone number and the addresses"
        }
        GlassButton {
            objectName: "copyDetails"
            text: "Copy all"
            symbol: "copy"
            onClicked: dialog.nerd.copyAll(withPrivate.checked)
        }
    }
}
