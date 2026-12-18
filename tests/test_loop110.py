"""End-to-end tests, confined to a disposable root with no real device access."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
RULE = "etc/udev/rules.d/69-shokz-loop110.rules"
ALIAS = "etc/modprobe.d/shokz-loop110.conf"
PROFILE = "output:analog-stereo+input:mono-fallback"
DRIVER = "sys/module/snd_usb_audio/parameters/quirk_alias"
DEVICE = "sys/bus/usb/devices/42-7.9"
STUB = (Path(__file__).with_name("fake_tools.py")).read_text()


class Loop110(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=KIT, prefix=".test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for directory in [
            "usr",
            "dev",
            "tmp",
            "proc",
            "sys/bus/usb/devices",
            "workspace",
            "run",
            "etc/udev/rules.d",
            "etc/modprobe.d",
            "var/lib/alsa",
            "kit",
        ]:
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        for name in ["bin", "lib", "lib64", "sbin"]:
            (self.root / name).symlink_to("usr/" + name)
        self.put(
            "run/audio",
            json.dumps(
                {
                    "profile": "off",
                    "sink": "prior-sink",
                    "source": "prior-source",
                    "sinkmute": True,
                    "sourcemute": True,
                    "sinkvol": 21000,
                    "sourcevol": 14000,
                }
            ),
        )
        self.put("run/stub", STUB).chmod(0o755)
        self.args = [
            "bwrap",
            "--die-with-parent",
            "--unshare-all",
            "--bind",
            str(self.root),
            "/",
            "--ro-bind",
            "/usr",
            "/usr",
            "--dev",
            "/dev",
            "--clearenv",
            "--setenv",
            "HOME",
            "/workspace",
            "--setenv",
            "PATH",
            "/usr/bin:/usr/sbin",
            "--chdir",
            "/tmp",
        ]
        for item in ["setup", "loop110.py", Path(RULE).name, Path(ALIAS).name]:
            self.args += ["--ro-bind", str(KIT / item), "/kit/" + item]
        for tool in [
            "sudo",
            "pactl",
            "wpctl",
            "udevadm",
            "modprobe",
            "modinfo",
            "alsactl",
            "amixer",
        ]:
            path = Path(shutil.which(tool, path="/usr/bin:/usr/sbin"))
            self.args += ["--ro-bind", str(self.root / "run/stub"), str(path)]
        self.args += ["--", "/bin/bash", "/kit/setup"]

    def put(self, name, txt):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(txt)
        return path

    def change(self, **changes):
        path = self.root / "run/audio"
        path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))

    def plug(self):
        self.put(DRIVER, "35112b0a:35112b1e,(null)")
        self.put(DEVICE + "/idVendor", "3511")
        self.put(DEVICE + "/idProduct", "2b0a")
        for n in range(5):
            sub = self.root / DEVICE / f"42-7.9:1.{n}"
            sub.mkdir()
            (sub / "bInterfaceClass").write_text("03" if n < 2 else "01")
            (sub / "driver").symlink_to("/drivers/" + ("usbhid" if n < 2 else "snd-usb-audio"))
            if n == 0:
                for num in (42, 43):
                    (sub / f"0003:3511:2B0A.1234/input/input{num}/event{num}").mkdir(parents=True)
        self.put("sys/class/sound/card7/id", "Loop110")
        (self.root / "sys/class/sound/card7/device").symlink_to("/" + DEVICE + "/42-7.9:1.2")
        self.put("proc/asound/card7/usbid", "3511:2b1e")

    def cli(self, *args, ok=True):
        result = subprocess.run(
            self.args + list(args), capture_output=True, text=True, timeout=12, check=False
        )
        self.assertEqual(result.returncode == 0, ok, (args, result.stdout, result.stderr))
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_setup_repeat_check_rollback(self):
        self.cli("--help")
        self.cli("--version")
        self.cli("--dry-run")
        self.assertFalse((self.root / RULE).exists())
        self.cli("install")
        self.cli("install")
        self.assertNotIn("2b1e", (self.root / RULE).read_text())
        self.assertIn("35112b0a:35112b1e", (self.root / ALIAS).read_text())
        self.cli("configure", ok=False)
        self.plug()
        self.cli("configure")
        self.cli("configure")
        self.cli("check")
        audio = json.loads((self.root / "run/audio").read_text())
        self.assertEqual(
            (audio["profile"], audio["sourcemute"], audio["sinkvol"], audio["sourcevol"]),
            (PROFILE, True, 65536, 49412),
        )
        self.change(power=True)
        self.cli("check", ok=False)
        self.change(power=False)
        self.cli("rollback")
        self.assertFalse((self.root / ALIAS).exists() or (self.root / RULE).exists())
        audio = json.loads((self.root / "run/audio").read_text())
        self.assertEqual(
            (audio["profile"], audio["sink"], audio["source"]),
            ("off", "prior-sink", "prior-source"),
        )

    def test_keep_existing(self):
        self.put(ALIAS, (KIT / Path(ALIAS).name).read_text())
        self.cli()
        self.cli("rollback")
        self.assertTrue((self.root / ALIAS).exists())
        self.assertFalse((self.root / RULE).exists())

    def test_conflict(self):
        self.put(RULE, "custom")
        self.cli("install", ok=False)
        self.assertEqual((self.root / RULE).read_text(), "custom")
        self.assertFalse((self.root / ALIAS).exists())
        (self.root / RULE).unlink()
        self.change(conflict=True)
        self.cli("install", ok=False)
        self.assertFalse((self.root / RULE).exists())

    def test_wrong_device_and_driver(self):
        self.cli("install")
        self.plug()
        self.put(DEVICE + "/idProduct", "2b1e")
        self.cli("configure", ok=False)
        self.put(DEVICE + "/idProduct", "2b0a")
        self.put(DRIVER, "(null)")
        self.cli("configure", ok=False)
        self.put(DRIVER, "35112b0a:35112b1e")
        self.change(no_profile=True)
        self.cli("configure", ok=False)
        self.assertNotIn("set-card-profile", (self.root / "run/calls").read_text())

    def test_custom_rule_on_rollback(self):
        self.cli("install")
        self.put(RULE, "custom")
        self.cli("rollback", ok=False)
        self.assertEqual((self.root / RULE).read_text(), "custom")
        self.assertTrue((self.root / ALIAS).exists())

    def test_connected_and_duplicate(self):
        self.plug()
        self.cli("install", ok=False)
        self.assertFalse((self.root / RULE).exists())
        self.put("sys/bus/usb/devices/4-5/idVendor", "3511")
        self.put("sys/bus/usb/devices/4-5/idProduct", "2b0a")
        self.cli("configure", ok=False)
        self.cli("rollback")
        self.cli("invalid", ok=False)

    def test_driver_loaded(self):
        self.put(DRIVER, "(null)")
        self.assertIn("reboot", self.cli("install").stdout)
        self.cli("rollback")

    def test_existing_profile_and_rollback(self):
        self.cli("install")
        self.plug()
        self.change(profile=PROFILE)
        self.cli("configure")
        self.cli("check")
        self.change(sourcemute=False)
        self.cli("check", ok=False)
        self.cli("rollback")
        d = json.loads((self.root / "run/audio").read_text())
        self.assertEqual((d["sinkvol"], d["sourcevol"], d["sinkmute"]), (21000, 14000, True))

    def test_legacy_and_symlink(self):
        path = self.put("etc/udev/rules.d/80-shokz-loop110-disable-hid.rules", "unrelated")
        self.cli("install", ok=False)
        path.unlink()
        (self.root / RULE).symlink_to("/run/not-a-rule")
        self.cli("install", ok=False)
        self.assertFalse((self.root / ALIAS).exists())

    def test_partial_install(self):
        self.change(bad_reload=True)
        self.cli("install", ok=False)
        self.assertFalse((self.root / RULE).exists() or (self.root / ALIAS).exists())

    def test_save_failed(self):
        self.cli("install")
        self.plug()
        self.change(fail_store=True)
        self.cli("configure", ok=False)
        self.change(fail_store=False)
        self.cli("rollback")
        self.assertEqual(json.loads((self.root / "run/audio").read_text())["profile"], "off")


if __name__ == "__main__":
    unittest.main()
