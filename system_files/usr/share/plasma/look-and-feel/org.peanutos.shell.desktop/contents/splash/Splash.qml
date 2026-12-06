/*
    PeanutOS Shell splash screen: shown while your desktop loads after you log in.
    Built from the structure of KDE's Breeze splash (GPL-2.0-or-later).
*/

import QtQuick
import org.kde.kirigami as Kirigami

Rectangle {
    id: root
    color: "#F4ECE0"

    property int stage

    onStageChanged: {
        if (stage == 2) {
            introAnimation.running = true;
        } else if (stage == 5) {
            introAnimation.target = dots;
            introAnimation.from = 1;
            introAnimation.to = 0;
            introAnimation.running = true;
        }
    }

    Item {
        id: content
        anchors.fill: parent
        opacity: 0

        Image {
            id: logo
            readonly property real size: Kirigami.Units.gridUnit * 9
            anchors.centerIn: parent
            anchors.verticalCenterOffset: -Kirigami.Units.gridUnit * 2
            asynchronous: true
            source: "images/peanutos-logo.png"
            sourceSize.width: size
            sourceSize.height: size
        }

        Text {
            id: title
            anchors.top: logo.bottom
            anchors.topMargin: Kirigami.Units.gridUnit
            anchors.horizontalCenter: parent.horizontalCenter
            text: "PeanutOS"
            color: "#2A1D12"
            font.family: "DM Sans"
            font.pixelSize: Kirigami.Units.gridUnit * 2
            font.weight: Font.DemiBold
            textFormat: Text.PlainText
            Accessible.name: text
            Accessible.role: Accessible.StaticText
        }

        Row {
            id: dots
            anchors.top: title.bottom
            anchors.topMargin: Kirigami.Units.gridUnit * 2
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: Kirigami.Units.gridUnit * 0.6

            Repeater {
                model: 3
                Rectangle {
                    id: dot
                    required property int index
                    width: Kirigami.Units.gridUnit * 0.6
                    height: width
                    radius: width / 2
                    color: "#A85A14"
                    opacity: 0.3

                    SequentialAnimation on opacity {
                        loops: Animation.Infinite
                        running: Kirigami.Units.longDuration > 1
                        PauseAnimation { duration: dot.index * 200 }
                        NumberAnimation { from: 0.3; to: 1; duration: 400; easing.type: Easing.InOutQuad }
                        NumberAnimation { from: 1; to: 0.3; duration: 400; easing.type: Easing.InOutQuad }
                        PauseAnimation { duration: (2 - dot.index) * 200 }
                    }
                }
            }
        }
    }

    OpacityAnimator {
        id: introAnimation
        running: false
        target: content
        from: 0
        to: 1
        duration: Kirigami.Units.veryLongDuration * 2
        easing.type: Easing.InOutQuad
    }
}
