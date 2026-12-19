"""Generate the synthetic demo documents in sample_documents/ and their manifest. Every value is invented."""
import io
import json
from pathlib import Path

import docx
import fitz
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sample_documents"
BANNER = "DEMO SAMPLE - SYNTHETIC DATA - NOT A REAL DOCUMENT"

CATEGORIES = {
    "invoice": ("Invoice", ["INVOICE 2026-0142", "Bill to: Northwind Traders", "Invoice number 2026-0142",
                            "Amount due: 1,250.00 USD", "Due date: 30 November 2026", "Subtotal 1,160.00   VAT 90.00"]),
    "contract": ("Contract", ["SERVICES AGREEMENT", "This agreement is made between Acme Ltd and Globex Corp.",
                              "The parties agree to the terms below.", "Governing law: England and Wales.",
                              "Signed for each party:"]),
    "kyc": ("KYC Document", ["Know your customer form", "Full name: Jane Doe", "Date of birth: 1984-03-02",
                             "Passport number: 512345678", "Proof of address: utility bill dated October 2026",
                             "Beneficial owner: Jane Doe, 100 percent"]),
    "bank-statement": ("Bank Statement", ["BANK STATEMENT", "Statement period: 1 October 2026 to 31 October 2026",
                                          "Account number: 00123456", "Opening balance: 2,400.00 USD",
                                          "Closing balance: 3,150.25 USD"]),
    "claim-form": ("Claim Form", ["CLAIM FORM", "Claim number: 0931", "Policy number: P-22817",
                                  "Incident date: 12 October 2026", "Reimbursement requested: 480.00 USD"]),
}
FORMATS = {"txt": "txt", "docx": "docx", "native-pdf": "pdf", "scan-png": "png", "scan-pdf": "pdf"}


def font(size):
    try:
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def render_scan(lines):
    """A page image of the text, as a scanner would produce it (no text layer)."""
    img = Image.new("L", (1400, 120 + 70 * len(lines)), color=255)
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((60, 50 + 70 * i), line, fill=0, font=font(40))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def write_docx(path, lines):
    doc = docx.Document()
    doc.add_paragraph(lines[0])
    doc.add_heading(lines[1], level=1)
    for line in lines[2:]:
        doc.add_paragraph(line)
    doc.save(path)


def write_native_pdf(path, lines):
    doc = fitz.open()
    page = doc.new_page()
    y = 60
    for line in lines:
        page.insert_text((60, y), line, fontsize=12)
        y += 20
    doc.save(path)
    doc.close()


def write_scanned_pdf(path, lines):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(fitz.Rect(40, 40, 555, 400), stream=render_scan(lines))
    doc.save(path)
    doc.close()


def main():
    OUT.mkdir(exist_ok=True)
    manifest = []
    for slug, (label, content) in CATEGORIES.items():
        lines = [BANNER, *content]
        for fmt, ext in FORMATS.items():
            name = f"{slug}-{fmt}.{ext}"
            path = OUT / name
            if fmt == "txt":
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            elif fmt == "docx":
                write_docx(path, lines)
            elif fmt == "native-pdf":
                write_native_pdf(path, lines)
            elif fmt == "scan-png":
                path.write_bytes(render_scan(lines))
            else:
                write_scanned_pdf(path, lines)
            manifest.append({"file": name, "label": label, "format": fmt})
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(manifest)} synthetic documents to {OUT}")


if __name__ == "__main__":
    main()
