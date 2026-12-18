#!/usr/bin/python3 -I
import json
import os
import sys
from pathlib import Path as P

tool = P(sys.argv[0]).name
a = sys.argv[1:]
db = P("/run/audio")
d = json.loads(db.read_text())
with open("/run/calls", "a") as f:
    print(tool, *a, file=f)
if tool == "sudo":
    if a[0] == "-v":
        sys.exit(0)
    os.execvp(a[0], a)
if tool == "udevadm":
    if a[0] == "info":
        print("LIBINPUT_IGNORE_DEVICE=1")
        if d.get("power"):
            print("TAGS=:power-switch:")
    elif a[0] == "control" and d.get("bad_reload"):
        sys.exit(1)
elif tool == "modprobe":
    cfg = P("/etc/modprobe.d/shokz-loop110.conf")
    if cfg.exists():
        print(cfg.read_text().replace("snd-usb-audio", "snd_usb_audio"))
    if d.get("conflict"):
        print("options snd_usb_audio quirk_alias=35112b0a:12345678")
elif tool == "modinfo":
    print("quirk_alias:Quirk aliases")
elif tool == "wpctl":
    print("WirePlumber")
elif tool == "amixer":
    print("Mono: Playback 45 [100%] [0.00dB] [on]")
    print("Mono: Capture 37 [82%] [-8.00dB] [off]")
elif tool == "alsactl":
    file = P("/var/lib/alsa/asound.state")
    if "-f" in a:
        file = P(a[a.index("-f") + 1])
    if "store" in a:
        if d.get("fail_store") and "-f" not in a:
            sys.exit(1)
        if a[-1] not in ("Loop110", "7"):
            sys.exit(2)
        file.write_text(
            "state.DAC {\n}\nstate.Loop110 {\n"
            + "".join(
                f" control.{i} {{\n name '{k}'\n value {v}\n }}\n"
                for i, (k, v) in enumerate(
                    [
                        ("PCM Playback Volume", 45),
                        ("Mic Capture Volume", 37),
                        ("PCM Playback Switch", "true"),
                        ("Mic Capture Switch", "false"),
                    ]
                )
            )
            + "}\n"
        )
    else:
        assert "restore" in a and file.exists()
elif tool == "pactl":
    if a[:2] == ["-f", "json"]:
        a = a[2:]
    if a[0] == "info":
        print(
            json.dumps(
                {
                    "server_name": "PulseAudio (on PipeWire 1.6)",
                    "default_sink_name": d["sink"],
                    "default_source_name": d["source"],
                }
            )
        )
    elif a[0] == "list":
        card = "alsa_card.usb-Shokz_Loop110_DYNAMIC"
        props = {
            "api.alsa.card": "7",
            "alsa.card": "7",
            "alsa.id": "Loop110",
            "device.name": card,
            "device.vendor.id": "0x3511",
            "device.product.id": "0x2b0a",
        }
        if a[1] == "cards":
            profiles = {
                "output:analog-stereo+input:mono-fallback": {"available": True},
                "off": {"available": True},
            }
            if d.get("no_profile"):
                profiles.pop("output:analog-stereo+input:mono-fallback")
            print(
                json.dumps(
                    [
                        {
                            "index": 655,
                            "name": card,
                            "properties": props,
                            "profiles": profiles,
                            "active_profile": d["profile"],
                        }
                    ]
                )
            )
        elif a[1] in ("sinks", "sources"):
            k = a[1][:-1]
            name = (
                "alsa_output.usb-Shokz_Loop110_DYNAMIC.analog-stereo"
                if k == "sink"
                else "alsa_input.usb-Shokz_Loop110_DYNAMIC.mono-fallback"
            )
            nodes = [{"name": "prior-" + k, "properties": {}, "index": 888}]
            if d["profile"] != "off":
                nodes.append(
                    {
                        "name": name,
                        "properties": props,
                        "index": 99,
                        "mute": d[k + "mute"],
                        "volume": {"mono": {"value": d[k + "vol"]}},
                    }
                )
            print(json.dumps(nodes))
        else:
            print("[]")
    elif a[0] == "set-card-profile":
        d["profile"] = a[2]
    elif a[0].startswith("set-default-"):
        d[a[0].split("-")[-1]] = a[1]
    elif a[0].endswith("-mute"):
        d[a[0].split("-")[1] + "mute"] = a[2] in ("1", "true", "yes")
    elif a[0].endswith("-volume"):
        d[a[0].split("-")[1] + "vol"] = 65536 if a[2] == "100%" else int(a[2])
    else:
        sys.exit(3)
    db.write_text(json.dumps(d))
else:
    sys.exit(5)
