# Agentic Scraper Backend

This local FastAPI service extracts a short quotation from a permitted public web page. A planner can quote visible text, follow an indexed link on the same host or stop. The browser runs fixed code. It never evaluates script text returned by a model.

## Run the tests

Use Python 3.12 in the project root. The browser test reads two local HTML fixtures. It needs Chromium and no provider key.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
RUN_BROWSER_TEST=1 python -m pytest -q
```

On PowerShell, set `$env:RUN_BROWSER_TEST="1"` before running pytest. For an existing compatible Chromium binary set `CHROMIUM_PATH` to its absolute path.

## Run a live extraction

Copy `.env.example` to `.env`. Set `GEMINI_API_KEY` and a JSON-capable `GEMINI_MODEL` available in your account. Set a private random `SCRAPER_TOKEN` for the local API. `SCRAPER_HOSTS` lists exact, comma-separated hosts that you control or have permission to read. Use the sample host only for an authorized, low-volume check. Content is sent to the provider and may incur charges.

```bash
uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

In another terminal in the same environment, use the bundled client.

```bash
python poll_job.py --url https://example.com/ --goal "Quote the heading"
```

The client submits `POST /scrape`, receives HTTP 202 with a job ID and polls `GET /status/{job_id}`. For an existing job, pass its ID to `python poll_job.py`. Every route requires the `X-API-Key` header. `GET /jobs` lists recent work. `DELETE /jobs/{job_id}` and `DELETE /jobs` reject active jobs.

## Controls and limits

Each job is limited to five page selections and a 90-second cancellation deadline. A repeated URL or unmatched quote fails the job. Two jobs can be active. The single worker retains at most 100 jobs in memory.

Only direct HTTPS HTML pages on the configured host are supported. Redirects, JavaScript-driven sites, forms, sign-ins and cross-host links are outside this implementation. Snapshots include up to 12,000 text characters and the first 80 anchors before filtering. A verbatim quote can still be irrelevant. Host filtering alone cannot isolate a network. Use a restricted egress environment, a dedicated browser and a durable queue before any shared deployment.
