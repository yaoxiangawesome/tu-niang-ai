"""用立绘头部生成桌面快捷方式的图标。"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).parent
src = Image.open(HERE / "sprites" / "base.png").convert("RGBA")

# 头部（含兔耳）大致区域
box = (105, 10, 530, 445)
head = src.crop(box)

size = 512
canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))

# 背后一层很淡的粉色圆光，小尺寸下更容易认出是个角色
glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
d = ImageDraw.Draw(glow)
d.ellipse((26, 40, size - 26, size - 20), fill=(255, 178, 203, 120))
glow = glow.filter(ImageFilter.GaussianBlur(26))
canvas.alpha_composite(glow)

w = 452
h = int(head.height * w / head.width)
head = head.resize((w, h), Image.LANCZOS)
canvas.alpha_composite(head, ((size - w) // 2, size - h - 20))

canvas.save(HERE / "兔娘.ico", format="ICO",
            sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
canvas.resize((256, 256), Image.LANCZOS).save(HERE / "icon_preview.png")
print("ico ok", (HERE / "兔娘.ico").stat().st_size)
