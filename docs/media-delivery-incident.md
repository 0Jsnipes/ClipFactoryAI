# Media delivery failure and verified recovery

November 28, 2026. Branch: `feature/ghl-autopilot`.

## Actual published results

The original finished golf MP4 was reused without regeneration, remuxing or reencoding. GHL now confirms both platform posts as **published**:

| Platform | GHL publication timestamp (Eastern) | Public result |
|---|---|---|
| YouTube Shorts | November 28, 10:35:48 AM | [Published Short](https://www.youtube.com/shorts/InEylSiqYsE) |
| TikTok | November 28, 10:37:37 AM | [Published clip](https://www.tiktok.com/@clipfactoryai6/video/7713246652223589646) |

GHL published child IDs: YouTube `6b0af4c82bb3696e85c9340f`, TikTok `6b0af4c8189fcd9e6a6697d5`. Publication timestamps, preview links and status were retrieved from GHL, rather than inferred from successful scheduling.

Automatic publishing was paused throughout investigation and controlled testing. After both public tests, the stronger published-media verification gate passed through the running API and the previously authorized autopilot was restored. Final state: **two published, four scheduled, six active remote posts, six logical outbox rows**, three posts per selected account daily, Instagram disabled, fresh worker heartbeat.

## Failure evidence and diagnosis

The actual failed YouTube child was `6b0aed441eaabb4277cb6c90`, with the reported media-fetch error. TikTok child `6b0aed3c70b7e36c0239fb27` failed with an explicit unverified-media-domain error. Both referenced the same private R2 GET-presigned media.

| Investigation | Observed result |
|---|---|
| Expiration | Signing time November 28 at 07:16:15 UTC, TTL 604,800 seconds. The 15:00 UTC publication attempt was well within seven days. Expiration was ruled out. |
| Original R2 GET | HTTP 200, `video/mp4`, Content-Length 33,130,613 bytes. File remained accessible. |
| Original R2 byte range | HTTP 206, 1,024 bytes, `Content-Range: bytes 0-1023/33130613`. |
| Original R2 HEAD | HTTP 403. GET-only verification had missed this incompatibility. |
| Redirects | Original R2 access was direct. All replacement GHL URL checks required zero redirects. |
| Encoding/container | Existing H.264 High, 8-bit 4:2:0, AAC-LC stereo 48 kHz, MP4, `moov` before `mdat`. The original has full-range `yuvj420p`; both platforms successfully published this exact same file after the delivery change. Encoding was therefore not the cause of these failures. |
| TikTok domain | R2 domain explicitly rejected. GHL-hosted media subsequently published successfully. |

The reproducible YouTube transport incompatibility is HEAD 403 despite GET 200; this is consistent with using a GET-bound signature where a consumer probes with HEAD. GHL does not expose its internal fetch-method trace, so the exact internal YouTube/GHL HTTP request is not claimed as directly observed. TikTok's domain rejection is explicit evidence. Switching to GHL-owned hosting resolved both with unchanged video bytes.

A second defect concealed the failures: GHL soft-deleted each scheduled composer parent and created a platform-specific child. The old GET-parent-only status checker kept reporting `scheduled`. Reconciliation now follows the matching account/platform child, persists its ID and parent lineage, and reports its actual failure, processing or published status. Multiple or missing children are held for reconciliation; they do not trigger new posts.

## Permanent pipeline changes

- Direct GHL Media Storage upload is the publishing path. There is no fallback to a private R2 URL in Social Planner requests. Accepted GHL file IDs/URLs are persisted before accessibility checks, so a transient check failure reuses the accepted upload.
- Every upload, queue operation and final submission validates the finished file's approved SHA-256, MP4 structure, H.264 4:2:0, AAC audio and fast-start metadata. Incompatible files fail closed rather than silently publishing or regenerating them.
- Before scheduling/submission, unauthenticated HEAD and GET must return 200, byte ranges must return 206 with the expected Content-Range, and content type/length must match the MP4. Requests use identity encoding. Redirects are bounded and validated as public HTTPS; credential-bearing URLs, insecure/local destinations, HTML error pages, missing/incorrect lengths and inaccessible files are rejected with secret-safe error codes.
- R2 remains private backup storage in separate backup fields/jobs. All three existing backup objects were retained and their authenticated object lengths were verified. A backup retry cannot replace the GHL publishing URL.
- Failed-post recovery resolves the actual failed child and performs PUT on that existing ID, preserving the logical outbox row and quota. It never calls create. Concurrent accepted retries are guarded; already published, scheduled, pending and ambiguous records cannot be blindly retried. The dashboard offers an explicit existing-post retry after the published verification gate passes.
- The publication gate now requires the same approved GHL-hosted clip to be confirmed **published** on every enabled platform, with matching remote media and fresh accessibility checks. Drafts alone cannot pass. Migration 006 clears legacy draft-only verification and automatic publishing once on upgrade.
- GHL's controlled test retry creates normal platform children internally. These are followed as lineage, not treated as additional app-created/public duplicate posts. The active list was verified to contain exactly the original six logical publications.

The four future posts were temporarily held as drafts during the investigation, updated with GHL-hosted URLs and returned to their existing 1:20 PM and 4:40 PM Eastern schedules. IDs and schedule times were read back and preserved.

## Validation and evidence

- **162 Python regression tests passed**, including a repeat after the migration parsing repair.
- Frontend production build passed; focused AutomationPanel lint passed with zero warnings. Existing build bundle/Lottie warnings remain.
- `pip check` passed. Built client credential scan: 16 files, four configured credential values, zero matches.
- Actual GHL-hosted HEAD 200, GET 200 and range 206 were verified for all three finished files: 33,130,613; 24,122,176; and 19,071,404 bytes. Correct `video/mp4` and exact lengths, no redirects.
- Runtime API published-gate verification returned HTTP 200. Backend/worker were restarted with the new code; the worker resumed with a fresh heartbeat. Remote state was verified again before autopilot restoration.
- Deployment validation initially caught a semicolon in a migration comment that the existing statement splitter treated as SQL. It was corrected, the upgrade applied safely, and the complete suite passed afterward. Automatic publishing stayed disabled through that repair.
- No clips were regenerated and no original files, R2 objects, Docker volumes or backups were deleted.

Local ignored evidence: `data/media-failure-diagnosis.json`, `data/ghl-failure-posts.json`, `data/ghl-hosted-media-checks.json`, `data/ghl-recovery-status.json`, `data/ghl-remaining-schedules-repaired.json`, `data/ghl-media-fix-final-state.json`, `data/media-fix-final-verified-tests.txt`. No signed URLs or credentials are printed in this report.

Official contracts used: [GHL Media Storage upload](https://marketplace.gohighlevel.com/docs/ghl/medias/upload-media-content/), [edit an existing post](https://marketplace.gohighlevel.com/docs/ghl/social-planner/edit-post/), and [list posts](https://marketplace.gohighlevel.com/docs/ghl/social-planner/get-posts/). Context7's official HighLevel library was consulted, with the current official portal used for v3 details.
