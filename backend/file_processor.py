"""
Turns an uploaded file into what the extraction pipeline and the review screen need:

* `text`  – the document's text (per page for PDFs), used as extra context for Claude
            and, for text-only formats, shown in the review screen;
* `pages` – page images (PNG/JPEG bytes) for PDFs and images. These exact images are
            sent to Claude and stored for the review screen, so the boxes Claude returns
            line up with what the user sees.
"""
import io
import logging
from typing import List, Optional, Tuple, TypedDict

import docx
import pymupdf
from PIL import Image, ImageOps

logger = logging.getLogger("invoice_reader.file_processor")

MAX_PDF_PAGES = 30
RENDER_DPI = 150
MAX_IMAGE_SIDE = 2000             # px, longest side sent to Claude / stored
MAX_IMAGE_BYTES = 4 * 1024 * 1024  # stay under the API's per-image limit

TEXT_EXTENSIONS = {"txt", "csv"}
IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
SUPPORTED_EXTENSIONS = {"pdf", "docx"} | TEXT_EXTENSIONS | IMAGE_EXTENSIONS


class PageImage(TypedDict):
    media_type: str
    data: bytes
    width: int
    height: int


# A word on a page: (x0, y0, x1, y1, text), coordinates normalized 0..1 from the top-left.
Word = Tuple[float, float, float, float, str]


class ProcessedFile(TypedDict, total=False):
    file_type: str
    kind: str                 # "pages" (visual) or "text"
    text: Optional[str]
    pages: List[PageImage]
    words: List[List[Word]]   # per page, PDFs only; used to snap Claude's boxes to exact positions


class UnsupportedFileError(ValueError):
    pass


def _encode_image(img: Image.Image) -> PageImage:
    img = ImageOps.exif_transpose(img)
    if max(img.size) > MAX_IMAGE_SIDE:
        img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    media_type = "image/png"
    if buf.tell() > MAX_IMAGE_BYTES:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=85)
        media_type = "image/jpeg"
    return {"media_type": media_type, "data": buf.getvalue(), "width": img.width, "height": img.height}


def _page_words(page) -> List[Word]:
    """Word boxes in the same frame as the rendered page image (page rotation applied)."""
    w, h = page.rect.width, page.rect.height
    if not w or not h:
        return []
    matrix = page.rotation_matrix
    out: List[Word] = []
    for x0, y0, x1, y1, text, *_ in page.get_text("words", sort=True):
        r = pymupdf.Rect(x0, y0, x1, y1) * matrix
        out.append((r.x0 / w, r.y0 / h, r.x1 / w, r.y1 / h, text))
    return out


def _process_pdf(file_bytes: bytes) -> ProcessedFile:
    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as e:
        raise UnsupportedFileError(f"Could not open PDF: {e}")

    with doc:
        if doc.needs_pass:
            raise UnsupportedFileError("PDF is password-protected.")
        if doc.page_count == 0:
            raise UnsupportedFileError("PDF has no pages.")
        if doc.page_count > MAX_PDF_PAGES:
            raise UnsupportedFileError(
                f"PDF has {doc.page_count} pages; the maximum is {MAX_PDF_PAGES}. Split the file and upload the invoice pages only."
            )

        pages: List[PageImage] = []
        text_parts: List[str] = []
        words: List[List[Word]] = []
        for i, page in enumerate(doc, start=1):
            words.append(_page_words(page))
            page_text = page.get_text("text").strip()
            if page_text:
                text_parts.append(f"--- Page {i} ---\n{page_text}")
            pix = page.get_pixmap(dpi=RENDER_DPI)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            pages.append(_encode_image(img))

    return {
        "file_type": "pdf",
        "kind": "pages",
        "text": "\n\n".join(text_parts) or None,   # None => scanned PDF; Claude reads the images
        "pages": pages,
        "words": words,
    }


def _process_image(file_bytes: bytes, ext: str) -> ProcessedFile:
    try:
        img = Image.open(io.BytesIO(file_bytes))
        img.load()
    except Exception as e:
        raise UnsupportedFileError(f"Could not read image: {e}")
    return {"file_type": ext, "kind": "pages", "text": None, "pages": [_encode_image(img)]}


def _process_docx(file_bytes: bytes) -> ProcessedFile:
    try:
        document = docx.Document(io.BytesIO(file_bytes))
    except Exception as e:
        raise UnsupportedFileError(f"Could not read DOCX: {e}")
    lines = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text for cell in row.cells))
    return {"file_type": "docx", "kind": "text", "text": "\n".join(lines), "pages": []}


def _process_text(file_bytes: bytes, ext: str) -> ProcessedFile:
    try:
        text = file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = file_bytes.decode("latin-1", errors="ignore")
    return {"file_type": ext, "kind": "text", "text": text, "pages": []}


def process_file(file_bytes: bytes, filename: str) -> ProcessedFile:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFileError(f"Unsupported file type: {ext or 'unknown'}")

    if ext == "pdf":
        return _process_pdf(file_bytes)
    if ext in IMAGE_EXTENSIONS:
        return _process_image(file_bytes, ext)
    if ext == "docx":
        return _process_docx(file_bytes)
    return _process_text(file_bytes, ext)
