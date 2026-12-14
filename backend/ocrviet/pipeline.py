"""Convert a scanned PDF / image to Markdown or plain text.

Per page:
  1. Page has a real text layer  -> take the text as is (exact, instant).
  2. Otherwise OCR it:
       - Tesseract (eng+vie) reads the page first (best on English contracts).
       - If the page turns out to be Vietnamese, it is re-read with
         PaddleOCR detection + VietOCR recognition (best on Vietnamese, also on poor scans).
"""
from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from . import pdfio
from .paths import default_output_dir
from .textutil import clean_text, is_vietnamese


@dataclass
class Options:
    lang: str = "auto"  # auto | en | vi
    force_ocr: bool = False
    fmt: str = "md"  # md | txt
    dpi: int = 300
    pages: list[int] | None = None  # 0-based page indexes, None = all
    workers: int = 0


@dataclass
class PageResult:
    index: int
    text: str
    method: str  # text-layer | tesseract | vietocr | empty


@dataclass
class Result:
    source: str
    pages: list[PageResult] = field(default_factory=list)
    content: str = ""
    output_path: str | None = None
    seconds: float = 0.0
    note: str | None = None

    def summary(self) -> dict:
        counts: dict[str, int] = {}
        for p in self.pages:
            counts[p.method] = counts.get(p.method, 0) + 1
        return counts


class Cancelled(Exception):
    pass


class Engines:
    """Lazily created, shared OCR engines."""

    def __init__(self):
        self._lock = threading.Lock()
        self._tess = None
        self._viet = None
        self.tess_error = None
        self.viet_error = None

    def tesseract(self):
        with self._lock:
            if self._tess is None and self.tess_error is None:
                try:
                    from .tesseract_engine import TesseractEngine

                    self._tess = TesseractEngine()
                except Exception as e:  # noqa: BLE001
                    self.tess_error = str(e)
            return self._tess

    def vietocr(self):
        with self._lock:
            if self._viet is None and self.viet_error is None:
                try:
                    from .vietocr_engine import VietOCREngine

                    self._viet = VietOCREngine(threads=max(1, (os.cpu_count() or 2) // 2))
                except Exception as e:  # noqa: BLE001
                    self.viet_error = str(e)
            return self._viet

    def status(self) -> dict:
        t, v = self.tesseract(), self.vietocr()
        return {
            "tesseract": bool(t), "tesseract_langs": sorted(t.langs) if t else [], "tesseract_error": self.tess_error,
            "vietocr": bool(v), "vietocr_error": self.viet_error,
        }


ENGINES = Engines()


def _ocr_page(img: np.ndarray, opts: Options) -> PageResult:
    tess = ENGINES.tesseract()
    viet = ENGINES.vietocr()
    if opts.lang == "vi" and viet:
        return PageResult(0, viet.ocr_image(img), "vietocr")
    if tess:
        text, conf = tess.ocr_image(img, prefer_vi=(opts.lang == "vi"), dpi=opts.dpi)
        if conf < 60 or len(text) < 20:
            rot = _fix_rotation(img)
            if rot is not None:
                t2, c2 = tess.ocr_image(rot, prefer_vi=(opts.lang == "vi"), dpi=opts.dpi)
                if c2 > conf:
                    img, text, conf = rot, t2, c2
        if opts.lang == "auto" and viet and is_vietnamese(text):
            vt = viet.ocr_image(img)
            if vt.strip():
                return PageResult(0, vt, "vietocr")
        return PageResult(0, text, "tesseract" if text.strip() else "empty")
    if viet:
        return PageResult(0, viet.ocr_image(img), "vietocr")
    raise RuntimeError("No OCR engine available: " + str(ENGINES.tess_error or ENGINES.viet_error))


def _fix_rotation(img: np.ndarray) -> np.ndarray | None:
    """Detect pages scanned sideways / upside down with Tesseract OSD."""
    tess = ENGINES.tesseract()
    if not tess or "osd" not in tess.langs:
        return None
    import subprocess, tempfile  # noqa: E401

    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        small = cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        cv2.imwrite(path, small)
        out = subprocess.run([tess.cmd, path, "stdout", "--psm", "0", "-l", "osd"], capture_output=True, text=True,
                             env=tess.env, timeout=120, creationflags=0x08000000 if os.name == "nt" else 0).stdout
    except Exception:  # noqa: BLE001
        return None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    rotate = 0
    for ln in out.splitlines():
        if ln.startswith("Rotate:"):
            rotate = int(ln.split(":")[1].strip() or 0)
    if rotate == 90:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if rotate == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    if rotate == 270:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return None


def render(result: Result, fmt: str) -> str:
    name = Path(result.source).name
    parts = []
    multi = len(result.pages) > 1
    if fmt == "md":
        parts.append(f"# {name}")
    for p in result.pages:
        body = clean_text(p.text) if p.text else ""
        if multi or fmt == "md":
            parts.append(f"## Trang {p.index + 1}" if fmt == "md" else f"===== Trang {p.index + 1} =====")
        parts.append(body if body else "(trang trống / không có chữ)")
    return "\n\n".join(parts).strip() + "\n"


def _writable(folder: Path) -> bool:
    """Real write test (os.access is wrong for Windows network shares)."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".ocrviet-write-test-{os.getpid()}-{threading.get_ident()}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def output_path_for(source: Path, fmt: str, out_dir: Path | None = None) -> Path:
    suffix = ".ocr.md" if fmt == "md" else ".ocr.txt"
    if out_dir is None:
        out_dir = source.parent
    out = out_dir / (source.stem + suffix)
    return out


def convert(source: str | Path, opts: Options | None = None, out: str | Path | None = None,
            progress: Callable[[int, int, str], None] | None = None,
            cancel: threading.Event | None = None, save: bool = True) -> Result:
    opts = opts or Options()
    src = Path(source)
    if src.suffix.lower() not in pdfio.SUPPORTED_EXT:
        raise ValueError("Chỉ hỗ trợ PDF hoặc ảnh (PNG, JPG, TIFF, BMP, WEBP)")
    t0 = time.time()
    early_note = None
    if save and not out:
        target_dir = output_path_for(src, opts.fmt).parent
        if not _writable(target_dir):
            out = output_path_for(src, opts.fmt, default_output_dir())
            early_note = "Thư mục chứa file gốc không cho ghi, nên kết quả được lưu vào " + str(out.parent)
    total = pdfio.page_count(src)
    wanted = [i for i in range(total) if opts.pages is None or i in opts.pages]
    n = len(wanted)
    results: dict[int, PageResult] = {}
    done = 0
    lock = threading.Lock()

    def report(msg: str):
        if progress:
            progress(done, n, msg)

    def work(page: pdfio.Page):
        nonlocal done
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        r = _ocr_page(page.image, opts)
        r.index = page.index
        with lock:
            results[page.index] = r
            done += 1
            report(f"Đã xong trang {page.index + 1}")

    report("Đang đọc file…")
    workers = opts.workers or max(1, min(4, (os.cpu_count() or 2) - 1))
    futures = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for page in pdfio.iter_pages(src, dpi=opts.dpi, force_ocr=opts.force_ocr, pages=opts.pages):
            if cancel is not None and cancel.is_set():
                break
            if page.text is not None:
                with lock:
                    results[page.index] = PageResult(page.index, page.text, "text-layer")
                    done += 1
                    report(f"Trang {page.index + 1} có sẵn chữ")
            else:
                while sum(1 for f in futures if not f.done()) >= workers * 2:  # bound memory
                    time.sleep(0.05)
                futures.append(ex.submit(work, page))
        for f in futures:
            try:
                f.result()
            except Cancelled:
                pass
    if cancel is not None and cancel.is_set():
        raise Cancelled()
    res = Result(source=str(src), pages=[results[i] for i in sorted(results)])
    res.content = render(res, opts.fmt)
    res.seconds = time.time() - t0
    res.note = early_note
    if save:
        op = Path(out) if out else output_path_for(src, opts.fmt)
        try:
            op.parent.mkdir(parents=True, exist_ok=True)
            op.write_text(res.content, encoding="utf-8")
            res.output_path = str(op)
        except OSError:
            if early_note:  # the fallback folder itself failed
                res.note = "Không lưu được file kết quả. Bấm \"Lưu thành…\" để chọn chỗ lưu."
                return res
            # Read-only folder (network share, protected folder): os.access cannot tell on Windows,
            # so try the write and fall back to Downloads. The text is never lost: it stays in res.content.
            try:
                op = output_path_for(src, opts.fmt, default_output_dir())
                op.write_text(res.content, encoding="utf-8")
                res.output_path = str(op)
                res.note = "Không ghi được vào thư mục đã chọn, nên kết quả được lưu vào " + str(op.parent)
            except OSError:
                res.note = "Không lưu được file kết quả. Bấm \"Lưu thành…\" để chọn chỗ lưu."
    return res
