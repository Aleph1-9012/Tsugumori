"""Exercise monitor routing and native brightness units without real displays."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[3] / "config/quickshell/scripts"))
import brightness_ctl  # noqa: E402


class BrightnessTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.drm = root / "drm"
        self.panel = root / "backlight/nvidia_wmi_ec_backlight"
        self.panel.mkdir(parents=True)
        (self.panel / "type").write_text("firmware\n")
        (self.panel / "max_brightness").write_text("200\n")
        self.level = self.panel / "brightness"
        self.level.write_text("120\n")
        self.connect("card2-eDP-2")
        self.enterContext(mock.patch.multiple(brightness_ctl, DRM=self.drm,
                                               BACKLIGHT=self.panel.parent, STATE=root / "state"))
        self.enterContext(mock.patch("shutil.which", side_effect=lambda name: f"/usr/bin/{name}"))
        self.run = self.enterContext(mock.patch.object(brightness_ctl, "run"))

    def connect(self, name: str) -> Path:
        connector = self.drm / name
        connector.mkdir(parents=True)
        (connector / "status").write_text("connected\n")
        return connector

    def test_panel_prefers_the_backlight_on_the_connected_gpu(self) -> None:
        connector = self.drm / "card2-eDP-2"
        (connector / "device").mkdir()
        for name in ("amdgpu_bl1", "nvidia_0"):
            gpu = self.drm.parent / name
            gpu.mkdir()
            device = self.panel.parent / name
            device.mkdir()
            (device / "device").symlink_to(gpu)
        (connector / "device/device").symlink_to(self.drm.parent / "nvidia_0")

        self.assertEqual(brightness_ctl.panel_device(connector, 1), self.panel.parent / "nvidia_0")

    def test_laptop_reads_and_sets_the_firmware_backlight(self) -> None:
        self.assertEqual(brightness_ctl.brightness("eDP-2"), 60)
        self.run.assert_not_called()

        def write(*args: str) -> str:
            self.level.write_text(args[-1])
            return ""

        self.run.side_effect = write
        self.assertEqual(brightness_ctl.brightness("eDP-2", 65), 65)
        self.run.assert_called_once_with(
            "brightnessctl", "--class=backlight", "--device=nvidia_wmi_ec_backlight",
            "--quiet", "set", "130",
        )

    def test_keys_move_even_when_one_level_exceeds_five_percent(self) -> None:
        (self.panel / "max_brightness").write_text("8\n")
        self.level.write_text("2\n")
        self.run.side_effect = lambda *args: self.level.write_text(args[-1])
        brightness_ctl.step_panel(True)
        self.assertEqual(self.level.read_text(), "3")
        brightness_ctl.step_panel(False)
        self.assertEqual(self.level.read_text(), "2")

    def test_slider_and_hardware_keys_keep_panel_and_firmware_in_sync(self) -> None:
        helper = Path("/fake/panel")
        self.enterContext(mock.patch.object(brightness_ctl, "nvidia_helper", return_value=helper))
        panel_percent = "60"
        writes = []
        firmware = ("brightnessctl", "--class=backlight", "--device=nvidia_wmi_ec_backlight",
                    "--quiet", "set")

        def run(*args: str) -> str:
            nonlocal panel_percent
            if args == (str(helper),):
                return panel_percent
            writes.append(args)
            if args[0] == str(helper):
                panel_percent = args[1]
            else:
                self.level.write_text(args[-1])
            return ""

        self.run.side_effect = run
        self.assertEqual(brightness_ctl.brightness("eDP-2"), 60)
        self.assertEqual(brightness_ctl.brightness("eDP-2", 40), 40)
        brightness_ctl.step_panel(True)
        brightness_ctl.step_panel(False)
        self.assertEqual(writes, [
            (str(helper), "40"), (*firmware, "80"),
            (str(helper), "45"), (*firmware, "90"),
            (str(helper), "40"), (*firmware, "80"),
        ])

    def test_ignored_firmware_write_restores_the_previous_gpu_level(self) -> None:
        with mock.patch.object(brightness_ctl, "nvidia_helper", return_value=Path("/fake/panel")):
            self.run.side_effect = ["60", "40", "", "60"]
            with self.assertRaises(OSError):
                brightness_ctl.brightness("eDP-2", 40)
        self.assertEqual(self.run.call_args.args, ("/fake/panel", "60"))

    def test_external_monitor_uses_its_own_bus_and_maximum(self) -> None:
        bus = self.drm.parent / "i2c-7"
        bus.mkdir()
        (self.connect("card2-DP-5") / "ddc").symlink_to(bus)
        current = 60

        def ddc(*args: str) -> str:
            nonlocal current
            self.assertEqual(args[:3], ("ddcutil", "--bus", "7"))
            if args[3:] == ("--terse", "getvcp", "10"):
                return f"VCP 10 C {current} 200\n"
            self.assertEqual(args[3:], ("setvcp", "10", "130"))
            current = 130
            return ""

        self.run.side_effect = ddc
        self.assertEqual(brightness_ctl.brightness("DP-5"), 30)
        self.assertEqual(brightness_ctl.brightness("DP-5", 65), 65)
        self.assertEqual(current, 130)
        self.assertEqual(self.level.read_text(), "120\n")

    def test_missing_disconnected_and_ambiguous_outputs_never_write(self) -> None:
        (self.connect("card2-DP-5") / "status").write_text("disconnected\n")
        self.connect("card1-eDP-2")
        for name in ("HDMI-A-1", "DP-5", "eDP-2"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                brightness_ctl.brightness(name, 65)
        self.run.assert_not_called()

    def test_identical_monitors_use_distinct_buses_and_skip_unchanged_values(self) -> None:
        for connector, bus in (("card0-HDMI-A-1", "i2c-12"), ("card1-DP-3", "i2c-4")):
            display = self.connect(connector)
            (display / "edid").write_bytes(bytes(range(128)))
            (self.drm.parent / bus).mkdir()
            (display / "ddc").symlink_to(self.drm.parent / bus)

        self.run.return_value = "VCP 10 C 19 50"
        self.assertEqual(brightness_ctl.brightness("HDMI-A-1", 38), 38)
        self.assertEqual(brightness_ctl.brightness("DP-3", 70), 70)
        self.assertEqual(self.run.call_args_list, [
            mock.call("ddcutil", "--bus", "12", "--terse", "getvcp", "10"),
            mock.call("ddcutil", "--bus", "4", "--terse", "getvcp", "10"),
            mock.call("ddcutil", "--bus", "4", "setvcp", "10", "35"),
        ])

    def test_dock_reassigning_the_bus_during_a_read_cancels_the_write(self) -> None:
        display = self.connect("card4-DP-2")
        link = display / "ddc"
        link.symlink_to(self.drm.parent / "i2c-4")

        def reassign(*args: str) -> str:
            link.unlink()
            link.symlink_to(self.drm.parent / "i2c-9")
            return "VCP 10 C 64 100"

        self.run.side_effect = reassign
        with self.assertRaises(brightness_ctl.DisplayChanged):
            brightness_ctl.brightness("DP-2", 30)
        self.run.assert_called_once_with("ddcutil", "--bus", "4", "--terse", "getvcp", "10")

    def test_failed_write_does_not_dim_a_replacement_monitor(self) -> None:
        display = self.connect("card1-DP-2")
        (display / "ddc").symlink_to(self.drm.parent / "i2c-4")
        (display / "edid").write_bytes(b"a" * 128)

        def replace_display(*args: str) -> str:
            if "getvcp" in args:
                return "VCP 10 C 64 100"
            (display / "edid").write_bytes(b"b" * 128)
            raise OSError("Monitor disconnected")

        self.run.side_effect = replace_display
        with self.assertRaises(brightness_ctl.DisplayChanged):
            brightness_ctl.brightness("DP-2", 30)

    def test_gpu_preference_follows_monitor_across_ports_and_can_be_cleared(self) -> None:
        first = self.connect("card2-DP-4")
        second = self.connect("card1-HDMI-A-1")
        (self.drm / "card2-eDP-2/edid").write_bytes(bytes(128))
        (first / "edid").write_bytes(b"a" * 128)
        (second / "edid").write_bytes(b"b" * 128)
        brightness_ctl.use_gpu("DP-4", True)
        (first / "edid").write_bytes(b"b" * 128)
        (second / "edid").write_bytes(b"a" * 128)
        with self.assertRaisesRegex(ValueError, "GPU brightness"):
            brightness_ctl.brightness("HDMI-A-1", 50)
        self.run.assert_not_called()
        self.run.return_value = "VCP 10 C 45 50"
        self.assertEqual(brightness_ctl.brightness("DP-4"), 90)
        brightness_ctl.use_gpu("HDMI-A-1", False)
        self.assertEqual(brightness_ctl.brightness("HDMI-A-1"), 90)

    def test_no_bus_link_requires_a_unique_edid(self) -> None:
        edid = bytes(range(128))
        (self.drm / "card2-eDP-2/edid").write_bytes(bytes(128))
        (self.connect("card2-DP-5") / "edid").write_bytes(edid + bytes(128))
        self.run.return_value = "VCP 10 C 70 100"
        self.assertEqual(brightness_ctl.brightness("DP-5"), 70)
        self.run.assert_called_once_with(
            "ddcutil", "--edid", edid.hex(), "--terse", "getvcp", "10",
        )

        (self.connect("card2-HDMI-A-1") / "edid").write_bytes(edid)
        with self.assertRaises(ValueError):
            brightness_ctl.brightness("DP-5", 65)
        self.run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
