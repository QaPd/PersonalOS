/*
    PeanutOS log-out screen: a small rounded text button (Cancel).

    SPDX-License-Identifier: GPL-2.0-or-later
*/

import QtQuick
import QtQuick.Controls as QQC2

import org.kde.kirigami as Kirigami

import "timer.js" as AutoTriggerTimer

QQC2.AbstractButton {
    id: pill

    implicitWidth: Math.max(Kirigami.Units.gridUnit * 5, pillLabel.implicitWidth + pill.leftPadding + pill.rightPadding)
    implicitHeight: pillLabel.implicitHeight + pill.topPadding + pill.bottomPadding
    leftPadding: Kirigami.Units.gridUnit
    rightPadding: Kirigami.Units.gridUnit
    topPadding: Kirigami.Units.smallSpacing * 2
    bottomPadding: Kirigami.Units.smallSpacing * 2
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: pill.text

    function focusNeighbour(forward) {
        AutoTriggerTimer.cancelAutoTrigger();
        const item = pill.nextItemInFocusChain(forward);
        if (item) {
            item.forceActiveFocus(forward ? Qt.TabFocusReason : Qt.BacktabFocusReason);
        }
    }

    background: Rectangle {
        radius: height / 2
        color: pill.hovered || pill.activeFocus ? "#f6e6d2" : "transparent"
        border.width: pill.activeFocus ? 2 : 1
        border.color: pill.activeFocus ? "#a85a14" : "#e5d8c6"
    }

    contentItem: QQC2.Label {
        id: pillLabel
        text: pill.text
        textFormat: Text.PlainText
        color: "#2a1d12"
        font.weight: Font.DemiBold
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }

    Keys.onPressed: (event) => {
        AutoTriggerTimer.cancelAutoTrigger();
        event.accepted = false;
    }
    Keys.onReturnPressed: pill.clicked()
    Keys.onEnterPressed: pill.clicked()
    Keys.onLeftPressed: pill.focusNeighbour(false)
    Keys.onRightPressed: pill.focusNeighbour(true)
}
