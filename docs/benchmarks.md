# Benchmarks and test results

These are measurements from one sandbox machine, recorded when this version was built. They are not load tests, and
they must not be read as the system's performance on your hardware.

## Upload-to-classification latency (L0 path)

Produced by `scripts/benchmark.py 50`.

| Measure | Value |
|---|---|
| Documents | 50 short text files, each classified by the rules |
| Median (p50) | 21.6 ms |
| 95th percentile (p95) | 25.5 ms |
| Maximum | 145.7 ms |
| Machine | x86_64, 1 logical CPU |
| Python | 3.12.3 |
| Database | SQLite in a temporary directory |
| Processing | inline (`CELERY_EAGER=1`), in-process test client, no network |

What this does not measure: OCR, the trained model, the LLM, PostgreSQL under concurrent load, real network latency,
Redis and worker queueing, and any document larger than a few kilobytes. The spec's target of a p95 under 3 seconds
for single-page documents is therefore not verified. The OCR and LLM stages are the ones to measure next.

## Test results

- Backend: 78 tests passed on SQLite (1 skipped) and 79 on PostgreSQL 16.15, including the live Redis and Celery worker test, the eight-worker race test, and the Redis-shared rate-limit test.
- Frontend: 20 tests passed, including a live-backend integration test, and the production build succeeded.
- Coverage of the spec's test list: authentication, authorization, tenant isolation, upload, duplicates, PDF and DOCX
  extraction, OCR (on generated scans), L0, L1 training and prediction, calibration, routing, L2 validation, evidence
  checks, human review, persistence, background jobs, secure downloads, and migrations. Browser end-to-end tests have not
  been run; the sandbox can't download a browser.

## Demo seed

Produced by `scripts/seed_demo.py` (see `docs/ml.md`):
25 documents, 20 routed automatically (20 correct), 5 sent to review, 17 reviewed, model version 1 trained and
activated on 17 documents.

## Run history

- Hardening pass (current): p50 21.6 ms, p95 25.5 ms, max 145.7 ms, 50 uploads. This run includes the security headers and per-request logging added in this pass. Scanning is off, as in the benchmark's development settings. The increase from the earlier run was not isolated, and single-machine timings vary between runs.
- Earlier run: p50 11.9 ms, p95 15.7 ms, max 99.9 ms, before the security headers and logging were added.
