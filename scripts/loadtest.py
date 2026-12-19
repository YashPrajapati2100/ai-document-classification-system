"""Load test against a running API and worker. Measures what a client sees: upload latency, and the time from upload
until the document leaves the queue (queueing, processing and the status poll together).

Usage: python scripts/loadtest.py --base http://127.0.0.1:8000 --email you@example.com --password '...' -n 200 -c 16
The numbers describe this machine and this setup only. Report the hardware and settings with any result.
"""
import argparse
import concurrent.futures as cf
import json
import platform
import statistics
import time
import uuid

import httpx


def pct(values, p):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(p * (len(values) - 1)))], 1) if values else None


def summarize(values):
    return {"p50_ms": pct(values, 0.5), "p95_ms": pct(values, 0.95), "max_ms": pct(values, 1.0),
            "mean_ms": round(statistics.fmean(values), 1) if values else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("-n", type=int, default=200, help="documents to upload")
    parser.add_argument("-c", type=int, default=16, help="concurrent clients")
    parser.add_argument("--timeout", type=float, default=180, help="seconds to wait for each document to finish")
    args = parser.parse_args()

    with httpx.Client(base_url=args.base, timeout=60) as c:
        token = c.post("/api/v1/auth/login", json={"email": args.email, "password": args.password}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    def upload(i):
        body = f"Invoice {i} amount due and subtotal vat for load test {uuid.uuid4().hex}".encode()
        t0 = time.perf_counter()
        with httpx.Client(base_url=args.base, timeout=60, headers=headers) as client:
            r = client.post("/api/v1/documents", files={"file": (f"load-{i}.txt", body, "text/plain")})
        ms = (time.perf_counter() - t0) * 1000
        if r.status_code != 200:
            return {"ok": False, "status": r.status_code, "upload_ms": ms}
        return {"ok": True, "id": r.json()["id"], "upload_ms": ms, "t0": t0}

    def finish(item):
        deadline = time.perf_counter() + args.timeout
        with httpx.Client(base_url=args.base, timeout=60, headers=headers) as client:
            while time.perf_counter() < deadline:
                status = client.get(f"/api/v1/documents/{item['id']}").json()["status"]
                if status not in ("queued", "processing"):
                    return {"status": status, "end_to_end_ms": (time.perf_counter() - item["t0"]) * 1000}
                time.sleep(0.05)
        return {"status": "timeout", "end_to_end_ms": None}

    start = time.perf_counter()
    with cf.ThreadPoolExecutor(max_workers=args.c) as pool:
        uploads = list(pool.map(upload, range(args.n)))
    upload_wall = time.perf_counter() - start
    accepted = [u for u in uploads if u["ok"]]
    with cf.ThreadPoolExecutor(max_workers=args.c) as pool:
        finished = list(pool.map(finish, accepted))
    total_wall = time.perf_counter() - start

    outcomes = {}
    for f in finished:
        outcomes[f["status"]] = outcomes.get(f["status"], 0) + 1
    errors = {}
    for u in uploads:
        if not u["ok"]:
            errors[str(u["status"])] = errors.get(str(u["status"]), 0) + 1
    report = {
        "documents_requested": args.n,
        "concurrent_clients": args.c,
        "accepted": len(accepted),
        "upload_errors": errors,
        "upload_throughput_per_s": round(len(accepted) / upload_wall, 1),
        "upload_latency": summarize([u["upload_ms"] for u in accepted]),
        "end_to_end_latency": summarize([f["end_to_end_ms"] for f in finished if f["end_to_end_ms"] is not None]),
        "final_statuses": outcomes,
        "wall_seconds": round(total_wall, 1),
        "machine": f"{platform.machine()}, {__import__('os').cpu_count()} logical CPUs, Python {platform.python_version()}",
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
