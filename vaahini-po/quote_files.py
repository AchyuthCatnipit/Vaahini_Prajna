"""Prajna step 2: read supplier quotation files (PDF, Excel, CSV, photo) so the AI can extract them.

PDF with real text -> text        Scanned PDF / photo -> image for the vision model
Excel / CSV        -> rows as text
"""
import csv
import io
import re
from pathlib import Path

import pymupdf as fitz  # PyMuPDF
from openpyxl import load_workbook

SUPPORTED = {".pdf", ".xlsx", ".xlsm", ".csv", ".png", ".jpg", ".jpeg"}
MAX_FILE_MB = 10
MAX_PAGES = 5          # scanned pages sent to the AI per file
MAX_IMAGES = 8         # images sent to the AI per quotation
MAX_ROWS = 300         # Excel / CSV rows read per sheet
MAX_CHARS = 20000      # text sent to the AI per file
MIN_PAGE_TEXT = 40     # fewer characters than this on a PDF page = treat it as scanned


def safe_name(name):
    """File names come from outside: keep only the name itself, without folders or odd characters."""
    base = re.split(r"[\\/]", str(name or ""))[-1]
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")
    return base[-100:] or "attachment"


def _read_pdf(path):
    texts, images, scanned = [], [], 0
    try:
        pdf = fitz.open(path)
    except Exception:
        raise ValueError("damaged, or not a real PDF") from None
    with pdf as doc:
        if doc.needs_pass:
            raise ValueError("the PDF is password protected")
        pages = len(doc)
        for page in doc:
            text = page.get_text("text", sort=True).strip()
            if len(text) >= MIN_PAGE_TEXT:
                texts.append(text)
            else:
                scanned += 1
                if len(images) < MAX_PAGES:
                    images.append(("png", page.get_pixmap(dpi=150).tobytes("png")))
    how = f"PDF, {pages} page(s)" + (f", {scanned} scanned" if scanned else "")
    if scanned > len(images):
        how += f", only the first {len(images)} scanned pages read"
    return "\n".join(texts), images, how


def _rows_text(rows):
    out = []
    for i, values in enumerate(rows):
        if i >= MAX_ROWS:
            out.append(f"(only the first {MAX_ROWS} rows are shown)")
            break
        cells = ["" if v is None else str(v).strip() for v in values]
        if any(cells):
            out.append(" | ".join(cells).strip(" |"))
    return "\n".join(out)


def _read_excel(path):
    wb = load_workbook(path, data_only=True)
    parts = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        text = _rows_text(ws.iter_rows(values_only=True))
        if text:
            parts.append(f"[Sheet: {ws.title}]\n{text}")
    wb.close()
    return "\n".join(parts), [], f"Excel, {len(parts)} sheet(s)"


def _read_csv(path):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    return _rows_text(csv.reader(io.StringIO(text))), [], "CSV"


def read_quote_files(folder):
    """Read every file in the folder. One bad file never stops the others.
    Returns {"text": str, "images": [(format, bytes)], "files": [{"name", "ok", "info"}]}"""
    folder = Path(folder)
    text, images, files = [], [], []
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if not path.is_file():
            continue
        ext = path.suffix.lower()
        try:
            if ext not in SUPPORTED:
                raise ValueError(f"file type {ext or '(none)'} is not supported")
            if path.stat().st_size > MAX_FILE_MB * 1024 * 1024:
                raise ValueError(f"larger than {MAX_FILE_MB} MB")
            if ext == ".pdf":
                t, imgs, how = _read_pdf(path)
            elif ext in (".xlsx", ".xlsm"):
                t, imgs, how = _read_excel(path)
            elif ext == ".csv":
                t, imgs, how = _read_csv(path)
            else:
                t, imgs, how = "", [("png" if ext == ".png" else "jpeg", path.read_bytes())], "photo"
            if not t.strip() and not imgs:
                raise ValueError("the file is empty")
            room = MAX_IMAGES - len(images)
            if len(imgs) > room:
                imgs = imgs[:max(room, 0)]
                how += ", some images skipped"
            if len(t) > MAX_CHARS:
                t = t[:MAX_CHARS]
                how += ", long text shortened"
            if t.strip():
                text.append(f"=== File: {path.name} ===\n{t}")
            images += imgs
            files.append({"name": path.name, "ok": True, "info": how})
        except Exception as e:
            files.append({"name": path.name, "ok": False, "info": str(e)[:150]})
    return {"text": "\n\n".join(text), "images": images, "files": files}
