"""Draws icon.ico: a television with a map pin. Needs Pillow; only for people who want to change the icon."""
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024
image = Image.new("RGBA", (S, S))
d = ImageDraw.Draw(image)
d.rounded_rectangle((24, 24, S - 24, S - 24), 210, fill="#0b6e6e")
d.rounded_rectangle((150, 236, S - 150, 716), 54, fill="#ffffff")
d.rounded_rectangle((196, 282, S - 196, 670), 26, fill="#16202c")
d.rounded_rectangle((360, 770, S - 360, 822), 26, fill="#ffffff")
d.ellipse((392, 318, 632, 558), fill="#ffb52e")
d.polygon([(414, 506), (610, 506), (512, 642)], fill="#ffb52e")
d.ellipse((462, 388, 562, 488), fill="#16202c")
image.save(Path(__file__).resolve().parents[1] / "icon.ico", sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
image.resize((256, 256), Image.LANCZOS).save(Path(__file__).resolve().parents[1] / "docs" / "icon.png")
