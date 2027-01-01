// ABOUTME: A field for several lines of text. It scrolls when the text is longer than the field.
// ABOUTME: It has the look of GlassField, and never reads its text as HTML.
import QtQuick
import QtQuick.Controls.Basic

ScrollView {
    id: view

    property alias text: area.text
    property alias placeholderText: area.placeholderText

    implicitHeight: 92
    background: Rectangle {
        radius: 12
        color: Theme.track
        border.width: 2
        border.color: area.activeFocus ? Theme.accent : Qt.alpha(Theme.accent, 0)

        Behavior on border.color { ColorAnimation { duration: Theme.quick } }
    }

    TextArea {
        id: area
        leftPadding: 14
        rightPadding: 14
        topPadding: 10
        bottomPadding: 10
        textFormat: TextEdit.PlainText
        wrapMode: TextEdit.Wrap
        tabStopDistance: 24
        color: Theme.text
        placeholderTextColor: Theme.secondaryText
        background: null
        // The key Tab goes to the next field, because no value contains a tab.
        KeyNavigation.priority: KeyNavigation.BeforeItem
        KeyNavigation.tab: nextItemInFocusChain()
    }
}
