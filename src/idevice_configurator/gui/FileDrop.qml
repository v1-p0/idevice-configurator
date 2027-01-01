// ABOUTME: Lets the user drop files on the parent item, and shows a frame while the files are above it.
// ABOUTME: It accepts only files of this computer, not addresses from a browser.
import QtQuick

DropArea {
    id: area

    // The frame is then red. The parent still gets the files, to say why it cannot take them.
    property bool refused: false

    signal droppedFiles(files: var)

    function local(urls: var): var {
        return [...urls].filter(url => url.toString().startsWith("file://"));
    }

    anchors.fill: parent
    onEntered: drag => drag.accepted = local(drag.urls).length > 0
    onDropped: drop => {
        drop.accept(Qt.CopyAction);
        area.droppedFiles(local(drop.urls));
    }

    Rectangle {
        anchors.fill: parent
        visible: area.containsDrag
        radius: 18
        color: "transparent"
        border.width: 2
        border.color: area.refused ? Theme.negative : Theme.accent
    }
}
