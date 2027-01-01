// ABOUTME: The menu of the saved backups. The controller keeps the selected one.
// ABOUTME: Names in a backup are untrusted, so the entries use PlainLabel.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ComboBox {
    id: savedBackups

    required property QtObject controller

    function label(backup: var): string {
        return `${backup.device_name} (${backup.identifier})${backup.encrypted ? ", encrypted" : ""}`;
    }

    // The text comes from the controller, not from this menu, so it names the backup that an action uses.
    readonly property string selected: {
        const backup = savedBackups.controller.savedBackups[savedBackups.controller.backupIndex];
        return backup ? label(backup) : "";
    }

    objectName: "savedBackups"
    Layout.fillWidth: true
    implicitHeight: 38
    enabled: count > 0 && !savedBackups.controller.busy
    opacity: enabled ? 1 : 0.6
    model: savedBackups.controller.savedBackups
    onModelChanged: currentIndex = savedBackups.controller.backupIndex
    // Several pages have this menu. All of them must show the backup that the controller uses.
    Connections {
        target: savedBackups.controller
        function onBackupsChanged(): void { savedBackups.currentIndex = savedBackups.controller.backupIndex; }
    }
    onActivated: index => savedBackups.controller.selectBackup(index)
    contentItem: PlainLabel {
        leftPadding: 16
        rightPadding: 38
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        text: savedBackups.selected || "The backup folder has no backups."
    }
    indicator: Icon {
        x: savedBackups.width - width - 16
        y: (savedBackups.height - height) / 2
        visible: savedBackups.count > 0
        symbol: "chevron-down"
    }
    background: Rectangle {
        radius: height / 2
        color: savedBackups.hovered ? Theme.controlHovered : Theme.control
        border.width: savedBackups.visualFocus ? 2 : 1
        border.color: savedBackups.visualFocus ? Theme.accent : Theme.rim
    }
    delegate: ItemDelegate {
        id: backup

        required property var modelData
        required property int index

        width: ListView.view.width
        highlighted: savedBackups.highlightedIndex === index
        contentItem: PlainLabel {
            elide: Text.ElideRight
            color: backup.highlighted ? "white" : Theme.text
            text: savedBackups.label(backup.modelData)
        }
        background: Rectangle {
            radius: 12
            color: backup.highlighted ? Theme.accent : "transparent"
        }
    }
    popup: Popup {
        y: savedBackups.height + 6
        width: savedBackups.width
        height: Math.min(contentItem.implicitHeight + 2 * padding, 260)
        padding: 6
        transformOrigin: Popup.Top
        enter: GrowIn {}
        exit: ShrinkOut {}
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: savedBackups.popup.visible ? savedBackups.delegateModel : null
            currentIndex: savedBackups.highlightedIndex
        }
        background: MenuGlass { objectName: savedBackups.objectName + "Glass" }
    }
}
