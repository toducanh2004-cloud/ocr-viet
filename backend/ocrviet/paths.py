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


def _windows_downloads() -> Path | None:
    """Real Downloads folder on Windows (it can be moved to D:, OneDrive or a network drive by IT)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]

        # FOLDERID_Downloads {374DE290-123F-4565-9164-39C4925E467B}
        fid = GUID(0x374DE290, 0x123F, 0x4565, (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
        buf = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(buf)) == 0:
            path = buf.value
            ctypes.windll.ole32.CoTaskMemFree(buf)
            return Path(path)
    except Exception:  # noqa: BLE001
        pass
    return None


def downloads_dir() -> Path | None:
    env = os.environ.get("OCRVIET_DOWNLOADS")  # set by the desktop app from Electron's app.getPath('downloads')
    for cand in (Path(env) if env else None, _windows_downloads(), Path.home() / "Downloads"):
        if cand and cand.is_dir():
            return cand
    return None


def default_output_dir() -> Path:
    """Fallback folder for results: the user's real Downloads folder (Documents / home if missing)."""
    home = Path.home()
    for d in (downloads_dir(), home / "Documents", home):
        if d and d.is_dir():
            return d
    home.mkdir(parents=True, exist_ok=True)
    return home
