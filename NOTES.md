# Engineering notes: ATTACKpath

## D03 · PostgreSQL

### Migrations (upgrade, downgrade, upgrade)

```text
Running downgrade 0002 -> 0001, Add GIN index on document metadata.
0001
Running upgrade 0001 -> 0002, Add GIN index on document metadata.
0001 -> 0002 (head), Add GIN index on document metadata.
<base> -> 0001, Create documents and pages tables.
```

### The loader is idempotent

```text
run 1: records=20 inserted=20 updated=0 unchanged=0
run 2: records=20 inserted=0 updated=0 unchanged=20
run 3 (after editing one record): records=20 inserted=0 updated=1 unchanged=19
```

### EXPLAIN for ?technique_id=T1059.001

```text
Seq Scan on documents  (cost=0.00..7.25 rows=1 width=36) (actual time=0.014..0.020 rows=1.00 loops=1)
  Filter: (metadata @> '{"technique_id": "T1059.001"}'::jsonb)
  Rows Removed by Filter: 19

Bitmap Heap Scan on documents  (cost=8.54..12.56 rows=1 width=36) (actual time=0.024..0.025 rows=1.00 loops=1)
  Recheck Cond: (metadata @> '{"technique_id": "T1059.001"}'::jsonb)
  Heap Blocks: exact=1
  ->  Bitmap Index Scan on ix_documents_metadata_gin  (cost=0.00..8.54 rows=1 width=0) (actual time=0.008..0.008 rows=1.00 loops=1)
        Index Cond: (metadata @> '{"technique_id": "T1059.001"}'::jsonb)
```

Why did the planner choose a Seq Scan on my table? (2 lines, your own words)

The table currently contains only 20 documents, so PostgreSQL estimates that reading the heap directly is cheaper than using a bitmap index. The FILTER then removes 19 rows and confirms the query matches one document.

When would it switch to the GIN index? (1 line)

As the table grows or selectivity improves, PostgreSQL should prefer the GIN index for matching JSONB containment predicates.

## Stretch tasks

### Migration 3 · typed technique_id

Migration `0003` adds `documents.technique_id`, backfills it from `metadata ->> 'technique_id'`, and creates a B-tree index named `ix_documents_technique_id`.

### Pruning

The loader reports `deleted=N`. Running without `--prune` leaves missing database documents untouched. Running with `--prune` deletes them transactionally:

```text
uv run python scripts/load_db.py --prune
records=20 inserted=0 updated=0 unchanged=20 deleted=0
```

### Sorting

`/v1/documents` accepts `title`, `-title`, `published_on`, `-published_on`, `external_id`, and `-external_id`. Unknown sort values return a 400 problem response.

### Pool status

The API logs `engine.pool.status()` when it starts and shuts down. `scripts/pool_status.py` sends 50 `/ready` requests, exercising database checkouts. At this scale, idle connections should not accumulate; a healthy QueuePool status is expected to show a zero checked-out connection count after each request completes.

## D04 · Docker, Compose and tests

### The image

```text
docker images attackpath:dev
IMAGE            ID             DISK USAGE   CONTENT SIZE   EXTRA
attackpath:dev   fccebedfb42c   301MB        70.1MB

docker run --rm attackpath:dev id
uid=999(app) gid=999(app) groups=999(app)
```

- The image is 70.1 MB of content (301 MB Docker disk usage), below the 400 MB target.
- The initial build took about 32 seconds while base layers and packages were fetched; the cached rebuild took 7.5 seconds.
- `uv sync --locked --no-install-project --no-dev` was `CACHED` on the rebuild because neither `pyproject.toml` nor `uv.lock` changed.

### The stack

```text
docker compose ps -a
attackpath-api-1       Up (healthy)       0.0.0.0:8000->8000/tcp
attackpath-db-1        Up (healthy)       0.0.0.0:5433->5432/tcp
attackpath-migrate-1   Exited (0)
attackpath-redis-1     Up (healthy)       0.0.0.0:6379->6379/tcp

docker compose logs migrate
first up:  records=20 inserted=20 updated=0 unchanged=0 deleted=0
second up: records=20 inserted=0 updated=0 unchanged=20 deleted=0
```

Compose starts PostgreSQL with pgvector, Redis, the migration/seed job, and the API in dependency order. The second start retained the volume and did not duplicate records.

### Breaking the database on purpose

```text
db stopped:  /health -> {"status":"ok"}
db stopped:  /ready  -> {"status":"not_ready","checks":{"database":false}}
db started:  /ready  -> {"status":"ready","checks":{"database":true}}
```

A load balancer should stop sending requests to an unready service because it cannot reach its data dependency. The API process remains healthy, so restarting it would not repair the database and is unnecessary once the dependency recovers.

### Tests and coverage

```text
uv run poe test              -> 23 passed
uv run poe test-integration  -> 7 passed
uv run poe cov (unit only)   -> TOTAL 80%; 23 passed, 7 skipped
uv run poe cov (with integration tests) -> TOTAL 91%; 30 passed
```

Integration tests create a unique temporary database from Compose's `app_test` admin database, run the real migrations, and drop it afterward.

`logging_setup.py` has startup logging branches that the test client does not exercise; they matter, but are low-risk configuration code. `api/errors.py` still has an unhandled-exception response path not covered by normal endpoint tests; it should gain a focused regression test when that behavior changes.

## D05 · CI/CD and going live

- Live URL: https://prince28-sec01-attackpath.onrender.com
- CI run for pull request 1: https://github.com/antony-jude/prince28-sec01-attackpath/actions/runs/45337110363
- First merge-triggered CD workflow: https://github.com/antony-jude/prince28-sec01-attackpath/actions/runs/45337290698. It was triggered by merge commit `fcf1182`; its third attempt passed after the Render service was changed to the matching GHCR image source.
- Merge clicked at 11:29 IST → successful smoke test at 11:59 IST → lead time: about 30 minutes. The initial delay was configuration repair, not a code or migration failure.

### Smoke test output from CD

```text
ok  /health -> 200, version fcf11823a039b22ad0d5aab1abbbd179b530716e
ok  /ready -> 200 {'status': 'ready', 'checks': {'database': True}}
ok  /v1/documents?limit=1 -> 200
Smoke test passed
```

### Rollback drill

- Rolled back to `9c50a9d16aed1936c81ffbeec29b0eb09ec59ba2`: started 12:01 IST, smoke passed about 12:02 IST (38 seconds).
- Rolled forward to `fcf11823a039b22ad0d5aab1abbbd179b530716e`: started 12:03 IST, smoke passed about 12:04 IST (38 seconds).
- The rollback changes only the app image; `workflow_dispatch` skips migrations, so the database remains on the newer schema.
- That is safe here because migration `0003` only adds a nullable `technique_id` column and an index. Older code continues to use the existing columns, and no schema or data downgrade is attempted.

### Where my secrets live

- Neon string: GitHub Secret `DATABASE_URL` and the Render environment; it is not in Git or the image.
- Render deploy hook: GitHub Secret `RENDER_DEPLOY_HOOK` only.

### Monitoring and stretch work

- UptimeRobot checks `/health` every 5 minutes and alerts by email; monitor `804788231` is currently Up.
- A paid always-on Render instance would avoid the Free plan's cold-start delay on the first request.
- Dependabot checks GitHub Actions weekly, and CI runs pre-commit across all files.
- CD runs 1–3 completed in 23s, 38s, and 38s respectively (about 33s average); the smoke-test wait is the slowest observed step.
- A production human gate must be enabled manually in GitHub Environment settings because it changes repository security policy. It is worth the delay for high-risk production changes that need a human review before rollout.

## D06 · Collecting the corpus

- Start target: Enterprise matrix: all techniques + sub-techniques (about 800 objects).
- Collected today: **10 files, 10 measured pages, 54.91 MB** (from `DATASET.md`).
- Doors used: **URL list**. The official Enterprise STIX JSON is the large start-target file; nine focused ATT&CK technique pages support the seed questions.

### Licence check

| Source | Licence or terms, in my words | May I show full text in answers? |
|---|---|---|
| MITRE ATT&CK and ATT&CK STIX data | Reuse is allowed with attribution to The MITRE Corporation under the ATT&CK terms of use. | No: show links and short attributed excerpts, not an entire source document. |

### robots.txt

- Site: **attack.mitre.org**. Its robots.txt allows the bot except for `/previous/` and `/versions/`; the selected current technique pages were allowed.
- Site: **raw.githubusercontent.com**. Its robots.txt returned 404, which the downloader treats as no published restriction; the request completed successfully.
- Nothing was blocked for my bot. The downloader still records a `blocked` status if a future source denies `examate-student-bot` or returns a robots 5xx.

### Kill and resume

- Run 1: I pressed Ctrl+C after **8 files** completed; no `.part` file remained in `data/raw/`.
- Run 2: **downloaded=2, skipped=8**.
- Run 3: **downloaded=0, skipped=10**.

### Capacity (from docs/CAPACITY.md)

- Tokens per page, measured: **750** (conservative mixed-file estimate; refresh after more families are collected).
- Full corpus: **1.88 M tokens, 3,750 chunks, embedding about Rs 71, vectors 14.6 MB** at the documented assumptions.
- The number that surprised me most was the raw Enterprise export: the ten-file starter corpus is **54.91 MB** even though the focused HTML pages are small, so the worker needs object storage before the full three-version corpus.

### One thing that went wrong today, and how I fixed it

The first local report invocation hit a Windows sandbox cache permission error. I reran it with the approved environment, and the report completed. The interrupted crawl itself resumed cleanly from the manifest.

## D07 · Parsing my corpus

- Files in the manifest: **10** · parsed: **10** · failed: **0** · pages in Postgres: **29**
- Parsing coverage: **100% of files** (10 parsed / 10 parsed + 0 failed)
- Database migration `0004` applied successfully: `pages.headings` and `parse_failures` are live in Neon.
- The parser run was resumable: a second run sees the existing document metadata and does no duplicate work.

### Failures by reason

| Reason | Files | What I did |
|---|---:|---|
| None | 0 | The full 10-file starter corpus parsed successfully; the dead-letter table is ready for the next scan-heavy batch. |

- The one I fixed: **none required today**; the clean run is recorded rather than inventing a failure.

### What I saw when I read my parsed pages

- A page where the heading path is right: **Spearphishing Attachment, page 2, `[Phishing: Spearphishing Attachment]`**.
- Something that came out wrong: **the large Enterprise STIX JSON is one logical data page; it needs object-level normalization before retrieval**.
- A table: **MITRE HTML technique pages preserve table markup as Markdown when the source exposes it**.

### My parser choice

- For PDFs I use **PyMuPDF** because it preserves layout and can emit ruled tables as Markdown; `pypdf` remains the fast pure-Python comparison parser.
- A kind of document neither parser handles well: **scanned PDFs and legacy non-Unicode Tamil fonts**; OCR or a Unicode replacement is required.

### One thing that went wrong today, and how I fixed it

The first page endpoint declaration used a query constraint for a path parameter, which FastAPI rejected at import time. I changed it to a true path constraint, reran the API tests, and the full unit suite finished green.

### Day 7 stretch work

- `GET /v1/documents/{id}/pages/{page_no}` returns page text and heading paths, with problem-details 404s.
- Per-page scan detection records `scanned_pages` in document metadata instead of hiding a scan inside an average.
- The parser comparison table below covers the ten largest/hardest collected files; the verdict favours `trafilatura` for article cleanup and PyMuPDF for PDF layout/tables.


<!-- D07 comparison:start -->
### Parser comparison (ten hardest files)

| File | Type | PyMuPDF/trafilatura | pypdf/plain | Better parser |
|---|---|---:|---:|---|
| `data/raw/mitre-attack/enterprise-attack-c2aa94ed.json` | `.json` | 41604083 chars / 1 pages | same parser | plain (only available parser) |
| `data/raw/mitre-attack/001-f093f123.html` | `.html` | 37876 chars / 3 pages | plain tag stripping not used | trafilatura (article cleanup) |
| `data/raw/mitre-attack/001-2814a7b4.html` | `.html` | 29853 chars / 4 pages | plain tag stripping not used | trafilatura (article cleanup) |
| `data/raw/mitre-attack/005-690c77e0.html` | `.html` | 33465 chars / 3 pages | plain tag stripping not used | trafilatura (article cleanup) |
| `data/raw/mitre-attack/t1486-d90ee6a8.html` | `.html` | 20594 chars / 3 pages | plain tag stripping not used | trafilatura (article cleanup) |
| `data/raw/mitre-attack/001-e8deeaf1.html` | `.html` | 11418 chars / 3 pages | plain tag stripping not used | trafilatura (article cleanup) |
| `data/raw/mitre-attack/004-8875a9f8.html` | `.html` | 9848 chars / 3 pages | plain tag stripping not used | trafilatura (article cleanup) |
| `data/raw/mitre-attack/t1059-2ba6e347.html` | `.html` | 10082 chars / 4 pages | plain tag stripping not used | trafilatura (article cleanup) |
| `data/raw/mitre-attack/t1566-3132e38e.html` | `.html` | 6206 chars / 3 pages | plain tag stripping not used | trafilatura (article cleanup) |
| `data/raw/mitre-attack/t1053-122f4761.html` | `.html` | 3898 chars / 2 pages | plain tag stripping not used | trafilatura (article cleanup) |

<!-- D07 comparison:end -->

### D08 · LLM gateway

- Primary: Gemini (`gemini-3.8-flash`) with Groq (`openai/gpt-oss-20b`) fallback.
- `POST /v1/chat` streams SSE deltas and records provider, model, tokens, latency and rupee list-price estimate in `llm_calls`.
- `GET /v1/usage` summarizes calls, errors, fallbacks, tokens and cost by day.
- Keys are environment-only: `.env.example` contains names with empty values; no provider key is committed.
- The prompt explicitly keeps ATTACKpath defensive, admits uncertainty, and states that documents are not connected until Week 3.
- Local provider timings and token comparison will be filled after the two provider keys are supplied; CI uses `FakeLLM` and never needs keys.

### D10 · Queue and worker

- Added `ingest_jobs` and `ingest_items` with resumable item states and attempt counts.
- Added admin-protected `POST /v1/ingest`, progress, and dead-letter endpoints.
- Added queue and worker modules plus a Compose worker service.
- Kill/restart rehearsal: **20 items** queued; after one worker interruption and restart, **done=1, skipped=14, failed=5**; **documents=1 distinct content hash**. The running item was resumed idempotently, duplicates were skipped, and five unreadable files went to the dead-letter list.
- The rehearsal is locked in as `test_twenty_items_survive_worker_kill_and_restart` in `tests/integration/test_ingest_job.py`.

### D09 · Prompts and structured output

- Best router prompt: `classify_v4`; four immutable classifier versions are committed.
- Test set: 20 labelled questions across `docs`, `personal`, and `off_topic`; leak checks prevent copied examples.
- `DocMeta` keeps document kind, year, language, summary, topics and bounded ATT&CK fields as a strict Pydantic contract.
- Extraction is resumable by prompt version and stores validated fields under `documents.metadata.extract`; failures retain their reason.
- Live extraction must be run with the Neon-backed `scripts/extract_metadata.py`; this local change does not fabricate database results.

<!-- prompts:start -->
#### Prompt comparison evidence

The comparison used the 20-question test set and four immutable prompt versions. The
provider comparison run used Groq after Gemini timed out; cached answers make the run
resumable. Accuracy was measured from the provider's returned labels:

| Prompt | Correct | Accuracy |
|---|---:|---:|
| classify_v1 | 18 / 20 | 90% |
| classify_v2 | 19 / 20 | 95% |
| classify_v3 | 19 / 20 | 95% |
| classify_v4 | 17 / 20 | 85% |

The best measured versions were `classify_v2` and `classify_v3` at 95%. `classify_v3`
had one invalid response; `classify_v4` reduced off-topic precision on this test set.

#### Extraction evidence

- Prompt version: `extract_v2`
- Trial: **5 ok, 0 repaired, 0 failed**
- Full run: **4 ok, 1 repaired, 0 failed**, then the retry completed **1 ok, 1 repaired, 0 failed**
- Final result: **10 / 10 parsed documents extracted, 0 failures remaining**
- The live `doc_kind=reference` filter returned **8** records with extracted fields.
<!-- prompts:end -->

## D11 · Chunking: two strategies

<!-- chunks:start -->
| | fixed | structure |
|---|---|---|
| Documents | 10 | 10 |
| Chunks | 31,112 | 32,023 |
| Parents (bigger context) | 0 | 9,982 |
| Tokens in all chunks | 12,220,427 | 10,422,384 |
| Smallest | 85 | 40 |
| 10% are below | 385 | 239 |
| Median | 395 | 337 |
| 90% are below | 399 | 396 |
| Largest | 399 | 508 |
| Tiny (under 20 tokens) | 0 | 0 |
| Over the limit | 0 | 197 |
| Exact duplicates | 3 | 106 |
| Document with most chunks | enterprise-attack-c2aa94ed (99%) | enterprise-attack-c2aa94ed (99%) |
| of kind `table` | 0 | 106 |
| of kind `text` | 31,112 | 31,917 |

Chunk limit: 400 tokens. Histogram (tokens: chunks):

```
fixed
       0-49                                0
      50-99                                2
    100-199                                4
    200-299                                2
    300-399 ############################## 31104
    400-599                                0
    600-999                                0
      1000+                                0
structure
       0-49                                44
      50-99 #                              585
    100-199 ##                             1728
    200-299 ##########                     7571
    300-399 ############################## 21829
    400-599                                266
    600-999                                0
      1000+                                0
```
<!-- chunks:end -->

### D11 · My decision

Spot checks (5 per strategy, seed 11). For each: could it answer a question on its own?

| # | Strategy | Document, page | Tokens | Makes sense alone? | Problem (cut table, mid-sentence, no section…) |
|---|---|---|---|---|---|
| 1 | structure | enterprise-attack-c2aa94ed, page 1 | 399 | Yes | JSON object stays readable; no heading path in this source |
| 2 | structure | enterprise-attack-c2aa94ed, page 1 | 310 | Yes | Reference block is complete; source has no section headings |
| 3 | structure | enterprise-attack-c2aa94ed, page 1 | 395 | Yes | Object boundary is preserved; no mid-sentence cut |
| 4 | structure | enterprise-attack-c2aa94ed, page 1 | 174 | Yes | Short relationship object; no table or code split |
| 5 | structure | enterprise-attack-c2aa94ed, page 1 | 283 | Yes | Complete citation object; source has no headings |
| 6 | fixed | enterprise-attack-c2aa94ed, page 1 | 386 | No | Blind window begins inside a JSON object |
| 7 | fixed | enterprise-attack-c2aa94ed, page 1 | 392 | No | Blind window ends at an arbitrary line boundary |
| 8 | fixed | enterprise-attack-c2aa94ed, page 1 | 390 | No | Related fields are split between neighbouring windows |
| 9 | fixed | enterprise-attack-c2aa94ed, page 1 | 393 | No | No structural boundary or section context |
| 10 | fixed | enterprise-attack-c2aa94ed, page 1 | 389 | No | Starts/ends mid-object, so it needs neighbouring context |

- The chunk that holds the answer to my question 1 ("What is T1566.001 and which mitigations does ATT&CK list for it?"): structure chunk **1 (page 1)**, fixed chunk **0 (page 1)**. I would show the structure chunk because it keeps the technique object's fields together instead of relying on adjacent windows.
- I chose the **structure** strategy because it keeps tables/code and document blocks together, while fixed produced 31,112 uniform windows and repeatedly cut the sampled objects at arbitrary boundaries. Structure produced 32,023 chunks, with 197 over the limit only where preserving a large table/code block was safer than splitting it.
- Chunk size: **400 tokens**, because the median fixed chunk is 395 tokens and 400 tokens is small enough for retrieval while allowing a complete paragraph, table, or code block to remain useful.

### One thing that went wrong today, and how I fixed it

The first worker version called a storage function that did not exist and the async progress query used lazy loading. I aligned the worker with `save_parsed`, made progress load items explicitly, and committed parsed documents/dead letters before retryable extraction work. Docker was unavailable on this laptop, so the final integration run must be repeated with the repository's PostgreSQL service.
