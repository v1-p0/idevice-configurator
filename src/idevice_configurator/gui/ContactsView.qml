// ABOUTME: Shows the contacts of a backup: the people on the left, and the card of the selected one on the right.
// ABOUTME: Everything here comes from a backup and is untrusted, so all texts use PlainLabel.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: view

    required property QtObject viewer

    function clearSearch(): void { search.clear(); }

    // The photo of a person, which is already round, or the first letters of the name.
    component Portrait: Rectangle {
        id: portrait

        property string photo
        property string name

        implicitWidth: 34
        implicitHeight: implicitWidth
        radius: width / 2
        color: image.status === Image.Ready ? "transparent" : Theme.track
        onPhotoChanged: image.source = photo === "" ? "" : view.viewer.picture(photo)
        Component.onCompleted: image.source = photo === "" ? "" : view.viewer.picture(photo)

        Connections {
            target: view.viewer
            function onPictureReady(name: string, url: string): void {
                if (name === portrait.photo)
                    image.source = url;
            }
        }
        PlainLabel {
            anchors.centerIn: parent
            visible: image.status !== Image.Ready
            font.pixelSize: portrait.width * 0.38
            font.weight: Font.DemiBold
            color: Theme.secondaryText
            text: portrait.name.split(" ").filter(word => word !== "").slice(0, 2).map(word => Array.from(word)[0]).join("")
        }
        Image {
            id: image
            objectName: "portrait-" + portrait.name
            anchors.fill: parent
            asynchronous: true
            cache: false
            mipmap: true
        }
    }

    RowLayout {
        anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
        spacing: 16

        GlassList {
            id: people
            objectName: "people"
            upperBar: peopleBar
            Layout.preferredWidth: 240
            Layout.fillHeight: true
            spacing: 2
            model: view.viewer.model
            // Qt prepares entries outside the view in the background, and warns if a search removes them meanwhile.
            cacheBuffer: 0
            EmptyHint { parent: people; visible: people.count === 0; text: "There are no entries." }
            delegate: ItemDelegate {
                id: person

                required property string title
                required property string photo
                required property int index

                objectName: "person-" + index
                width: ListView.view.width - 10
                height: 46
                padding: 6
                leftPadding: 10
                highlighted: view.viewer.person === index
                onClicked: view.viewer.selectPerson(index)
                contentItem: RowLayout {
                    spacing: 10
                    Portrait { photo: person.photo; name: person.title }
                    PlainLabel {
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        color: person.highlighted ? "white" : Theme.text
                        text: person.title
                    }
                }
                background: Rectangle {
                    radius: 14
                    color: person.highlighted ? Theme.accent : person.hovered ? Theme.controlHovered : "transparent"
                }
            }
        }

        GlassList {
            id: card
            objectName: "card"
            upperBar: peopleBar
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10
            visible: people.count > 0
            model: view.viewer.card.fields
            header: RowLayout {
                width: ListView.view.width - 12
                height: 88
                spacing: 16
                Portrait {
                    implicitWidth: 68
                    photo: view.viewer.card.photo || ""
                    name: view.viewer.card.name || ""
                }
                ColumnLayout {
                    spacing: 2
                    PlainLabel {
                        objectName: "cardName"
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        font.pixelSize: 20
                        font.weight: Font.DemiBold
                        text: view.viewer.card.name || ""
                    }
                    PlainLabel {
                        Layout.fillWidth: true
                        visible: text !== ""
                        elide: Text.ElideRight
                        color: Theme.secondaryText
                        text: view.viewer.card.work || ""
                    }
                }
            }
            delegate: ColumnLayout {
                id: line

                required property var modelData

                width: ListView.view.width - 12
                spacing: 1
                PlainLabel { font.pixelSize: 11; color: Theme.secondaryText; text: line.modelData.label }
                PlainLabel { Layout.fillWidth: true; wrapMode: Text.Wrap; text: line.modelData.value }
            }
        }
    }

    EdgeBar {
        id: peopleBar

        RowLayout {
            anchors { left: parent.left; right: parent.right }
            spacing: 8
            PlainLabel {
                Layout.fillWidth: true
                color: Theme.secondaryText
                text: view.viewer.count === 1 ? "1 contact" : view.viewer.count + " contacts"
            }
            GlassField {
                id: search
                objectName: "contactSearch"
                Layout.preferredWidth: 200
                placeholderText: "Search"
                onTextChanged: view.viewer.search(text)
            }
        }
    }
}
