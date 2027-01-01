// ABOUTME: A label that never reads its text as HTML. All text in the window uses it.
// ABOUTME: Text from a device can contain an image tag, and that tag crashes Qt.
import QtQuick
import QtQuick.Controls.Basic

Label {
    textFormat: Text.PlainText
    color: Theme.text
}
