// ABOUTME: The glass of a dialog. It blurs the whole window behind it, not only the colored shapes.
// ABOUTME: Its tint is stronger than that of a panel, so text behind it does not disturb.
import QtQuick
import QtQuick.Controls.Basic

Glass {
    backdrop: ApplicationWindow.window ? ApplicationWindow.window.scene : null
    radius: 28
    tint: Theme.dialog
    plain: Theme.popup
    blur: 26
    coarseness: 4
}
