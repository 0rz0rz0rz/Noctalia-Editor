#!/usr/bin/env python3
"""Take the pictures of the app for the README: tools/screenshots.py [folder]   (default: docs/screenshots)

Runs offscreen in a temporary home, with texts written here and Noctalia's default colors: nothing personal gets into them.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "noctalia-editor-app"), str(ROOT / "noctalia-editor-app" / "host")]
DARK = """primary=#f5e6a3 on_primary=#2c2a14 secondary=#a9aefe on_secondary=#11112d tertiary=#9bdfc4 on_tertiary=#11112d error=#fd4663
on_error=#11112d surface=#16162c on_surface=#f3edf7 on_surface_variant=#9a9cc0 surface_container=#20213d surface_container_high=#2a2b4d
surface_container_highest=#3a3c63 secondary_container=#444567 on_secondary_container=#b8bbf5 outline_variant=#3f4168"""
LIGHT = """primary=#5d65f5 on_primary=#eff0ff secondary=#8e93d8 on_secondary=#eff0ff tertiary=#0e0e43 on_tertiary=#eff0ff error=#fd4663
on_error=#0e0e43 surface=#e6e8fa on_surface=#0e0e43 surface_container=#eff0ff on_surface_variant=#4b55c8 outline=#8288fc
outline_variant=#c3c7f0 hover=#0e0e43 on_hover=#eff0ff"""
TRIP = """# Weekend in the mountains

A hut above the lake, **two nights**. The bus leaves at 8:10 from the
north side of the station.

## To pack

- [x] Boots and a warm jacket
- [x] Map, see the [route](#route)
- [ ] Torch
- [ ] Something sweet

## Route

| Day | From | To | Hours |
| --- | --- | --- | --- |
| 1 | Station | Hut | 4 |
| 2 | Hut | Summit and back | 6 |
| 3 | Hut | Station | 3 |

> [!TIP]
> The spring behind the hut is dry in August.

```sh
# the photos afterwards
rsync -av camera/ ~/Pictures/mountains/
```
"""
KDL = """// Example of a compositor's configuration
input {
    keyboard {
        xkb { layout "us"; }
        repeat-delay 300
    }
    touchpad { tap; natural-scroll; }
}

layout {
    gaps 12
    border { width 2; active-color "#a9aefe"; }
}

binds {
    Mod+Return { spawn "kitty"; }
    Mod+E { spawn "noctalia-editor"; }
    Mod+Q { close-window; }
}
"""
FSTAB = """# <device>                                 <folder>  <type>  <options>          <dump> <check>
UUID=0a1b2c3d-1111-2222-3333-444455556666  /         btrfs   rw,noatime,subvol=/@   0 0
UUID=0A1B-2C3D                             /boot     vfat    umask=0077             0 2
"""
UNIT = """[Unit]
Description=Copy the photos every evening
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/rsync -a %h/Pictures/ /mnt/backup/Pictures/
Nice=10

[Install]
WantedBy=default.target
"""


def take(home, target):
    import driver
    import main
    from PySide6.QtWidgets import QApplication
    palette = Path(home, "config", "noctalia-editor", "noctalia-palette.conf")
    palette.parent.mkdir(parents=True)
    palette.write_text("\n".join(DARK.split()))
    app = main.create_app()
    folder = Path(home, "notes")
    folder.mkdir()
    for name, text in (("trip.md", TRIP), ("config.kdl", KDL), ("photos.service", UNIT), ("fstab", FSTAB)):
        (folder / name).write_text(text)
    window = main.create_window(app)
    window.resize(1100, 720)
    window.start([[str(folder / name), 0, 1] for name in ("fstab", "photos.service", "config.kdl", "trip.md")])
    window.show()
    driver.quiet(window)
    tabs = {tab.name: tab for tab in window.ordered_tabs()}

    def shot(name):
        window.toast.hide()
        driver.pause(0.15)
        if not window.grab().save(str(target / f"{name}.png")):
            raise SystemExit(f"cannot write {target / name}.png")

    def preview():
        driver.wait(lambda: getattr(window.tab, "previewed", (0, 0, ""))[2] == window.theme.roles["surface"])
        driver.pause(0.2)
    window._set_mode(tabs["trip.md"], "both")
    preview()
    shot("preview")
    window.select(tabs["config.kdl"])
    tabs["config.kdl"].editor.go_to(17)
    shot("editor")
    window.act("replace")
    window.find_bar.regex.setChecked(True)
    window.find_bar.field.setText('spawn "(.+?)"')
    window.find_bar.other.setText(r'spawn "\1" "--new"')
    driver.wait(lambda: window.found and window.found["ready"])
    QApplication.focusWidget() and QApplication.focusWidget().clearFocus()
    shot("replace")
    window._close_find()
    window.select(tabs["trip.md"])
    palette.write_text("\n".join(LIGHT.split()))
    driver.wait(lambda: window.theme.roles["surface"] == "#e6e8fa")
    preview()
    shot("light")
    driver.close(window)


if __name__ == "__main__":
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs" / "screenshots").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    import driver
    with tempfile.TemporaryDirectory(prefix="noctalia-editor-shots-") as temporary:
        driver.isolate(temporary)
        os.environ["LC_ALL"] = "en_US.UTF-8"
        take(temporary, folder)
        sys.stdout.flush()
    os._exit(0)
