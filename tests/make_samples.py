"""Generate the scanned-looking sample pages used by the CI smoke test (text written for testing, no real documents)."""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent / "samples"
EN = """ARTICLE 12. LIMITATION OF LIABILITY
12.1 Notwithstanding any other provision of the SUBCONTRACT, the total liability of
SUBCONTRACTOR shall not exceed fifty percent (50%) of the SUBCONTRACT PRICE.
12.2 Neither PARTY shall be liable to the other for any indirect or consequential loss,
including loss of profit, loss of use or loss of production, howsoever arising.
12.3 The limitations in this Article shall not apply in case of gross negligence or wilful misconduct.""".splitlines()
VI = """Điều 7. Bảo hiểm
7.1. Bên B phải mua và duy trì bảo hiểm trách nhiệm đối với bên thứ ba trong suốt thời gian thực hiện hợp đồng.
7.2. Mọi chi phí bảo hiểm đã được bao gồm trong giá trị hợp đồng và không được điều chỉnh.""".splitlines()


def page(lines, font_path, size, path):
    W, H = 1654, 900
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(font_path, size)
    y = 80
    for ln in lines:
        d.text((110, y), ln, font=f, fill=0)
        y += int(size * 1.9)
    g = np.array(img)
    rng = np.random.default_rng(0)
    M = cv2.getRotationMatrix2D((W / 2, H / 2), 0.4, 1.0)
    g = cv2.warpAffine(g, M, (W, H), borderValue=255)
    g = cv2.GaussianBlur(g, (3, 3), 0.7)
    g = np.clip(g.astype(np.int16) + rng.normal(0, 10, g.shape), 0, 255).astype(np.uint8)
    cv2.imwrite(str(path), g)


if __name__ == "__main__":
    font = sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
    OUT.mkdir(exist_ok=True)
    page(EN, font, 30, OUT / "sample_en.png")
    page(VI, font, 30, OUT / "sample_vi.png")
