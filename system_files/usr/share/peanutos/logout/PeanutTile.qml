/*
    PeanutOS log-out screen: one big power button (icon and label).

    SPDX-License-Identifier: GPL-2.0-or-later
*/

import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts

import org.kde.kirigami as Kirigami

import "timer.js" as AutoTriggerTimer

QQC2.AbstractButton {
    id: tile

    // An SVG in icons/, without ".svg"
    property string iconFile
    // The action this screen was opened for, filled with the peanut color
    property bool primary: false

    readonly property color fillColor: tile.primary ? (tile.hovered ? "#c8701f" : "#a85a14")
                                                    : (tile.hovered || tile.activeFocus ? "#f6e6d2" : "#f7f0e6")
    readonly property color inkColor: tile.primary ? "#ffffff" : "#2a1d12"

    implicitWidth: Kirigami.Units.gridUnit * 6
    implicitHeight: Kirigami.Units.gridUnit * 6
    padding: Kirigami.Units.smallSpacing * 2
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: tile.text

    function focusNeighbour(forward) {
        AutoTriggerTimer.cancelAutoTrigger();
        const item = tile.nextItemInFocusChain(forward);
        if (item) {
            item.forceActiveFocus(forward ? Qt.TabFocusReason : Qt.BacktabFocusReason);
        }
    }

    background: Rectangle {
        radius: 14
        color: tile.fillColor
        border.width: tile.activeFocus ? 2 : 0
        border.color: tile.primary ? "#2a1d12" : "#a85a14"

        Behavior on color {
            ColorAnimation {
                duration: Kirigami.Units.shortDuration
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: Kirigami.Units.smallSpacing

        Item {
            Layout.fillHeight: true
        }

        Kirigami.Icon {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: Kirigami.Units.iconSizes.medium
            Layout.preferredHeight: Kirigami.Units.iconSizes.medium
            source: Qt.resolvedUrl("icons/" + tile.iconFile + ".svg")
            isMask: true
            color: tile.inkColor
        }

        QQC2.Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: tile.text
            textFormat: Text.PlainText
            color: tile.inkColor
            font.weight: Font.DemiBold
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
        }

        Item {
            Layout.fillHeight: true
        }
    }

    Keys.onPressed: (event) => {
        AutoTriggerTimer.cancelAutoTrigger();
        event.accepted = false;
    }
    Keys.onReturnPressed: tile.clicked()
    Keys.onEnterPressed: tile.clicked()
    Keys.onLeftPressed: tile.focusNeighbour(false)
    Keys.onRightPressed: tile.focusNeighbour(true)
}
