"""Queue an ingestion batch and watch its database-backed progress."""

import argparse
import time

import httpx


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--token", default="")
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()
    headers = {"X-Admin-Token": args.token} if args.token else {}
    with httpx.Client(base_url=args.url.rstrip("/"), timeout=30) as client:
        response = client.post(
            "/v1/ingest",
            headers=headers,
            json={"limit": args.limit, "retry_failed": args.retry_failed},
        )
        print(f"HTTP {response.status_code}: {response.text}")
        if response.status_code != 202:
            return 1
        job_id = response.json().get("job_id")
        while job_id:
            progress = client.get(f"/v1/ingest/{job_id}").json()
            print(progress)
            if progress.get("queued", 0) + progress.get("running", 0) == 0:
                break
            time.sleep(2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
