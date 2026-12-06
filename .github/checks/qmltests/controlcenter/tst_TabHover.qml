import QtQuick
import QtTest
import "../../../../config/quickshell/components/controlcenter"

Item {
    id: scene
    width: 1100; height: 800

    QtObject {
        id: backend
        property bool open: true
        property bool closing: false
        property int level: 3
        property string slot: "top"
        property string sub: "wifi"
        property string action: ""
        property bool keyboardNavigation: false
        property int rows: 1
        onSubChanged: rows = rows === 1 ? 24 : 1
        property var notifications: []
        property real audioVolume: 0.5
        property bool audioMuted: false
        property real brightnessLevel: 1
        property bool brightnessAvailable: true
        property string activeMonitor: "test"
        property string wifiPromptSSID: ""
        property string wifiError: ""
        property string gpuActiveId: "test"
        property var gpuStatus: ({gpus: []})
        property bool gpuBusy: false
        property bool gpuFailed: false
        property string gpuMessage: ""
        function gpuSelectionDetails() { return "Test GPU" }
        function gpuActiveLabel() { return "Test GPU" }
        function gpuLabel() { return "Test GPU" }
        function detailH3() { return sub }
        function detailStatus() { return sub }
        function detailOn() { return true }
        function summaryForSlot() { return ["", "", ""] }
        function firstAction() { return "row0" }
        function actList() {
            return Array.from({length: rows}, (_, i) => ({key: "row" + i, label: "Row " + i}))
        }
        readonly property var tabs: ({top: ["wifi", "bluetooth"], left: ["send", "receive"],
            right: ["history", "dnd"], bottom: ["output", "volume", "brightness", "gpu"]})
        function subList(slot) { return tabs[slot].map(key => ({key: key, label: key})) }
    }

    ControlCenterView {
        id: view
        anchors.centerIn: parent
        width: Math.min(936, parent.width - 80)
        height: implicitHeight
        availableHeight: parent.height - 80
        controller: backend
        reducedMotion: true
    }

    TestCase {
        name: "ControlCenterHover"
        when: windowShown

        function test_stationary_pointer_data() {
            return [{tag: "wide", width: 1100, height: 800, reducedMotion: true},
                    {tag: "compact", width: 620, height: 1100, reducedMotion: true},
                    {tag: "wide-animated", width: 1100, height: 800, reducedMotion: false}]
        }

        function test_stationary_pointer(data) {
            scene.width = data.width
            scene.height = data.height
            view.reducedMotion = data.reducedMotion
            const details = findChild(view, "controlDetails")
            for (const slot of Object.keys(backend.tabs)) {
                mouseMove(scene, 1, 1)
                backend.slot = slot
                backend.sub = backend.tabs[slot][0]
                tryCompare(view, "displaySlot", slot)
                for (const key of backend.tabs[slot]) {
                    const tab = findChild(view, "controlSub-" + key)
                    verify(tab !== null, key)
                    const before = tab.mapToItem(scene, 0, 0)
                    mouseMove(tab, tab.width / 2, tab.height / 2)
                    tryCompare(backend, "sub", key)
                    tryCompare(view, "displaySub", key)
                    compare(tab.mapToItem(scene, 0, 0), before)
                    backend.rows = backend.rows === 1 ? 24 : 1
                    view.requestRefresh()
                    tryCompare(view, "refreshPending", false)
                    wait(70)
                    compare(tab.mapToItem(scene, 0, 0), before, key + " moved under the pointer")
                    verify(details.mapToItem(scene, 0, details.height).y <= scene.height - 39)
                    compare(backend.sub, key)
                }

                mouseMove(scene, 1, 1)
                const firstKey = backend.tabs[slot][0]
                const lastKey = backend.tabs[slot][backend.tabs[slot].length - 1]
                const first = findChild(view, "controlSub-" + firstKey)
                first.forceActiveFocus(Qt.TabFocusReason)
                keyClick(Qt.Key_Space)
                tryCompare(backend, "sub", firstKey)
                mouseClick(findChild(view, "controlSub-" + lastKey))
                tryCompare(backend, "sub", lastKey)
            }
        }
    }
}
