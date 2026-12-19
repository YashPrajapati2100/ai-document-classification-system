# Synthetic demo documents

Every file here is invented for testing. None of it is a real person's data or a real organization's document. Each
file starts with the line `DEMO SAMPLE - SYNTHETIC DATA - NOT A REAL DOCUMENT`.

There are 25 files: five categories, each in five formats. `manifest.json` gives the expected label of every file.

| Format | Files | Notes |
|---|---|---|
| `txt` | 5 | Plain text |
| `docx` | 5 | Word document with a heading and paragraphs |
| `native-pdf` | 5 | PDF with a text layer |
| `scan-png` | 5 | Image of the text with no text layer; needs Tesseract |
| `scan-pdf` | 5 | PDF whose only content is an image of the text; needs Tesseract |

Categories: Invoice, Contract, KYC Document, Bank Statement, Claim Form.

Regenerate the files with `python scripts/make_samples.py`. Load them into a database with
`python scripts/seed_demo.py`, which creates the organization "DEMO (synthetic data)". Measured results are in
`docs/benchmarks.md`.
