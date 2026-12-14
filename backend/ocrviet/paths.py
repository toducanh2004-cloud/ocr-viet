"""Locate bundled resources (models, Tesseract) in dev and frozen (PyInstaller) builds."""
import os
import shutil
import sys
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent


def base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return PKG_DIR


def models_dir() -> Path:
    env = os.environ.get("OCRVIET_MODELS")
    if env:
        return Path(env)
    for cand in (base_dir() / "models", base_dir() / "ocrviet" / "models", PKG_DIR / "models"):
        if (cand / "vietocr_cnn.onnx").exists():
            return cand
    return PKG_DIR / "models"


def tesseract_cmd() -> str | None:
    env = os.environ.get("OCRVIET_TESSERACT")
    if env and Path(env).exists():
        return env
    exe = "tesseract.exe" if os.name == "nt" else "tesseract"
    roots = [base_dir(), Path(sys.executable).parent, PKG_DIR.parent]
    for r in roots:
        for cand in (r / "tesseract" / exe, r.parent / "tesseract" / exe):
            if cand.exists():
                return str(cand)
    found = shutil.which("tesseract")
    if found:
        return found
    if os.name == "nt":
        for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
            if Path(p).exists():
                return p
    return None


def tessdata_dir(cmd: str | None) -> str | None:
    env = os.environ.get("OCRVIET_TESSDATA")
    if env:
        return env
    if cmd:
        cand = Path(cmd).parent / "tessdata"
        if (cand / "eng.traineddata").exists():
            return str(cand)
    return None


def default_output_dir() -> Path:
    """Fallback folder for results: the user's Downloads folder (Documents / home if missing)."""
    home = Path.home()
    for d in (home / "Downloads", home / "Documents", home):
        if d.is_dir():
            return d
    home.mkdir(parents=True, exist_ok=True)
    return home
