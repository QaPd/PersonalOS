/*
    PeanutOS log-out screen: dims the desktop and shows the PeanutOS power popup.

    Based on KDE Plasma 6.8's Logout.qml. The popup is PeanutControls.qml. If it can't load,
    KDE's own LogoutControls.qml is used instead, so shutting down always works.

    SPDX-FileCopyrightText: 2014 Aleix Pol Gonzalez <aleixpol@blue-systems.com>
    SPDX-License-Identifier: GPL-2.0-or-later
*/

import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Window

import org.kde.kirigami as Kirigami

import "timer.js" as AutoTriggerTimer
import "PeanutShared.js" as Shared

Item {
    id: root
    Kirigami.Theme.inherit: false
    Kirigami.Theme.colorSet: Kirigami.Theme.Complementary

    signal logoutRequested()
    signal haltRequested()
    signal haltUpdateRequested()
    signal suspendRequested(int spdMethod)
    signal rebootRequested()
    signal rebootRequested2(int opt)
    signal rebootUpdateRequested()
    signal cancelRequested()
    signal lockScreenRequested()
    signal cancelSoftwareUpdateRequested()

    function sleepRequested() {
        root.suspendRequested(2);
    }

    function hibernateRequested() {
        root.suspendRequested(4);
    }

    property real timeout: 30
    property real remainingTime: root.timeout
    readonly property bool countingDown: countDownTimer.running && !root.shutdownBlocked

    readonly property bool updatePending: typeof softwareUpdatePending !== "undefined" && softwareUpdatePending === true

    property var currentAction: {
        switch (sdtype) {
        case ShutdownType.ShutdownTypeReboot:
            return () => root.updatePending ? root.rebootUpdateRequested() : root.rebootRequested();
        case ShutdownType.ShutdownTypeHalt:
            return () => root.updatePending ? root.haltUpdateRequested() : root.haltRequested();
        default:
            return () => root.logoutRequested();
        }
    }

    readonly property bool showAllOptions: sdtype === ShutdownType.ShutdownTypeDefault

    // Newer Plasma versions report programs that are blocking shutdown. Don't count down while they do.
    readonly property bool shutdownBlocked: typeof shutdownInhibitors !== "undefined" && !!shutdownInhibitors
        && maysd && shutdownInhibitors.length > 0
        && (sdtype === ShutdownType.ShutdownTypeHalt || sdtype === ShutdownType.ShutdownTypeReboot)

    onShutdownBlockedChanged: {
        if (root.shutdownBlocked) {
            AutoTriggerTimer.cancelAutoTrigger();
        }
    }

    function createControls(fileName) {
        const component = Qt.createComponent(Qt.resolvedUrl(fileName));
        if (component.status !== Component.Ready) {
            console.warn("PeanutOS: could not load", fileName, component.errorString());
            return null;
        }
        const controls = component.createObject(root);
        if (!controls) {
            console.warn("PeanutOS: could not create", fileName);
        }
        return controls;
    }

    function ensureControlsExist() {
        if (!Shared.controls) {
            Shared.controls = root.createControls("PeanutControls.qml") || root.createControls("LogoutControls.qml");
        }
    }

    Component.onCompleted: {
        if (root.shutdownBlocked) {
            countDownTimer.running = false;
        }
        root.ensureControlsExist();
    }

    // Move the popup to the screen the mouse is on.
    HoverHandler {
        onHoveredChanged: {
            if (hovered) {
                if (root.Window.window) {
                    root.Window.window.requestActivate();
                }
                if (Shared.controls && Shared.controls.parent !== root) {
                    Shared.controls.parent = root;
                }
            }
        }
    }

    QQC2.Action {
        onTriggered: root.cancelRequested()
        shortcut: "Escape"
    }

    onRemainingTimeChanged: {
        if (root.remainingTime <= 0) {
            (root.currentAction)();
        }
    }

    Timer {
        id: countDownTimer
        running: !root.showAllOptions
        repeat: true
        interval: 1000
        onTriggered: root.remainingTime--
        Component.onCompleted: {
            AutoTriggerTimer.addCancelAutoTriggerCallback(function() {
                countDownTimer.running = false;
            });
        }
    }

    // Warm dark tint over the (blurred) desktop.
    Rectangle {
        id: backgroundRect
        anchors.fill: parent
        color: "#1b120b"
        opacity: 0.6
    }

    // Clicking outside the popup closes it.
    MouseArea {
        anchors.fill: parent
        onClicked: root.cancelRequested()
    }
}
