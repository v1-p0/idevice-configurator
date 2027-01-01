// ABOUTME: Shows one picture as large as the window allows. A click, Escape or Close ends it.
// ABOUTME: The small picture is there at once, and the large one replaces it when it is ready.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: popup

    required property QtObject preview
    required property QtObject nerd

    objectName: "preview"
    anchors.centerIn: parent
    width: parent ? parent.width - 64 : 0
    height: parent ? parent.height - 64 : 0
    padding: 16
    modal: true
    focus: true
    visible: preview.shown
    onAboutToHide: preview.stop()
    onClosed: preview.close()

    enter: GrowIn {}
    exit: ShrinkOut {}
    Overlay.modal: Rectangle {
        color: Qt.rgba(0, 0, 0, 0.5)
        Behavior on opacity { NumberAnimation { duration: Theme.quick } }
    }
    background: DialogGlass {}
    contentItem: ColumnLayout {
        spacing: 12

        RowLayout {
            spacing: 12
            PlainLabel {
                objectName: "previewName"
                Layout.fillWidth: true
                Layout.leftMargin: 6
                elide: Text.ElideMiddle
                font.weight: Font.DemiBold
                text: popup.preview.name
            }
            Spinner { visible: popup.preview.loading; Layout.preferredWidth: 20; Layout.preferredHeight: 20 }
            GlassButton { objectName: "closePreview"; text: "Close"; onClicked: popup.close() }
        }
        Image {
            id: picture
            objectName: "previewPicture"
            Layout.fillWidth: true
            Layout.fillHeight: true
            asynchronous: true
            cache: false
            // Without this, the picture is gone for a moment while the large one loads.
            retainWhileLoading: true
            fillMode: Image.PreserveAspectFit
            source: popup.preview.picture
            Icon {
                anchors.centerIn: parent
                visible: picture.status !== Image.Ready
                symbol: "image"
                size: 48
                color: Theme.secondaryText
            }
            TapHandler { onTapped: popup.close() }
        }
        PlainLabel {
            objectName: "previewNote"
            Layout.fillWidth: true
            visible: text !== ""
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            color: Theme.secondaryText
            text: popup.preview.note
        }
        NerdLine {
            objectName: "previewFacts"
            Layout.fillWidth: true
            Layout.leftMargin: 6
            nerd: popup.nerd
            text: popup.preview.facts
        }
    }
}
