"""The evaluation harness. Its numbers here come from the synthetic demo files, so they only check the harness."""
import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_harness_reports_routing_and_confusion_on_a_labelled_csv(tmp_path):
    manifest = json.loads((ROOT / "sample_documents" / "manifest.json").read_text())
    rows = [m for m in manifest if m["format"] == "txt"]
    csv_path = tmp_path / "labels.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["file", "label"])
        for m in rows:
            writer.writerow([str(ROOT / "sample_documents" / m["file"]), m["label"]])
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "evaluate.py"), str(csv_path)],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    report = json.loads(r.stdout)
    assert report["documents"] == len(rows) == 5
    assert 0.0 <= report["accuracy"] <= 1.0
    assert sum(report["routing"].values()) == 5
    assert sum(c["count"] for c in report["confusion"]) == 5
    assert report["errors"] == []


def test_harness_rejects_a_csv_without_labels(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("filename,category\na.txt,Invoice\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "evaluate.py"), str(bad)],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode != 0 and "file and label" in r.stderr
