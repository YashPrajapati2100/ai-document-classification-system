"""Measure the classifier on a labelled set of files that you supply.

Input: a CSV with two columns, file and label. Relative file paths are resolved from the CSV's folder. Labels must be
category names (DEFAULT_CATEGORIES) or Other. Output: JSON with accuracy, routing counts, the precision and coverage
of automatic routing under each category's own threshold, and a confusion table.

Only real, labelled documents from your own collection give evidence about accuracy. The synthetic files in
sample_documents/ exist to test this harness. Results on them say nothing about production documents.

Usage:
  python scripts/evaluate.py labels.csv
  python scripts/evaluate.py labels.csv --model-artifact path/to/v1.joblib --model-sha256 <hash>
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.ml import DEFAULT_CATEGORIES, classify, extract_text, load_artifact, sniff  # noqa: E402


def evaluate(rows, model=None, categories=DEFAULT_CATEGORIES):
    results, errors = [], []
    for path, label in rows:
        try:
            data = path.read_bytes()
            kind = sniff(data, path.name)
            text = extract_text(kind, data)
            final, _ = classify(text, path.name, categories, model, None)
        except Exception as e:  # an unreadable file counts as wrong, and is listed
            errors.append({"file": str(path), "error": type(e).__name__})
            results.append({"label": label, "predicted": "", "route": "error"})
            continue
        results.append({"label": label, "predicted": final.label, "route": final.route})
    n = len(results)
    correct = sum(r["predicted"] == r["label"] for r in results)
    auto = [r for r in results if r["route"] == "auto"]
    auto_correct = sum(r["predicted"] == r["label"] for r in auto)
    return {
        "documents": n,
        "accuracy": round(correct / n, 4) if n else None,
        "routing": dict(Counter(r["route"] for r in results)),
        "auto_routed": len(auto),
        "auto_precision": round(auto_correct / len(auto), 4) if auto else None,
        "auto_coverage": round(len(auto) / n, 4) if n else None,
        "confusion": [{"label": k[0], "predicted": k[1], "count": v}
                      for k, v in sorted(Counter((r["label"], r["predicted"]) for r in results).items())],
        "errors": errors,
        "note": "Accuracy is only meaningful on real, labelled documents from your own collection.",
    }


def load_rows(csv_path):
    base = Path(csv_path).resolve().parent
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not {"file", "label"} <= set(reader.fieldnames or []):
            raise SystemExit("The CSV needs two columns: file and label")
        rows = []
        for line in reader:
            path = Path(line["file"])
            rows.append((path if path.is_absolute() else base / path, line["label"].strip()))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv")
    parser.add_argument("--model-artifact")
    parser.add_argument("--model-sha256", default="")
    args = parser.parse_args()
    model = load_artifact(Path(args.model_artifact), args.model_sha256) if args.model_artifact else None
    print(json.dumps(evaluate(load_rows(args.csv), model), indent=2))


if __name__ == "__main__":
    main()
