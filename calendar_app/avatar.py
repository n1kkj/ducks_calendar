from datetime import date
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

MONTHS = "ЯНВАРЬ ФЕВРАЛЬ МАРТ АПРЕЛЬ МАЙ ИЮНЬ ИЮЛЬ АВГУСТ СЕНТЯБРЬ ОКТЯБРЬ НОЯБРЬ ДЕКАБРЬ".split()
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def calendar_avatar(day: date) -> bytes:
    image = Image.new("RGB", (640, 640), "#000000")
    draw = ImageDraw.Draw(image)
    for label, top, size, color in (
        (MONTHS[day.month - 1], 126, 66, "#ff453a"),
        (str(day.day), 226, 309, "#ffffff"),
    ):
        font = ImageFont.truetype(FONT, size)
        left, _, right, _ = draw.textbbox((0, 0), label, font=font)
        draw.text((320 - (left + right) / 2, top), label, font=font, fill=color, anchor="lt")
    output = BytesIO()
    image.save(output, "JPEG", quality=95, subsampling=0)
    return output.getvalue()
