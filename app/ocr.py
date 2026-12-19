import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from app import config


class OCRUnavailable(RuntimeError):
    """Tesseract is missing or failed. The message is safe to show to users."""


def tesseract_available():
    return shutil.which("tesseract") is not None


def preprocess(data: bytes) -> np.ndarray:
    """Grayscale, upscale small scans, denoise, and binarize with Otsu thresholding."""
    img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError("The image could not be decoded")
    if img.shape[1] < 1200:  # Tesseract works best on roughly 300 dpi text, so upscale small scans
        scale = 1200 / img.shape[1]
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    img = cv2.medianBlur(img, 3)
    _, img = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return img


def ocr_image(data: bytes, lang: str = "eng") -> str:
    if not tesseract_available():
        raise OCRUnavailable("Tesseract OCR is not installed. On Ubuntu: sudo apt install tesseract-ocr tesseract-ocr-eng")
    processed = preprocess(data)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "page.png"
        cv2.imwrite(str(src), processed)
        try:
            result = subprocess.run(["tesseract", str(src), "stdout", "-l", lang, "--psm", "6"],
                                    capture_output=True, text=True, timeout=config.OCR_TIMEOUT_SECONDS, check=False)
        except subprocess.TimeoutExpired:
            raise OCRUnavailable("OCR timed out. Try a smaller or clearer scan.")
    if result.returncode != 0:
        raise OCRUnavailable(f"Tesseract failed: {result.stderr.strip()[:200]}")
    return result.stdout.strip()


def ocr_pdf_page(page, dpi: int = 200) -> str:
    return ocr_image(page.get_pixmap(dpi=dpi).tobytes("png"))
