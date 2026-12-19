"""Write docs/openapi.json and docs/api-endpoints.md from the application's OpenAPI schema."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402

PUBLIC = {"/api/v1/auth/login", "/api/v1/auth/register", "/health/live", "/health/ready", "/api/v1/auth/password-reset", "/api/v1/auth/password-reset/confirm"}


def main():
    spec = app.openapi()
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "openapi.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    rows = [
        "# API endpoints",
        "",
        "Generated from the OpenAPI schema by `scripts/export_openapi.py`. Business routes live under `/api/v1`. "
        "Send the token from `POST /api/v1/auth/login` in the `Authorization: Bearer` header. Interactive "
        "documentation is served at `/docs`.",
        "",
        "| Method | Path | Summary | Access |",
        "|---|---|---|---|",
    ]
    count = 0
    for path in sorted(spec["paths"]):
        for method, op in spec["paths"][path].items():
            if method not in {"get", "post", "put", "delete"}:
                continue
            access = "public" if path in PUBLIC else "bearer token"
            rows.append(f"| {method.upper()} | `{path}` | {op.get('summary', '')} | {access} |")
            count += 1
    (docs / "api-endpoints.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"Wrote {count} operations to docs/api-endpoints.md")


if __name__ == "__main__":
    main()
