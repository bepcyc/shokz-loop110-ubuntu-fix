# Shokz Loop110 Ubuntu Fix

Set up a **Shokz Loop110 USB-A adapter** for calls on Ubuntu or Pop!_OS. This tool keeps the USB control interfaces attached, filters spurious power-key events, and saves a duplex audio profile with consistent mixer levels.

Use it if Sound hangs when you start a speaker test, the microphone fails to open, or playback gets quiet partway through the first word after reconnecting.

> [!IMPORTANT]
> This setup targets USB ID **`3511:2b0a`**. Check the ID before installing. The similar `3511:2b1e` adapter and direct Bluetooth connections are outside its scope.

[Quick start](#quick-start) | [Verify a call](#verify-a-call) | [What changes](#what-changes) | [Troubleshooting](#troubleshooting) | [Rollback](#rollback)

## Quick start

Use a regular terminal in your desktop session. Run the commands as your normal user. The tool asks for `sudo` only for system changes.

### 1. Identify the adapter

If the dongle is connected, run this before unplugging it.

```bash
lsusb -d 3511:2b0a
```

Look for a line containing `ID 3511:2b0a`. If there is no match, check `lsusb -d 3511:` and stop here. Only one matching adapter should be connected during configuration.

**Requirements:** Ubuntu 24.04 or Pop!_OS 24.04 with PipeWire, pipewire-pulse, WirePlumber, Python 3.10+, and a version of udev that supports `udevadm verify`. The kernel must support the [OpenComm2 microphone quirk](https://github.com/torvalds/linux/commit/6a83d6f3bb3c329a73e3483651fb77b78bac1878).

<details>
<summary>Install missing command-line tools</summary>

On a desktop already running PipeWire, install any missing packages from this list.

```bash
sudo apt update
sudo apt install git python3 usbutils udev kmod alsa-utils pulseaudio-utils wireplumber pipewire-pulse
```

If you just installed audio services, sign out and back in. Check that `pactl info` mentions PipeWire and `wpctl status` responds. The installer does not migrate a PulseAudio desktop.

</details>

### 2. Install with the dongle unplugged

```bash
git clone https://github.com/bepcyc/shokz-loop110-ubuntu-fix.git
cd shokz-loop110-ubuntu-fix
./setup --dry-run
./setup install
```

The dry run checks the driver option, rule syntax and existing configuration. Review the [udev rule](69-shokz-loop110.rules) and [driver option](shokz-loop110.conf) before granting administrator access.

If the installer requests a reboot, leave the dongle unplugged and reboot. Return to this directory afterward. The loaded USB audio driver can also serve other devices, so the installer leaves it running.

### 3. Connect and configure

Turn on the headset, plug in the dongle and wait for **Shokz Loop110** to appear in Sound. Prefer a direct USB port. An extra hub can add several seconds to device discovery.

> [!WARNING]
> Pause playback, close calling apps and take off the headset first. Configuration selects the Loop110 as the default output at **100%** and the default microphone at **75%, muted**.

```bash
./setup configure
```

A successful run ends with the following output.

```text
Analog Stereo | output 100% | microphone 75%, muted
Test both channels in Sound.
```

The tool exits after setup. It adds no background process, recurring USB reset or fixed port assignment. You can change the volume normally afterward.

## Verify a call

1. Reduce the volume to a comfortable level. In **Settings > Sound**, test both channels and listen for a drop in volume through the end of each phrase.
2. Select the Loop110 for input and unmute the microphone when ready. Speak and check that the input meter moves. Check the selected devices in your calling app too.
3. Close Sound, wait 20 seconds, then test again. Leaving Sound open can keep the microphone active.
4. Leave the dongle plugged in. Turn the headset off and on, then repeat the test.

Run `./setup check` to compare the live configuration against the original preset. It reads the USB driver bindings, input-device properties, default routes and mixer state. It does not record audio or play a tone. An intentional volume or mute change will also produce a mismatch. A successful check alone cannot confirm the radio link.

## What changes

| Component | Effect |
| --- | --- |
| [udev](69-shokz-loop110.rules) | Keeps both HID interfaces attached. Clears the keyboard and switch classifications before `70-power-switch.rules`, so a headset report cannot act as the computer's power key through that rule. The desktop ignores button events from this adapter. |
| [USB audio driver](shokz-loop110.conf) | Uses `quirk_alias=35112b0a:35112b1e` to apply the kernel's existing workaround for a microphone that rejects PITCH control. The physical USB ID stays the same. |
| [Audio profile](loop110.py) | Selects Analog Stereo Output + Mono Input. Discovers the card and its routes at runtime, even if the device number changes. |
| ALSA mixer | Stores the selected card's levels with `alsactl store`. This avoids restoring a quiet hardware level at plug-in while the desktop shows full volume. |

Installation writes two files under `/etc/udev/rules.d/` and `/etc/modprobe.d/`. Configuration saves a local rollback snapshot in `${XDG_STATE_HOME:-$HOME/.local/state}/loop110-usb-a/`. Keep that directory private. Repeating configuration preserves the first snapshot.

The [Linux driver guide](https://docs.kernel.org/sound/alsa-configuration.html#module-snd-usb-audio) explains quirk aliases. The [libinput documentation](https://wayland.freedesktop.org/libinput/doc/latest/ignoring-devices.html) describes input filtering.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| The card takes a long time to appear | Try a direct port. Wait for the card to appear before running `configure`. Avoid disconnecting a shared hub, especially one with mounted drives. |
| The installer reports a conflict | Review the named file. Older rules may disable the USB HID interfaces entirely. Back up the existing configuration before deciding which rule to keep. |
| The microphone quirk is inactive | Check `cat /sys/module/snd_usb_audio/parameters/quirk_alias`. Look for `35112b0a:35112b1e`. Reboot with the adapter unplugged if the module was already loaded. |
| Sound is quiet at full desktop volume | While audio plays, use the headset's volume buttons to reach a comfortable level. Check the level again during a call. |
| The microphone meter stays flat | Unmute the microphone in Sound and on the headset. Check the selected input and the app's microphone permission. |
| The card is present but the headset is silent | Check the wireless connection. If needed, leave the call and disconnect only the dongle for a few seconds. A USB reset can restore the card while the headset is still silent. |

To capture a failure before unplugging the dongle, run these read-only commands.

```bash
timeout 3 pactl info
timeout 3 wpctl status
journalctl -k --since '5 minutes ago' -g '3511|cannot set freq|usb_set_interface failed|failed to enable PITCH'
journalctl --user --since '5 minutes ago' -u pipewire -u pipewire-pulse -u wireplumber
```

Redact serial numbers, account names, machine names and unrelated devices before sharing excerpts.

## Rollback

Close calling apps. If you ran `configure`, reconnect the same dongle and any previous default devices. Restoring the previous settings can unmute the microphone.

```bash
./setup rollback
```

The tool restores the saved profile and mixer settings, reselects available previous defaults and removes system files it installed if their contents still match. It stops on conflicting edits. Unplug the dongle and reboot to clear the driver option.

## Compatibility and tests

The hardware configuration was tested on Pop!_OS 24.04 with kernel 7.2.6, PipeWire 1.6.8 and WirePlumber 0.5.12. Other distribution and firmware combinations may behave differently. USB timeouts can also come from the adapter, hub or controller.

To run the [isolated tests](tests/test_loop110.py) on Linux, install the runtime tools plus the following development dependencies. The tests use Bubblewrap, a disposable filesystem and simulated audio devices. They require unprivileged user namespaces. No headset or administrator privileges are needed for the test run.

```bash
sudo apt install make bubblewrap shellcheck
make check
```

For bug reports, include the USB ID, kernel and audio service versions, connection type, and the shortest sequence that reproduces the problem. Please include a regression test with a code change. See [security reporting](SECURITY.md) for sensitive issues.

[MIT license](LICENSE). Independent community project. No affiliation with Shokz.
