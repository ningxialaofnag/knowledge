from pathlib import Path
import json, sys
import fitz
from PIL import Image, ImageDraw, ImageFont

out = Path(sys.argv[1])
font_path = r'C:\Windows\Fonts\arialbd.ttf'
if not Path(font_path).is_file():
    font_path = r'C:\Windows\Fonts\arial.ttf'
font = ImageFont.truetype(font_path, 64)
img = Image.new('RGB', (1240, 1754), 'white')
draw = ImageDraw.Draw(img)
lines = ['KnowledgeHub OCR', 'Windows x64 verification', 'Serial 20261227']
for index, line in enumerate(lines):
    draw.text((100, 260 + index * 130), line, fill='black', font=font)
png = out / 'ocr-scan-ci.png'
pdf = out / 'ocr-scan-ci.pdf'
img.save(png)
img.save(pdf, 'PDF', resolution=150.0)
doc = fitz.open(pdf)
text = '\n'.join(page.get_text() for page in doc)
images = sum(len(page.get_images(full=True)) for page in doc)
info = {'text_len': len(text.strip()), 'images': images, 'bytes': pdf.stat().st_size}
print(json.dumps(info))
