#!/usr/bin/env python3
"""Command-line control for the AULA F75 Max keyboard on Linux.

Talks to the keyboard through /dev/hidraw* with plain ioctls, so it needs no
hidapi or Swift toolchain. Protocol ported from VitalyArt/Aula-F75-Max-Driver
(MIT). Clock and screen go over the USB-C cable; battery and RGB go over the
2.4 GHz dongle.
"""
import argparse
import datetime
import fcntl
import glob
import os
import select
import sys
import time

# USB-C IDs seen so far: AULA F75 Max (800a), EPOMAKER x Aula F75 (80b1, issue #1).
WIRED = ((0x0C45, 0x800A), (0x0C45, 0x80B1))
DONGLE = ((0x05AC, 0x024F),)
WIRED_COMMAND_PAGE = 0xFF13
WIRED_RAW_PAGE = 0xFF68
DONGLE_RAW_PAGE = 0xFF60

COMMAND_LEN = 64
SCREEN = 128
HEADER_LEN = 256
FRAME_BYTES = SCREEN * SCREEN * 2
CHUNK_LEN = 4096
MAX_FRAMES = 255
DELAY_MS = (30, 500)  # frame delay range the firmware handles (per mohin7/aula-f75max hardware notes)
SLOT = 1

RGB_MODES = [
    "off", "static", "single-on", "single-off", "glittering", "falling", "colourful", "breath", "spectrum", "outward",
    "scrolling", "rolling", "rotating", "explode", "launch", "ripples", "flowing", "pulsating", "tilt", "shuttle",
]
DIRECTIONS = ["right", "down", "left", "up"]


def _ioc(direction, nr, size):
    return (direction << 30) | (size << 16) | (ord("H") << 8) | nr


def HIDIOCSFEATURE(size):
    return _ioc(3, 0x06, size)


def HIDIOCGFEATURE(size):
    return _ioc(3, 0x07, size)


# ---------------------------------------------------------------- discovery

def _usage_pages(descriptor):
    """Top-level usage pages declared in a HID report descriptor."""
    pages, i = [], 0
    while i < len(descriptor):
        prefix = descriptor[i]
        if prefix == 0xFE:  # long item
            i += 3 + descriptor[i + 1]
            continue
        size = (0, 1, 2, 4)[prefix & 0x03]
        if prefix & 0xFC == 0x04:  # Usage Page (global)
            pages.append(int.from_bytes(descriptor[i + 1:i + 1 + size], "little"))
        i += 1 + size
    return pages


def endpoints():
    """Every hidraw node: (path, bus, vid, pid, name, usage pages)."""
    found = []
    for node in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        props = {}
        with open(os.path.join(node, "device/uevent")) as f:
            for line in f:
                key, _, value = line.strip().partition("=")
                props[key] = value
        bus, vid, pid = (int(x, 16) for x in props["HID_ID"].split(":"))
        with open(os.path.join(node, "device/report_descriptor"), "rb") as f:
            pages = _usage_pages(f.read())
        found.append(("/dev/" + os.path.basename(node), bus, vid, pid, props.get("HID_NAME", ""), pages))
    return found


def find(ids, page):
    for path, _bus, vid, pid, _name, pages in endpoints():
        if (vid, pid) in ids and page in pages:
            return path
    return None


def open_endpoint(ids, page, label):
    path = find(ids, page)
    if path is None:
        sys.exit(f"{label} not found. Is it plugged in?")
    try:
        return os.open(path, os.O_RDWR)
    except PermissionError:
        sys.exit(f"No permission on {path}. Install the udev rule (see README.md), then replug.")


# ---------------------------------------------------------------- transport

class AulaError(Exception):
    pass


def command_exchange(fd, packet, ack=True):
    """SET_FEATURE the 64-byte packet, then GET_FEATURE the reply.

    The keyboard needs ~35 ms before each step; reading too early returns a bare
    echo. A control command was accepted when reply byte 3 is 0x01. Data pages
    (like the time payload) only echo, so they pass ack=False.
    """
    buf = bytearray(b"\x00" + bytes(packet))  # report ID 0: the interface is unnumbered
    time.sleep(0.035)
    fcntl.ioctl(fd, HIDIOCSFEATURE(len(buf)), buf)
    time.sleep(0.035)
    reply = bytearray(COMMAND_LEN + 1)
    fcntl.ioctl(fd, HIDIOCGFEATURE(len(reply)), reply)
    reply = bytes(reply[1:])
    if ack and reply[3] != 0x01:
        raise AulaError(f"keyboard rejected command {packet[0]:02x} {packet[1]:02x} (reply {reply[:8].hex(' ')})")
    return reply


def set_feature(fd, packet):
    buf = bytearray(b"\x00" + bytes(packet))
    fcntl.ioctl(fd, HIDIOCSFEATURE(len(buf)), buf)


def read_timeout(fd, ms, size=512):
    ready, _, _ = select.select([fd], [], [], ms / 1000)
    return os.read(fd, size) if ready else b""


def packet(first, second, **fields):
    data = bytearray(COMMAND_LEN)
    data[0], data[1] = first, second
    for index, value in fields.items():
        data[int(index.lstrip("b"))] = value
    return data


def checksum(report, index):
    report[index] = 0
    report[index] = sum(report) & 0xFF
    return report


# ---------------------------------------------------------------- clock

def time_payload(now):
    data = bytearray(COMMAND_LEN)
    data[0:4] = bytes([0x00, SLOT, 0x5A, now.year - 2000])
    data[4:9] = bytes([now.month, now.day, now.hour, now.minute, now.second])
    data[10] = (now.isoweekday()) % 7  # Sunday = 0
    data[62:64] = b"\xaa\x55"
    return data


def sync_time(now=None, verbose=False):
    now = now or datetime.datetime.now()
    fd = open_endpoint(WIRED, WIRED_COMMAND_PAGE, "Keyboard over USB-C")
    try:
        steps = [
            ("begin", packet(0x04, 0x18)),
            ("prepare", packet(0x04, 0x28, b8=0x01)),
            ("time", time_payload(now)),
            ("commit", packet(0x04, 0x02)),
        ]
        for name, data in steps:
            reply = command_exchange(fd, data, ack=name != "time")
            if verbose:
                print(f"{name:8} sent {bytes(data[:12]).hex(' ')}  reply {reply[:12].hex(' ')}")
    finally:
        os.close(fd)
    print(f"Clock set to {now:%a %Y-%m-%d %H:%M:%S}")


# ---------------------------------------------------------------- screen

def encode_image(path, fit):
    from PIL import Image, ImageSequence

    source = Image.open(path)
    frames, delays = [], []
    for frame in ImageSequence.Iterator(source):
        if len(frames) == MAX_FRAMES:
            break
        canvas = Image.new("RGB", (SCREEN, SCREEN), "black")
        rgba = frame.convert("RGBA")
        w, h = rgba.size
        if fit == "stretch":
            scaled = rgba.resize((SCREEN, SCREEN), Image.LANCZOS)
            canvas.paste(scaled, (0, 0), scaled)
        else:
            scale = (min if fit == "fit" else max)(SCREEN / w, SCREEN / h)
            size = (max(1, round(w * scale)), max(1, round(h * scale)))
            scaled = rgba.resize(size, Image.LANCZOS)
            canvas.paste(scaled, ((SCREEN - size[0]) // 2, (SCREEN - size[1]) // 2), scaled)
        # The firmware caps one frame at 500 ms, so longer holds repeat the frame.
        duration = max(frame.info.get("duration") or 100, DELAY_MS[0])
        repeats = -(-duration // DELAY_MS[1])
        for _ in range(min(repeats, MAX_FRAMES - len(frames))):
            frames.append(canvas)
            delays.append(round(duration / repeats / 2))  # device unit is 2 ms

    payload_len = HEADER_LEN + len(frames) * FRAME_BYTES
    chunks = -(-payload_len // CHUNK_LEN)
    stream = bytearray(chunks * CHUNK_LEN)
    stream[0] = len(frames)
    stream[1:1 + len(delays)] = bytes(delays)
    for index, canvas in enumerate(frames):
        offset = HEADER_LEN + index * FRAME_BYTES
        rgb = canvas.tobytes()
        for i in range(SCREEN * SCREEN):
            r, g, b = rgb[i * 3:i * 3 + 3]
            pixel = (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)
            stream[offset + i * 2] = pixel & 0xFF
            stream[offset + i * 2 + 1] = pixel >> 8
    return stream, len(frames)


def upload_image(path, fit):
    stream, frame_count = encode_image(path, fit)
    chunks = len(stream) // CHUNK_LEN
    command = open_endpoint(WIRED, WIRED_COMMAND_PAGE, "Keyboard over USB-C")
    raw = open_endpoint(WIRED, WIRED_RAW_PAGE, "Keyboard screen channel")
    try:
        clear_display(command)  # stale image memory glitches playback, so start clean every time
        command_exchange(command, packet(0x04, 0x18))
        command_exchange(command, packet(0x04, 0x72, b2=SLOT, b8=chunks & 0xFF, b9=chunks >> 8))
        read_timeout(raw, 150)
        for index in range(chunks):
            os.write(raw, b"\x00" + bytes(stream[index * CHUNK_LEN:(index + 1) * CHUNK_LEN]))
            read_timeout(raw, 350)
            print(f"\rUploading {frame_count} frame(s): {index + 1}/{chunks}", end="", flush=True)
        command_exchange(command, packet(0x04, 0x02))
    finally:
        os.close(command)
        os.close(raw)
    print("\nDone.")


def clear_display(fd):
    command_exchange(fd, packet(0x04, 0x19))
    command_exchange(fd, packet(0x04, 0x15, b8=0x08))
    zero = bytearray(COMMAND_LEN)
    for _ in range(7):
        set_feature(fd, zero)
        time.sleep(0.04)
    command_exchange(fd, zero, ack=False)
    command_exchange(fd, packet(0x04, 0x02))


def reset_display():
    """Wipe the stored screen images: the display-memory step of the official app's factory reset.

    Byte-for-byte from upstream's factoryReset (captured from AULA's Windows app),
    minus the keymap, lighting and keyboard-settings steps. Fixed an image screen
    that had shown RGB-shift glitches on every image since new.
    """
    fd = open_endpoint(WIRED, WIRED_COMMAND_PAGE, "Keyboard over USB-C")
    try:
        clear_display(fd)
    finally:
        os.close(fd)
    print("Screen memory cleared. Turn the dial away from image mode and back, then upload with `aula image`.")


# ---------------------------------------------------------------- dongle

def battery():
    fd = open_endpoint(DONGLE, DONGLE_RAW_PAGE, "2.4 GHz dongle")
    try:
        for length in (64, 33, 32):
            query = checksum(bytearray([0x20, 0x01] + [0] * (length - 2)), 31)
            os.write(fd, b"\x00" + bytes(query))
            reply = read_timeout(fd, 250)
            if len(reply) >= 4 and reply[0] == 0x20 and reply[1] == 0x01 and 0 < reply[3] <= 100:
                return reply[3]
    finally:
        os.close(fd)
    return None


def rgb(mode, color, brightness, speed, direction, colorful):
    fd = open_endpoint(DONGLE, DONGLE_RAW_PAGE, "2.4 GHz dongle")
    try:
        os.write(fd, b"\x00" + bytes(checksum(bytearray([0x0F] + [0] * 31), 31)))
        time.sleep(0.05)
        report = bytearray(32)
        report[0:4] = bytes([0x05, 0x10, 0x00, mode])
        if mode != 0:
            report[4:7] = color.to_bytes(3, "big")
            report[11:15] = bytes([int(colorful), brightness, speed, direction])
        report[17:19] = b"\xaa\x55"
        os.write(fd, b"\x00" + bytes(checksum(report, 31)))
    finally:
        os.close(fd)


# ---------------------------------------------------------------- cli

def cmd_list(_args):
    for path, bus, vid, pid, name, pages in endpoints():
        if (vid, pid) in WIRED + DONGLE:
            via = {3: "usb", 5: "bluetooth"}.get(bus, f"bus {bus}")
            print(f"{path:14} {via:10} {vid:04x}:{pid:04x} {name:22} pages {' '.join(f'{p:04x}' for p in pages)}")


def main():
    parser = argparse.ArgumentParser(prog="aula", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="show the keyboard's HID endpoints").set_defaults(run=cmd_list)

    p = sub.add_parser("sync-time", help="set the screen clock to the system time (USB-C)")
    p.add_argument("--at", help="set this time instead, e.g. '2026-10-04 12:34:00' (for testing)")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(run=lambda a: sync_time(datetime.datetime.fromisoformat(a.at) if a.at else None, a.verbose))

    p = sub.add_parser("image", help="upload an image or GIF to the screen (USB-C)")
    p.add_argument("path")
    p.add_argument("--fit", choices=["fit", "fill", "stretch"], default="fill")
    p.set_defaults(run=lambda a: upload_image(a.path, a.fit))

    p = sub.add_parser("reset-display", help="wipe the stored screen images (USB-C)")
    p.set_defaults(run=lambda a: reset_display())

    p = sub.add_parser("battery", help="battery percentage (2.4 GHz dongle)")
    p.set_defaults(run=lambda a: print(f"{level}%" if (level := battery()) is not None else "No battery reply"))

    p = sub.add_parser("rgb", help="set the backlight (2.4 GHz dongle)")
    p.add_argument("--mode", choices=RGB_MODES, default="static")
    p.add_argument("--color", type=lambda s: int(s.lstrip("#"), 16), default=0xFFFFFF, help="hex, e.g. ff8800")
    p.add_argument("--brightness", type=int, default=5, choices=range(1, 6))
    p.add_argument("--speed", type=int, default=3, choices=range(1, 6))
    p.add_argument("--direction", choices=DIRECTIONS, default="right")
    p.add_argument("--colorful", action="store_true", help="rainbow instead of --color")
    p.set_defaults(run=lambda a: rgb(RGB_MODES.index(a.mode), a.color, a.brightness, a.speed,
                                     DIRECTIONS.index(a.direction), a.colorful))

    args = parser.parse_args()
    try:
        args.run(args)
    except AulaError as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
