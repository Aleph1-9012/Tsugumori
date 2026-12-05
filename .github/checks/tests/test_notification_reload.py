"""Exercise a real Quickshell reload on a private bus without opening desktop windows."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import unittest


SOURCE = Path(__file__).parents[3] / "config/quickshell/widgets/Notifications.qml"


@unittest.skipUnless(all(shutil.which(cmd) for cmd in ("qs", "gdbus", "dbus-daemon")),
                     "Quickshell and D-Bus are required")
class NotificationReloadTest(unittest.TestCase):
    def test_reload_preserves_history_order_and_live_actions(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="qs-history-")))
        # Offscreen Qt has no PanelWindow backend. Load the actual service
        # and IPC handlers, omitting the per-screen popup delegates.
        service, panels, _ = SOURCE.read_text().partition("    Variants {")
        self.assertTrue(panels)
        (root / "Notifications.qml").write_text(service.replace(
            'import "../services/NotificationMarkup.js" as NotificationMarkup\n', "") + "}\n")
        shell = root / "shell.qml"
        config = """import Quickshell
import Quickshell.Io
ShellRoot {
    Notifications { id: notifications }
    IpcHandler {
        target: "probe"
        function generation(): int { return GENERATION }
        function trackedCount(): int { return notifications.tracked.values.length }
    }
}
"""
        shell.write_text(config.replace("GENERATION", "1"))
        bus = f"unix:path={root}/bus"
        env = {**os.environ, "XDG_RUNTIME_DIR": str(root), "XDG_CACHE_HOME": str(root / "cache"),
               "XDG_CONFIG_HOME": str(root / "config"), "DBUS_SESSION_BUS_ADDRESS": bus,
               "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "QS_NO_RELOAD_POPUP": "1"}
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("DISPLAY", None)

        def start(*args):
            process = subprocess.Popen(args, env=env)
            self.addCleanup(process.wait, timeout=5)
            self.addCleanup(process.terminate)

        def call(*args, check=True):
            return subprocess.run(args, env=env, text=True, capture_output=True,
                                  check=check, timeout=5).stdout.strip()

        ipc = ("qs", "ipc", "--path", str(shell), "call")
        daemon = ("gdbus", "call", "--session", "-d", "org.freedesktop.Notifications",
                  "-o", "/org/freedesktop/Notifications", "-m")

        def notify(label, replaces="0"):
            reply = call(*daemon, "org.freedesktop.Notifications.Notify", "Test", replaces, "", label,
                         "message", "['default', 'Open']", "{}", "0")
            match = re.fullmatch(r"\(uint32 (\d+),\)", reply)
            self.assertIsNotNone(match, reply)
            return match.group(1)

        def wait_until(ready):
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if ready():
                    return
                time.sleep(0.05)
            self.fail("The private notification session did not become ready")

        start("dbus-daemon", "--session", "--nofork", "--address=" + bus)
        wait_until((root / "bus").is_socket)
        start("qs", "--path", str(shell))
        wait_until(lambda: call(*ipc, "probe", "generation", check=False) == "1")

        archived_id = notify("Archived")
        call(*daemon, "org.freedesktop.Notifications.CloseNotification", archived_id)
        active_id = notify("Active")
        call(*ipc, "notifs", "setDnd", "true")
        notify("Quiet")
        history = json.loads(call(*ipc, "notifs", "getHistory"))
        self.assertEqual([n["summary"] for n in history], ["Quiet", "Active", "Archived"])

        shell.write_text(config.replace("GENERATION", "2"))
        wait_until(lambda: call(*ipc, "probe", "generation", check=False) == "2")
        self.assertEqual(json.loads(call(*ipc, "notifs", "getHistory")), history)
        self.assertEqual(call(*ipc, "notifs", "getDnd"), "true")
        self.assertEqual(call(*ipc, "probe", "trackedCount"), "1")

        self.assertEqual(notify("Updated", replaces=active_id), active_id)
        self.assertEqual(json.loads(call(*ipc, "notifs", "getHistory"))[0]["summary"], "Updated")
        call(*ipc, "notifs", "activate", active_id)
        self.assertEqual(call(*ipc, "probe", "trackedCount"), "0")
