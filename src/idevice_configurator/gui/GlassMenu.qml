// ABOUTME: A small menu with short, fixed choices, such as file formats.
// ABOUTME: For text from a device use BackupMenu's pattern with PlainLabel entries.
import QtQuick
import QtQuick.Controls.Basic

ComboBox {
    id: menu

    implicitHeight: 36
    implicitWidth: 130
    contentItem: PlainLabel {
        leftPadding: 16
        rightPadding: 30
        verticalAlignment: Text.AlignVCenter
        text: menu.displayText
    }
    indicator: Icon {
        x: menu.width - width - 14
        y: (menu.height - height) / 2
        symbol: "chevron-down"
    }
    background: Rectangle {
        radius: height / 2
        color: menu.hovered ? Theme.controlHovered : Theme.control
        border.width: menu.visualFocus ? 2 : 1
        border.color: menu.visualFocus ? Theme.accent : Theme.rim
    }
    delegate: ItemDelegate {
        id: choice

        required property string modelData
        required property int index

        width: ListView.view.width
        highlighted: menu.highlightedIndex === index
        contentItem: PlainLabel {
            text: choice.modelData
            color: choice.highlighted ? "white" : Theme.text
        }
        background: Rectangle {
            radius: 12
            color: choice.highlighted ? Theme.accent : "transparent"
        }
    }
    popup: Popup {
        y: menu.height + 6
        width: menu.width
        height: Math.min(contentItem.implicitHeight + 2 * padding, 300)
        padding: 6
        transformOrigin: Popup.Top
        enter: GrowIn {}
        exit: ShrinkOut {}
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: menu.popup.visible ? menu.delegateModel : null
            currentIndex: menu.highlightedIndex
        }
        background: MenuGlass { objectName: menu.objectName + "Glass" }
    }
}
