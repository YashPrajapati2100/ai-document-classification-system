# Security

This page separates what is implemented from what is missing. Don't treat the system as hardened until the gaps at the end are closed or accepted for your data.

## Authentication

- Sign-in returns a JWT signed with HS256 using `JWT_SECRET`. Tokens last `JWT_TTL_MINUTES` (480 by default).
- Passwords are hashed with Argon2id (argon2-cffi defaults). Hashes created by the earlier PBKDF2-SHA256 scheme still verify, and they are upgraded to Argon2 at the next successful sign-in.
- Sign-in is throttled: after 10 failed attempts for an email address within 15 minutes, further attempts return HTTP 429. The counter is shared through Redis in production (`RATE_LIMIT_BACKEND=redis`).
- `ENVIRONMENT=production` refuses to start unless `JWT_SECRET` and `FILE_ENCRYPTION_KEY` are set.
- Logout (`POST /api/v1/auth/logout`) revokes every token issued before it, and clears the session cookies.

## Roles and permissions

The server checks the role on every operation.

| Ability | org_admin | document_manager | reviewer |
|---|---|---|---|
| Sign in; read documents, jobs and categories of their organization; download originals | yes | yes | yes |
| Upload documents (single and bulk); retry failed jobs | yes | yes | no |
| Review and correct classifications | yes | yes | yes |
| View analytics and model versions | yes | yes | no |
| Create, edit and delete categories | yes | no | no |
| Create users | yes | no | no |
| Train and activate model versions | yes | no | no |

## Tenant isolation

- The tenant comes from the verified token. Request bodies never choose it.
- Every query filters on the caller's tenant. A missing object and an object owned by another organization both return 404, so a caller can't tell which IDs exist elsewhere.
- Stored files sit under a tenant-specific prefix, and each tenant's encryption key is derived separately.
- Duplicate detection is per tenant. A global check would reveal that another organization holds the same file.
- Tests: `tests/test_isolation.py` attacks each object type from a second tenant, including lists, analytics and jobs. It also checks that every operation in the API schema rejects a request without a token. `tests/test_admin.py` checks that downloads hide other tenants' files, that files outside the tenant's storage are never served, and that reviewers can't edit the taxonomy. `tests/test_jobs.py` and `tests/test_workflow.py` cover jobs and model versions.

## Uploads

- Checked when the file arrives: an empty file is refused with 422, and a file larger than `MAX_UPLOAD_BYTES` (20 MB by default) is refused with 413. The stored name is the file's SHA-256 followed by a short alphanumeric extension (or `bin`). The client's file name is kept as metadata only and never becomes part of a path.
- Checked during processing, not at upload: PDF (`%PDF`), PNG, JPEG and DOCX (a ZIP container with a `.docx` name) must match their signatures. TXT, CSV, JSON and EML files must decode as UTF-8 and must not contain NUL bytes in their first 4 KB. Any other file type is refused during processing with "Unsupported file type". Such files are still stored, encrypted, before they are refused. Rejecting unsupported types at upload is a planned hardening step.

## Encryption of stored originals

- Each file is encrypted with AES-256-GCM. Each tenant's key is derived from `FILE_ENCRYPTION_KEY` with HKDF-SHA256.
- The storage reference is authenticated as associated data. A file moved to another location, or a file that was modified, fails its integrity check.
- With the S3 backend, the bucket also applies server-side encryption (AES-256).
- Losing `FILE_ENCRYPTION_KEY` makes every stored original unreadable. Keep a backup in a secrets manager.

## Downloads

`GET /api/v1/documents/{id}/file` returns the original as an attachment. The file name is sanitized, the response carries `X-Content-Type-Options: nosniff` and `Cache-Control: private, no-store`, and the download is written to the audit log. A missing file, a file that fails its integrity check, and a file outside the tenant's storage all return 404 "File not found". The whole file is read into memory before it is sent.

## Processing failures

A failed job shows its reason to the user when the reason is safe to show: unsupported file types and OCR problems, such as Tesseract not being installed. Any other error is shown as "Processing failed. An operator can retry this job." The traceback goes to the worker's log under "Processing failed for job N". Nothing else keeps the cause.

## Audit log

Audit entries record these actions: `register` (organization created), `upload`, `review`, `download`, `retry_job`, `create_user`, `create_category`, `update_category`, `delete_category`, `train_model` and `activate_model`. Each entry records the tenant, the user, the action, a short detail and the time. There is no screen for reading the log yet, and no retention policy.

## Known gaps

- The browser session is an httpOnly cookie, so page scripts can't read it. Changes made with it must echo the CSRF cookie in a header.
- Logout (`POST /api/v1/auth/logout`) revokes every token issued before it.
- PostgreSQL row-level security is not used. Application checks are the only tenant boundary.
- Encryption keys can't be rotated. Changing the key means re-encrypting every stored file.
- The login throttle is shared through Redis when `RATE_LIMIT_BACKEND=redis`, the production default.
- Only sign-in is rate limited.
- Unsupported file types are accepted at upload and refused during processing.
- Extracted text is stored unencrypted in the database. Protect it with database and disk encryption.
- Downloads read the whole file into memory. Streaming isn't implemented.
- No virus scanning. No PII masking in the pipeline (the spec lists it as optional).
- No password reset, multi-factor authentication or single sign-on.
- The S3 adapter has been tested only against an in-process mock (moto), not against AWS or MinIO.
- The audit log has no viewer and no retention policy.
- Processing failure causes exist only in the worker log.

## Production checklist

1. `ENVIRONMENT=production`, with `JWT_SECRET` (48 or more random characters) and `FILE_ENCRYPTION_KEY` set.
2. TLS in front of the API and the frontend. `CORS_ORIGINS` lists the real frontend origin only.
3. PostgreSQL and Redis not reachable from the internet. Separate database users for the application and for administration.
4. Backups of the database and of the storage directory or bucket, with the encryption key kept in a secrets manager.
5. `alembic upgrade head` run as a separate step before the API and workers start.
6. Administrators created with `scripts/create_admin.py`. Delete the demo organization if you seeded one.
7. The gaps above reviewed, and each one either closed or accepted for your data.

## Added in the security hardening pass

- **Malware scanning.** Every upload is sent to ClamAV before it is stored, when `MALWARE_SCAN=required` (the production default). Infected files are refused and audited. An unreachable scanner refuses the upload (fail closed). See `docs/operations.md`.
- **Security headers.** Responses carry `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and for API responses a `Content-Security-Policy` of `default-src 'none'` and `Cache-Control: no-store`.
- **Audit viewer.** `GET /api/v1/audit` lists the organization's audit entries for administrators only. It is paginated and tenant-scoped, and the audit page in the frontend reads from it.
- **Backups exclude the key.** `scripts/backup.py` leaves the development key file out of the storage archive.
- **Tests.** `tests/test_operations.py` covers headers, scanning (against a fake clamd that implements the INSTREAM protocol), fail-closed behaviour, and the audit viewer's access rules.

## Added in the completion pass

- **Row-level security (PostgreSQL).** The `documents` table has a row policy. A session sees and writes only its own tenant's rows, and the database enforces this even for raw queries. The tenant is applied per transaction (`app/tenancy.py`), so pooled connections don't carry one request's tenant into the next. The application role must not have `BYPASSRLS`. Operator views that count across tenants (`/metrics`) say so explicitly. Tests: `tests/test_rls.py`. The browser test runs on PostgreSQL with this enforced.
- **Encryption key rotation.** `FILE_ENCRYPTION_KEYS=new:<base64>,old:<base64>` lists keys; the first writes, all read. Each file records its key id. `scripts/rotate_file_keys.py` re-encrypts everything under the primary key. Tests cover local and S3 storage (S3 through a mock), legacy files, and tamper detection.
- **Password reset** by e-mail over SMTP (`SMTP_*`, `PUBLIC_APP_URL`). Tokens are single-use, stored as SHA-256 hashes, and expire after 30 minutes. Requests are rate-limited and answered the same way whether or not the account exists. Confirming a reset ends every existing session.
- **User management.** Administrators list users, change roles, and deactivate or reactivate them. Deactivation ends the user's sessions at once. Administrators can't change their own role or deactivate themselves.

## Known gaps after the completion pass

- Extracted text is encrypted at rest with the file key ring (`app/textcrypt.py`). Text stored before this change is still plain until its document is reprocessed.
- PII detection is pattern-based. Names and postal addresses are not detected.
- The PostgreSQL superuser and any role with `BYPASSRLS` see all rows. Keep those roles to operators and backups.
- Real ClamAV signature updates were not verified here; the scanner protocol is tested against a fake daemon.
