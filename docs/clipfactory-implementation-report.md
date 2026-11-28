# ClipFactory AI implementation report

Date: November 28, 2026 (America/New_York).

**Historical first-phase report.** The storage/scope/GPU blockers below were subsequently resolved. See [the public launch verification report](clipfactory-public-launch-report.md) for the current measured results and remaining requirements.

The local production path generated a real authorized clip and passed QA. **Launch is not complete:** media upload is blocked by the GHL token's permissions, so real clip drafts and public scheduling remain unverified. Automatic public publishing is disabled. Work stays on `feature/ghl-autopilot`, pending review; `main` was not changed.

## Implemented

- A separate Docker automation worker with restart policy, shutdown handling, heartbeats, exclusive SQLite job claims, expiring leases, timeouts, bounded retries, and durable failure states.
- Daily scheduling at **03:00 America/New_York**, including DST and persistent daily execution deduplication. Production target defaults to 100; publishing defaults to three posts per selected account per day.
- SQLite migrations, WAL transactions, concurrent startup protection, source/candidate/clip/run/job/publishing/metric/cost records, and online backups under `data/backups/`.
- Authorized source management for YouTube channels, individual URLs, video RSS/podcast feeds, and local directories under configured roots. Licensing/partnership permissions require a recorded note. Pending research suggestions cannot be ingested automatically.
- Gemini topic ranking, explanations, optional OpenAI-compatible research, conservative AI cost reservations, configured-price token bounds, and recorded provider cost estimates. Failed calls retain their reservation when actual cost is unknown.
- The existing Faster Whisper / Gemini / FFmpeg / subject-tracking pipeline, reused for unattended jobs. Excerpt history preserves original source offsets; subsequent full-source processing excludes already used ranges.
- Existing Remotion rendering for animated captions, hooks, and configurable branding. Existing caption/framing editor remains available for generated projects.
- Automated full video decode, audio presence, duration, 9:16 dimensions, black frames, silence, file hashes, overlapping source ranges, caption font metrics/safe-area/timing, and AI context/completeness checks. Rejections retain reasons.
- R2/S3 upload with stable configured public URLs, or documented GHL Media Storage upload. Missing/failed uploads preserve local media and a retryable persistent job.
- GHL connected account discovery, explicit account selection, TikTok/YouTube metadata, draft and scheduled request contracts, per-account quotas, status read-back, and durable publishing outbox.
- Ambiguous create responses are held for reconciliation. A restart during submission never blindly resends. Scheduling an existing verified draft updates that remote post instead of creating a second one.
- Global stop for new publishing requests. Already accepted remote schedules must be cancelled in GHL; the UI states this explicitly.
- A launch gate requiring the same approved, QA-passed clip to have a confirmed GHL draft for every enabled platform. Account/platform changes revoke verification. Automatic scheduling requires an explicit configuration change after verification.
- Dashboard sections for overview, sources/history, clips/approval/download/regeneration/metadata, automation controls, publishing, analytics, and settings. Pause/resume and Run Now controls use the persistent service.
- Supported GHL account-level statistics persistence. Unavailable per-clip views/retention remain unavailable. Ranking feedback requires at least ten actual measured publications and caps its adjustment; aggregate account impressions are never attributed to individual sources.
- Disk safeguards and cleanup limited to old worker-owned temporary files in inactive directories. Originals, editor sources, final clips, and pending upload media are retained.
- Loopback-only Docker ports, local-origin controls, server-side GHL credentials, secret/cache exclusions from Docker contexts, and a client bundle credential scan.
- Optional Windows logon startup scripts; no Windows task was installed automatically.

## Actual validation

| Check | Observed result |
|---|---|
| Existing backend baseline | 82 passed, 2 cancellation tests failed before Docker init was enabled |
| Final Python suite | **125 passed** in the rebuilt backend environment |
| Frontend ESLint | **0 errors, 26 pre-existing warnings**; strict zero-warning acceptance is not met |
| Frontend production build | Passed; existing bundle-size and Lottie eval warnings remain |
| Analytics / emoji / phrase self-checks | All three passed |
| Renderer tests | 2 passed |
| Renderer TypeScript build | Passed |
| Docker services | Backend, frontend, renderer, automation running; backend and renderer images rebuilt successfully |
| Browser | Source/history display, GHL discovery, settings save, clip preview/editor, pause/resume, and analytics failure display checked |
| Mobile viewport | 390×844; no horizontal document overflow; pause disables Run Now |
| Persistence | Real clip, source history, run, and failed upload survived container recreation; database backup created |
| Client credentials | 16 built client files checked against 4 configured credential values; **0 matches** |
| Image secrets | `.env.local` absent from rebuilt image; image config contains generated Ultralytics settings, not copied host auth configuration |

Tests include GHL request contracts, mocked draft/read-back and ambiguous failures, scheduling a draft without duplication, account changes revoking launch verification, permission revocation, database startup/backup, job leasing/recovery, DST, budget limits, corruption/audio/aspect checks, caption readability, safe retention, and editor project compatibility.

## Real smoke clip

The user supplied and explicitly confirmed permission to create and publish clips from:

https://www.youtube.com/watch?v=gPuefi-UpaQ

A 180-second excerpt beginning at source second 60 was used to bound the initial test. Original source offsets were retained, and the full source remains eligible for later processing.

- Gemini generation succeeded with `gemini-3.5-flash-lite`. Other probed models returned an unavailable-model error, 503, or timeout; listing a model alone was not treated as proof it could generate.
- Faster Whisper base, CPU/int8: **180 seconds transcribed in 44.11 seconds**.
- Clip: **“How Was He This Good at Golf While Drunk?”**
- Original source range: **108.56–142.24 seconds**.
- Finished duration: **33.749 seconds**; **1080×1920**, with audio.
- Decode QA passed; black-frame ratio **0.0**, excessive-silence ratio **0.0**. Context review and caption geometry/timing passed. A rendered frame was visually inspected.
- Semantic review + Remotion rendering + final QA took approximately **124 seconds** for this clip. This is a single-clip measurement, not a 100-clip/day capacity guarantee.
- File: `output/auto-e74b85ff572d43bb920ab26a011504e5/remotion_0_1795845263445.mp4`.
- Estimated known AI charges recorded by this smoke path are approximately **$0.00642**; two earlier interrupted attempts retain **$1.00** in reservations because their actual charges are unknown. These are configured-price estimates, not a billing statement.
- The predicted score of 95 is a model estimate, not a promise of audience performance.

## Publishing verification and required setup

GHL authentication and active TikTok/YouTube account discovery succeeded with HTTP 200. The actual rendered media upload returned **HTTP 401: “The token is not authorized for this scope.”** The documented `medias.write` permission is missing. The dated and current documented media versions were checked; both rejected the existing token. R2 keys are also absent.

The supported statistics request returned HTTP 401 as well. It requires `socialplanner/statistics.readonly`.

Required GHL permissions for the complete path:

- `socialplanner/account.readonly` — already working.
- `socialplanner/post.write` — real clip create/update remains unverified.
- `socialplanner/post.readonly` — real draft read-back remains unverified.
- `medias.write` — needed when using GHL storage.
- `socialplanner/statistics.readonly` — needed for supported account analytics.

References: [GHL media upload](https://marketplace.gohighlevel.com/docs/ghl/medias/upload-media-content/index.html), [create post](https://marketplace.gohighlevel.com/docs/ghl/social-planner/create-post/index.html), [statistics](https://marketplace.gohighlevel.com/docs/ghl/social-planner/get-statistics/index.html).

Update permissions in the existing private integration and, if needed, update the token locally in `.env.local`. Do not put it in Git or browser configuration. Alternatively configure `S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET`, `AWS_REGION`, and stable `S3_PUBLIC_BASE_URL` for R2/S3.

Then restart the backend/worker and retry the retained upload job. In the dashboard, approve the completed clip, create one draft for each enabled platform, confirm both in GHL, and select **Verify draft path**. Scheduling remains gated until this passes. Public publishing and automatic scheduling have **not** been enabled by this implementation session.

**No real GHL draft, scheduled post, or public publication is claimed.** The clip/run remains `awaiting_upload`. The first scheduling step still requires successful external verification and an approved publishing configuration.

## Hardware and remaining limits

- Windows detects **NVIDIA GeForce RTX 3050 OEM, 8192 MiB VRAM**, driver 596.49.
- Backend PyTorch is **2.15.0+cpu**; `torch.cuda.is_available()` is false, CTranslate2 reports zero CUDA devices, and an actual NVENC encoding probe failed.
- GPU transcription/encoding and NVIDIA Container Toolkit exposure are therefore **not verified or enabled**. CPU operation is functional; concurrency defaults to one.
- Sustained 100-unique-clips/day throughput has not been benchmarked. One approved source and insufficient acceptable moments must produce an explicit shortfall rather than filler.
- Podcast ingestion currently requires video enclosures; audio-only feeds do not become invented video content.
- Per-clip views/retention, source/topic performance attribution, and live feedback adjustment cannot be verified with the currently authorized aggregate statistics access. No fabricated zero metrics or synthetic performance history are supplied.
- AI context/virality checks are model judgments. Caption checks verify metrics/timing/placement, not perfect transcription or visual OCR accuracy.
- Editor exports remain available through the existing editor; use regeneration and fresh QA/approval for production media revisions. Already scheduled/published media cannot be silently replaced.
- No original commentary is fabricated. The generated description attributes the source; substantive added commentary remains an editorial task when appropriate.
- Production public launch and merge remain pending external storage/publishing verification and review.

## Dependency audit

Compatible updates applied: **Pillow 12.2.0 → 12.3.0**, **DOMPurify 3.4.14 → 3.5.0**. Build, lint, editor checks, renderer checks, and the Python suite were rerun.

The remaining audit is **not clean**:

- Python audit reports **47 advisory entries in three packages**: Pillow 12.3.0 (42), protobuf 4.25.9 (2), setuptools 79.0.1 (3). Some entries duplicate advisory identifiers. The reported fixes include major-version changes; MediaPipe also constrains protobuf. These were not force-upgraded.
- Frontend production audit reports **2 high-severity package findings** involving Zod and pinned Remotion media. The suggested automatic fix changes the pinned Remotion version and needs coordinated validation.
- Torch/torchvision CPU wheels were not covered by the PyPI audit.

Local raw Python audit: `data/pip-audit.json`. Re-run audits before public deployment; do not interpret passing functional tests as vulnerability clearance.

## Git and changed files

Branch: `feature/ghl-autopilot`. The original remote test commit `828c096` was incorporated; its remote history was merged without force-pushing. Logical implementation commits include `fb8f714`, `89d85b6`, `8cbe273`, `69e851a`, `ac58b0f`, `911b1dd`, `f8756f8`, and `1040008`. `main` remains unchanged.

Changes are concentrated in:

- `automation/`: store, migrations, discovery, AI budgets, producer, publishing outbox, analytics, media QA, health, retention, editor bridge, API.
- `ghl_autopilot.py`: verified GHL adapter and request contracts.
- `app.py`, `main.py`: router, environment access, local origin controls, bounded automation AI calls.
- `docker-compose.yml`, Docker ignore rules, Vite configuration: worker, init/restart policies, loopback ports, proxy target, Windows mount polling, secret/cache exclusions.
- `dashboard/src/components/AutomationPanel.jsx`, `dashboard/src/App.jsx`, `dashboard/index.html`: production controls and application branding.
- `remotion/src/compositions/ShortVideo.tsx`, `remotion/src/lib/types.ts`, renderer source/Dockerfile: branded renders and runnable renderer tests.
- `requirements.txt`, `requirements-dev.txt`, dashboard lockfile, `.env.example`, `.gitignore`.
- `scripts/`: smoke production, redacted diagnostics, provider probe, credential scan, optional Windows startup.
- `tests/test_*.py`: persistence, publishing, permissions, scheduling/recovery, costs, media, analytics, retention, revisions, editor integration.

Exact file list: `git diff --name-only main...feature/ghl-autopilot`.

## Commands (PowerShell, repository directory)

Start or rebuild:

```powershell
docker compose up -d --build
docker compose ps
```

Dashboard: http://localhost:5175/#automation. Backend: http://localhost:8000. Renderer: http://localhost:3100.

Stop without deleting data:

```powershell
docker compose stop
```

Trigger a production run:

```powershell
Invoke-RestMethod -Method Post -Uri 'http://localhost:5175/api/automation/run' -ContentType 'application/json' -Body '{}'
```

After storage/token configuration, retry the retained real upload:

```powershell
docker compose restart backend automation
Invoke-RestMethod -Method Post -Uri 'http://localhost:5175/api/automation/jobs/0b52b07f0b1f4185aa46383e7cb5eff7/retry' -ContentType 'application/json' -Body '{}'
```

Pause / resume / emergency stop:

```powershell
Invoke-RestMethod -Method Patch -Uri 'http://localhost:5175/api/automation/settings' -ContentType 'application/json' -Body '{"enabled":false}'
Invoke-RestMethod -Method Patch -Uri 'http://localhost:5175/api/automation/settings' -ContentType 'application/json' -Body '{"enabled":true}'
Invoke-RestMethod -Method Post -Uri 'http://localhost:5175/api/automation/stop-publishing' -ContentType 'application/json' -Body '{}'
```

Run checks:

```powershell
docker compose exec -T backend python -m pip install --target /tmp/clipfactory-testdeps pytest
docker compose exec -T -e PYTHONPATH=/tmp/clipfactory-testdeps backend python -m pytest -q
docker compose exec -T frontend npm run lint
docker compose exec -T frontend npm run build
docker compose exec -T renderer npm test
docker compose exec -T renderer npm run build
docker compose exec -T backend python scripts/check-secret-exposure.py
```

If `AUTOMATION_ADMIN_TOKEN` is configured for a separate authenticated reverse proxy, supply its header locally to automation requests. The default Compose services bind to loopback.
