import pymupdf
import pytest

from app.error_codes import ServiceError
from app.infrastructure.parsing import parse_chunks


def make_pdf(path, texts):
    with pymupdf.open() as pdf:
        for text in texts:
            page = pdf.new_page()
            page.insert_textbox(pymupdf.Rect(50, 50, 520, 750), text)
        pdf.save(path)


def test_pdf_direct_text_split_preserves_page(tmp_path):
    path = tmp_path / "source.pdf"
    make_pdf(path, ["alpha graph text " * 20, "beta second page"])
    chunks = parse_chunks(path, 100, 10)
    assert len(chunks) > 2
    assert {chunk["page"] for chunk in chunks} == {1, 2}
    assert all(len(chunk["text"]) <= 100 for chunk in chunks)
    assert all("beta" not in chunk["text"] for chunk in chunks if chunk["page"] == 1)
    assert "beta second page" in next(chunk["text"] for chunk in chunks if chunk["page"] == 2)


def test_image_only_and_encrypted_pdf_report_explicit_error(tmp_path):
    image_only = tmp_path / "image-only.pdf"
    protected = tmp_path / "protected.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page()
        page = pdf.new_page()
        image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 10, 10), False)
        image.clear_with(128)
        page.insert_image(pymupdf.Rect(10, 10, 50, 50), pixmap=image)
        pdf.save(image_only)
        pdf.save(protected, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="password")
    with pytest.raises(ServiceError) as caught:
        parse_chunks(image_only)
    assert caught.value.code == 40007
    with pytest.raises(ServiceError) as caught:
        parse_chunks(protected)
    assert caught.value.code == 40006


def test_pdf_joins_line_end_hyphens_without_mixing_columns(tmp_path):
    path = tmp_path / "columns.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((40, 60), "The study intro-\nduced new content.")
        page.insert_text((330, 60), "Right column.")
        pdf.save(path)
    assert parse_chunks(path) == [
        {"page": 1, "text": "The study introduced new content.\nRight column."}
    ]


def test_text_bom_gb18030_and_corrupt_pdf(tmp_path):
    path = tmp_path / "notes.txt"
    for encoding in ("utf-8-sig", "gb18030"):
        path.write_text("课程知识与检索", encoding=encoding)
        assert parse_chunks(path)[0] == {"page": None, "text": "课程知识与检索"}
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a PDF")
    with pytest.raises(ServiceError) as caught:
        parse_chunks(broken)
    assert caught.value.code == 40006
