"""Read PDFs and images page by page. A page that already has a text layer is
returned as text (exact, no OCR); otherwise it is rendered to an image for OCR."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED_EXT = IMAGE_EXT | {".pdf"}
_pdfium_lock = threading.Lock()  # pdfium is not thread-safe


@dataclass
class Page:
    index: int  # 0-based
    text: str | None  # text layer, if usable
    image: np.ndarray | None  # grayscale page image for OCR


def _imread(path: Path) -> list[np.ndarray]:
    data = np.fromfile(str(path), dtype=np.uint8)  # works with Unicode paths on Windows
    if path.suffix.lower() in {".tif", ".tiff"}:
        ok, imgs = cv2.imdecodemulti(data, cv2.IMREAD_GRAYSCALE)
        if ok and imgs:
            return list(imgs)
    img = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError(f"Cannot read image: {path.name}")
    return [img]


def page_count(path: Path) -> int:
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium

        with _pdfium_lock:
            doc = pdfium.PdfDocument(str(path))
            n = len(doc)
            doc.close()
        return n
    return len(_imread(path))


def text_layer_chars(path: Path, max_pages: int = 5) -> list[int]:
    """Number of non-space characters in the text layer of the first pages."""
    import pypdfium2 as pdfium

    out = []
    with _pdfium_lock:
        doc = pdfium.PdfDocument(str(path))
        for i in range(min(len(doc), max_pages)):
            tp = doc[i].get_textpage()
            out.append(len("".join(tp.get_text_range().split())))
        doc.close()
    return out


def iter_pages(path: Path, dpi: int = 300, force_ocr: bool = False, pages: list[int] | None = None, min_chars: int = 30):
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        for i, img in enumerate(_imread(path)):
            if pages is None or i in pages:
                yield Page(i, None, img)
        return
    import pypdfium2 as pdfium

    with _pdfium_lock:
        doc = pdfium.PdfDocument(str(path))
        n = len(doc)
    try:
        for i in range(n):
            if pages is not None and i not in pages:
                continue
            with _pdfium_lock:
                page = doc[i]
                text = None
                if not force_ocr:
                    t = page.get_textpage().get_text_range()
                    if len("".join(t.split())) >= min_chars:
                        text = t
                img = None
                if text is None:
                    w, h = page.get_size()
                    scale = dpi / 72.0
                    if max(w, h) * scale > 7000:  # very large sheets (drawings)
                        scale = 7000 / max(w, h)
                    pil = page.render(scale=scale, grayscale=True).to_pil()
                    img = np.array(pil.convert("L"))
                page.close()
            yield Page(i, text, img)
    finally:
        with _pdfium_lock:
            doc.close()
