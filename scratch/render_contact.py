from pathlib import Path

import fitz
from PIL import Image, ImageDraw

source = Path("scratch/model_revised_reviewed_FA.pdf")
out = Path("scratch/model_render")
out.mkdir(exist_ok=True)
pages = fitz.open(source)
thumbs = []
for index, page in enumerate(pages, 1):
    pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
    path = out / f"page-{index}.png"
    pix.save(str(path))
    thumb = Image.open(path)
    thumb.thumbnail((420, 600))
    thumbs.append(thumb.copy())
cols = 2
rows = (len(thumbs) + cols - 1) // cols
sheet = Image.new("RGB", (420 * cols, 650 * rows), "#dddddd")
draw = ImageDraw.Draw(sheet)
for index, thumb in enumerate(thumbs):
    x, y = (index % cols) * 420, (index // cols) * 650
    sheet.paste(thumb, (x, y + 20))
    draw.text((x + 10, y + 3), str(index + 1), fill="black")
sheet.save(out / "contact.png")
print(len(pages), out / "contact.png")
