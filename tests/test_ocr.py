import io
import shutil

import pymupdf as fitz
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app import ml, ocr
from app.main import app

client = TestClient(app)
needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")


def font(size):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def scan_png(lines, width=1400):
    img = Image.new("L", (width, 120 + 70 * len(lines)), color=255)
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((60, 50 + 70 * i), line, fill=0, font=font(40))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_preprocess_upscales_small_scans_and_binarizes():
    out = ocr.preprocess(scan_png(["SMALL"], width=600))
    assert out.shape[1] >= 1200
    assert set(np.unique(out).tolist()) <= {0, 255}


def test_missing_tesseract_gives_a_clear_error(monkeypatch):
    monkeypatch.setattr(ocr.shutil, "which", lambda name: None)
    with pytest.raises(ocr.OCRUnavailable, match="not installed"):
        ocr.ocr_image(scan_png(["INVOICE"]))


@needs_tesseract
def test_ocr_reads_a_scanned_image():
    text = ocr.ocr_image(scan_png(["INVOICE 1042", "AMOUNT DUE 500 USD"])).upper()
    assert "INVOICE" in text and "1042" in text and "500" in text


@needs_tesseract
def test_scanned_pdf_pages_are_ocred():
    pdf = fitz.open()
    page = pdf.new_page(width=595, height=842)
    page.insert_image(fitz.Rect(40, 40, 555, 300), stream=scan_png(["CLAIM FORM", "CLAIM NUMBER 0931"]))
    text = ml.extract_text("pdf", pdf.tobytes()).upper()
    assert "[PAGE 1]" in text and "CLAIM" in text and "0931" in text


@needs_tesseract
def test_scanned_invoice_image_is_classified_end_to_end():
    r = client.post("/api/v1/auth/register", json={"org_name": "Scan Co", "email": "scan-admin@scan.test", "password": "correct-horse-1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    scan = scan_png(["INVOICE 1042", "AMOUNT DUE 500 USD", "DUE DATE 30 NOVEMBER 2026"])
    doc = client.post("/api/v1/documents", headers=headers, files={"file": ("scan.png", scan, "image/png")}).json()
    assert doc["status"] == "auto" and doc["label"] == "Invoice" and doc["method"] == "L0"
