# aula

Command-line control for the AULA F75 Max keyboard on Linux. One Python file, no hidapi or Swift toolchain. The protocol comes from [VitalyArt/Aula-F75-Max-Driver](https://github.com/VitalyArt/Aula-F75-Max-Driver) (MIT), with fixes from the hardware notes in [mohin7/aula-f75max](https://github.com/mohin7/aula-f75max).

> **Use at your own risk.** This is an unofficial tool, not affiliated with or endorsed by AULA or Epomaker. It talks to the keyboard with reverse-engineered commands and comes with no warranty (see the MIT licence of the projects it builds on). Screen glitches in image mode come from the keyboard itself, not this tool; report those to AULA.

Also works with the EPOMAKER x Aula F75 (USB ID `0c45:80b1`), reported in issue #1.

## What works over which link

| Command | USB-C cable | 2.4 GHz dongle | Bluetooth |
|---|---|---|---|
| `sync-time`, `image` | yes | no | no |
| `battery`, `rgb` | no | yes | no |

Bluetooth has no settings channel. Its only vendor service (`0xFEE0`) is the firmware update channel, and this tool never touches it.

## Install

```
sudo install -m 0755 aula.py /usr/local/bin/aula
sudo install -m 0644 udev/60-aula-f75.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

Then replug the cable and dongle. The rule lets the logged-in user run `aula` without `sudo`, and syncs the clock 2 seconds after the cable is plugged in. `image` needs Pillow (`python3-pil`).

## Commands

```
aula list                                  # the keyboard's HID endpoints
aula sync-time                             # set the screen clock to the system time
aula sync-time --at "2026-10-04 12:34:00"  # set a specific time (testing)
aula image cat.gif --fit fill              # fit | fill | stretch
aula battery
aula rgb --mode breath --color ff8800 --brightness 3
aula rgb --mode rolling --colorful
aula reset-display                         # wipe stored screen images
```

## Glitchy image screen

Image mode can show RGB-shift "glitch" distortion while the menus look fine. It seems to only happen while the keyboard is connected over **USB-C**; on the 2.4 GHz dongle or Bluetooth, the same image appears to play cleanly. The cause is inside the keyboard, so this tool can't fix it, but you can work around it:

- **Unplug the cable** once the clock has synced and your image is uploaded.
- **Use a pure black background** (`#000000`) if you stay on USB-C. Black pixels don't show the distortion; "nearly black" isn't enough.
- **Turn the dial away from image mode and back** until it plays cleanly.

`aula image` clears the stored image memory before every upload. To clear it on its own, run `aula reset-display`; the screen looks scrambled until the next upload.

## Art

`art/` has three looping 128x128 animations (synthwave, matrix rain, terminal) and `make_art.py`, which regenerates them. Run it from inside `art/`.
