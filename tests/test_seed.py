import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_seed_builds_a_labelled_demo_organization():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "seed_demo.py")], cwd=ROOT, env=os.environ.copy(),
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr
    summary = json.loads(r.stdout)
    assert summary["organization"].startswith("DEMO") and summary["documents"] == 25
    assert summary["model"].get("version") == 1 and summary["model"].get("active") is True
    assert summary["status_counts"].get("failed", 0) <= 5
