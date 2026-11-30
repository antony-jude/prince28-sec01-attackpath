# D10 ingestion report

<!-- generated:start -->

## Queue design

- `POST /v1/ingest` writes an `ingest_jobs` row and one `ingest_items` row per manifest record, then returns `202`.
- Each item has an explicit `queued`, `running`, `done`, `skipped`, or `failed` state and an attempt counter.
- The worker checks content hashes before writing documents, so retries are idempotent.
- `GET /v1/ingest/{job_id}` exposes progress; `/v1/ingest/dead-letter` exposes permanent failures.

## Evidence to fill after the local worker rehearsal

- First run: ___ documents queued; done ___, skipped ___, failed ___
- Worker interruption: queued ___, running ___, done ___, failed ___
- Recovery: lost ___, doubled ___
- Live request: HTTP 202 with the admin token; HTTP 401 without it

The worker service is included in `docker-compose.yml` and uses the same image as the API.
<!-- generated:end -->
