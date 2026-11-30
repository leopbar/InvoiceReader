"""
Tests for backend.file_processor — PDF rendering, images, DOCX and text handling.
"""
import io

import docx
import pymupdf
import pytest
from PIL import Image

from backend.file_processor import process_file, UnsupportedFileError, MAX_PDF_PAGES, MAX_IMAGE_SIDE


def _pdf(pages_text):
    doc = pymupdf.open()
    for t in pages_text:
        page = doc.new_page()
        if t:
            page.insert_text((72, 72), t)
    data = doc.tobytes()
    doc.close()
    return data


class TestPDF:
    def test_text_pdf(self):
        result = process_file(_pdf(["Invoice INV-1", "Total 5.00"]), "a.pdf")
        assert result["kind"] == "pages"
        assert len(result["pages"]) == 2
        assert result["pages"][0]["media_type"] in ("image/png", "image/jpeg")
        assert "--- Page 1 ---\nInvoice INV-1" in result["text"]
        assert "--- Page 2 ---\nTotal 5.00" in result["text"]

    def test_scanned_pdf_has_no_text_but_has_pages(self):
        result = process_file(_pdf([""]), "scan.pdf")
        assert result["text"] is None
        assert len(result["pages"]) == 1

    def test_invalid_pdf(self):
        with pytest.raises(UnsupportedFileError):
            process_file(b"not a pdf", "bad.pdf")

    def test_too_many_pages(self):
        with pytest.raises(UnsupportedFileError, match="maximum"):
            process_file(_pdf([""] * (MAX_PDF_PAGES + 1)), "long.pdf")


class TestImages:
    def _img(self, size, fmt):
        buf = io.BytesIO()
        Image.new("RGB", size, "white").save(buf, format=fmt)
        return buf.getvalue()

    def test_png(self):
        result = process_file(self._img((300, 200), "PNG"), "x.PNG")
        assert result["file_type"] == "png"
        assert result["pages"][0]["width"] == 300

    def test_large_jpeg_is_downscaled(self):
        result = process_file(self._img((4000, 3000), "JPEG"), "photo.jpg")
        page = result["pages"][0]
        assert max(page["width"], page["height"]) == MAX_IMAGE_SIDE

    def test_corrupt_image(self):
        with pytest.raises(UnsupportedFileError):
            process_file(b"nope", "x.png")


def test_docx():
    d = docx.Document()
    d.add_paragraph("Invoice INV-9")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Widget", "5.00"
    buf = io.BytesIO()
    d.save(buf)
    result = process_file(buf.getvalue(), "a.docx")
    assert result["kind"] == "text"
    assert "Invoice INV-9" in result["text"]
    assert "Widget | 5.00" in result["text"]


def test_txt_latin1_fallback():
    result = process_file("Preço 5,00".encode("latin-1"), "a.txt")
    assert result["text"] == "Preço 5,00"


def test_unsupported():
    with pytest.raises(UnsupportedFileError):
        process_file(b"x", "a.exe")
