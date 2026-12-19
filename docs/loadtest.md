# Load test results

Produced by `scripts/loadtest.py` against the real stack on one machine: PostgreSQL 16, Redis 7, the API under uvicorn
(one process), and a Celery worker with four processes. Scanning was off and rate limiting was in memory, as in
development. Machine: x86_64, 1 logical CPU, Python 3.12.3.

| Setting | Value |
|---|---|
| Documents uploaded | 120 (all unique, all text) |
| Concurrent clients | 12 |
| Accepted | 120; no upload errors |
| Upload throughput | 16.4 documents per second |
| Upload latency p50 / p95 / max | 703 ms / 1,151 ms / 1,357 ms |
| Upload to finished, p50 / p95 / max | 8,216 ms / 8,628 ms / 8,806 ms |
| Final statuses | 120 auto |
| Wall time | 12.6 s |

Reading the numbers: the upload-to-finished time is dominated by queueing. Every document waited behind the four
worker processes on one CPU. With more CPUs and workers the queue drains faster; this run doesn't show that. The run
used one API process, so it doesn't show API scaling either.

Not measured here: OCR documents (each page costs seconds of CPU), LLM classification, several API processes, a
production-sized database, sustained load over hours, and the behaviour when Redis or the scanner is down under load.
