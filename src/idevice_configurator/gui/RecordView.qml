// ABOUTME: Shows the records of a backup: the chats on the left, and the messages or other entries on the right.
// ABOUTME: Everything here comes from a backup and is untrusted, so all texts use PlainLabel.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: view

    required property QtObject viewer
    required property bool available
    signal copyRequested(index: int)

    function clearSearch(): void { search.clear(); }

    // All have the same size, so the list does not jump when a picture is ready.
    component ChatPicture: AbstractButton {
        id: tile

        required property string modelData

        objectName: "picture-" + modelData.split("/").pop()
        width: 160
        height: 160
        text: modelData.split("/").pop()
        Accessible.name: text
        onClicked: view.viewer.enlarge(modelData)
        Component.onCompleted: thumbnail.source = view.viewer.picture(modelData)

        Connections {
            target: view.viewer
            function onPictureReady(name: string, url: string): void {
                if (name === tile.modelData)
                    thumbnail.source = url;
            }
        }
        contentItem: Item {
            Rectangle {
                anchors.fill: parent
                radius: 8
                color: Theme.track
                Icon {
                    anchors.centerIn: parent
                    visible: thumbnail.status !== Image.Ready
                    symbol: "image"
                    size: 28
                    color: Theme.secondaryText
                }
            }
            Image {
                id: thumbnail
                anchors.fill: parent
                asynchronous: true
                cache: false
                clip: true
                fillMode: Image.PreserveAspectCrop
            }
            Rectangle {
                anchors.fill: parent
                radius: 8
                color: tile.hovered ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                border.width: tile.visualFocus ? 2 : 0
                border.color: Theme.text
            }
        }
    }

    RowLayout {
        anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
        spacing: 12

        GlassList {
            upperBar: recordBar
            Layout.preferredWidth: 180
            Layout.fillHeight: true
            visible: count > 0
            spacing: 2
            model: view.viewer.groups
            delegate: GlassButton {
                required property string modelData
                required property int index

                objectName: "group-" + index
                width: ListView.view.width - 10
                flat: true
                alignment: Text.AlignLeft
                text: modelData
                highlighted: view.viewer.group === index
                onClicked: view.viewer.selectGroup(index)
            }
        }

        GlassList {
            upperBar: recordBar
            id: entries
            objectName: "entries"

            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 6
            model: view.viewer.model
            // Qt prepares entries outside the view in the background, and warns if a search removes them meanwhile.
            cacheBuffer: 0
            EmptyHint { parent: entries; visible: entries.count === 0; text: "There are no entries." }
            delegate: Item {
                id: entry

                required property int index
                required property string title
                required property string text
                required property string detail
                required property bool mine
                required property bool hasFiles
                required property var pictures
                readonly property bool chat: view.viewer.groups.length > 0

                width: ListView.view.width - 12
                height: bubble.height

                Rectangle {
                    id: bubble

                    x: entry.mine ? entry.width - width : 0
                    width: entry.chat ? Math.min(entry.width * 0.8, 520) : entry.width
                    height: content.implicitHeight + 18
                    radius: 16
                    color: entry.mine ? Theme.accent : Theme.control

                    ColumnLayout {
                        id: content

                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 9; leftMargin: 14 }
                        spacing: 2

                        RowLayout {
                            spacing: 8
                            PlainLabel {
                                Layout.fillWidth: true
                                visible: !entry.mine
                                elide: Text.ElideRight
                                font.weight: Font.DemiBold
                                text: entry.title
                            }
                            GlassButton {
                                objectName: "copyFiles-" + entry.index
                                implicitHeight: 26
                                visible: entry.hasFiles
                                enabled: view.available
                                text: "Copy files"
                                onClicked: view.copyRequested(entry.index)
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            visible: entry.pictures.length > 0
                            spacing: 6
                            Repeater {
                                model: entry.pictures
                                ChatPicture {}
                            }
                        }
                        PlainLabel {
                            Layout.fillWidth: true
                            visible: text !== ""
                            wrapMode: Text.Wrap
                            color: entry.mine ? "white" : Theme.text
                            text: entry.text
                        }
                        PlainLabel {
                            Layout.fillWidth: true
                            visible: text !== ""
                            wrapMode: Text.Wrap
                            font.pixelSize: 11
                            color: entry.mine ? "white" : Theme.secondaryText
                            text: entry.detail
                        }
                    }
                }
            }
        }
    }

    EdgeBar {
        id: recordBar
        objectName: "recordBar"

        RowLayout {
            anchors { left: parent.left; right: parent.right }
            spacing: 8
            PlainLabel {
                Layout.fillWidth: true
                color: Theme.secondaryText
                text: view.viewer.count === 1 ? "1 entry" : view.viewer.count + " entries"
            }
            GlassField {
                id: search
                objectName: "recordSearch"
                Layout.preferredWidth: 200
                placeholderText: "Search"
                onTextChanged: view.viewer.search(text)
            }
        }
    }
}
