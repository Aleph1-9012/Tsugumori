pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io

// One controller per connected screen. A pending drag or slow DDC reply stays
// with its original output, even when another screen becomes active.
Scope {
    id: output

    required property string monitor
    required property string helperPath
    required property bool active

    readonly property bool internal: /^(eDP|LVDS|DSI)-/.test(monitor)
    property int percent: -1
    property bool gpu: false
    property int pending: -1

    onActiveChanged: {
        if (active) {
            if (gpu && percent < 0)
                percent = 100
            else if (!gpu && !hardware.running)
                percent = -1

            Qt.callLater(refresh)
        } else {
            keyRefresh.stop()
            writeTimer.stop()
            pending = -1
        }
    }

    function refresh() {
        if (active && !gpu && !hardware.running && pending < 0)
            request(-1)
    }

    function adjust(value) {
        if (!active || percent < 0)
            return

        const next = Math.max(1, Math.min(100, Math.round(value)))

        if (next === percent)
            return

        percent = next

        if (gpu) {
            applyGamma()
            return
        }

        pending = next

        // Coalesce slow DDC writes, but keep laptop controls responsive.
        if (!internal)
            writeTimer.restart()
        else if (!writeTimer.running)
            writeTimer.start()
    }

    function request(level) {
        const args = ["python3", helperPath, monitor]

        if (level >= 0)
            args.push(String(level))

        hardware.requested = level
        hardware.command = args
        hardware.running = true
    }

    Timer {
        id: writeTimer
        interval: output.internal ? 60 : 180
        onTriggered: {
            if (hardware.running || output.pending < 0)
                return

            output.request(output.pending)
            output.pending = -1
        }
    }

    Process {
        id: hardware
        property int requested: -1
        stdout: StdioCollector { id: result }
        stderr: StdioCollector {}

        onExited: exitCode => {
            const text = result.text.trim()

            if (exitCode !== 0 || !/^(100|[1-9]?[0-9])$/.test(text)) {
                writeTimer.stop()
                const wanted = output.pending >= 0 ? output.pending : requested
                output.pending = -1

                if (output.internal || exitCode === 2) {
                    output.percent = -1
                    return
                }

                // A failed read starts at neutral. A rejected write retains
                // the user's requested level without sending another DDC write.
                output.gpu = true
                output.percent = wanted >= 0 ? wanted : 100
                if (output.percent < 100)
                    output.applyGamma()

                return
            }

            if (output.pending >= 0) {
                if (!writeTimer.running)
                    writeTimer.start()
                return
            }

            output.percent = Number(text)
        }
    }

    function applyGamma() {
        if (percent === 100) {
            releaseGamma.restart()
            if (gamma.ready)
                gamma.write("100\n")
            return
        }

        releaseGamma.stop()
        if (gamma.ready)
            gamma.write(percent + "\n")
        else if (!gamma.running)
            gamma.running = true
    }

    Timer {
        id: releaseGamma
        interval: 300
        onTriggered: {
            gamma.stopping = true
            gamma.ready = false
            gamma.running = false
        }
    }

    // Keep the Wayland connection only while the output is dimmed. Removing
    // a screen destroys its process, releasing that screen's gamma table.
    Process {
        id: gamma
        property bool ready: false
        property bool stopping: false
        command: ["python3", output.helperPath, "--gamma", output.monitor]
        stdinEnabled: true
        onStarted: {
            ready = true
            stopping = false
            gamma.write(output.percent + "\n")
        }
        onExited: {
            ready = false

            if (output.percent === 100)
                return

            if (stopping && output.percent > 0)
                Qt.callLater(output.applyGamma)
            else
                output.percent = -1
        }
        stderr: StdioCollector {}
    }

    Process {
        running: output.active && output.internal
        command: ["udevadm", "monitor", "--kernel", "--subsystem-match=backlight"]
        stdout: SplitParser {
            onRead: line => {
                if (line.startsWith("KERNEL["))
                    keyRefresh.restart()
            }
        }
    }

    Timer {
        id: keyRefresh
        interval: 120
        onTriggered: output.refresh()
    }
}
