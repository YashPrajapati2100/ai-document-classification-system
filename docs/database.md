# Database

PostgreSQL is the supported database. SQLite works for development and for the test suite. The schema is created by
Alembic migrations only. Set `DATABASE_URL` and run `alembic upgrade head`.

## Entity relationship diagram

```mermaid
erDiagram
    TENANTS ||--o{ USERS : employs
    TENANTS ||--o{ CATEGORIES : defines
    TENANTS ||--o{ DOCUMENTS : owns
    TENANTS ||--o{ MODEL_VERSIONS : trains
    TENANTS ||--o{ PROCESSING_JOBS : runs
    TENANTS ||--o{ FEEDBACK : collects
    TENANTS ||--o{ AUDIT_LOG : records
    USERS ||--o{ DOCUMENTS : uploads
    USERS ||--o{ FEEDBACK : gives
    USERS ||--o{ AUDIT_LOG : performs
    DOCUMENTS ||--o{ CLASSIFICATIONS : has
    DOCUMENTS ||--o{ FEEDBACK : receives
    DOCUMENTS ||--o{ PROCESSING_JOBS : processed_by

    TENANTS {
        int id PK
        string name
    }
    USERS {
        int id PK
        int tenant_id FK
        string email UK
        string password_hash
        string role
    }
    CATEGORIES {
        int id PK
        int tenant_id FK
        string name
        text keywords
        float auto_threshold
        float unknown_below
        bool always_review
    }
    DOCUMENTS {
        int id PK
        int tenant_id FK
        int uploaded_by FK
        string sha256
        string filename
        string storage_path
        text text
        string status
        string label
        float confidence
        string method
        string final_label
        int model_version
    }
    CLASSIFICATIONS {
        int id PK
        int document_id FK
        string method
        string label
        float confidence
        text detail
    }
    FEEDBACK {
        int id PK
        int tenant_id FK
        int document_id FK
        int reviewer_id FK
        string label
        text comment
    }
    PROCESSING_JOBS {
        int id PK
        int tenant_id FK
        int document_id FK
        string state
        int attempts
        text error
        datetime dispatched_at
        int dispatch_attempts
    }
    MODEL_VERSIONS {
        int id PK
        int tenant_id FK
        int version
        string artifact_sha256
        text metrics_json
        bool is_active
    }
    AUDIT_LOG {
        int id PK
        int tenant_id FK
        int user_id FK
        string action
        text detail
    }
```

## Constraints worth knowing

- `users.email` is unique across the installation.
- `documents` is unique on (`tenant_id`, `sha256`). This is what makes duplicate detection per tenant.
- `categories` is unique on (`tenant_id`, `name`).
- `model_versions` is unique on (`tenant_id`, `version`).
- Indexes exist on every `tenant_id` column and on `classifications.document_id`, `feedback.document_id` and
  `processing_jobs.document_id`.

## Migrations

- Revision `c7a1e2f9d001` adds dispatch tracking to `processing_jobs`. An existing database is upgraded with `alembic upgrade head`.
- The baseline revision is in `migrations/versions/`. Databases created by earlier development versions must be
  recreated, because they predate it.
- `tests/test_migrations.py` checks that the models and the migrations describe the same schema. Alembic's comparison ignores column types.
- On startup the API calls `init_db()`, which applies any pending migrations. In production, run it once as a separate step before
  starting the API and the workers, so that two processes don't migrate at the same time.
- Row-level security in PostgreSQL is not used yet. Tenant isolation is enforced in the application (see
  `docs/security.md`).
