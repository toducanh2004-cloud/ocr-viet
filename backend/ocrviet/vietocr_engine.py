"""Vietnamese OCR engine: PaddleOCR text detection (PP-OCRv4, ONNX via RapidOCR)
+ VietOCR seq2seq recognition (ONNX, exported from the official VietOCR weights).

Same architecture as bmd1905/vietnamese-ocr and hoaivannguyen/deepdoc_vietocr,
re-implemented on onnxruntime only (no PyTorch / PaddlePaddle needed at runtime).
"""
from __future__ import annotations

import os
import re
import threading

import cv2
import numpy as np
import onnxruntime as ort

from .paths import models_dir
from .textutil import HEADING as _HEADING, join_lines

PAD, SOS, EOS = 0, 1, 2


class VietOCRRecognizer:
    def __init__(self, threads: int = 0):
        d = models_dir()
        so = ort.SessionOptions()
        so.log_severity_level = 3
        if threads:
            so.intra_op_num_threads = threads
        prov = ["CPUExecutionProvider"]
        self.cnn = ort.InferenceSession(str(d / "vietocr_cnn.onnx"), so, providers=prov)
        self.enc = ort.InferenceSession(str(d / "vietocr_encoder.onnx"), so, providers=prov)
        self.dec = ort.InferenceSession(str(d / "vietocr_decoder.onnx"), so, providers=prov)
        vocab = (d / "vocab.txt").read_text(encoding="utf8")
        self.i2c = {i + 4: c for i, c in enumerate(vocab)}

    @staticmethod
    def _prep(img: np.ndarray, h: int = 32) -> np.ndarray:
        H, W = img.shape[:2]
        w = max(32, int(np.ceil(h * W / max(H, 1) / 10) * 10))

        im = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA if H > h else cv2.INTER_CUBIC)
        if im.ndim == 2:
            im = cv2.cvtColor(im, cv2.COLOR_GRAY2RGB)
        else:
            im = cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
        return im.transpose(2, 0, 1).astype(np.float32) / 255.0

    def _decode_batch(self, x: np.ndarray, max_len: int = 160) -> list[str]:
        src = self.cnn.run(None, {"img": x})[0]
        enc, hidden = self.enc.run(None, {"src": src})
        n = x.shape[0]
        tok = np.full(n, SOS, np.int64)
        seqs = []
        done = np.zeros(n, bool)
        for _ in range(max_len):
            logits, hidden = self.dec.run(None, {"tgt": tok, "hidden": hidden, "enc": enc})
            tok = logits.argmax(-1).astype(np.int64)
            seqs.append(tok)
            done |= tok == EOS
            if done.all():
                break
        out = []
        for row in np.stack(seqs, 1):
            chars = []
            for t in row:
                if t == EOS:
                    break
                chars.append(self.i2c.get(int(t), ""))
            out.append("".join(chars))
        return out

    def recognize(self, crops: list[np.ndarray], batch: int = int(os.environ.get("OCRVIET_REC_BATCH", "1"))) -> list[str]:
        preps = [self._prep(c) for c in crops]
        order = sorted(range(len(preps)), key=lambda i: preps[i].shape[2])
        out: list[str] = [""] * len(preps)
        for k in range(0, len(order), batch):
            idx = order[k:k + batch]
            W = max(preps[i].shape[2] for i in idx)
            x = np.ones((len(idx), 3, 32, W), np.float32)
            for j, i in enumerate(idx):
                x[j, :, :, : preps[i].shape[2]] = preps[i]
            for i, t in zip(idx, self._decode_batch(x)):
                out[i] = t.strip()
        return out


def _split_long(img: np.ndarray, max_ratio: float = 12.0) -> list[np.ndarray]:
    """VietOCR was trained on short text pieces; cut long lines at word gaps."""
    h, w = img.shape[:2]
    if w <= max_ratio * h:
        return [img]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    _, bw = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = (bw > 0).sum(0) > 0
    gaps = []
    x = 0
    while x < w:
        if not ink[x]:
            s = x
            while x < w and not ink[x]:
                x += 1
            if x - s >= max(2, 0.12 * h) and s > 0 and x < w:
                gaps.append(((s + x) // 2, x - s))
        else:
            x += 1
    pieces, start, limit = [], 0, int(max_ratio * h)
    while w - start > limit:
        win = [g for g in gaps if start + 0.3 * limit < g[0] <= start + limit]
        wide = [g for g in win if g[1] >= 0.2 * h]
        cands = wide or win
        cut = max(cands, key=lambda g: g[0])[0] if cands else start + limit
        pieces.append(img[:, start:cut])
        start = cut
    pieces.append(img[:, start:])
    return pieces


def _crop(img: np.ndarray, box, pad: int = 3) -> np.ndarray:
    pts = np.array(box, np.float32)
    w = int(max(np.linalg.norm(pts[0] - pts[1]), np.linalg.norm(pts[2] - pts[3])))
    h = int(max(np.linalg.norm(pts[0] - pts[3]), np.linalg.norm(pts[1] - pts[2])))
    dst = np.array([[pad, pad], [w + pad, pad], [w + pad, h + pad], [pad, h + pad]], np.float32)
    M = cv2.getPerspectiveTransform(pts, dst)
    out = cv2.warpPerspective(img, M, (w + 2 * pad, h + 2 * pad), borderMode=cv2.BORDER_REPLICATE)
    if out.shape[0] > 1.5 * out.shape[1]:  # vertical text box
        out = cv2.rotate(out, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return out


def _layout(boxes, texts) -> str:
    """Group recognized boxes into lines (top-to-bottom, left-to-right) and paragraphs."""
    items = []
    for b, t in zip(boxes, texts):
        if not t:
            continue
        b = np.array(b)
        items.append([b[:, 1].min(), b[:, 1].max(), b[:, 0].min(), b[:, 0].max(), t])
    if not items:
        return ""
    items.sort(key=lambda it: (it[0] + it[1]) / 2)
    lines: list[list] = []
    for it in items:
        cy = (it[0] + it[1]) / 2
        if lines:
            cur = lines[-1]
            ly = np.mean([(c[0] + c[1]) / 2 for c in cur])
            lh = np.mean([c[1] - c[0] for c in cur])
            if abs(cy - ly) < 0.5 * lh:
                cur.append(it)
                continue
        lines.append([it])
    rows = []
    for ln in lines:
        ln.sort(key=lambda c: c[2])
        rows.append((min(c[0] for c in ln), max(c[1] for c in ln), ln[0][2], max(c[3] for c in ln),
                     "   ".join(c[4] for c in ln)))
    height = float(np.median([r[1] - r[0] for r in rows]))
    gaps = [b[0] - a[1] for a, b in zip(rows, rows[1:])]
    med_gap = float(np.median(gaps)) if gaps else 0.0
    left = float(np.percentile([r[2] for r in rows], 10))
    right = float(np.percentile([r[3] for r in rows], 90))
    paras, cur = [], [rows[0]]
    for prev, r in zip(rows, rows[1:]):
        gap = r[0] - prev[1]
        new_para = (
            gap > max(1.6 * med_gap, med_gap + 0.5 * height)  # extra vertical space
            or abs(r[2] - prev[2]) > 2.5 * height and r[2] > left + 2.5 * height  # indent change
            or prev[3] < right - 0.25 * (right - left)  # previous line ends early
            or _HEADING.match(r[4]) is not None  # "Điều 2.", "1.2.", "Article 5", "-", "a)"
        )
        if new_para:
            paras.append(cur)
            cur = []
        cur.append(r)
    paras.append(cur)
    return "\n\n".join(join_lines([r[4] for r in p]) for p in paras)


class VietOCREngine:
    """Full page OCR: detection + recognition. Thread-safe."""

    def __init__(self, threads: int = 0):
        from rapidocr_onnxruntime import RapidOCR

        self.det = RapidOCR(det_limit_side_len=int(os.environ.get("OCRVIET_DET_SIDE", "960")), det_limit_type="min", intra_op_num_threads=threads or -1)
        self.rec = VietOCRRecognizer(threads)
        self._lock = threading.Lock()

    def ocr_image(self, img: np.ndarray) -> str:
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        boxes, _ = self.det(img, use_det=True, use_cls=False, use_rec=False)
        if not boxes:
            return ""
        crops, owner = [], []
        for i, b in enumerate(boxes):
            for piece in _split_long(_crop(img, b)):
                crops.append(piece)
                owner.append(i)
        texts = self.rec.recognize(crops)
        joined = [[] for _ in boxes]
        for i, t in zip(owner, texts):
            if t:
                joined[i].append(t)
        return _layout(boxes, [" ".join(j) for j in joined])
