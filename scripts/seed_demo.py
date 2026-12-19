"""Create a demo organization with labelled synthetic documents, reviewer decisions and an approved model.

Run after `alembic upgrade head`. Every document is synthetic. The organization is named "DEMO (synthetic data)".
Usage: python scripts/seed_demo.py [--samples sample_documents]
The generated passwords are printed once. Save them, or delete the demo organization.
"""
import argparse
import json
import secrets
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.models import SessionLocal, User  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.services import (  # noqa: E402
    activate_model_version, create_organization, record_review, run_processing_job, store_upload, train_tenant_model,
)
from app.tenancy import apply_tenant  # noqa: E402

ORG = "DEMO (synthetic data)"
ADMIN_EMAIL = "demo-admin@example.test"
REVIEWER_EMAIL = "demo-reviewer@example.test"
TEXT_FORMATS = {"txt", "docx", "native-pdf"}  # reviewers spot-check these; scanned files stay in the queue


def seed(samples_dir):
    manifest = json.loads((samples_dir / "manifest.json").read_text(encoding="utf-8"))
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == ADMIN_EMAIL)) is not None:
            raise SystemExit("Demo data already exists in this database.")
        admin_password = secrets.token_urlsafe(12)
        reviewer_password = secrets.token_urlsafe(12)
        tenant, admin = create_organization(db, ORG, ADMIN_EMAIL, admin_password)
        apply_tenant(db, tenant.id)
        reviewer = User(tenant_id=tenant.id, email=REVIEWER_EMAIL,
                        password_hash=hash_password(reviewer_password), role="reviewer")
        db.add(reviewer)
        db.commit()

        processed = []  # (document, manifest item, status straight after automatic classification)
        for item in manifest:
            doc, job, _ = store_upload(db, admin, item["file"], (samples_dir / item["file"]).read_bytes())
            if job is not None:
                run_processing_job(db, job.id)
            processed.append((doc, item, doc.status))

        for doc, item, status in processed:
            if status in ("review", "unknown"):
                record_review(db, doc, reviewer, item["label"], "Confirmed by the demo reviewer")
            elif status == "auto" and item["format"] in TEXT_FORMATS:
                record_review(db, doc, reviewer, doc.label, "Spot check: approved")
        db.commit()

        try:
            trained = train_tenant_model(db, tenant.id, admin.id)
            activate_model_version(db, tenant.id, trained["version"], admin.id)  # an administrator approves it
            model = {"version": trained["version"], "active": True, "trained_on": trained["metrics"]["trained_on"],
                     "holdout_accuracy": trained["metrics"]["accuracy"]}
        except ValueError as e:
            model = {"error": str(e)}

        auto = [(doc, item) for doc, item, status in processed if status == "auto"]
        correct = sum(1 for doc, item in auto if doc.label == item["label"])
        return {
            "organization": ORG,
            "documents": len(processed),
            "automatic_counts": dict(Counter(status for _, _, status in processed)),
            "status_counts": dict(Counter(doc.status for doc, _, _ in processed)),
            "auto_accepted": len(auto),
            "auto_correct": correct,
            "auto_precision_on_demo_samples": round(correct / len(auto), 3) if auto else None,
            "model": model,
            "credentials": {"admin_email": ADMIN_EMAIL, "admin_password": admin_password,
                            "reviewer_email": REVIEWER_EMAIL, "reviewer_password": reviewer_password},
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples", default=str(ROOT / "sample_documents"))
    args = parser.parse_args()
    print(json.dumps(seed(Path(args.samples)), indent=2))


if __name__ == "__main__":
    main()
