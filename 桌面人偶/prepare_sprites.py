"""把生成的三张立绘整理成桌面人偶用的透明帧。"""
from PIL import Image, ImageDraw, ImageFilter
import numpy as np

S = r"C:\Users\yx556\DoubaoWork\chats\2026-11-21\new-chat-3\兔娘AI\桌面人偶\sprites"

base = Image.open(S + r"\base.png").convert("RGBA")
mask = base.getchannel("A")
a = np.array(mask)
ys, xs = np.where(a > 12)
pad = 10
box = (max(0, xs.min() - pad), max(0, ys.min() - pad),
       min(base.width, xs.max() + pad), min(base.height, ys.max() + pad))

frames = {}
frames["base"] = base.crop(box)
blink = Image.open(S + r"\blink.png").convert("RGB").crop(box)
blink.putalpha(mask.crop(box))
frames["blink"] = blink

# 统一高度到 960，宽度按比例
target_h = 960
for k, im in frames.items():
    w = int(im.width * target_h / im.height)
    frames[k] = im.resize((w, target_h), Image.LANCZOS)
    frames[k].save(S + rf"\{k}.png")
    print(k, frames[k].size)

# 软阴影
sw, sh = 300, 90
sh_img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
d = ImageDraw.Draw(sh_img)
d.ellipse((10, 10, sw - 10, sh - 10), fill=(90, 40, 60, 70))
sh_img = sh_img.filter(ImageFilter.GaussianBlur(18))
sh_img.save(S + r"\shadow.png")
print("shadow ok")
