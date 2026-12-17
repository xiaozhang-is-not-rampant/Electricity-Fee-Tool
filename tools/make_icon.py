# -*- coding: utf-8 -*-
"""生成应用图标 assets/icon.ico（蓝底渐变 + 白色闪电）。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
TOP = (46, 134, 222)     # #2e86de
BOTTOM = (0, 77, 153)    # #004d99
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def _lerp(c1: tuple, c2: tuple, t: float) -> tuple:
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def main():
    ASSETS.mkdir(exist_ok=True)

    # 垂直渐变背景
    grad = Image.new("RGBA", (SIZE, SIZE))
    gd = ImageDraw.Draw(grad)
    for y in range(SIZE):
        gd.line([(0, y), (SIZE, y)], fill=_lerp(TOP, BOTTOM, y / (SIZE - 1)) + (255,))

    # 圆角遮罩
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, SIZE - 1, SIZE - 1], radius=58, fill=255
    )

    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)

    # 白色闪电
    d = ImageDraw.Draw(img)
    bolt = [
        (149, 26),
        (84, 139),
        (121, 139),
        (105, 230),
        (173, 111),
        (135, 111),
    ]
    d.polygon(bolt, fill=(255, 255, 255, 255))

    img.save(ASSETS / "icon.ico", format="ICO",
             sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    img.save(ASSETS / "icon_preview.png")
    print("saved:", ASSETS / "icon.ico")


if __name__ == "__main__":
    main()