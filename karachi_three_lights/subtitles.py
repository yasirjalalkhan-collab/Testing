"""Urdu story captions for Three Lights: one transparent PNG per shot (needs Pillow with raqm and Noto Nastaliq Urdu)."""
import sys
from PIL import Image, ImageDraw, ImageFont

LINES = [
    "شام ڈھل رہی تھی، اور چٹانی ساحل پر ایک پرانا مینار کھڑا تھا۔",
    "ایک نوجوان ماہی گیر جیٹی پر اپنے والد کا انتظار کر رہا تھا۔",
    "دور سمندر میں نارنجی کشتی طوفان سے لڑ رہی تھی۔",
    "اچانک بجلی گری، اور مینار کی روشنی بجھ گئی۔",
    "کشتی سے سرخ روشنی تین بار چمکی، مدد کا اشارہ۔",
    "بیٹے نے چراغ تھاما، اور اس کی لو آہستہ آہستہ جاگ اٹھی۔",
    "اس نے جیٹی پر تین چراغ روشن کیے۔",
    "تین روشنیاں اندھیرے سمندر میں راستہ بن گئیں۔",
    "کشتی خطرناک چٹانوں کے بیچ سے راستہ تلاش کرتی رہی۔",
    "پھر مینار کی روشنی لوٹ آئی، اور پورا ساحل جگمگا اٹھا۔",
    "کشتی خیریت سے جیٹی کے قریب پہنچی، اور دونوں نے ایک دوسرے کو پہچان لیا۔",
    "صبح کی روشنی میں باپ بیٹا مل گئے، اور چراغ آہستہ آہستہ بجھ گئے۔",
]


def main(font_path, out_dir, w=1280, h=720):
    font = ImageFont.truetype(font_path, int(h * 0.062), layout_engine=ImageFont.Layout.RAQM)
    for i, text in enumerate(LINES, 1):
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        box = d.textbbox((0, 0), text, font=font, direction="rtl", language="ur")
        bw, bh = box[2] - box[0], box[3] - box[1]
        x, y = (w - bw) / 2 - box[0], h * 0.90 - bh - box[1]
        d.rounded_rectangle((x + box[0] - 26, y + box[1] - 14, x + box[2] + 26, y + box[3] + 22), 18, fill=(0, 0, 0, 120))
        d.text((x + 2, y + 2), text, font=font, fill=(0, 0, 0, 200), direction="rtl", language="ur")
        d.text((x, y), text, font=font, fill=(255, 244, 222, 255), direction="rtl", language="ur")
        im.save(f"{out_dir}/sub_{i:02d}.png")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
