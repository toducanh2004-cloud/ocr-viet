"""Command line interface.

  ocrviet convert FILE [FILE...] [-o OUT] [--lang auto|en|vi] [--format md|txt] [--force-ocr] [--pages 1-5,8] [--stdout]
  ocrviet check FILE            -> says whether a PDF needs OCR (image-only) or already has text
  ocrviet serve [--port 8765]   -> local web server used by the desktop app
  ocrviet doctor                -> shows which OCR engines are available
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


def parse_pages(spec: str | None) -> list[int] | None:
    if not spec:
        return None
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a) - 1, int(b)))
        elif part:
            out.add(int(part) - 1)
    return sorted(out)


def cmd_convert(a) -> int:
    from .pipeline import Options, convert

    opts = Options(lang=a.lang, force_ocr=a.force_ocr, fmt=a.format, pages=parse_pages(a.pages), dpi=a.dpi)
    rc = 0
    for f in a.files:
        src = Path(f)
        if not src.exists():
            print(f"[loi] Khong tim thay file: {f}", file=sys.stderr)
            rc = 1
            continue
        out = None
        if a.output:
            o = Path(a.output)
            out = o / (src.stem + (".ocr.md" if a.format == "md" else ".ocr.txt")) if (o.is_dir() or len(a.files) > 1) else o

        def prog(done, total, msg):
            if not a.quiet:
                print(f"\r[{done}/{total}] {msg}" + " " * 10, end="", file=sys.stderr, flush=True)

        try:
            res = convert(src, opts, out=out, progress=prog, save=not a.stdout)
        except Exception as e:  # noqa: BLE001
            print(f"\n[loi] {src.name}: {e}", file=sys.stderr)
            rc = 1
            continue
        if not a.quiet:
            print("", file=sys.stderr)
        if a.stdout:
            sys.stdout.write(res.content)
        else:
            print(json.dumps({"source": str(src), "output": res.output_path, "pages": len(res.pages),
                              "methods": res.summary(), "seconds": round(res.seconds, 1), "note": res.note}, ensure_ascii=False))
            if res.output_path is None:  # could not save anywhere: do not lose the text
                sys.stdout.write(res.content)
    return rc


def cmd_check(a) -> int:
    from .pdfio import IMAGE_EXT, page_count, text_layer_chars

    for f in a.files:
        p = Path(f)
        if p.suffix.lower() in IMAGE_EXT:
            info = {"file": str(p), "type": "image", "needs_ocr": True}
        else:
            chars = text_layer_chars(p, max_pages=a.sample)
            low = sum(1 for c in chars if c < 30)
            info = {"file": str(p), "type": "pdf", "pages": page_count(p), "text_chars_first_pages": chars,
                    "needs_ocr": (low >= max(1, len(chars) // 2))}
        print(json.dumps(info, ensure_ascii=False))
    return 0


def cmd_serve(a) -> int:
    from .server import run

    run(host=a.host, port=a.port)
    return 0


def cmd_doctor(a) -> int:
    from . import __version__
    from .paths import models_dir, tesseract_cmd
    from .pipeline import ENGINES

    st = ENGINES.status()
    st.update({"version": __version__, "tesseract_cmd": tesseract_cmd(), "models_dir": str(models_dir())})
    print(json.dumps(st, ensure_ascii=False, indent=2))
    return 0 if (st["tesseract"] or st["vietocr"]) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ocrviet", description="OCR Viet - OCR PDF scan / anh (tieng Anh + tieng Viet), chay offline")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("convert", help="OCR file PDF/anh thanh Markdown hoac text")
    c.add_argument("files", nargs="+")
    c.add_argument("-o", "--output", help="file hoac thu muc dau ra (mac dinh: canh file goc, ten *.ocr.md)")
    c.add_argument("--lang", default="auto", choices=["auto", "en", "vi"])
    c.add_argument("--format", default="md", choices=["md", "txt"])
    c.add_argument("--force-ocr", action="store_true", help="OCR ca nhung trang da co chu")
    c.add_argument("--pages", help="vi du: 1-5,8")
    c.add_argument("--dpi", type=int, default=300)
    c.add_argument("--stdout", action="store_true", help="in ket qua ra man hinh, khong luu file")
    c.add_argument("-q", "--quiet", action="store_true")
    k = sub.add_parser("check", help="kiem tra PDF co can OCR khong")
    k.add_argument("files", nargs="+")
    k.add_argument("--sample", type=int, default=5)
    s = sub.add_parser("serve", help="chay server cho giao dien")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    sub.add_parser("doctor", help="kiem tra engine OCR")
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] not in {"convert", "check", "serve", "doctor", "-h", "--help"} and Path(argv[0]).suffix:
        argv = ["convert", *argv]  # `ocrviet file.pdf` shortcut (also drag-and-drop onto the exe)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 0
    fn = {"convert": cmd_convert, "check": cmd_check, "serve": cmd_serve, "doctor": cmd_doctor}[a.cmd]
    sys.exit(fn(a))
