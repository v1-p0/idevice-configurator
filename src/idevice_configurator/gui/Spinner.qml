// ABOUTME: The sign of work in progress: a ring of eight marks that turns in steps, as on iOS.
// ABOUTME: It turns only while it is visible.
import QtQuick

Item {
    id: spinner

    property bool running: false
    property int step: 0

    implicitWidth: 20
    implicitHeight: 20
    visible: running

    Timer {
        interval: 100
        repeat: true
        running: spinner.running && spinner.visible
        onTriggered: spinner.step = (spinner.step + 1) % 8
    }
    Repeater {
        model: 8
        Rectangle {
            required property int index

            x: (spinner.width - width) / 2
            width: spinner.width * 0.13
            height: spinner.height * 0.3
            radius: width / 2
            color: Theme.text
            // The mark at the current step is the darkest, and the ones behind it fade.
            opacity: 1 - ((spinner.step - index + 8) % 8) * 0.115
            transform: Rotation { origin.x: spinner.width * 0.065; origin.y: spinner.height / 2; angle: index * 45 }
        }
    }
}
