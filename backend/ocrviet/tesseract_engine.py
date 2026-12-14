"""English / Vietnamese OCR with Tesseract 5 (LSTM). Best measured accuracy on
scanned English contract pages, so it is the default engine for non-Vietnamese pages."""
from __future__ import annotations

import csv
import io
import os
import re
import subprocess
import tempfile

import cv2
import numpy as np

from .paths import tessdata_dir, tesseract_cmd
from .textutil import HEADING, join_lines

_NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: no black console flashes


class TesseractEngine:
    def __init__(self):
        self.cmd = tesseract_cmd()
        if not self.cmd:
            raise RuntimeError("Tesseract not found")
        self.tessdata = tessdata_dir(self.cmd)
        self.env = dict(os.environ, OMP_THREAD_LIMIT="1")
        if self.tessdata:
            self.env["TESSDATA_PREFIX"] = self.tessdata
        self.langs = self._langs()

    def _langs(self) -> set[str]:
        try:
            out = subprocess.run([self.cmd, "--list-langs"], capture_output=True, text=True, env=self.env,
                                 creationflags=_NO_WINDOW, timeout=60).stdout
            return {ln.strip() for ln in out.splitlines()[1:] if ln.strip()}
        except Exception:
            return {"eng"}

    def lang_string(self, prefer_vi: bool) -> str:
        order = ["vie", "eng"] if prefer_vi else ["eng", "vie"]
        got = [l for l in order if l in self.langs]
        return "+".join(got) or "eng"

    def ocr_image(self, img: np.ndarray, prefer_vi: bool = False, dpi: int = 300) -> tuple[str, float]:
        """Return (text, mean word confidence 0-100)."""
        fd, path = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            cv2.imwrite(path, img)
            args = [self.cmd, path, "stdout", "-l", self.lang_string(prefer_vi), "--psm", "3", "--dpi", str(dpi),
                    "-c", "preserve_interword_spaces=1", "tsv"]
            res = subprocess.run(args, capture_output=True, env=self.env, creationflags=_NO_WINDOW, timeout=600)
            tsv = res.stdout.decode("utf8", errors="replace")
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        return self._tsv_to_text(tsv)

    @staticmethod
    def _tsv_to_text(tsv: str) -> tuple[str, float]:
        rows = list(csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE))
        paras: dict = {}
        order = []
        all_conf = []
        for r in rows:
            if r.get("level") != "5":
                continue
            word = (r.get("text") or "").strip()
            if not word:
                continue
            try:
                conf = float(r["conf"])
                left, width = int(r["left"]), int(r["width"])
            except (TypeError, ValueError, KeyError):
                continue
            pkey = (int(r["page_num"]), int(r["block_num"]), int(r["par_num"]))
            lkey = int(r["line_num"])
            if pkey not in paras:
                paras[pkey] = {}
                order.append(pkey)
            ln = paras[pkey].setdefault(lkey, {"words": [], "conf": [], "right": 0})
            ln["words"].append(word)
            ln["conf"].append(conf)
            ln["right"] = max(ln["right"], left + width)
            all_conf.append(conf)
        out = []
        for pk in order:
            lines = [paras[pk][k] for k in sorted(paras[pk])]
            words = [w for ln in lines for w in ln["words"]]
            confs = [c for ln in lines for c in ln["conf"]]
            text = " ".join(words)
            # drop specks: signatures, stamps, scribbles (short and unreadable)
            if len(text) <= 12 and (not confs or np.mean(confs) < 60):
                continue
            if not re.search(r"[0-9A-Za-zÀ-ỹ]{2}", text):
                continue
            right = max(ln["right"] for ln in lines)
            chunks: list[list[str]] = [[]]
            for i, ln in enumerate(lines):
                s_ln, is_toc = _clean_toc_line(" ".join(ln["words"]))
                chunks[-1].append(s_ln)
                last = i == len(lines) - 1
                nxt = None if last else " ".join(lines[i + 1]["words"])
                if not last and (is_toc or ln["right"] < 0.75 * right or HEADING.match(nxt)):
                    chunks.append([])  # keep the line break (TOC entry, short line / list)
            t = "\n".join(join_lines(c) for c in chunks if c)
            t = _LEADERS.sub(" ... ", t)
            if t.strip():
                out.append(t.strip())
        return "\n\n".join(out), (float(np.mean(all_conf)) if all_conf else 0.0)


_LEADERS = re.compile(r"(?:\s*[.·•…_]\s*){5,}")  # dot leaders in tables of contents
_TOC_LINE = re.compile(r"(?:[.·…_]{4,}|\.\s\.\s\.)[^\n]*\d+\s*$")


def _is_leader_junk(tok: str) -> bool:
    if re.fullmatch(r"[.·…_\-—|:,]{2,}", tok):
        return True
    t = tok.strip(".,:;|")
    if len(t) >= 10 and re.fullmatch(r"[acenorsu]+", t):
        doubles = len(re.findall(r"(.)\1", t))
        vowels = sum(ch in "aou" for ch in t) / len(t)
        if doubles >= 3 and vowels <= 0.15:
            return True
    return False


def _clean_toc_line(line: str) -> tuple[str, bool]:
    """'ARTICLE 3. ENTIRE AGREEMENT uu... cceccsc 24' -> ('ARTICLE 3. ENTIRE AGREEMENT ... 24', True)."""
    m = re.search(r"\s(\d{1,4})\s*$", line)
    toks = line.split()
    if not m or len(toks) < 3:
        return line, False
    body = toks[:-1]
    cut = None
    for i, tok in enumerate(body):
        if i == 0:
            continue
        if "..." in tok or "…" in tok or _is_leader_junk(tok):
            cut = i
            break
    if cut is None:
        return line, False
    head = body[:cut]
    first = body[cut]
    for mark in ("...", "…"):
        if mark in first and not first.startswith(mark):
            head.append(first.split(mark)[0])  # 'SUBCONTRACT...' keeps 'SUBCONTRACT'
            break
    head_s = " ".join(head).rstrip(" .-")
    if not head_s:
        return line, False
    return f"{head_s} ... {toks[-1]}", True
