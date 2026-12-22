"""Urdu story captions for Three Lights: one transparent PNG per shot (needs Pillow with raqm and Noto Nastaliq Urdu)."""
import sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

LINES = [
    "شام ڈھل رہی تھی، مینار اپنی جگہ کھڑا تھا۔",
    "بیٹا جیٹی پر اپنے والد کی راہ دیکھ رہا تھا۔",
    "دور، والد کی کشتی طوفان سے لڑ رہی تھی۔",
    "اچانک بجلی گری، اور مینار بجھ گیا۔",
    "کشتی سے سرخ روشنی تین بار چمکی۔",
    "بیٹے نے اپنا چراغ جلایا۔",
    "پھر جیٹی پر ایک ایک کر کے تین چراغ روشن کیے۔",
    "تین روشنیاں، اندھیرے سمندر میں راستہ بن گئیں۔",
    "کشتی چٹانوں کے بیچ سے راستہ بناتی رہی۔",
    "اور پھر، مینار دوبارہ جاگ اٹھا۔",
    "باپ اور بیٹے نے ایک دوسرے کو پہچان لیا۔",
    "صبح ہوئی، تو چراغوں کا کام پورا ہو چکا تھا۔",
]


def main(font_path, out_dir, w=1280, h=720):
    font = ImageFont.truetype(font_path, int(h * 0.050), layout_engine=ImageFont.Layout.RAQM)
    for i, text in enumerate(LINES, 1):
        kw = dict(font=font, direction="rtl", language="ur")
        box = ImageDraw.Draw(Image.new("L", (8, 8))).textbbox((0, 0), text, **kw)
        x, y = (w - (box[2] - box[0])) / 2 - box[0], h * 0.945 - box[3]
        glow = Image.new("L", (w, h), 0)
        ImageDraw.Draw(glow).text((x, y), text, fill=255, stroke_width=3, **kw)
        glow = glow.filter(ImageFilter.GaussianBlur(5)).point(lambda v: min(215, int(v * 1.5)))
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        im.putalpha(glow)
        ImageDraw.Draw(im).text((x, y), text, fill=(255, 246, 228, 255), **kw)
        im.save(f"{out_dir}/sub_{i:02d}.png")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
