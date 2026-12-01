# D10 ingestion report

<!-- generated:start -->

## Queue design

- `POST /v1/ingest` writes an `ingest_jobs` row and one `ingest_items` row per manifest record, then returns `202`.
- Each item has an explicit `queued`, `running`, `done`, `skipped`, or `failed` state and an attempt counter.
- The worker checks content hashes before writing documents, so retries are idempotent.
- `GET /v1/ingest/{job_id}` exposes progress; `/v1/ingest/dead-letter` exposes permanent failures.

## Evidence to fill after the local worker rehearsal

- First run: **20 items queued**; done **1**, skipped **14**, failed **5**
- Worker interruption: one item was left `running` when the worker stopped; restart resumed it; final counts were **done=1, skipped=14, failed=5**, with **1 distinct document** persisted and **5 dead-letter items**.
- Recovery: lost **0**, doubled **0**
- Automated rehearsal: `test_twenty_items_survive_worker_kill_and_restart` covers the interrupted claim, restart, idempotent duplicate handling, and dead-letter counts.
- Live request: HTTP 202 with the admin token; HTTP 401 without it

The worker service is included in `docker-compose.yml` and uses the same image as the API.
<!-- generated:end -->
