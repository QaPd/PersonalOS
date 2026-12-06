/*
    PeanutOS log-out screen: the power popup, a card in the middle of the screen.
    Logout.qml creates it. If it can't load, KDE's LogoutControls.qml is used instead.

    Based on KDE Plasma 6.8's LogoutControls.qml.
    SPDX-FileCopyrightText: 2014 Aleix Pol Gonzalez <aleixpol@blue-systems.com>
    SPDX-License-Identifier: GPL-2.0-or-later
*/

import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts

import org.kde.coreaddons as KCoreAddons
import org.kde.kirigami as Kirigami
import org.kde.plasma.private.sessions

Item {
    id: controls
    anchors.fill: parent

    readonly property Item hostRoot: parent
    readonly property bool showAllOptions: sdtype === ShutdownType.ShutdownTypeDefault
    readonly property bool updatePending: typeof softwareUpdatePending !== "undefined" && softwareUpdatePending === true
    readonly property bool countingDown: !!controls.hostRoot && controls.hostRoot.countingDown === true
    readonly property int secondsLeft: controls.hostRoot ? Math.max(0, Math.ceil(controls.hostRoot.remainingTime)) : 0
    readonly property real timeout: controls.hostRoot ? Math.max(1, controls.hostRoot.timeout) : 30

    readonly property string titleText: {
        if (controls.showAllOptions) {
            return "What would you like to do?";
        }
        switch (sdtype) {
        case ShutdownType.ShutdownTypeReboot:
            return controls.updatePending ? "Install updates and restart?" : "Restart your PC?";
        case ShutdownType.ShutdownTypeNone:
            return "Log out?";
        default:
            return controls.updatePending ? "Install updates and shut down?" : "Shut down your PC?";
        }
    }

    readonly property string subtitleText: {
        if (controls.countingDown) {
            const seconds = controls.secondsLeft === 1 ? "1 second" : controls.secondsLeft + " seconds";
            switch (sdtype) {
            case ShutdownType.ShutdownTypeReboot:
                return "PeanutOS restarts in " + seconds;
            case ShutdownType.ShutdownTypeNone:
                return "Logging out in " + seconds;
            default:
                return "PeanutOS shuts down in " + seconds;
            }
        }
        const name = kuser.fullName || kuser.loginName;
        return name ? "Signed in as " + name : "";
    }

    function focusDefaultTile() {
        let tile = shutdownTile;
        if (sdtype === ShutdownType.ShutdownTypeReboot) {
            tile = rebootTile;
        } else if (sdtype === ShutdownType.ShutdownTypeNone) {
            tile = logoutTile;
        }
        if (!tile.visible) {
            tile = null;
            for (let i = 0; i < tileGrid.children.length; ++i) {
                if (tileGrid.children[i].visible) {
                    tile = tileGrid.children[i];
                    break;
                }
            }
        }
        (tile || cancelButton).forceActiveFocus(Qt.OtherFocusReason);
    }

    opacity: 0
    onHostRootChanged: {
        fadeIn.restart();
        Qt.callLater(controls.focusDefaultTile);
    }
    Component.onCompleted: {
        fadeIn.restart();
        Qt.callLater(controls.focusDefaultTile);
    }

    NumberAnimation {
        id: fadeIn
        target: controls
        property: "opacity"
        from: 0
        to: 1
        duration: Kirigami.Units.longDuration
        easing.type: Easing.InOutQuad
    }

    KCoreAddons.KUser {
        id: kuser
    }

    // For the "someone else is logged in" warning
    SessionsModel {
        id: otherSessionsModel
        includeUnusedSessions: false
        includeOwnSession: false
    }

    Kirigami.ShadowedRectangle {
        id: card

        readonly property real padding: Kirigami.Units.gridUnit * 1.5
        readonly property int tileCount: tileGrid.visibleChildren.length
        readonly property real tilesWidth: card.tileCount * Kirigami.Units.gridUnit * 6 + Math.max(0, card.tileCount - 1) * tileGrid.columnSpacing
        readonly property real contentWidth: Math.min(controls.width - Kirigami.Units.gridUnit * 2 - card.padding * 2,
                                                      Math.max(card.tilesWidth, Kirigami.Units.gridUnit * 20))

        anchors.centerIn: parent
        width: card.contentWidth + card.padding * 2
        height: content.implicitHeight + card.padding * 2

        radius: 20
        color: "#fffdf9"
        border.width: 1
        border.color: "#e5d8c6"
        shadow.size: Kirigami.Units.gridUnit * 2
        shadow.yOffset: Math.round(Kirigami.Units.gridUnit / 2)
        shadow.color: Qt.rgba(0, 0, 0, 0.35)

        // Clicks on the card don't close it; clicks outside it do.
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
        }

        ColumnLayout {
            id: content
            x: card.padding
            y: card.padding
            width: card.contentWidth
            spacing: Kirigami.Units.largeSpacing

            RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.largeSpacing

                Kirigami.Icon {
                    Layout.preferredWidth: Kirigami.Units.iconSizes.large
                    Layout.preferredHeight: Kirigami.Units.iconSizes.large
                    source: "peanutos-logo"
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0

                    QQC2.Label {
                        Layout.fillWidth: true
                        text: controls.titleText
                        textFormat: Text.PlainText
                        color: "#2a1d12"
                        font.pointSize: Kirigami.Theme.defaultFont.pointSize * 1.5
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }

                    QQC2.Label {
                        Layout.fillWidth: true
                        visible: text !== ""
                        text: controls.subtitleText
                        textFormat: Text.PlainText
                        color: "#6e5a46"
                        elide: Text.ElideRight
                    }
                }
            }

            QQC2.Label {
                Layout.fillWidth: true
                visible: otherSessionsModel.count > 0 && (sdtype !== ShutdownType.ShutdownTypeNone || controls.showAllOptions)
                text: otherSessionsModel.count === 1
                    ? "Someone else is logged in too. If the PC shuts down or restarts, they may lose their work."
                    : otherSessionsModel.count + " other people are logged in. If the PC shuts down or restarts, they may lose their work."
                textFormat: Text.PlainText
                color: "#7a3f0b"
                wrapMode: Text.WordWrap
            }

            QQC2.Label {
                Layout.fillWidth: true
                visible: typeof rebootToFirmwareSetup !== "undefined" && rebootToFirmwareSetup === true
                text: typeof isUefi !== "undefined" && isUefi === true
                    ? "When it restarts, the PC will open its UEFI settings."
                    : "When it restarts, the PC will open its firmware setup."
                textFormat: Text.PlainText
                color: "#6e5a46"
                wrapMode: Text.WordWrap
            }

            QQC2.Label {
                Layout.fillWidth: true
                visible: typeof rebootToBootLoaderMenu !== "undefined" && rebootToBootLoaderMenu === true
                text: "When it restarts, the PC will show the boot menu."
                textFormat: Text.PlainText
                color: "#6e5a46"
                wrapMode: Text.WordWrap
            }

            QQC2.Label {
                readonly property string entry: typeof rebootToBootLoaderEntry !== "undefined" && rebootToBootLoaderEntry ? String(rebootToBootLoaderEntry) : ""
                Layout.fillWidth: true
                visible: entry !== ""
                text: "When it restarts, the PC will start " + entry + "."
                textFormat: Text.PlainText
                color: "#6e5a46"
                wrapMode: Text.WordWrap
            }

            GridLayout {
                id: tileGrid
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: Kirigami.Units.smallSpacing
                rowSpacing: Kirigami.Units.largeSpacing
                columnSpacing: Kirigami.Units.largeSpacing
                columns: card.tilesWidth <= card.contentWidth ? Math.max(1, card.tileCount) : Math.max(1, Math.ceil(card.tileCount / 2))

                PeanutTile {
                    id: sleepTile
                    iconFile: "sleep"
                    text: "Sleep"
                    visible: !!spdMethods.SuspendState && controls.showAllOptions
                    onClicked: controls.hostRoot.sleepRequested()
                }

                PeanutTile {
                    id: hibernateTile
                    iconFile: "hibernate"
                    text: "Hibernate"
                    visible: !!spdMethods.HibernateState && controls.showAllOptions
                    onClicked: controls.hostRoot.hibernateRequested()
                }

                PeanutTile {
                    id: rebootTile
                    iconFile: controls.updatePending ? "update" : "restart"
                    text: controls.updatePending ? "Update and restart" : "Restart"
                    primary: sdtype === ShutdownType.ShutdownTypeReboot
                    visible: !!maysd && (sdtype === ShutdownType.ShutdownTypeReboot || controls.showAllOptions)
                    onClicked: {
                        if (controls.updatePending) {
                            controls.hostRoot.rebootUpdateRequested();
                        } else {
                            controls.hostRoot.rebootRequested();
                        }
                    }
                }

                PeanutTile {
                    id: rebootWithoutUpdatesTile
                    iconFile: "restart"
                    text: "Restart"
                    visible: !!maysd && controls.updatePending && (sdtype === ShutdownType.ShutdownTypeReboot || controls.showAllOptions)
                    onClicked: controls.hostRoot.rebootRequested()
                }

                PeanutTile {
                    id: shutdownTile
                    iconFile: controls.updatePending ? "update" : "shutdown"
                    text: controls.updatePending ? "Update and shut down" : "Shut down"
                    primary: sdtype === ShutdownType.ShutdownTypeHalt
                    visible: !!maysd && (sdtype === ShutdownType.ShutdownTypeHalt || controls.showAllOptions)
                    onClicked: {
                        if (controls.updatePending) {
                            controls.hostRoot.haltUpdateRequested();
                        } else {
                            controls.hostRoot.haltRequested();
                        }
                    }
                }

                PeanutTile {
                    id: shutdownWithoutUpdatesTile
                    iconFile: "shutdown"
                    text: "Shut down"
                    visible: !!maysd && controls.updatePending && (sdtype === ShutdownType.ShutdownTypeHalt || controls.showAllOptions)
                    onClicked: controls.hostRoot.haltRequested()
                }

                PeanutTile {
                    id: logoutTile
                    iconFile: "logout"
                    text: "Log out"
                    primary: sdtype === ShutdownType.ShutdownTypeNone
                    visible: !!canLogout && (sdtype === ShutdownType.ShutdownTypeNone || controls.showAllOptions)
                    onClicked: controls.hostRoot.logoutRequested()
                }
            }

            // Countdown bar, shrinking until the action happens
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 4
                visible: controls.countingDown
                radius: 2
                color: "#f0e4d4"

                Rectangle {
                    width: parent.width * Math.min(1, controls.secondsLeft / controls.timeout)
                    height: parent.height
                    radius: 2
                    color: "#a85a14"

                    Behavior on width {
                        NumberAnimation {
                            duration: 1000
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true

                Item {
                    Layout.fillWidth: true
                }

                PeanutPill {
                    id: cancelButton
                    text: "Cancel"
                    onClicked: controls.hostRoot.cancelRequested()
                }
            }
        }
    }
}
