# API endpoints

Generated from the OpenAPI schema by `scripts/export_openapi.py`. Business routes live under `/api/v1`. Send the token from `POST /api/v1/auth/login` in the `Authorization: Bearer` header. Interactive documentation is served at `/docs`.

| Method | Path | Summary | Access |
|---|---|---|---|
| GET | `/api/v1/analytics/summary` | Summary | bearer token |
| GET | `/api/v1/audit` | Audit Log | bearer token |
| POST | `/api/v1/auth/login` | Login | public |
| POST | `/api/v1/auth/logout` | Logout | bearer token |
| POST | `/api/v1/auth/register` | Register | public |
| GET | `/api/v1/categories` | List Categories | bearer token |
| POST | `/api/v1/categories` | Create Category | bearer token |
| PUT | `/api/v1/categories/{name}` | Update Category | bearer token |
| DELETE | `/api/v1/categories/{name}` | Delete Category | bearer token |
| POST | `/api/v1/documents` | Upload | bearer token |
| GET | `/api/v1/documents` | List Documents | bearer token |
| POST | `/api/v1/documents/bulk` | Upload Bulk | bearer token |
| GET | `/api/v1/documents/{doc_id}` | Get One | bearer token |
| GET | `/api/v1/documents/{doc_id}/file` | Download Document | bearer token |
| POST | `/api/v1/documents/{doc_id}/review` | Review | bearer token |
| GET | `/api/v1/documents/{doc_id}/reviews` | Review History | bearer token |
| GET | `/api/v1/jobs` | List Jobs | bearer token |
| GET | `/api/v1/jobs/{job_id}` | Job Detail | bearer token |
| POST | `/api/v1/jobs/{job_id}/retry` | Retry Job | bearer token |
| GET | `/api/v1/me` | Me | bearer token |
| POST | `/api/v1/model/train` | Train | bearer token |
| GET | `/api/v1/model/versions` | List Versions | bearer token |
| GET | `/api/v1/model/versions/{version}` | Get Version | bearer token |
| POST | `/api/v1/model/versions/{version}/activate` | Activate Version | bearer token |
| GET | `/api/v1/review/summary` | Review Summary Endpoint | bearer token |
| GET | `/api/v1/review/workload` | Review Workload | bearer token |
| POST | `/api/v1/users` | Create User | bearer token |
| GET | `/health/live` | Health Live | public |
| GET | `/health/ready` | Health Ready | public |
