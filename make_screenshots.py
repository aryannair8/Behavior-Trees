"""Render saved tick output (screenshots/full_run.txt) to PNG images for the README."""
import re
from PIL import Image, ImageDraw, ImageFont

text = open("screenshots/full_run.txt", encoding="utf-8").read()
font = ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 15)


def render(lines, path):
    lines = [l.replace("✓", "v").replace("✕", "x") for l in lines]
    w = max(font.getlength(l) for l in lines) + 30
    h = len(lines) * 18 + 20
    img = Image.new("RGB", (int(w), h), "#1e1e1e")
    d = ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        d.text((15, 10 + i * 18), l, font=font, fill="#d4d4d4")
    img.save(path)


def ticks(block, wanted):
    parts = re.split(r"(?m)^(?=--- tick )", block)
    return [p.rstrip().splitlines() for p in parts[1:] if int(re.match(r"--- tick (\d+)", p).group(1)) in wanted]


blocks = re.split(r"={72}\nSCENARIO ", text)[1:]
blocks = [b for b in blocks if not b.startswith("=")]
plans = {"a_normal": (0, [1, 3, 5]), "b_low_battery": (1, [1, 4, 5]), "c_obstacle": (2, [1, 2, 6])}
# blocks come as [header+body] pairs; locate by scenario letter
by_letter = {b[0]: b for b in re.split(r"(?m)^={72}\n(?=SCENARIO )", text)[0:0]}
for name, (_, wanted) in plans.items():
    letter = name[0]
    m = re.search(rf"SCENARIO {letter}\).*?(?=\nSCENARIO |\Z)", text, re.S)
    body = m.group(0)
    head = body.splitlines()[0]
    lines = [head, ""]
    for t in ticks(body, wanted):
        lines += t + [""]
    render(lines, f"screenshots/scenario_{name}.png")

struct = text.split("Writing ")[0].rstrip().splitlines()
render(struct, "screenshots/tree_diagram.png")
print("ok")
