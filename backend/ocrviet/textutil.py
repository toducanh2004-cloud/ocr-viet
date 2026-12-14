"""Shared text helpers: Vietnamese detection and paragraph reflow."""
import re
import unicodedata

# Start of a numbered clause / list item: "Điều 2.", "1.2.", "Article 5", "-", "a)", "(iv)"
HEADING = re.compile(r"^\s*(Điều|ĐIỀU|Chương|CHƯƠNG|Mục|MỤC|Phần|PHẦN|Article|ARTICLE|Clause|CLAUSE|Section|SECTION|Appendix|APPENDIX)\s+\w+"
                      r"|^\s*(\d+(\.\d+)*\.?|[a-zđ]\)|\([a-zđivx]+\)|[-•●▪–])\s+\S")


# Combining marks used by Vietnamese letters (tones, breve, circumflex, horn) plus đ.
_VI_MARKS = {"\u0300", "\u0301", "\u0303", "\u0309", "\u0323", "\u0306", "\u0302", "\u031b"}


def vietnamese_ratio(text: str) -> float:
    letters = vi = 0
    for ch in text:
        if not ch.isalpha():
            continue
        letters += 1
        if ch in "đĐ" or any(c in _VI_MARKS for c in unicodedata.normalize("NFD", ch)):
            vi += 1
    return vi / letters if letters else 0.0


_VI_COMMON = {"của", "và", "các", "được", "trong", "này", "với", "cho", "không", "những", "theo", "là", "có",
              "một", "người", "đã", "về", "từ", "khi", "để", "bên", "hợp", "đồng", "ngày", "tháng", "năm", "điều"}


def is_vietnamese(text: str, threshold: float = 0.04) -> bool:
    """Vietnamese page: enough Vietnamese letters AND real common Vietnamese words
    (OCR noise on dotted form lines can produce stray accented letters)."""
    if vietnamese_ratio(text) < threshold:
        return False
    words = [w.strip(".,;:()\"'").lower() for w in text.split()]
    hits = sum(1 for w in words if w in _VI_COMMON)
    return hits >= 3 or (len(words) < 15 and hits >= 1)


def join_lines(lines: list[str]) -> str:
    """Reflow the lines of one paragraph into a single line, keeping exact words."""
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if not out:
            out = ln
        elif re.search(r"[A-Za-zÀ-ỹ]-$", out) and not out.endswith(" -"):
            out += ln  # word split by a hyphen at line end: "sub-" + "Article"
        else:
            out += " " + ln
    return out


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u00ad", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
