// ABOUTME: One row of the profile editor: a field with the control for its type, or the heading of a group.
// ABOUTME: It reads the value when it is created. After that only the user changes the control.
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: row

    required property var modelData
    required property QtObject editor
    readonly property string type: modelData.type
    readonly property string path: modelData.path
    readonly property bool written: type === "text" || type === "password"
    // The number of values in a section. It changes while the user edits, and the row stays.
    readonly property int count: editor.counts[path] || 0
    // The search led to this row.
    property bool wanted: false
    property bool ready: false
    property string problem

    signal fileRequested(path: string)

    SequentialAnimation on opacity {
        running: row.wanted
        loops: 2
        NumberAnimation { from: 1; to: 0.3; duration: Theme.normal }
        NumberAnimation { from: 0.3; to: 1; duration: Theme.normal }
    }

    function write(text: string): void {
        if (!ready)
            return;
        editor.setText(path, text);
        problem = editor.problem(path);
    }

    spacing: 5

    Component.onCompleted: {
        if (type === "switch")
            box.checked = editor.checked(path);
        else if (type === "choice")
            menu.currentIndex = editor.choice(path);
        else if (type !== "group" && type !== "options" && type !== "unknown")
            field.text = lines.text = fileText.text = editor.text(path);
        problem = editor.problem(path);
        ready = true;
    }

    RowLayout {
        visible: row.type === "group"
        Layout.leftMargin: row.modelData.level * 18
        spacing: 6

        GlassButton {
            objectName: row.type === "group" ? "group-" + row.path : ""
            Layout.fillWidth: true
            implicitHeight: 32
            leftPadding: 10
            flat: true
            alignment: Text.AlignLeft
            symbol: row.modelData.open ? "chevron-down" : "chevron-right"
            text: row.modelData.label + (row.count ? `  (${row.count} set)` : "")
            font.weight: row.modelData.used || row.count ? Font.Bold : Font.Medium
            // Later, because the change replaces this row while it still handles the click.
            onClicked: Qt.callLater(row.editor.toggle, row.path)
        }
        GlassButton {
            objectName: "addEntry-" + row.path
            implicitHeight: 30
            visible: row.modelData.list === true
            text: "Add"
            onClicked: Qt.callLater(row.editor.addEntry, row.path)
        }
        GlassButton {
            objectName: "raiseEntry-" + row.path
            implicitHeight: 30
            visible: row.modelData.number > 1
            text: "Up"
            onClicked: Qt.callLater(row.editor.raiseEntry, row.path)
        }
        GlassButton {
            objectName: "removeEntry-" + row.path
            implicitHeight: 30
            visible: row.modelData.number > 0
            text: "Remove"
            onClicked: Qt.callLater(row.editor.removeEntry, row.path)
        }
    }
    PlainLabel {
        Layout.fillWidth: true
        Layout.leftMargin: row.modelData.level * 18
        visible: row.type !== "switch" && row.type !== "group"
        elide: Text.ElideRight
        font.weight: Font.Medium
        text: row.modelData.label
    }
    GlassCheckBox {
        id: box
        objectName: row.type === "switch" ? "field-" + row.path : ""
        Layout.fillWidth: true
        Layout.leftMargin: row.modelData.level * 18
        padding: 0
        visible: row.type === "switch"
        text: row.modelData.label
        onToggled: row.editor.setChecked(row.path, checked)
    }
    PlainLabel {
        id: detail

        // A click shows a long text to its end.
        property bool all: false

        Layout.fillWidth: true
        Layout.leftMargin: row.modelData.level * 18 + (row.type === "switch" ? 30 : row.type === "group" ? 28 : 0)
        visible: text !== ""
        wrapMode: Text.Wrap
        maximumLineCount: all ? 100 : 2
        elide: Text.ElideRight
        font.pixelSize: 11
        color: Theme.secondaryText
        text: row.modelData.detail

        MouseArea {
            anchors.fill: parent
            cursorShape: detail.truncated ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: detail.all = !detail.all
        }
    }
    GlassField {
        id: field
        objectName: row.written ? "field-" + row.path : ""
        Layout.fillWidth: true
        Layout.leftMargin: row.modelData.level * 18
        visible: row.written
        echoMode: row.type !== "password" ? TextInput.Normal : TextInput.Password
        placeholderText: row.modelData.hint || ""
        onTextChanged: if (row.written) row.write(text)
    }
    GlassTextArea {
        id: lines
        objectName: row.type === "lines" ? "field-" + row.path : ""
        Layout.fillWidth: true
        Layout.leftMargin: row.modelData.level * 18
        visible: row.type === "lines"
        placeholderText: row.modelData.hint || ""
        onTextChanged: if (row.type === "lines") row.write(text)
    }
    GlassMenu {
        id: menu
        objectName: row.type === "choice" ? "field-" + row.path : ""
        Layout.fillWidth: true
        Layout.leftMargin: row.modelData.level * 18
        visible: row.type === "choice"
        model: row.modelData.choices || []
        onActivated: index => row.editor.setChoice(row.path, index)
    }
    Repeater {
        model: row.type === "options" ? row.modelData.choices : []
        GlassCheckBox {
            required property string modelData
            required property int index

            objectName: "option-" + row.path + "-" + index
            Layout.fillWidth: true
            Layout.leftMargin: row.modelData.level * 18
            padding: 0
            text: modelData
            Component.onCompleted: checked = row.editor.hasOption(row.path, index)
            onToggled: row.editor.setOption(row.path, index, checked)
        }
    }
    PlainLabel {
        Layout.leftMargin: row.modelData.level * 18
        visible: row.type === "options" && row.modelData.choices.length === 0
            || row.type === "choice" && row.modelData.choices.length === 1
        font.pixelSize: 12
        color: Theme.secondaryText
        text: "Add a certificate to this profile first."
    }
    RowLayout {
        Layout.leftMargin: row.modelData.level * 18
        visible: row.type === "file"
        spacing: 8
        PlainLabel { id: fileText; Layout.fillWidth: true; elide: Text.ElideRight }
        GlassButton { text: "Choose…"; onClicked: row.fileRequested(row.path) }
    }
    PlainLabel {
        objectName: "problem-" + row.path
        Layout.fillWidth: true
        Layout.leftMargin: row.modelData.level * 18
        visible: text !== ""
        wrapMode: Text.Wrap
        font.pixelSize: 12
        color: Theme.negativeText
        text: row.problem
    }
}
