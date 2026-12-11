# Deploying the RegBridge demo on Railway

One Railway service runs everything. The root `Dockerfile` builds the React app, installs the pinned
backend (`backend/requirements.lock`), and starts `uvicorn app.deploy:app`. That process serves the
API (`/api/v2/rg/...`), the web app from the same origin, and a health check at `/healthz`. The
analysis core (`backend/app/rg/`), the prompts, the rules and the standards data are the frozen
evaluation versions. `make check-freeze` confirms this.

## 1. Create the service

1. Push `main` to GitHub.
2. In Railway, choose **New project → Deploy from GitHub repo**, then pick this repository and the
   `main` branch.
3. Railway finds the root `Dockerfile` and builds with it. You don't need a build or start command.

Deploy from GitHub rather than with `railway up` from a working folder. A git checkout holds only the
redistributable documents and the filtered predictions. The build also runs `deploy/release_filter.py`,
which removes anything else (non-redistributable articles, unfiltered predictions, run logs, raw
downloads, annotation packets). The image therefore never serves restricted text, whatever folder it
was built from. Note that `railway up` skips git-ignored files, and `results/` is git-ignored apart from
the files that were force-added, so a `railway up` deploy would lack the precomputed results.

## 2. Service settings

Set these in the dashboard under **Settings**:

| Setting | Value | Why |
|---|---|---|
| Healthcheck path | `/healthz` | Railway waits for this before switching traffic |
| Replicas | `1` | Live jobs and rate limits are held in memory by one process |
| Restart policy | On failure | |
| Networking | Generate a domain, or add `regbridge.org` as a custom domain | Target port: the `PORT` Railway sets (the app reads it) |
| Serverless / app sleeping | Off for the review period | A cold start adds about 10 s and drops running jobs |

## 3. Variables

| Variable | Value | Notes |
|---|---|---|
| `RG_API_LIVE_ENABLED` | `true` | Turns live runs on. Without it the demo serves only precomputed results. |
| `OLLAMA_API_KEY` | your Ollama Cloud key | Set it as a sealed variable. It is never logged or returned. |
| `RG_API_LIVE_RATE_PER_HOUR` | `10` (default) | Live runs per visitor IP per hour |
| `RG_API_LIVE_DAILY_CAP` | `200` (default) | Live runs per day across all visitors. This is the budget guard. |
| `RG_LIVE_MAX_CONCURRENT` | `2` (default) | Runs at once. The rest wait in the queue. |
| `RG_LIVE_MAX_QUEUED` | `8` (default) | Queued plus running jobs. Beyond this, visitors get a "try again" message. |
| `RG_LIVE_JOB_TIMEOUT_S` | `900` (default) | Longest single run |
| `RG_LIVE_MODELS` | empty = all three | Optional restriction, such as `gpt-oss-120b,beam` |
| `RG_LIVE_DEFAULT_MODEL` | `gpt-oss-120b` (default) | Preselected in the model selector |

Do not set `LLM_MODE`, `LLM_BASE_URL`, `LLM_API_KEY` or `LLM_MODEL`. They belong to the older
synchronous route, `POST /api/v2/rg/analyze`, which stays off in production. Live runs go through
`/api/v2/rg/live/*`.

The daily cap and the hourly limit reset when the service restarts, because they are held in memory.
Set a spending limit at Ollama as well, as the hard ceiling.

## 4. Check the deployment

```powershell
curl.exe https://<your-domain>/healthz
```

```powershell
curl.exe https://<your-domain>/api/v2/rg/live/models
```

The models reply should show `"live_enabled": true` and `"available": true` for each model. Then open
the site, choose a showcase document (precomputed, no model call), and run one short pasted protocol
with each model.

## What live runs do

- `GET /api/v2/rg/live/models` lists gpt-oss-120b, Beam and DeepSeek-V4.1-Flash, all on Ollama Cloud.
  Each runs with the settings used in the evaluation (same prompts, temperature 0, 16k output cap,
  medium reasoning effort, the same retries).
- `POST /api/v2/rg/live/analyze` takes the body of `POST /api/v2/rg/analyze` plus `model`. It checks
  and parses the input at once, then queues the run and replies `202` with a job.
- `GET /api/v2/rg/live/jobs/{job_id}` reports `queued`, `running`, `completed` (with the analysis) or
  `failed` (with a plain message and no decision). A run takes from under a minute to several minutes.

Finished analyses are kept in the container's temporary store (`RG_STORE_DIR`) and are lost on
redeploy. No uploaded text is written to logs.

## Local run of the same image

```powershell
docker build -t regbridge-demo .
```

```powershell
docker run --rm -p 8000:8000 -e RG_API_LIVE_ENABLED=true -e OLLAMA_API_KEY=$env:OLLAMA_API_KEY regbridge-demo
```

Then open http://127.0.0.1:8000/.
