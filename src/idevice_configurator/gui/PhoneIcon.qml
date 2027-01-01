// ABOUTME: A small drawing of an iPhone.
// ABOUTME: Its height sets its size. It can show a picture of the screen, which already has round corners.
import QtQuick

Rectangle {
    id: phone

    property color screen: Theme.accent
    property string picture

    implicitWidth: height * 0.5
    radius: width * 0.26
    color: Theme.dark ? "#3a3a44" : "#2c2c31"

    Rectangle {
        anchors.fill: parent
        anchors.margins: Math.max(1, parent.width * 0.07)
        radius: parent.radius - anchors.margins
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.lighter(phone.screen, 1.5) }
            GradientStop { position: 1; color: phone.screen }
        }

        Image {
            objectName: phone.picture === "" ? "" : "lockScreen"
            anchors.fill: parent
            source: phone.picture
            mipmap: true
        }

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.width * 0.12
            width: parent.width * 0.34
            height: Math.max(1, parent.width * 0.1)
            radius: height / 2
            color: "#101014"
        }
    }
}
