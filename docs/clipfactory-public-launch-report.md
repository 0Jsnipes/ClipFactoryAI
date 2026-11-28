# ClipFactory AI public launch verification

Date: November 28, 2026, America/New_York. Branch: `feature/ghl-autopilot`.

**Updated after the first real publishing failure:** private R2 presigned delivery was replaced with direct GHL Media Storage delivery. Both platforms have now actually published the unchanged test clip. See [media delivery incident and verified recovery](media-delivery-incident.md) for current behavior, actual public links and regression results. The sections below preserve the earlier scheduling-stage evidence.

## Verified publishing path

The locally configured Cloudflare R2 credentials successfully uploaded the retained real clip to a private bucket. Signed GET range requests succeeded; unsigned requests were rejected with R2's authentication error. No public bucket or public ACL was required or enabled. Credentials and signed URLs are omitted from client state, this report, and diagnostic output.

The GHL token now successfully performs direct Media Storage uploads. The retained clip and two additional authorized clips were each created/read back as TikTok and YouTube Shorts drafts: **six verified drafts**. The launch gate passed. The initial retained upload job is complete. Renewed private URLs were also submitted to the same existing draft IDs and read back successfully.

The user explicitly authorized this schedule and ongoing daily publishing. **All six schedules were accepted and read back through GHL**, with the original remote draft IDs and exact UTC times preserved. Automatic publishing is enabled, limited to three posts per selected account daily. **No public post is claimed yet:** GHL currently reports `scheduled`, not `published`.

| Verified Eastern schedule for November 28 | Clip | Duration |
|---|---|---|
| 10:00 AM | How Was He This Good at Golf While Drunk? | 33.749 s |
| 1:20 PM | Airport Fit Check & Travel VLOG | 33.984 s |
| 4:40 PM | Being Terrified on a Helicopter Ride | 39.509 s |

Each slot targets TikTok `clipfactoryai` and YouTube `Jared Snipes`. Instagram remains disabled. Both the default limit and explicit selected-account overrides are three daily. Authorization, real IDs, local previews and accepted schedules are recorded in ignored `data/launch-plan.json` and `data/launch-scheduling-results.json`. GHL confirmed UTC times 15:00, 18:20 and 21:40 on November 28, 2026. A second read-back confirmed six unique IDs, all still scheduled.

Account statistics also now return successfully for both selected accounts. Aggregate statistics are not attributed to these unpublished clips; per-clip public performance remains unavailable until real published measurements exist.

Private media URLs default to seven days, with configurable 1-hour–7-day expiration. Persistent object keys allow renewal without reuploading. Schedules beyond the signing window remain queued locally until a URL can cover publication plus a bounded grace period. URLs refresh immediately before submission and during reconciliation of remote schedules. Renewal updates the existing remote post; ambiguous submissions are held for reconciliation instead of blindly creating another post. Long-term expiration and delayed platform ingestion beyond the configured grace window still need operational observation.

## Editing and source discovery

Implemented configurable business, comedy, motivational, technology, and interview presets; content-based selection; eased zooms; animated keyword emphasis; source-frame silence cuts with synchronized captions/audio; configurable branding and faithful opening hooks. Separately labeled original commentary can be enabled when source-context review supports it. No invented speaker audio is generated.

Active-speaker selection uses speech-gated lower-face motion, confidence separation, confirmation samples and minimum holds. It is a conservative visual heuristic, not audio speaker diarization. Uncertain sections retain their prior framing. User-edited framing is respected. A visual review caught and repaired the native fill renderer's missing tracked-face fallback; automated media validation alone did not detect that crop defect.

Licensed assets require recorded permission evidence. B-roll is selected from topic-matching approved library assets; music is optional with speech-timed attack/release ducking. No supplied licensed library was available for these production clips. An isolated real render using owned color/tone fixtures verified green B-roll at the intended time and measured music amplitude during speech at **0.218×** its normal amplitude. Fixtures were not registered as production sources, uploaded or published.

Discovery now gathers source metadata and engagement signals, keeps unknown engagement neutral, canonicalizes YouTube URL aliases and tracking parameters, and deduplicates candidates. Existing Gemini credentials support assisted research without another API subscription; research suggestions remain pending until source authorization is recorded. Authorization is rechecked at production, upload and publishing boundaries.

## Actual runtime benchmarks

Host GPU: NVIDIA GeForce RTX 3050 OEM, 8 GB; driver 596.49. Docker GPU reservations and `compute,utility,video` capabilities are configured for backend and automation. Actual CUDA tensor multiplication, CTranslate2 device discovery, Faster Whisper CUDA transcription and FFmpeg NVENC encoding succeeded.

CUDA environment: PyTorch `2.11.0+cu128`, torchvision `0.26.0+cu128`, CUDA 12.8, Faster Whisper 1.2.1, CTranslate2 4.9.1. Compose defaults to CUDA/int8_float16, NVENC auto with actual runtime probing, concurrency one. `docker-compose.cpu.yml` provides explicit CPU/int8/libx264 fallback without GPU reservations.

| Authorized source, 180-second excerpt | CPU ASR | GPU ASR |
|---|---:|---:|
| gPuefi-UpaQ | 48.16 s | 16.51 s |
| p3fzPL49-rk | 44.25 s | 11.78 s |
| sAhSn-r97LU | 65.91 s | 6.79 s |
| Total | 158.32 s | 35.08 s |

Approximately **4.51× faster transcription** in these runs. Both used base, beam 5, word timestamps and VAD; CPU used int8/four threads, GPU int8_float16. These precision modes produced different transcripts and word counts. CPU measurement overlapped image export; they are practical observations, not a controlled performance study. Ten seconds of synthetic 1080×1920 footage encoded in 3.286 s with libx264 versus 1.917 s with NVENC in the GPU container (1.71×).

GPU transcription mean system CPU was 16.7–28.6%, mean GPU 45.5–47.3%, peak global VRAM 5,786 MB. CPU runs averaged 53.3–62.2% system CPU. Resource readings include other host/container activity and baseline GPU memory, not exclusively the model.

The full production test used the two additional explicitly authorized videos, including real Gemini analysis, framing, Remotion rendering, QA and private upload. Four moments were requested; source overlap prevention retained two distinct candidates. Both initially failed caption timing QA due to one-frame words. Display holds were repaired independently of speech/cut timestamps, and both were rerendered/uploaded. Initial failed-pass evidence is retained in `data/production-benchmark-initial.json`; cumulative results including repairs are retained in `data/production-benchmark.json`. A later visual crop repair also requires rerendering and is included in the final cumulative measurements.

Final cumulative results, **including both rounds of failed-render repairs and a renderer-startup retry**:

| Measurement | Actual result |
|---|---:|
| Accepted distinct clips / privately uploaded | 2 / 2 |
| Total wall time including repairs | 1,518.15 s (25.30 min) |
| Accepted clips per hour | 4.743 |
| Initial production mean CPU / GPU | 58.41% / 36.10% |
| Initial peak global VRAM | 5,935 MB |
| Final repair peak global VRAM | 5,356 MB |
| Retained output disk growth | 335,498,370 bytes (319.96 MiB) |
| Downloaded benchmark input bytes, additional | 68,160,186 bytes |
| Known configured-price AI estimate | $0.0168287 |
| Unknown benchmark cost reservations | $0 |

These costs are provider-token/configured-price estimates, not billing statements. R2 storage/requests, GHL subscriptions and electricity were not priced or claimed free. Earlier first-phase interrupted calls retain separate unknown reservations.

The final runtime check found that a 128-pixel NVENC probe was rejected by this driver despite real NVENC support. The probe now uses 320×240; fresh backend and worker processes return true, automatic selection chooses `h264_nvenc`, and a real 1080×1920 encode with those selected arguments passed. The recorded full-production benchmark predates that probe repair and therefore includes possible CPU encoding fallback; its throughput is not presented as fully optimized GPU production.

At the measured cumulative rate, 100 clips would take approximately **21.1 production hours**. This is an extrapolation from two accepted clips including engineering repairs, not a sustained daily capacity result. More representative uninterrupted production, quality sampling, authorized source inventory and storage planning are still needed. The final host/runtime disk check was approximately 40 GiB free; a 10-GiB safeguard remains active. Sources and old final renders are retained, so indefinite 100/day production requires adequate disk capacity or an explicitly approved retention/archive policy.

## Regression and dependency results

- Python regression: **147 passed**, including a repeat in the final rebuilt CUDA runtime in **23.12 seconds**.
- Dashboard lint: zero errors, 26 pre-existing warnings. Strict zero-warning acceptance is still unmet.
- Dashboard production build passed; existing bundle size and Lottie eval warnings remain.
- Analytics, emoji and phrase self-checks passed.
- Renderer tests: **three passed**, including source-resolution preservation for selected-speaker fill crops; renderer and composition TypeScript builds passed; audio-ducking self-check passed.
- Dashboard, renderer and composition npm audits: **zero findings**, including development dependencies. Remotion packages align at 4.0.547; renderer uses lockfiles with `npm ci` and overrides vulnerable transitive qs to 6.17.1.
- Pillow upgraded to 13.0.0. `pip check` passed in the CUDA runtime.
- Python audit still reports protobuf 4.25.9 (fix requires >=5.29.6; MediaPipe 0.10.14 requires <5) and setuptools 81.0.0 (fixes require 83/84.1; CUDA PyTorch 2.11 requires <82). These incompatible fixes were not forced. CUDA torch/torchvision local-version wheels were skipped by pip-audit's PyPI lookup, so a clean audit is not claimed for them.
- Built client scan checked 16 files against four configured credential values: zero matches. Environment files are excluded from image contexts and git.
- Daily New York 03:00/DST, durable daily deduplication, exclusive leases/restart recovery, upload backoff, ambiguous publish handling, same-post renewal and three-per-platform quotas are covered by passing regression tests.
- Live backend/automation restart preserved all six scheduled remote IDs and enabled publishing settings. The restarted worker had a new identity and fresh heartbeat, with no duplicate posts. Production remains configured for `03:00 America/New_York`. This is restart and schedule-logic verification, not an assertion that a full 100-clip 03:00 run has completed.
- Backend and automation both expose the real RTX 3050 and CUDA; the final CUDA image rebuilt successfully with Pillow 13/setuptools 81 and passed `pip check`. Renderer health gating waits for its startup bundle before launching automation. No Docker volumes, originals or backups were removed.
- Current browser check was blocked: Astera CLI returned `APP_REQUIRED: browserEnabled needs the Astera app running`. The [Astera browser skill](C:/Users/jared/.codex/skills/astera-browser/SKILL.md) requires stopping browser checks on helper failure; no substitute browser was used. Existing first-phase browser results remain historical, not verification of the new controls.

## Reproduction and evidence

Run in the project directory with locally configured credentials; none of these scripts prints credentials or signed URLs:

```powershell
docker compose config --quiet
docker compose -f docker-compose.yml -f docker-compose.cpu.yml config --quiet
docker compose build backend renderer
docker compose exec -T backend python scripts/verify-storage-and-drafts.py
docker compose exec -T backend python scripts/verify-media-refresh.py
docker compose exec -T backend python scripts/verify-licensed-render.py
docker compose exec -T backend python scripts/prepare-launch-plan.py
# Only after explicit authorization of that exact plan:
docker compose exec -T backend python scripts/activate-launch.py --authorized
```

Stop the automation worker before isolated benchmarks. `benchmark-production.py` creates a new run and enforces auto-publishing disabled. `repair-benchmark.py --all` rerenders that run and preserves failure/repair costs in cumulative throughput. Runtime ASR measurements, transcripts, draft verification and resource evidence remain local under ignored `data/`. No volumes, originals or backups were deleted.

## Commits and review

The implementation remains on the existing feature branch and [draft PR #1](https://github.com/0Jsnipes/ClipFactoryAI/pull/1); `main` was not merged or overwritten.

- `3d75e18`: private R2 delivery, expiration and GHL media renewal.
- `1fdb1c3`: CUDA/NVENC configuration and runtime benchmark tools.
- `57dc34a`: editing presets, licensed assets, synchronized captions/cuts and speaker activity.
- `c74781f`: discovery metadata, ranking and URL deduplication.
- `b847081`: durable recovery, publishing quota/renewal tests and launch preparation.
- `4462d7f`: aligned Remotion and compatible npm advisory fixes.
- `9253c38`: tracked native crops, renderer health gating and authorized launch activation.
- `27bc76d`: private storage and CPU fallback configuration guidance.
- `9f0b226`: runtime-compatible NVENC probe dimensions.
- `8046ef2`: source resolution protection for speaker crops, with regression coverage.

Remaining limitations: no observed public `published` result yet; sustained 100/day capacity and multi-day URL refresh are not proven; small benchmark and shared-host resource measurements; heuristic speaker detection; no supplied licensed production asset library; two incompatible Python dependency upgrades; current new-controls browser check unavailable; existing lint/build warnings and finite retained-media disk capacity. These are reported rather than hidden behind the passed launch gate.
