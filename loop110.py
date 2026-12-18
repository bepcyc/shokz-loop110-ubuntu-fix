"""One-shot setup for the tested USB-A Loop110. No background service."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parent
SAVE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "loop110-usb-a"
RULE = Path("/etc/udev/rules.d/69-shokz-loop110.rules")
MOD = Path("/etc/modprobe.d/shokz-loop110.conf")
OLD = RULE.with_name("80-shokz-loop110-disable-hid.rules")
PARAM = Path("/sys/module/snd_usb_audio/parameters/quirk_alias")
PROFILE = "output:analog-stereo+input:mono-fallback"
ALIAS = "35112b0a:35112b1e"
MANIFEST = SAVE / "installed.json"
BACKUP = SAVE / "audio.json"
STATE = Path("/var/lib/alsa/asound.state")
HELP = """Shokz Loop110 USB-A setup for Ubuntu and Pop!_OS

Usage: ./setup [command]

  install       Install udev and driver settings with the dongle unplugged.
  configure     Select the connected Loop110 and save its mixer settings.
  check         Verify the current setup without changing it.
  rollback      Restore previous settings and remove files installed here.
  --dry-run     Check prerequisites and file conflicts without making changes.
  --version     Print the version.
  --help        Show this help.

Run as your desktop user. The default command is install."""
NO_DEVICE = "Connect one Loop110 USB-A and wait for it to appear in Sound."
REBOOT = "Unplug the dongle and reboot to load the driver settings."
CONFLICT = "Conflicting settings found. Review the file before continuing."
USER = "Run as your desktop user, without sudo."
AUDIO_ERROR = "Check PipeWire, WirePlumber and the Loop110 entry in Sound."
ERROR = "Setup failed."


class Problem(Exception):
    pass


def require(test, message):
    if not test:
        raise Problem(message)


def run(*args, limit=3):
    # sudo authenticates on the controlling terminal, without capturing passwords.
    return subprocess.run(
        args, check=True, stdout=subprocess.PIPE, text=True, timeout=limit
    ).stdout.strip()


def admin(command, *args):
    run("sudo", shutil.which(command), *args, limit=20)


def authenticate():
    run("sudo", "-v", limit=120)


def write(path, data):
    SAVE.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=SAVE, delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump(data, f)
            f.flush()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def usb_devices():
    result = []
    for path in Path("/sys/bus/usb/devices").glob("*/idVendor"):
        try:
            if (
                path.read_text().strip() == "3511"
                and (path.parent / "idProduct").read_text().strip() == "2b0a"
            ):
                result.append(path.parent.resolve())
        except FileNotFoundError:
            continue
    return result


def same(path):
    return (
        not path.is_symlink()
        and path.is_file()
        and path.read_bytes() == (KIT / path.name).read_bytes()
    )


def dependencies():
    names = [
        "udevadm",
        "modinfo",
        "modprobe",
        "sudo",
        "pactl",
        "wpctl",
        "alsactl",
        "amixer",
        "install",
        "rm",
    ]
    missing = [tool for tool in names if not shutil.which(tool)]
    require(
        not missing, "Install the missing dependencies listed in the README.\n" + " ".join(missing)
    )


def verify_files(*, checking=False):
    for path in (RULE, MOD):
        # A local rule file may also cover other devices. A read-only
        # check validates the live properties below. Installation is strict.
        if checking and path == RULE:
            require(path.is_file() and not path.is_symlink(), "Run ./setup install first.")
            continue
        require(not path.is_symlink() and (not path.exists() or same(path)), f"{CONFLICT}\n{path}")
    require(not OLD.exists() and not OLD.is_symlink(), f"{CONFLICT}\n{OLD}")
    # Do not silently override other snd-usb-audio quirks.
    config = run("modprobe", "--showconfig")
    aliases = re.findall(
        r"^options snd[_-]usb[_-]audio .*?quirk_alias=([^\s]+)", config, re.MULTILINE
    )
    require(not aliases or aliases == [ALIAS], f"{CONFLICT}\nquirk_alias")
    return bool(aliases)


def installed_files():
    entries = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    for path in (RULE, MOD):
        if str(path) in entries and (path.exists() or path.is_symlink()):
            require(
                same(path) and hashlib.sha256(path.read_bytes()).hexdigest() == entries[str(path)],
                f"{CONFLICT}\n{path}",
            )
    return entries


def active():
    return PARAM.exists() and ALIAS in PARAM.read_text().strip().split(",")


def install(dry=False):
    require(
        "quirk_alias:" in run("modinfo", "-p", "snd-usb-audio"),
        "The installed USB audio driver lacks quirk_alias.",
    )
    run("udevadm", "verify", KIT / RULE.name)
    has_alias = verify_files()
    entries = installed_files()
    needed = [path for path in (MOD, RULE) if not path.exists() and not (path == MOD and has_alias)]
    if dry:
        print("Prerequisites checked. No changes made.")
        return
    if needed:
        require(not usb_devices(), "Unplug the Loop110 and run install again.")
        authenticate()
        created = []
        try:
            for path in needed:
                require(not path.exists() and not path.is_symlink(), CONFLICT)
                admin("install", "-m", "0644", "--", KIT / path.name, path)
                created.append(path)
                require(same(path), f"{CONFLICT}\n{path}")
            admin("udevadm", "control", "--reload-rules")
            for path in created:
                entries[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
            write(MANIFEST, entries)
        except (Exception, KeyboardInterrupt):
            for path in reversed(created):
                if same(path):
                    admin("rm", "--", path)
            if created:
                admin("udevadm", "control", "--reload-rules")
            raise
    print("System files are ready.")
    if PARAM.parent.parent.exists() and not active():
        print(REBOOT)
        print("After reboot, connect the Loop110 and run ./setup configure.")
        return
    print("Connect the Loop110, then run ./setup configure.")


def model():
    devices = usb_devices()
    require(len(devices) == 1, NO_DEVICE)
    usb = devices[0]
    cards = [
        p
        for p in Path("/sys/class/sound").glob("card[0-9]*")
        if (p / "device").resolve().parent == usb
    ]
    require(len(cards) == 1, NO_DEVICE)
    card = cards[0]
    number = card.name[4:]
    require(number.isdigit(), NO_DEVICE)
    identifier = (card / "id").read_text().strip()
    require(re.fullmatch(r"[a-zA-Z0-9_]+", identifier), NO_DEVICE)
    return usb, number, identifier


def hardware(usb, number):
    require(verify_files(checking=True), "Run ./setup install first.")
    require(active(), REBOOT)
    require(
        (Path("/proc/asound") / ("card" + number) / "usbid").read_text().strip().lower()
        == "3511:2b1e",
        "The microphone quirk is inactive. See Troubleshooting in the README.",
    )
    bound = []
    for kind in usb.glob("*:*/bInterfaceClass"):
        bound.append((kind.read_text().strip(), (kind.parent / "driver").resolve().name))
    require(
        bound.count(("03", "usbhid")) == 2 and bound.count(("01", "snd-usb-audio")) == 3,
        "Check the USB drivers and any older udev rules.",
    )
    events = list(usb.glob("*:*/*:3511:*/input/input*/event*"))
    require(len(events) >= 2, "Missing button interfaces. Check for older udev rules.")
    for event in events:
        props = run("udevadm", "info", "-q", "property", event)
        require(
            "LIBINPUT_IGNORE_DEVICE=1" in props.splitlines()
            and not re.search(
                r"^(?:CURRENT_)?TAGS=.*:power-switch:|^ID_INPUT_(?:KEY|SWITCH)=1",
                props,
                re.MULTILINE,
            ),
            "Button filtering is inactive. Unplug the dongle and check udev rules.",
        )


def pulse(*args):
    return json.loads(run("pactl", "-f", "json", *args))


def get_card(number):
    cards = [
        c
        for c in pulse("list", "cards")
        if str(c["properties"].get("api.alsa.card")) == number
        and c["name"].startswith("alsa_card.usb-")
    ]
    require(len(cards) == 1, NO_DEVICE)
    return cards[0]


def endpoints(card):
    nodes = {}
    for kind in ("sink", "source"):
        matches = [
            item
            for item in pulse("list", kind + "s")
            if item["properties"].get("device.name") == card["name"]
            and not item["name"].endswith(".monitor")
        ]
        if len(matches) == 1:
            nodes[kind] = matches[0]
    return nodes


def ready(card):
    for _ in range(25):
        nodes = endpoints(card)
        if (
            len(nodes) == 2
            and nodes["sink"]["name"].endswith(".analog-stereo")
            and nodes["source"]["name"].endswith(".mono-fallback")
        ):
            return nodes
        time.sleep(0.12)
    raise Problem(AUDIO_ERROR)


def session():
    info = pulse("info")
    require("PipeWire" in info.get("server_name", ""), AUDIO_ERROR)
    run("wpctl", "status")
    return info


def levels(node):
    return [int(v["value"]) for v in node["volume"].values()]


def verify_audio(card, identifier):
    info = session()
    require(card["active_profile"] == PROFILE, "Select Analog Stereo Output + Mono Input.")
    items = ready(card)
    for k, node in items.items():
        require(
            info["default_" + k + "_name"] == node["name"],
            "Select the Loop110 for both input and output in Sound.",
        )
        require(node.get("state") != "ERROR", AUDIO_ERROR)
    out, mic = items["sink"], items["source"]
    require(
        not out["mute"] and levels(out) and all(v == 65536 for v in levels(out)),
        "Output differs from the setup preset. Check volume and mute in Sound.",
    )
    require(
        mic["mute"] and levels(mic) and all(abs(v - 49412) <= 64 for v in levels(mic)),
        "Microphone differs from the preset of 75% and muted.",
    )
    mix = run("amixer", "-c", identifier, "scontents")
    require(
        "Playback 45 [100%] [0.00dB] [on]" in mix and re.search(r"Capture 37 .*\[off\]", mix),
        "Check the hardware mixer levels for the Loop110.",
    )
    section = re.search(
        r"^state\." + re.escape(identifier) + r" \{(.*?)^\}",
        STATE.read_text(),
        re.MULTILINE | re.DOTALL,
    )
    values = dict(re.findall(r"name '([^']+)'\s+value (\w+)", section[1])) if section else {}
    require(
        all(
            values.get(k) == v
            for k, v in {
                "PCM Playback Volume": "45",
                "PCM Playback Switch": "true",
                "Mic Capture Volume": "37",
                "Mic Capture Switch": "false",
            }.items()
        ),
        "The saved ALSA mixer settings differ from the preset.",
    )
    print("Analog Stereo | output 100% | microphone 75%, muted")
    print("Test both channels in Sound.")


def configure(card, number, identifier):
    info = session()
    require(
        card.get("profiles", {}).get(PROFILE, {}).get("available", False),
        "This card lacks Analog Stereo Output + Mono Input.",
    )
    authenticate()
    if BACKUP.exists():
        require(json.loads(BACKUP.read_text())["card"] == card["name"], CONFLICT)
    else:
        snapshot = {
            "card": card["name"],
            "profile": card["active_profile"],
            "defaults": {},
            "nodes": {},
        }
        for k in ("sink", "source"):
            snapshot["defaults"][k] = info.get("default_" + k + "_name")
        for k, n in endpoints(card).items():
            snapshot["nodes"][k] = [n["name"], n["mute"], levels(n)]
        SAVE.mkdir(parents=True, mode=0o700, exist_ok=True)
        run("alsactl", "-f", SAVE / "before.state", "store", identifier)
        write(BACKUP, snapshot)
    if card["active_profile"] != PROFILE:
        run("pactl", "set-card-profile", card["name"], PROFILE)
    nodes = ready(card)
    out, mic = nodes["sink"]["name"], nodes["source"]["name"]
    run("pactl", "set-source-mute", mic, "1")
    run("pactl", "set-source-volume", mic, "49412")
    run("pactl", "set-sink-volume", out, "100%")
    run("pactl", "set-sink-mute", out, "0")
    run("pactl", "set-default-source", mic)
    run("pactl", "set-default-sink", out)
    require(model()[1:] == (number, identifier), NO_DEVICE)
    admin("alsactl", "store", identifier)
    verify_audio(get_card(number), identifier)


def restore_audio():
    _, number, identifier = model()
    card = get_card(number)
    data = json.loads(BACKUP.read_text())
    require(card["name"] == data["card"], NO_DEVICE)
    if card["active_profile"] != data["profile"]:
        run("pactl", "set-card-profile", card["name"], data["profile"])
    run("alsactl", "-f", SAVE / "before.state", "restore", identifier)
    for k, (name, mute, volumes) in data["nodes"].items():
        run("pactl", "set-" + k + "-volume", name, *map(str, volumes))
        run("pactl", "set-" + k + "-mute", name, str(int(mute)))
    for k, name in data["defaults"].items():
        if name and any(o["name"] == name for o in pulse("list", k + "s")):
            run("pactl", "set-default-" + k, name)
    admin("alsactl", "store", identifier)
    BACKUP.unlink()
    (SAVE / "before.state").unlink(missing_ok=True)


def rollback():
    entries = installed_files()
    if not entries and not BACKUP.exists():
        print("No saved changes to roll back.")
        return
    authenticate()
    if BACKUP.exists():
        restore_audio()
    for path in (RULE, MOD):
        if str(path) in entries and path.exists():
            admin("rm", "--", path)
    if entries:
        admin("udevadm", "control", "--reload-rules")
        MANIFEST.unlink()
    print("Rollback complete. Unplug the dongle and reboot.")


def main(args):
    command = args[0] if args else "install"
    require(len(args) <= 1, HELP)
    if command in ("--help", "-h"):
        print(HELP)
        return
    if command == "--version":
        print("1.0.0")
        return
    require(command in ("install", "configure", "check", "rollback", "--dry-run"), HELP)
    require(os.geteuid() != 0, USER)
    dependencies()
    if command in ("--dry-run", "install"):
        install(command == "--dry-run")
    elif command == "rollback":
        rollback()
    else:
        usb, number, identifier = model()
        hardware(usb, number)
        card = get_card(number)
        if command == "configure":
            print(
                "Output will be set to 100%. Pause playback and remove the headset.",
                file=sys.stderr,
            )
            configure(card, number, identifier)
        else:
            verify_audio(card, identifier)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        sys.exit(130)
    except (Problem, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(ERROR, file=sys.stderr)
        print(exc, file=sys.stderr)
        if BACKUP.exists() and sys.argv[1:] == ["configure"]:
            print("Retry ./setup configure or run ./setup rollback.", file=sys.stderr)
        sys.exit(1)
