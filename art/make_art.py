import math, random
from PIL import Image, ImageDraw, ImageFont

S = 128
MONO = "/home/c0dejedi/.local/share/fonts/JetBrainsMonoNL-Regular.ttf"
MONO_B = "/home/c0dejedi/.local/share/fonts/JetBrainsMonoNerdFontMono-Regular.ttf"


def save(name, frames, ms):
    frames[0].save(name, save_all=True, append_images=frames[1:], duration=ms, loop=0)


def synthwave():
    frames = []
    horizon = 70
    for t in range(16):
        im = Image.new("RGB", (S, S))
        d = ImageDraw.Draw(im)
        for y in range(horizon):  # sky gradient
            k = y / horizon
            d.line([0, y, S, y], fill=(int(20 + 90 * k), int(5 + 10 * k), int(60 + 40 * (1 - k))))
        for i in range(25):  # stars
            random.seed(i)
            x, y = random.randrange(S), random.randrange(horizon - 25)
            if (t + i) % 5:
                d.point((x, y), fill=(255, 255, 255))
        cx, cy, r = 64, horizon - 4, 26  # striped sun
        for y in range(cy - r, cy + 1):
            k = (y - (cy - r)) / r
            half = int(math.sqrt(max(r * r - (y - cy) ** 2, 0)))
            gap = y > cy - 14 and (y - cy) % 5 in (0, 1)
            if not gap:
                d.line([cx - half, y, cx + half, y], fill=(255, int(220 - 160 * k), int(60 + 80 * k)))
        d.rectangle([0, horizon, S, S], fill=(10, 0, 25))
        for i in range(-9, 10):  # converging grid
            d.line([64 + i * 4, horizon, 64 + i * 40, S], fill=(255, 40, 200))
        for j in range(8):  # scrolling horizontals
            z = (j + t / 16) / 8
            y = horizon + int((S - horizon) * z * z)
            d.line([0, y, S, y], fill=(255, 40, 200))
        d.line([0, horizon, S, horizon], fill=(0, 255, 255))
        frames.append(im)
    return frames


def matrix_rain():
    random.seed(7)
    font = ImageFont.truetype(MONO, 10)
    cols = 16
    heads = [random.randrange(-20, 16) for _ in range(cols)]
    speeds = [random.choice((1, 1, 2)) for _ in range(cols)]
    chars = "AULAF75MAX01アイウエオカキクケコ<>/*+=#"
    grid = [[random.choice("AULAF75MAX01<>/*+=#") for _ in range(16)] for _ in range(cols)]
    frames = []
    for t in range(24):
        im = Image.new("RGB", (S, S))
        d = ImageDraw.Draw(im)
        for c in range(cols):
            head = (heads[c] + t * speeds[c]) % 28 - 6
            for row in range(16):
                age = head - row
                if 0 <= age < 9:
                    g = 255 if age == 0 else int(200 * (1 - age / 9))
                    color = (200, 255, 200) if age == 0 else (0, g, 40)
                    d.text((c * 8, row * 8 - 1), grid[c][(row + t) % 16], font=font, fill=color)
        frames.append(im)
    return frames


def terminal():
    font = ImageFont.truetype(MONO, 11)
    big = ImageFont.truetype(MONO_B, 22)
    lines = ["$ aula sync-time", "clock ok", "$ aula image", "upload ok", "$ _"]
    frames = []
    script = []  # (line index, chars shown)
    for i, line in enumerate(lines):
        typed = line.startswith("$")
        steps = range(2, len(line) + 1, 2) if typed else [len(line)]
        for n in steps:
            script.append((i, n))
        script += [(i, len(line))] * 2
    script += [(len(lines) - 1, 3)] * 6
    for k, (i, n) in enumerate(script):
        im = Image.new("RGB", (S, S), (0, 0, 0))
        d = ImageDraw.Draw(im)
        d.text((8, 4), "F75", font=big, fill=(224, 162, 52))
        d.text((60, 13), "MAX", font=font, fill=(120, 130, 150))
        d.line([8, 32, 120, 32], fill=(40, 50, 70))
        for j in range(i + 1):
            text = lines[j] if j < i else lines[j][:n]
            ok = not lines[j].startswith("$")
            color = (80, 230, 140) if ok else (220, 225, 235)
            if j == len(lines) - 1:
                text = "$ " + ("_" if k % 2 else " ")
            d.text((8, 38 + j * 17), text, font=font, fill=color)
        frames.append(im)
    return frames


save("synthwave.gif", synthwave(), 120)
save("matrix.gif", matrix_rain(), 120)
save("terminal.gif", terminal(), 150)
