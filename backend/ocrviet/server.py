"""Local HTTP API + static UI. Listens on 127.0.0.1 only: files never leave the machine."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from queue import Queue

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__
from .paths import base_dir, default_output_dir
from .pipeline import ENGINES, Cancelled, Options, convert, output_path_for


@dataclass
class Job:
    id: str
    name: str
    source: str
    opts: Options
    save_dir: str | None = None
    status: str = "queued"  # queued | running | done | error | cancelled
    done: int = 0
    total: int = 0
    message: str = "Đang chờ…"
    output: str | None = None
    error: str | None = None
    methods: dict = field(default_factory=dict)
    seconds: float = 0.0
    created: float = field(default_factory=time.time)
    temp: bool = False
    cancel: threading.Event = field(default_factory=threading.Event)

    def public(self) -> dict:
        return {k: getattr(self, k) for k in ("id", "name", "source", "status", "done", "total", "message", "output",
                                               "error", "methods", "seconds", "created")} | {"format": self.opts.fmt}


JOBS: dict[str, Job] = {}
QUEUE: "Queue[str]" = Queue()


def _worker():
    while True:
        jid = QUEUE.get()
        job = JOBS.get(jid)
        if not job or job.cancel.is_set():
            continue
        job.status = "running"
        job.message = "Đang khởi động engine OCR…"

        def prog(done, total, msg):
            job.done, job.total, job.message = done, total, msg

        try:
            src = Path(job.source)
            out = None
            if job.save_dir:
                out = output_path_for(Path(job.name), job.opts.fmt, Path(job.save_dir))
            elif job.temp:
                out = output_path_for(Path(job.name), job.opts.fmt, default_output_dir())
            res = convert(src, job.opts, out=out, progress=prog, cancel=job.cancel)
            job.output, job.methods, job.seconds = res.output_path, res.summary(), round(res.seconds, 1)
            job.status, job.message = "done", "Hoàn thành"
        except Cancelled:
            job.status, job.message = "cancelled", "Đã huỷ"
        except Exception as e:  # noqa: BLE001
            job.status, job.error, job.message = "error", str(e), "Lỗi"
        finally:
            if job.temp:
                shutil.rmtree(Path(job.source).parent, ignore_errors=True)


app = FastAPI(title="OCR Viet", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])


class PathJob(BaseModel):
    paths: list[str]
    lang: str = "auto"
    fmt: str = "md"
    force_ocr: bool = False
    save_dir: str | None = None


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__}


@app.get("/api/engines")
def engines():
    return ENGINES.status()


@app.post("/api/jobs/paths")
def add_path_jobs(req: PathJob):
    out = []
    for p in req.paths:
        if not Path(p).is_file():
            raise HTTPException(400, f"Không tìm thấy file: {p}")
        job = Job(uuid.uuid4().hex[:10], Path(p).name, p, Options(lang=req.lang, fmt=req.fmt, force_ocr=req.force_ocr), req.save_dir)
        JOBS[job.id] = job
        QUEUE.put(job.id)
        out.append(job.public())
    return out


@app.post("/api/jobs/upload")
async def add_upload_job(file: UploadFile = File(...), lang: str = Form("auto"), fmt: str = Form("md"), force_ocr: bool = Form(False)):
    d = Path(tempfile.mkdtemp(prefix="ocrviet_"))
    name = Path(file.filename or "file.pdf").name
    dst = d / name
    with dst.open("wb") as fh:
        shutil.copyfileobj(file.file, fh)
    job = Job(uuid.uuid4().hex[:10], name, str(dst), Options(lang=lang, fmt=fmt, force_ocr=force_ocr), temp=True)
    JOBS[job.id] = job
    QUEUE.put(job.id)
    return job.public()


@app.get("/api/jobs")
def list_jobs():
    return [j.public() for j in sorted(JOBS.values(), key=lambda j: j.created, reverse=True)]


@app.get("/api/jobs/{jid}")
def get_job(jid: str):
    if jid not in JOBS:
        raise HTTPException(404)
    return JOBS[jid].public()


@app.post("/api/jobs/{jid}/cancel")
def cancel_job(jid: str):
    job = JOBS.get(jid)
    if not job:
        raise HTTPException(404)
    job.cancel.set()
    if job.status == "queued":
        job.status, job.message = "cancelled", "Đã huỷ"
    return job.public()


@app.delete("/api/jobs/{jid}")
def remove_job(jid: str):
    job = JOBS.pop(jid, None)
    if job:
        job.cancel.set()
    return {"ok": True}


@app.get("/api/jobs/{jid}/text", response_class=PlainTextResponse)
def job_text(jid: str):
    job = JOBS.get(jid)
    if not job or not job.output:
        raise HTTPException(404)
    return Path(job.output).read_text(encoding="utf-8")


@app.get("/api/jobs/{jid}/download")
def job_download(jid: str):
    job = JOBS.get(jid)
    if not job or not job.output:
        raise HTTPException(404)
    return FileResponse(job.output, filename=Path(job.output).name)


@app.post("/api/jobs/{jid}/reveal")
def job_reveal(jid: str):
    """Open the result's folder in Explorer/Finder (local machine only)."""
    job = JOBS.get(jid)
    if not job or not job.output:
        raise HTTPException(404)
    p = Path(job.output)
    if os.name == "nt":
        subprocess.Popen(["explorer", "/select,", str(p)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p.parent)])
    return {"ok": True}


def _static_dir() -> Path | None:
    for cand in (base_dir() / "web", base_dir().parent / "web", Path(__file__).resolve().parents[2] / "frontend" / "dist"):
        if (cand / "index.html").exists():
            return cand
    return None


def run(host: str = "127.0.0.1", port: int = 8765):
    import uvicorn

    threading.Thread(target=_worker, daemon=True).start()
    threading.Thread(target=ENGINES.status, daemon=True).start()  # warm up engines in background
    static = _static_dir()
    if static:
        app.mount("/", StaticFiles(directory=str(static), html=True), name="web")
    uvicorn.run(app, host=host, port=port, log_level="warning")
