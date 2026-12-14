"""Build the standalone OCR engine folder (dist/ocrviet-engine) with PyInstaller.

  python build_engine.py [--tesseract-dir PATH] [--web-dir ../frontend/dist]
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

ap = argparse.ArgumentParser()
ap.add_argument("--tesseract-dir", help="portable Tesseract folder to bundle (must contain tesseract(.exe) and tessdata/)")
ap.add_argument("--web-dir", default=str(HERE.parent / "frontend" / "dist"))
a = ap.parse_args()

subprocess.check_call([
    sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--console",
    "--name", "ocrviet-engine",
    "--collect-all", "rapidocr_onnxruntime",
    "--collect-data", "ocrviet",
    "--collect-submodules", "uvicorn",
    "--hidden-import", "multipart",
    "--exclude-module", "tkinter", "--exclude-module", "matplotlib", "--exclude-module", "torch",
    str(HERE / "run_engine.py"),
], cwd=HERE)

dist = HERE / "dist" / "ocrviet-engine"
web = Path(a.web_dir)
if (web / "index.html").exists():
    shutil.copytree(web, dist / "web", dirs_exist_ok=True)
else:
    print("WARNING: frontend not built, UI will be missing", file=sys.stderr)
if a.tesseract_dir:
    shutil.copytree(a.tesseract_dir, dist / "tesseract", dirs_exist_ok=True)
print("Built:", dist)
