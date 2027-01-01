// ABOUTME: A pane of glass with content.
// ABOUTME: The glass needs the backdrop of the window, because it bends that picture.
import QtQuick
import QtQuick.Controls.Basic

Pane {
    id: panel

    required property Item backdrop

    padding: 20
    background: Glass { backdrop: panel.backdrop }
}
