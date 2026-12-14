# Media & Proof Pipeline Runbook (S55)

## Quarantine & Sanitization
- Quarantine objects under `quarantine/{owner_id}/{attempt_id}/{intent_id}` are write-only (`If-None-Match: *`) and expire after 15 minutes.
- `media.orphans.sweep` deletes expired unconfirmed objects and records `media.delete_receipts`.
- Isolated validator (`ops/compose/validator.yaml`) re-encodes JPEG/PNG without EXIF/GPS and MP4 H.264 (`<=10.000s`) without metadata.

## One-Time Viewing & Hard Purge
- `POST /v1/attempts/{id}/view-grants` mints a 60s grant bound to `(jti, sid, asset_id, attempt_id, reviewer_id)`.
- `GET /v1/media/view/{opaque}` atomically claims once (`Range` rejected with `403`; second open returns `410`).
- `POST /v1/views/{grant_id}/confirm` purges the sanitized object and records `media.purge_receipts`.
- Any failed deletion (`completed_at IS NULL`) or expired 60s lease is retried by `run_media_purge_sweep` until `head_object` confirms absence.

## Real-Provider Gate (Pre-Production)
- Local checkpoints use `InMemoryStorageAdapter` (`ops/compose/storage.yaml` defines local MinIO for S3-compatible testing).
- Before production rollout, run S46/S49 conditional PUT (`If-None-Match: *`) and delete-after-confirm verification against the target S3/R2 provider.
