// ABOUTME: The space for one page that can be higher than the window, for example with the technical information.
// ABOUTME: It scrolls only if the page needs that. The page takes its width and height from here.
import QtQuick
import QtQuick.Controls.Basic

Flickable {
    readonly property Item page: contentItem.children[0] ?? null
    // The scroll bar must not cover the page.
    readonly property real pageWidth: width - (clip ? 12 : 0)

    contentHeight: Math.max(height, page ? page.implicitHeight : 0)
    clip: contentHeight > height
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}
}
