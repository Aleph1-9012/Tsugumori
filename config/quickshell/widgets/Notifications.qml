// notifications.qml
// Notification daemon with Sidonia styling.
//
// Installation :
//   1. Disable any other notification daemon (dunst, mako, swaync) via its own
//      service or autostart configuration; Tsugumori never terminates them.
//   2. qs -p notifications.qml
//
// Tests :
//   notify-send "Test" "This is a notification"
//   notify-send -u critical "ATTENTION" "Critical level"
//   notify-send -u low "Info" "Low level"

import QtQuick
import QtQuick.Layouts
import QtQml.Models
import Quickshell
import Quickshell.Io
import Quickshell.Services.Notifications
import Quickshell.Wayland
import "../services/NotificationMarkup.js" as NotificationMarkup

Scope {
    id: root

    readonly property int topOffsetPercent: 6
    readonly property int leftMargin: 24
    readonly property int notifWidth: 360
    readonly property int notifSpacing: 10
    readonly property int defaultTimeout: 5000
    readonly property int criticalTimeout: 10000

    // Copy only history data between QML engines. Look up live actions on the server.
    PersistentProperties {
        id: session
        reloadableId: "tsugumori-notification-history"
        property string savedHistory: "[]"
        property bool dndEnabled: false
        onReloaded: root.historyRestored = true
    }

    readonly property var history: JSON.parse(session.savedHistory)
    property alias dndEnabled: session.dndEnabled
    property bool historyRestored: false

    NotificationServer {
        id: notifServer

        actionsSupported: true
        bodyMarkupSupported: true
        bodyImagesSupported: false
        bodyHyperlinksSupported: false
        imageSupported: true
        keepOnReload: true

        onNotification: (n) => {
            n.tracked = true;
            if (n.lastGeneration) {
                // An older config can hand over live popups without a snapshot.
                if (!root.historyRestored && root.entryIndex(n.id) < 0) root.record(n)
                return
            }
            root.record(n)
            if (root.dndEnabled) {
                n.tracked = false
            }
        }
    }

    readonly property var tracked: notifServer.trackedNotifications
    readonly property var liveNotifications: tracked.values

    // Add a notification to the front of the history, deduplicated by id.
    function record(n) {
        // Extract action names for display.
        var actionNames = []
        try {
            if (n.actions) {
                for (var ai = 0; ai < n.actions.length; ai++) {
                    var a = n.actions[ai]
                    actionNames.push({
                        id: a.identifier || "",
                        text: a.text || ""
                    })
                }
            }
        } catch(e) {}

        // Hints / category / urgency level.
        var urgencyLabel = "normal"
        if (n.urgency === 0) urgencyLabel = "low"
        else if (n.urgency === 2) urgencyLabel = "critical"

        var entry = {
            id: n.id,
            summary: n.summary || "",
            body: n.body || "",
            app: n.appName || "",
            appIcon: n.appIcon || "",
            category: (n.hints && n.hints.category) || "",
            urgency: urgencyLabel,
            timeout: n.expireTimeout >= 0 ? n.expireTimeout : -1,
            desktopEntry: n.desktopEntry || "",
            hasImage: (n.image || "") !== "",
            actions: actionNames,
            ts: Date.now()
        }
        var list = [entry]
        for (var i = 0; i < root.history.length && list.length < 50; i++) {
            if (root.history[i].id !== n.id) list.push(root.history[i])
        }
        session.savedHistory = JSON.stringify(list)
    }

    // Replacement notifications update in place. Connections follow the
    // tracked model and are destroyed with this shell generation on reload.
    Instantiator {
        model: root.tracked
        delegate: Connections {
            required property var modelData
            target: modelData

            function refreshHistory() {
                if (root.entryIndex(modelData.id) >= 0) root.record(modelData)
            }

            function onSummaryChanged() { refreshHistory() }
            function onBodyChanged() { refreshHistory() }
            function onAppNameChanged() { refreshHistory() }
            function onAppIconChanged() { refreshHistory() }
            function onUrgencyChanged() { refreshHistory() }
            function onExpireTimeoutChanged() { refreshHistory() }
            function onDesktopEntryChanged() { refreshHistory() }
            function onImageChanged() { refreshHistory() }
            function onActionsChanged() { refreshHistory() }
            function onHintsChanged() { refreshHistory() }
        }
    }

    // Timeout in ms for a popup: expireTimeout 0 means never expire.
    function popupTimeout(n) {
        if (!n) return root.defaultTimeout
        if (n.expireTimeout === 0) return -1
        if (n.expireTimeout < 0)
            return n.urgency === 2 ? root.criticalTimeout : root.defaultTimeout
        return n.expireTimeout
    }

    function entryIndex(id) {
        for (var i = 0; i < root.history.length; i++) {
            if (root.history[i].id === id) return i
        }
        return -1
    }

    function removeEntry(id) {
        var index = root.entryIndex(id)
        if (index < 0) return null
        var list = root.history.slice()
        var entry = list.splice(index, 1)[0]
        session.savedHistory = JSON.stringify(list)
        return entry
    }

    function liveNotification(id) {
        return root.liveNotifications.find(n => n.id === id)
    }

    // Remove an entry and dismiss its notification. Never invokes an action.
    function dismiss(id) {
        if (!root.removeEntry(id)) return

        const notification = root.liveNotification(id)
        if (notification) notification.dismiss()
    }

    // Run the notification's default action, then remove the entry. The
    // ActionInvoked handler already closes non-resident notifications.
    function activate(id) {
        if (!root.removeEntry(id)) return
        const ref = root.liveNotification(id)
        if (!ref) return
        if (ref.actions) {
            for (var i = 0; i < ref.actions.length; i++) {
                if (ref.actions[i].identifier === "default") {
                    ref.actions[i].invoke()
                    break
                }
            }
        }
        if (ref.tracked) {
            ref.dismiss()
        }
    }

    function clearAll() {
        const entries = root.history
        session.savedHistory = "[]"

        for (const entry of entries) {
            const notification = root.liveNotification(entry.id)
            if (notification) notification.dismiss()
        }
    }

    // ─── IPC: expose history to the Control Center ───
    IpcHandler {
        target: "notifs"

        function getHistory(): string {
            return session.savedHistory
        }

        function getCount(): int {
            return root.history.length
        }

        function dismiss(id: int): void {
            root.dismiss(id)
        }

        function activate(id: int): void {
            root.activate(id)
        }

        function clearAll(): void {
            root.clearAll()
        }

        function setDnd(state: bool): void {
            root.dndEnabled = state
        }

        function getDnd(): bool {
            return root.dndEnabled
        }

        function toggleDnd(): bool {
            root.dndEnabled = !root.dndEnabled
            return root.dndEnabled
        }
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: panel
            required property ShellScreen modelData
            screen: modelData

            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "notifications"
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
            WlrLayershell.exclusionMode: ExclusionMode.Ignore

            anchors {
                top: true
                left: true
                bottom: true
            }
            implicitWidth: root.notifWidth + root.leftMargin + 40
            color: "transparent"

            // ═══════════════════════════════════════════════════════════
            // INPUT MASK: capture clicks ONLY in the area
            // around the notification stack. When there are none,
            // The region becomes 0x0, so everything passes through.
            // ═══════════════════════════════════════════════════════════
            mask: Region {
                x: column.x
                y: column.y
                width: notifRepeater.count > 0 ? root.notifWidth : 0
                height: {
                    // Explicit dependency to force recalculation.
                    column.layoutTrigger;
                    let h = 0;
                    for (let i = 0; i < column.children.length; i++) {
                        const c = column.children[i];
                        if (c && c.isNotifItem === true && c.height > 0) {
                            h += c.height + root.notifSpacing;
                        }
                    }
                    return Math.max(0, h - root.notifSpacing);
                }
            }

            Item {
                id: column
                anchors.left: parent.left
                anchors.leftMargin: root.leftMargin
                anchors.top: parent.top
                anchors.topMargin: parent.height * root.topOffsetPercent / 100
                width: root.notifWidth
                height: parent.height - anchors.topMargin

                // Trigger to force reevaluation of the window mask.
                property int layoutTrigger: 0

                Repeater {
                    id: notifRepeater
                    model: root.tracked

                    onItemAdded: column.layoutTrigger++
                    onItemRemoved: column.layoutTrigger++

                    delegate: NotifItem {
                        required property var modelData
                        required property int index

                        notification: modelData
                        width: root.notifWidth
                        itemIndex: index

                        onHeightChanged: column.layoutTrigger++
                    }
                }
            }
        }
    }

    // ════════════════════════════════════════════════════════════════
    // Notification component.
    // ════════════════════════════════════════════════════════════════
    component NotifItem: Item {
        id: notif

        property var notification: null
        property int itemIndex: 0
        property bool timedOut: false
        readonly property bool isNotifItem: true
        readonly property int timeoutMs: root.popupTimeout(notification)
        readonly property bool persistent: timeoutMs < 0

        readonly property int urgency: notification ? notification.urgency : 1
        readonly property color accentColor: {
            if (urgency === 2) return "#9e1010";
            if (urgency === 0) return "#7a7358";
            return "#cc1515";
        }

        readonly property string urgencyLabel: {
            if (urgency === 2) return "CRITICAL";
            if (urgency === 0) return "INFO";
            return "NOTICE";
        }

        readonly property string urgencyJp: {
            if (urgency === 2) return "緊急";
            if (urgency === 0) return "情報";
            return "通知";
        }

        // Calculate Y by summing the heights of preceding siblings.
        y: {
            let acc = 0;
            const parentItem = parent;
            if (!parentItem) return 0;
            for (let i = 0; i < parentItem.children.length; i++) {
                const c = parentItem.children[i];
                if (c === notif) break;
                if (c && c.isNotifItem === true) {
                    acc += c.height + root.notifSpacing;
                }
            }
            return acc;
        }

        Behavior on y {
            NumberAnimation { duration: 280; easing.type: Easing.OutCubic }
        }

        implicitHeight: card.implicitHeight
        height: implicitHeight

        state: "entering"

        states: [
            State {
                name: "entering"
                PropertyChanges { target: card; cardOpacity: 0; xOffset: -40 }
                PropertyChanges { target: scanLine; scanProgress: 0 }
            },
            State {
                name: "visible"
                PropertyChanges { target: card; cardOpacity: 1; xOffset: 0 }
                PropertyChanges { target: scanLine; scanProgress: 1 }
            },
            State {
                name: "closing"
                PropertyChanges { target: card; cardOpacity: 0; xOffset: 30 }
            }
        ]

        transitions: [
            Transition {
                from: "entering"; to: "visible"
                ParallelAnimation {
                    NumberAnimation {
                        target: card; property: "xOffset"
                        duration: 360; easing.type: Easing.OutCubic
                    }
                    NumberAnimation {
                        target: card; property: "cardOpacity"
                        duration: 240
                    }
                    NumberAnimation {
                        target: scanLine; property: "scanProgress"
                        from: 0; to: 1
                        duration: 550; easing.type: Easing.OutQuad
                    }
                }
            },
            Transition {
                from: "visible"; to: "closing"
                SequentialAnimation {
                    NumberAnimation {
                        target: card; property: "xShake"
                        from: 0; to: 6; duration: 50
                    }
                    NumberAnimation {
                        target: card; property: "xShake"
                        from: 6; to: -4; duration: 50
                    }
                    NumberAnimation {
                        target: card; property: "xShake"
                        from: -4; to: 0; duration: 50
                    }
                    ParallelAnimation {
                        NumberAnimation {
                            target: card; property: "xOffset"
                            duration: 280; easing.type: Easing.InCubic
                        }
                        NumberAnimation {
                            target: card; property: "cardOpacity"
                            duration: 280
                        }
                    }
                    ScriptAction {
                        script: {
                            const n = notif.notification;
                            if (n && n.tracked) {
                                if (notif.timedOut) n.expire();
                                else n.dismiss();
                            }
                        }
                    }
                }
            }
        ]

        Timer {
            id: closeTimer
            running: notif.state === "visible" && !notif.persistent
            repeat: false
            interval: notif.persistent ? root.defaultTimeout : notif.timeoutMs
            onTriggered: {
                notif.timedOut = true;
                notif.state = "closing";
            }
        }

        // Transition from entering → visible on mount.
        Component.onCompleted: {
            Qt.callLater(() => { if (notif.state === "entering") notif.state = "visible"; });
        }

        Rectangle {
            id: card
            property real xOffset: 0
            property real xShake: 0
            property real cardOpacity: 0

            x: xOffset + xShake
            opacity: cardOpacity
            width: parent.width
            implicitHeight: contentCol.implicitHeight + 12

            color: "#c8c8c4"
            border.color: "#cc1515"
            border.width: 1

            // Colored left border.
            Rectangle {
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: 3
                color: notif.accentColor
            }

            // Entry scanline.
            Rectangle {
                id: scanLine
                property real scanProgress: 0

                x: scanProgress * parent.width - 40
                y: 0
                width: 80
                height: parent.height
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "transparent" }
                    GradientStop { position: 0.5; color: "#406e2a2a" }
                    GradientStop { position: 1.0; color: "transparent" }
                }
                opacity: scanProgress > 0 && scanProgress < 1 ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 100 } }
                clip: true
                z: 2
            }

            // Decorative inner grid.
            Canvas {
                anchors.fill: parent
                anchors.leftMargin: 3
                opacity: 0.18
                z: 0
                onPaint: {
                    const ctx = getContext("2d");
                    ctx.strokeStyle = "rgba(70, 63, 46, 0.25)";
                    ctx.lineWidth = 1;
                    for (let x = 0; x < width; x += 16) {
                        ctx.beginPath();
                        ctx.moveTo(x, 0); ctx.lineTo(x, height);
                        ctx.stroke();
                    }
                    for (let y = 0; y < height; y += 16) {
                        ctx.beginPath();
                        ctx.moveTo(0, y); ctx.lineTo(width, y);
                        ctx.stroke();
                    }
                }
            }

            ColumnLayout {
                id: contentCol
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.leftMargin: 14
                anchors.rightMargin: 12
                anchors.topMargin: 10
                spacing: 6
                z: 1

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Rectangle {
                        Layout.preferredWidth: urgLabel.implicitWidth + 10
                        Layout.preferredHeight: 14
                        color: notif.accentColor

                        Text {
                            id: urgLabel
                            anchors.centerIn: parent
                            text: notif.urgencyLabel
                            color: "#c8c8c4"
                            font.family: "Iosevka"
                            font.pixelSize: 8
                            font.weight: Font.Medium
                            font.letterSpacing: 2
                        }
                    }

                    Text {
                        text: notif.urgencyJp
                        color: "#7a7358"
                        font.family: "Noto Sans JP"
                        font.pixelSize: 9
                    }

                    Text {
                        Layout.fillWidth: true
                        text: notif.notification
                              ? (notif.notification.appName || "SYSTEM").toUpperCase()
                              : "SYSTEM"
                        textFormat: Text.PlainText
                        color: "#7a7358"
                        font.family: "Iosevka"
                        font.pixelSize: 8
                        font.letterSpacing: 2
                        elide: Text.ElideRight
                    }

                    Text {
                        text: {
                            const d = new Date();
                            const p = n => String(n).padStart(2, '0');
                            return `${p(d.getHours())}:${p(d.getMinutes())}`;
                        }
                        color: "#7a7358"
                        font.family: "Iosevka"
                        font.pixelSize: 8
                        font.letterSpacing: 1
                    }

                    Rectangle {
                        Layout.preferredWidth: 16
                        Layout.preferredHeight: 14
                        color: closeMouse.containsMouse ? notif.accentColor : "transparent"
                        border.color: "#cc1515"
                        border.width: 1

                        Behavior on color { ColorAnimation { duration: 120 } }

                        Text {
                            anchors.centerIn: parent
                            text: "✕"
                            color: closeMouse.containsMouse ? "#c8c8c4" : "#cc1515"
                            font.family: "Iosevka"
                            font.pixelSize: 9
                            Behavior on color { ColorAnimation { duration: 120 } }
                        }

                        MouseArea {
                            id: closeMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: notif.state = "closing"
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: "#cc1515"
                    opacity: 0.2
                }

                // Content area: image on the left and text on the right.
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12

                    // ═══ THUMBNAIL (image or icon) ═══
                    Item {
                        id: imageWrap
                        Layout.preferredWidth: 64
                        Layout.preferredHeight: 64
                        Layout.alignment: Qt.AlignTop

                        readonly property string imageSource: {
                            if (!notif.notification) return "";
                            // Prefer the embedded image, then appIcon.
                            const img = notif.notification.image || "";
                            if (img.length > 0) return img;
                            const appIcon = notif.notification.appIcon || "";
                            if (appIcon.length > 0) {
                                // If it is an absolute path.
                                if (appIcon.startsWith("/") || appIcon.startsWith("file://")) {
                                    return appIcon;
                                }
                                // Otherwise it is a theme icon name.
                                return Quickshell.iconPath(appIcon, true);
                            }
                            return "";
                        }

                        visible: imageSource.length > 0

                        // Sidonia-styled frame.
                        Rectangle {
                            anchors.fill: parent
                            color: "transparent"
                            border.color: "#cc1515"
                            border.width: 1
                        }

                        // ID badge in the upper-left corner.
                        Rectangle {
                            anchors.top: parent.top
                            anchors.left: parent.left
                            width: 14
                            height: 10
                            color: notif.accentColor
                            z: 2

                            Text {
                                anchors.centerIn: parent
                                text: String(notif.itemIndex + 1).padStart(2, '0')
                                color: "#c8c8c4"
                                font.family: "Iosevka"
                                font.pixelSize: 7
                                font.letterSpacing: 0.5
                            }
                        }

                        // Image.
                        Image {
                            anchors.fill: parent
                            anchors.margins: 2
                            source: imageWrap.imageSource
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                            cache: true
                            sourceSize.width: 128
                            sourceSize.height: 128
                            smooth: true
                            visible: status === Image.Ready
                        }

                        // Small decorative corner markers.
                        Repeater {
                            model: 4
                            delegate: Item {
                                required property int index
                                width: 4
                                height: 4
                                x: (index % 2 === 0) ? 0 : parent.width - 4
                                y: (index < 2) ? 0 : parent.height - 4
                                z: 3

                                Rectangle {
                                    anchors.top: parent.top
                                    anchors.left: (parent.parent.x === 0 || index % 2 === 0) ? parent.left : undefined
                                    anchors.right: (index % 2 === 1) ? parent.right : undefined
                                    width: 4
                                    height: 1
                                    color: notif.accentColor
                                    visible: index === 0 || index === 1
                                }
                            }
                        }
                    }

                    // ═══ TEXT ═══
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop
                        spacing: 4

                        Text {
                            Layout.fillWidth: true
                            text: notif.notification ? notif.notification.summary : ""
                            textFormat: Text.PlainText
                            color: "#2e2a1f"
                            font.family: "Inter"
                            font.pixelSize: 13
                            font.weight: Font.Medium
                            font.letterSpacing: 0.8
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            visible: text.length > 0
                        }

                        Text {
                            Layout.fillWidth: true
                            text: notif.notification ? NotificationMarkup.toStyledText(notif.notification.body) : ""
                            color: "#cc1515"
                            font.family: "Inter"
                            font.pixelSize: 11
                            font.weight: Font.Light
                            font.letterSpacing: 0.3
                            wrapMode: Text.WordWrap
                            maximumLineCount: 4
                            elide: Text.ElideRight
                            textFormat: Text.StyledText
                            visible: text.length > 0
                            lineHeight: 1.4
                        }
                    }
                }

                // Actions (the Repeater accepts the ObjectModel directly).
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 4
                    spacing: 6
                    visible: actionRepeater.count > 0

                    Repeater {
                        id: actionRepeater
                        model: notif.notification ? notif.notification.actions : null

                        delegate: Rectangle {
                            required property var modelData

                            Layout.preferredHeight: 22
                            Layout.preferredWidth: actionText.implicitWidth + 16
                            color: actMouse.containsMouse ? "#cc1515" : "transparent"
                            border.color: "#cc1515"
                            border.width: 1

                            Behavior on color { ColorAnimation { duration: 120 } }

                            Text {
                                id: actionText
                                anchors.centerIn: parent
                                text: `▸ ${(modelData && modelData.text ? modelData.text : "").toUpperCase()}`
                                textFormat: Text.PlainText
                                color: actMouse.containsMouse ? "#c8c8c4" : "#cc1515"
                                font.family: "Iosevka"
                                font.pixelSize: 9
                                font.letterSpacing: 1.5
                                Behavior on color { ColorAnimation { duration: 120 } }
                            }

                            MouseArea {
                                id: actMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    notif.state = "closing";
                                    if (modelData && modelData.invoke) modelData.invoke();
                                }
                            }
                        }
                    }
                }

                Item { Layout.preferredHeight: 4 }
            }

            // Timeout progress bar.
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: 3
                height: 1
                color: notif.accentColor
                opacity: 0.3
                visible: !notif.persistent
                z: 1

                Rectangle {
                    id: progressBar
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: parent.width
                    color: notif.accentColor

                    NumberAnimation on width {
                        from: progressBar.parent.width
                        to: 0
                        duration: closeTimer.interval
                        running: notif.state === "visible" && !notif.persistent
                    }
                }
            }

            // Hover over the card → pause the timer.
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.MiddleButton
                propagateComposedEvents: true
                z: 0

                onEntered: closeTimer.stop()
                onExited: {
                    if (notif.state === "visible" && !notif.persistent) closeTimer.restart();
                }
                onClicked: (m) => {
                    if (m.button === Qt.MiddleButton) notif.state = "closing";
                }
            }
        }
    }
}
