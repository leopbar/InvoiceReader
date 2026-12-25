"""Less common files: rotated or locked PDFs, phone photos, transparency, tables in Word."""
import io

import docx
import pymupdf
import pytest
from PIL import Image

from backend.extraction.box_snapping import find_candidates
from backend.file_processor import UnsupportedFileError, process_file


def _pdf(rotation=0, **save_options) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((60, 80), "Total 540.00")
    page.set_rotation(rotation)
    return doc.tobytes(**save_options)


def _image(fmt, mode="RGB", size=(40, 20), **options) -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size).save(buf, fmt, **options)
    return buf.getvalue()


def test_password_protected_pdf():
    locked = _pdf(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    with pytest.raises(UnsupportedFileError, match="password"):
        process_file(locked, "locked.pdf")


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_words_line_up_with_the_page_image(rotation):
    out = process_file(_pdf(rotation), "a.pdf")
    page = out["pages"][0]
    (box,) = find_candidates(out["words"][0], "540.00")
    assert 0 <= box["x0"] < box["x1"] <= 1 and 0 <= box["y0"] < box["y1"] <= 1
    # there is ink inside the box and none in the mirrored place
    img = Image.open(io.BytesIO(page["data"])).convert("L")
    area = lambda x0, y0, x1, y1: img.crop((int(x0 * img.width), int(y0 * img.height), int(x1 * img.width), int(y1 * img.height)))
    assert area(box["x0"], box["y0"], box["x1"], box["y1"]).getextrema()[0] < 128
    assert area(1 - box["x1"], 1 - box["y1"], 1 - box["x0"], 1 - box["y0"]).getextrema()[0] > 200


def test_phone_photo_is_turned_upright():
    exif = Image.Exif()
    exif[0x0112] = 6                    # taken with the phone on its side
    page = process_file(_image("JPEG", exif=exif), "photo.JPG")["pages"][0]
    assert (page["width"], page["height"]) == (20, 40)


@pytest.mark.parametrize("fmt, mode, name", [("PNG", "RGBA", "a.png"), ("PNG", "P", "b.png"), ("WEBP", "RGB", "c.webp"),
                                             ("JPEG", "CMYK", "d.jpeg")])
def test_image_modes(fmt, mode, name):
    page = process_file(_image(fmt, mode), name)["pages"][0]
    assert Image.open(io.BytesIO(page["data"])).mode in ("RGB", "L")


def test_docx_tables_are_read():
    document = docx.Document()
    document.add_paragraph("Nota fiscal 7")
    row = document.add_table(rows=1, cols=2).rows[0]
    row.cells[0].text, row.cells[1].text = "Serviço", "100,00"
    buf = io.BytesIO()
    document.save(buf)
    assert process_file(buf.getvalue(), "nota.docx")["text"] == "Nota fiscal 7\nServiço | 100,00"


@pytest.mark.parametrize("name", ["fake.docx", "fake.pdf", "fake.png"])
def test_content_that_does_not_match_the_extension(name):
    with pytest.raises(UnsupportedFileError):
        process_file(b"plain text", name)


@pytest.mark.parametrize("name", ["noextension", "archive.zip", ".pdf.exe"])
def test_unknown_extensions(name):
    with pytest.raises(UnsupportedFileError, match="Unsupported"):
        process_file(b"x", name)
