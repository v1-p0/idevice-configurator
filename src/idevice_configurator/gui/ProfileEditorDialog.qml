// ABOUTME: The dialog that edits a profile: its parts on the left, and the fields of the selected part on the right.
// ABOUTME: The controls read their values when they are created, so typing never replaces a control.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts

GlassDialog {
    id: dialog

    required property QtObject editor

    heading: "Profile: " + editor.parts[0].title
    acceptText: "Save"
    acceptable: editor.valid
    // Not in the page, so it can fill the window.
    parent: Overlay.overlay
    width: parent ? parent.width - 48 : 820
    height: parent ? parent.height - 48 : 690
    background: DialogGlass {
        FileDrop { onDroppedFiles: files => dialog.editor.importFiles(files) }
    }
    // Escape or a click outside must not lose the changes.
    closePolicy: Popup.NoAutoClose
    onAccepted: editor.save()

    Connections {
        target: dialog.editor
        function onOpened(): void { dialog.open(); }
        function onCandidatesChanged(): void { importChoice.open(); }
        // Set here and not with a binding, so the list can stay at the same row when a group opens.
        function onRowsChanged(): void {
            const top = fields.part === dialog.editor.part ? fields.indexAt(1, fields.contentY + 1) : 0;
            if (fields.part !== dialog.editor.part) {
                fields.part = dialog.editor.part;
                appear.restart();
            }
            fields.model = dialog.editor.rows;
            if (top > 0)
                fields.positionViewAtIndex(Math.min(top, fields.count - 1), ListView.Beginning);
        }
        function onSelected(path: string): void {
            search.clear();
            onlySet.checked = dialog.editor.onlySet;
            fields.wanted = path;
            if (path !== "")
                fields.positionViewAtIndex(dialog.editor.rows.findIndex(row => row.path === path), ListView.Center);
        }
    }

    FileDialog {
        id: fileDialog
        property string path
        title: "Choose a certificate, a picture or another file"
        onAccepted: dialog.editor.setFile(path, selectedFile)
    }

    FileDialog {
        id: importDialog
        title: "Choose profiles, or files with settings"
        fileMode: FileDialog.OpenFiles
        nameFilters: ["Settings (*.mobileconfig *.plist *.json)"]
        onAccepted: dialog.editor.importFiles(selectedFiles)
    }

    GlassDialog {
        id: importChoice
        objectName: "importChoice"

        // The numbers of the settings that the user does not want.
        property var skipped: []

        parent: Overlay.overlay
        heading: "Import settings"
        acceptText: "Import"
        acceptable: skipped.length < dialog.editor.candidates.length
        width: 440
        onAboutToShow: skipped = []
        onAccepted: dialog.editor.importChosen(
            [...dialog.editor.candidates.keys()].filter(number => !skipped.includes(number)))

        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(contentHeight, 320)
            clip: true
            cacheBuffer: 0
            spacing: 8
            ScrollBar.vertical: ScrollBar {}
            model: importChoice.visible ? dialog.editor.candidates : []
            delegate: GlassCheckBox {
                required property var modelData
                required property int index

                objectName: "candidate-" + index
                width: ListView.view.width - 12
                checked: true
                text: modelData.detail ? `${modelData.title}: ${modelData.detail}` : modelData.title
                onToggled: importChoice.skipped = checked
                    ? importChoice.skipped.filter(number => number !== index)
                    : [...importChoice.skipped, index]
            }
        }
    }

    component Action: MenuItem {
        id: action

        implicitHeight: 34
        contentItem: PlainLabel {
            leftPadding: 8
            verticalAlignment: Text.AlignVCenter
            opacity: action.enabled ? 1 : 0.45
            color: action.highlighted ? "white" : Theme.text
            text: action.text
        }
        background: Rectangle {
            radius: 12
            color: action.highlighted ? Theme.accent : "transparent"
        }
    }

    GlassDialog {
        id: kindDialog
        objectName: "kindDialog"
        parent: Overlay.overlay
        heading: "Add settings"
        explanation: "These are all the settings that Apple describes for iOS."
        acceptText: "Add"
        acceptable: chosen !== ""
        width: 560
        onAccepted: dialog.editor.addPart(chosen)
        onAboutToShow: { chosen = ""; kindSearch.clear(); kindSearch.focus = true; }

        property string chosen
        // Apple can add a payload type that the list does not have yet.
        readonly property bool otherType: /^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/.test(kindSearch.text)

        GlassField {
            id: kindSearch
            objectName: "kindSearch"
            Layout.fillWidth: true
            placeholderText: "Search, or write a payload type such as com.example.settings"
        }
        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: kindDialog.parent ? kindDialog.parent.height - 330 : 380
            clip: true
            cacheBuffer: 0
            spacing: 2
            ScrollBar.vertical: ScrollBar {}
            model: [
                ...dialog.editor.kinds.filter(item =>
                    (item.label + " " + item.text).toLowerCase().includes(kindSearch.text.toLowerCase()))
                    // The first kind of each group also has the heading.
                    .map((item, index, found) =>
                        Object.assign({ heading: index === 0 || found[index - 1].group !== item.group }, item)),
                ...(kindDialog.otherType
                    ? [{ kind: kindSearch.text, label: kindSearch.text, text: "Edit this payload type as a property list." }]
                    : [])
            ]
            delegate: ItemDelegate {
                id: kind

                required property var modelData

                objectName: "kind-" + modelData.kind
                width: ListView.view.width - 12
                highlighted: modelData.kind === kindDialog.chosen
                topInset: modelData.heading ? 34 : 0
                topPadding: topInset + 8
                contentItem: Column {
                    PlainLabel { width: parent.width; font.weight: Font.Medium; text: kind.modelData.label }
                    PlainLabel {
                        width: parent.width
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        font.pixelSize: 11
                        color: Theme.secondaryText
                        text: kind.modelData.text
                    }
                }
                background: Rectangle {
                    radius: 14
                    color: kind.highlighted ? Theme.controlHovered : kind.hovered ? Theme.control : "transparent"
                    border.width: kind.visualFocus ? 2 : 0
                    border.color: Theme.accent
                }
                PlainLabel {
                    x: 8
                    y: 12
                    visible: kind.modelData.heading === true
                    font.weight: Font.DemiBold
                    color: Theme.secondaryText
                    text: visible ? kind.modelData.group : ""
                }
                onClicked: kindDialog.chosen = modelData.kind
                onDoubleClicked: { kindDialog.chosen = modelData.kind; kindDialog.accept(); }
            }
        }
    }

    GlassDialog {
        id: rawDialog
        objectName: "rawDialog"
        parent: Overlay.overlay
        heading: "Settings as a property list"
        explanation: "This has all the keys, also the ones that the tool does not know. It can contain passwords."
        acceptText: "Use"
        width: 640
        closePolicy: Popup.NoAutoClose
        onAboutToShow: { rawText.text = dialog.editor.raw(); problem.text = ""; }
        onClosed: rawText.text = ""

        // The dialog stays open while the text is not valid.
        function accept(): void {
            problem.text = dialog.editor.setRaw(rawText.text);
            if (problem.text === "")
                close();
        }

        GlassTextArea {
            id: rawText
            objectName: "rawText"
            Layout.fillWidth: true
            Layout.preferredHeight: 360
        }
        PlainLabel {
            id: problem
            objectName: "rawProblem"
            Layout.fillWidth: true
            visible: text !== ""
            wrapMode: Text.Wrap
            color: Theme.negativeText
        }
    }

    GlassField {
        id: search
        objectName: "fieldSearch"
        Layout.fillWidth: true
        placeholderText: "Search all the settings, also those that the profile does not have"
        onTextChanged: dialog.editor.setSearch(text)
    }
    RowLayout {
        Layout.topMargin: 8
        spacing: 20

        ColumnLayout {
            Layout.minimumWidth: 250
            Layout.preferredWidth: 250
            Layout.maximumWidth: 250
            spacing: 8

            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                ScrollBar.vertical: ScrollBar {}
                model: dialog.editor.parts
                delegate: ItemDelegate {
                    id: part

                    required property var modelData

                    objectName: "part-" + modelData.number
                    width: ListView.view.width
                    height: 48
                    highlighted: modelData.number === dialog.editor.part
                    contentItem: Item {
                        Column {
                            width: parent.width
                            anchors.verticalCenter: parent.verticalCenter
                            PlainLabel {
                                width: parent.width
                                elide: Text.ElideRight
                                font.weight: part.highlighted ? Font.DemiBold : Font.Normal
                                text: part.modelData.number === 0 ? "General" : part.modelData.title
                            }
                            PlainLabel {
                                width: parent.width
                                visible: text !== ""
                                elide: Text.ElideRight
                                font.pixelSize: 11
                                color: Theme.secondaryText
                                text: part.modelData.number === 0 ? part.modelData.title : part.modelData.detail
                            }
                        }
                    }
                    background: Rectangle {
                        radius: 14
                        color: part.highlighted ? Theme.controlHovered : part.hovered ? Theme.control : "transparent"
                        border.width: part.visualFocus ? 2 : 0
                        border.color: Theme.accent
                    }
                    onClicked: dialog.editor.selectPart(modelData.number)
                }
            }
            GlassButton {
                objectName: "addSettings"
                Layout.fillWidth: true
                text: "Add settings…"
                symbol: "plus"
                onClicked: kindDialog.open()
            }
            GlassButton {
                objectName: "editRaw"
                Layout.fillWidth: true
                text: "Edit as text…"
                symbol: "file-pen-line"
                enabled: dialog.editor.part > 0
                onClicked: rawDialog.open()
            }
            GlassButton {
                id: more
                objectName: "moreActions"
                Layout.fillWidth: true
                text: "More"
                symbol: "chevron-down"
                onClicked: actions.popup(more, 0, more.height + 6)

                Menu {
                    id: actions
                    readonly property bool chosen: dialog.editor.part > 0

                    padding: 6
                    width: 240
                    transformOrigin: Popup.Top
                    enter: GrowIn {}
                    exit: ShrinkOut {}
                    background: Rectangle {
                        radius: 18
                        color: Theme.popup
                        border.color: Theme.outline
                    }
                    Action { objectName: "importSettings"; text: "Import a file…"; onTriggered: importDialog.open() }
                    Action { objectName: "pasteSettings"; text: "Paste settings"; onTriggered: dialog.editor.pastePart() }
                    Action {
                        objectName: "copySettings"
                        text: "Copy these settings"
                        enabled: actions.chosen
                        onTriggered: dialog.editor.copyPart()
                    }
                    Action {
                        objectName: "duplicateSettings"
                        text: "Duplicate these settings"
                        enabled: actions.chosen
                        onTriggered: dialog.editor.duplicatePart()
                    }
                    Action {
                        objectName: "exportSettings"
                        text: "Export these settings"
                        enabled: actions.chosen
                        onTriggered: dialog.editor.exportPart()
                    }
                    Action {
                        objectName: "renewIdentifiers"
                        text: "Make this another profile"
                        onTriggered: dialog.editor.renewIdentifiers()
                    }
                }
            }
            GlassButton {
                objectName: "dropSettings"
                Layout.fillWidth: true
                text: "Remove these settings"
                symbol: "trash"
                enabled: dialog.editor.part > 0
                onClicked: dialog.editor.dropPart()
            }
            RowLayout {
                spacing: 6
                GlassField {
                    id: oldest
                    objectName: "oldestIos"
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    placeholderText: "From iOS"
                    onTextChanged: dialog.editor.setVersions(text, newest.text)
                }
                GlassField {
                    id: newest
                    objectName: "newestIos"
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    placeholderText: "To iOS"
                    onTextChanged: dialog.editor.setVersions(oldest.text, text)
                }
            }
        }

        ColumnLayout {
            visible: search.text.trim() === ""
            spacing: 12

            PlainLabel {
                Layout.fillWidth: true
                visible: text !== ""
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                font.pixelSize: 12
                color: Theme.secondaryText
                text: dialog.editor.explanation
            }
            GlassCheckBox {
                id: onlySet
                objectName: "onlySet"
                visible: dialog.editor.kind !== ""
                text: "Only with a value"
                onToggled: {
                    dialog.editor.setOnlySet(checked);
                    // The rows are different now, so the earlier position has no meaning.
                    fields.positionViewAtBeginning();
                }
            }
            ListView {
                id: fields
                objectName: "fields"

                property int part: -1
                // The path of the field that the search led to.
                property string wanted

                NumberAnimation on opacity { id: appear; running: false; from: 0; to: 1; duration: Theme.normal }

                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                // Qt makes the rows outside the view later, and warns if the window closes before that.
                cacheBuffer: 0
                spacing: 12
                ScrollBar.vertical: ScrollBar {}
                EmptyHint {
                    visible: dialog.editor.kind !== "" && fields.count === 0
                    text: "No field has a value."
                }
                delegate: ProfileField {
                    width: ListView.view.width - 14
                    editor: dialog.editor
                    wanted: modelData.path === fields.wanted
                    onFileRequested: path => {
                        fileDialog.path = path;
                        fileDialog.open();
                    }
                }
            }
        }

        ListView {
            id: results

            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: search.text.trim() !== ""
            clip: true
            cacheBuffer: 0
            spacing: 2
            ScrollBar.vertical: ScrollBar {}
            model: dialog.editor.results
            EmptyHint {
                visible: results.count === 0
                text: "No setting matches."
            }
            delegate: ItemDelegate {
                id: result

                required property var modelData
                required property int index

                objectName: "result-" + (modelData.path || modelData.kind)
                width: ListView.view.width - 14
                contentItem: Column {
                    PlainLabel {
                        width: parent.width
                        elide: Text.ElideRight
                        font.weight: result.modelData.used ? Font.Bold : Font.Medium
                        text: result.modelData.title
                    }
                    PlainLabel {
                        width: parent.width
                        elide: Text.ElideRight
                        font.pixelSize: 11
                        color: Theme.secondaryText
                        text: [
                            result.modelData.place,
                            typeof result.modelData.part !== "number" ? "Not in the profile. A click adds it." : "",
                            result.modelData.detail
                        ].filter(text => text).join("  ·  ")
                    }
                }
                background: Rectangle {
                    radius: 14
                    color: result.hovered ? Theme.control : "transparent"
                    border.width: result.visualFocus ? 2 : 0
                    border.color: Theme.accent
                }
                // Later, because the change replaces this row while it still handles the click.
                onClicked: Qt.callLater(dialog.editor.showResult, index)
            }
        }
    }
    PlainLabel {
        objectName: "editorProblems"
        Layout.fillWidth: true
        // The height stays the same, so the dialog does not move while the user types.
        Layout.preferredHeight: 34
        maximumLineCount: 2
        elide: Text.ElideRight
        wrapMode: Text.Wrap
        color: Theme.secondaryText
        text: dialog.editor.problems
    }
}
