# Sunflower Expert System — Step-by-Step Update Roadmap

> **Audit Date:** 2026-12-27  
> **System Version:** `0.1.0` (Ruleset `2026.09.1`, Alembic `0004`)  
> **Purpose:** Actionable, prioritized checklist of recommended system upgrades based on a full inspection of the backend, frontend, database, CI/CD, and cloud deployment setup. Check off items (`- [x]`) as you complete them.

---

## Current System Strengths (Already Solid)

- **Clean layered architecture:** FastAPI async backend (`routes -> services -> repositories -> models`) with a pure, isolated rule-based diagnosis engine (`backend/app/services/engine/scoring.py`).
- **Strong security foundation:** Argon2id password hashing, HttpOnly refresh token rotation families, CSRF token validation, PostgreSQL advisory-lock rate limiting, hardened CSP/security headers, and structured audit logging.
- **Full bilingual parity:** `frontend/src/locales/en.json` and `frontend/src/locales/km.json` are 100% synchronized and enforced by an automated Vitest parity check.
- **Offline-first PWA:** Service Worker caching (`vite-plugin-pwa`), IndexedDB offline diagnosis queue, and lazy-loaded route chunks.
- **Automated CI pipeline:** Ruff lint, Alembic upgrade/downgrade round-trip, Pytest on PostgreSQL 16, ESLint, TypeScript check, Vitest, Playwright auth E2E, `pip-audit` / `npm audit`, and multi-stage Docker validation.

---

## Phase 0 — Immediate Housekeeping (Do First)

### 0.1 Sync Git Branch & Clean Up Local Diffs
- [x] Pull/rebase the 7 commits behind `origin/fix/jwt-secret-setup` and review the uncommitted `Makefile` change (`prod-config` / `caddy-config`).
  - **Why:** Prevents merge conflicts before starting new updates.
  - **Files:** `Makefile`
  - **Steps:**
    1. Run `git diff Makefile` and decide whether to commit or stash the change.
    2. Run `git pull --rebase` on your active branch.
    3. Verify tests pass locally (`make test`).

### 0.2 Clean Up Leftover Review & Build Artifacts
- [x] Archive or remove `backend/weights_to_review.csv` if agronomic weight calibration for ruleset `2026.09.1` is complete.
  - **Why:** Keeps the backend root clean and avoids confusion over whether the CSV is used at runtime.
  - **Files:** `backend/weights_to_review.csv`
  - **Steps:**
    1. Confirm no script references `weights_to_review.csv`.
    2. Move it to `docs/ai-analysis/` for historical reference or delete it.

---

## Phase 1 — Production Reliability & Cloud Deployment Hardening

### 1.1 Replace Ephemeral Local Media Storage with Cloud Object Storage
- [x] Implement `S3MediaBackend` (Cloudflare R2, AWS S3, or Supabase Storage) to replace local disk uploads in production.
  - **Why:** `render.yaml` currently sets `MEDIA_BACKEND: local` (`/var/lib/sunflower/media`) without a persistent disk, and `S3MediaBackend` in `backend/app/services/media/storage.py` raises `NotImplementedError`. Uploaded disease/symptom images are wiped on every cloud redeploy or container restart.
  - **Files:** `backend/app/services/media/storage.py`, `backend/app/services/media/service.py`, `backend/app/core/config.py`, `render.yaml`, `.env.prod.example`
  - **Steps:**
    1. Choose a storage provider (Supabase Storage fits your existing Supabase Postgres stack, or Cloudflare R2 for S3-compatible zero-egress storage).
    2. Implement `save`, `get_url`, and `delete` in `S3MediaBackend` (using `aioboto3` or Supabase Storage REST/SDK).
    3. Add required env vars (`S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, access keys, CDN URL) to `Settings` and `.env.prod.example`.
    4. Update `render.yaml` to set `MEDIA_BACKEND: s3` (or `supabase`).
    5. Add unit tests mocking the storage backend and verify upload + delete end-to-end.

### 1.2 Harden `render.yaml` for Zero-Downtime Cloud Deploys
- [x] Upgrade Render health check, migration hook, and production security env vars.
  - **Why:** `render.yaml` currently uses `healthCheckPath: /health/live` (process-only) instead of `/health/ready` (DB + Alembic check), has no automatic migration command on deploy, and sets `RATE_LIMIT_FAIL_CLOSED: "false"`.
  - **Files:** `render.yaml`
  - **Steps:**
    1. Change `healthCheckPath` from `/health/live` to `/health/ready`.
    2. Add a `preDeployCommand` (e.g., `alembic upgrade head`) so migrations run automatically before new containers receive traffic.
    3. Add `METRICS_SECRET_KEY` (`generateValue: true`) and `TRUSTED_PROXY_IPS` so `/health/metrics` and client IP rate limiting work accurately behind Render's proxy.
    4. Consider setting `RATE_LIMIT_FAIL_CLOSED: "true"` once DB stability is confirmed.

### 1.3 Automate Scheduled Maintenance & Database Backups
- [ ] Schedule automated runs for `cleanup_expired` and PostgreSQL backup verification.
  - **Why:** `scripts/cleanup_expired`, `scripts/backup_postgres.sh`, and `scripts/verify_backup.sh` exist, but without a scheduler, expired refresh tokens, rate-limit buckets, and expired pending AI actions accumulate over time.
  - **Files:** `Makefile`, `scripts/backup_postgres.sh`, `scripts/verify_backup.sh`, `render.yaml` (or `.github/workflows/`)
  - **Steps:**
    1. Configure a daily cron job (Render Cron Job, host `crontab`, or GitHub Actions schedule) to run `python -m scripts.cleanup_expired`.
    2. Verify Supabase Point-in-Time Recovery (PITR) or schedule `backup_postgres.sh` + `verify_backup.sh --latest` with off-host storage.

### 1.4 Add Production Error Monitoring & Uptime Alerts
- [ ] Integrate error tracking (e.g., Sentry) and external uptime monitoring on `/health/ready`.
  - **Why:** Right now errors are only logged via `structlog` to container stdout. Real user crashes in the field (especially on mobile browsers) will go unnoticed without centralized error tracking.
  - **Files:** `backend/app/main.py`, `backend/app/core/config.py`, `frontend/src/main.tsx`
  - **Steps:**
    1. Add optional `SENTRY_DSN` env var for backend and `VITE_SENTRY_DSN` for frontend (disabled when unset).
    2. Set up a free uptime monitor (e.g., UptimeRobot or Better Stack) pinging `https://<your-api>/health/ready` every 5 minutes.

---

## Phase 2 — CI/CD, Code Quality & Test Coverage

### 2.1 Enforce `mypy` Strict Type Checking in CI
- [x] Add `mypy` to the `backend` job in `.github/workflows/ci.yml`.
  - **Why:** `backend/pyproject.toml` already configures `mypy` with `strict = true`, but `.github/workflows/ci.yml` only runs `ruff check .`. Without CI enforcement, type errors can silently creep back in.
  - **Files:** `.github/workflows/ci.yml`, `Makefile`
  - **Steps:**
    1. Add a step `- name: Run Mypy strict type check` running `mypy app ai` in `.github/workflows/ci.yml`.
    2. Add `mypy app ai` to `Makefile`'s `lint` target.

### 2.2 Expand Playwright E2E Tests to Cover Core User Journeys
- [ ] Add Playwright specs for diagnosis, disease comparison, offline sync, and admin management.
  - **Why:** `frontend/e2e/` currently only tests authentication (`auth-lifecycle.spec.ts`). Core grower and agronomist workflows are not verified end-to-end in a real browser.
  - **Files:** `frontend/e2e/`
  - **Steps:**
    1. Add `diagnosis-wizard.spec.ts`: select plant part -> choose symptoms -> submit -> verify ranked result & evidence breakdown.
    2. Add `disease-catalog-compare.spec.ts`: search diseases, open detail page, compare 2 diseases side-by-side.
    3. Add `offline-sync.spec.ts`: switch Playwright context offline -> queue diagnosis -> go online -> verify automatic sync.
    4. Add `admin-catalog.spec.ts`: sign in as admin -> create/edit/delete a draft disease or symptom.

### 2.3 Add Automated i18n Key Parity Test
- [x] Add a Vitest test asserting `en.json` and `km.json` have identical keys.
  - **Why:** Both files currently have 683 matching keys. A 20-line automated test guarantees future UI updates never ship missing Khmer or English labels.
  - **Files:** `frontend/src/i18n/__tests__/i18n.test.tsx`
  - **Steps:**
    1. Flatten keys of `en.json` and `km.json` in `i18n.test.tsx`.
    2. Assert `expect(missingInKm).toEqual([])` and `expect(missingInEn).toEqual([])`.

### 2.4 Sync Frontend API Types with Generated OpenAPI Schema
- [ ] Use `npm run gen:api` (`openapi-typescript`) as the single source of truth for API DTOs.
  - **Why:** Prevents silent drift between FastAPI Pydantic schemas and manually maintained TypeScript interfaces in `frontend/src/types/api.ts`.
  - **Files:** `frontend/package.json`, `frontend/src/api/generated/schema.d.ts`, `frontend/src/types/api.ts`
  - **Steps:**
    1. Run `npm run gen:api` against the running backend.
    2. Gradually replace duplicate manual request/response interfaces in `frontend/src/types/api.ts` with re-exports from `schema.d.ts`.

---

## Phase 3 — Frontend UX, Resilience & Accessibility

### 3.1 Add Global Error Boundary and 404 Not Found Page
- [x] Wrap the app in a React `ErrorBoundary` and add a catch-all `*` route in `router.tsx`.
  - **Why:** `frontend/src/App.tsx` and `frontend/src/router.tsx` currently lack a branded error boundary and a 404 page. Mistyped URLs or unexpected component crashes show raw router errors.
  - **Files:** `frontend/src/App.tsx`, `frontend/src/router.tsx`, `frontend/src/components/ui/ErrorBoundary.tsx` (new), `frontend/src/features/NotFoundPage.tsx` (new)
  - **Steps:**
    1. Create a bilingual `ErrorBoundary` with a "Reload" and "Go Home" button.
    2. Add a `{ path: "*", element: <NotFoundPage /> }` child route in `router.tsx`.
    3. Add unit tests for both components.

### 3.2 Improve PWA Update UX & Offline Data Freshness Indicator
- [ ] Show a subtle "Update available" notification and display when offline disease/symptom data was last synced.
  - **Why:** `vite.config.ts` uses `registerType: "autoUpdate"`. Farmers in rural areas benefit from knowing whether their offline catalog is fresh and when a new version is ready without losing an in-progress diagnosis.
  - **Files:** `frontend/vite.config.ts`, `frontend/src/components/ui/OfflineBanner.tsx`
  - **Steps:**
    1. Display a "Last synced" timestamp in the offline banner when disconnected.
    2. Avoid jarring mid-form reloads during SW updates.

### 3.3 Verify Khmer PDF Report Rendering & Add Print Stylesheet Fallback
- [x] Ensure `document.fonts.ready` completes before `html2canvas` PDF exports and add `@media print` CSS fallback (plus Khmer-safe BOM CSV exports across grower history and admin tables).
  - **Why:** Khmer script uses complex ligatures and stacked consonants that can clip or break in canvas-to-PDF rendering on some mobile devices.
  - **Files:** `frontend/src/features/diagnosis/components/` (report modal), `frontend/src/styles/`
  - **Steps:**
    1. Export sample reports in both English and Khmer on desktop and mobile viewports.
    2. Ensure the Khmer webfont finishes loading (`document.fonts.ready`) before `html2canvas` captures the report.
    3. Add clean `@media print` rules so "Print / Save as PDF" works reliably as a native fallback.

### 3.4 Mobile Field Accessibility & Contrast Audit
- [ ] Run an accessibility audit on `/check`, `/result`, `/journal`, and `/admin`.
  - **Why:** Field officers use the app outdoors on mobile phones; strong contrast, ≥44px tap targets, keyboard support, and ARIA live announcements for dynamic symptom scores significantly improve usability.
  - **Files:** `frontend/src/features/diagnosis/`, `frontend/src/components/ui/`
  - **Steps:**
    1. Run Lighthouse / axe-core on key pages in both light and dark themes.
    2. Fix any contrast, focus-ring, or ARIA label warnings.

---

## Phase 4 — High-Value Product Features

### 4.1 Cloud-Synced Field Journal (PostgreSQL + Offline Sync)
- [ ] Back up Field Journal (`/journal`) observations to PostgreSQL for signed-in growers while keeping offline-first support.
  - **Why:** Currently `frontend/src/features/journal/store.ts` saves journal entries **only in browser `localStorage`**. If a grower switches devices or clears browser data, all field notes and follow-up schedules are permanently lost.
  - **Files:**
    - Backend: new `backend/app/models/journal.py`, Alembic migration `0005`, `backend/app/api/v1/routes/journal.py`, `backend/app/services/journal.py`, `backend/app/repositories/journal.py`
    - Frontend: `frontend/src/features/journal/store.ts`, `frontend/src/features/journal/useJournal.ts`
  - **Steps:**
    1. Create `field_observations` table (`id`, `user_id`, `field_name`, `notes`, `observed_on`, `follow_up_on`, `severity`, `status`, `diagnosis_session_id` nullable FK, timestamps).
    2. Expose `GET/POST/PATCH/DELETE /api/v1/journal` with owner-only authorization.
    3. Keep `localStorage` for guest users; for authenticated users, sync local entries to the API and queue edits when offline.
    4. Allow creating a Field Journal entry in 1 click directly from a Diagnosis Result (`/check/:sessionId`).

### 4.2 Forgot Password & Email Verification Flow
- [ ] Implement self-service password reset and optional email verification.
  - **Why:** `backend/app/api/v1/routes/auth.py` and `users.py` currently have no password recovery flow. If a grower or agronomist forgets their password, an administrator must manually reset it.
  - **Files:** `backend/app/api/v1/routes/auth.py`, `backend/app/services/auth.py`, `backend/app/models/auth.py`, `frontend/src/features/auth/pages/`
  - **Steps:**
    1. Add a `password_reset_tokens` table (storing SHA-256 token hash, `user_id`, `expires_at`, `used_at`).
    2. Integrate a transactional email sender (Resend, Postmark, or SMTP via env vars).
    3. Add rate-limited `POST /api/v1/auth/forgot-password` and `POST /api/v1/auth/reset-password` endpoints (always returning a generic success message to prevent email enumeration).
    4. Revoke all active refresh token families upon password reset.
    5. Build `/forgot-password` and `/reset-password` pages in the frontend.

### 4.3 Active Session Management ("Log Out All Devices")
- [x] Let users view active sessions and revoke all sessions from `/profile`.
  - **Why:** Refresh token families are already tracked in PostgreSQL; exposing session revocation gives users self-service account security if a field tablet or phone is lost.
  - **Files:** `backend/app/api/v1/routes/auth.py`, `backend/app/services/auth.py`, `frontend/src/features/auth/pages/ProfilePage.tsx`
  - **Steps:**
    1. Add `GET /api/v1/auth/sessions` and `POST /api/v1/auth/logout-all`.
    2. Add a "Security & Active Sessions" card to `ProfilePage.tsx`.

### 4.4 Agronomist Ruleset Sandbox ("What-If" Weight Simulator)
- [x] Add an interactive test simulator inside `/admin/rulesets` to test ruleset parameter adjustments before publishing.
  - **Why:** Allows agronomists to safely test how changing a symptom's weight, `is_required`, or `is_pathognomonic` flag affects diagnosis rankings without touching the live ruleset.
  - **Files:** `backend/app/api/v1/routes/admin.py`, `backend/app/services/engine/scoring.py`, `frontend/src/features/admin/pages/RulesetsPage.tsx`
  - **Steps:**
    1. Add a dry-run endpoint `POST /api/v1/admin/rulesets/{id}/simulate` that runs `score_disease` / `rank` in memory without persisting a diagnosis session.
    2. Build a side-by-side "Current vs. Draft Ruleset" comparison panel in `RulesetsPage.tsx`.

---

## Phase 5 — Future / Advanced Upgrades (Optional)

### 5.1 Photo-Assisted Symptom Detection (AI Vision + Rule Engine Hybrid)
- [ ] Allow growers to upload a leaf/stem/head photo during `/check` to auto-suggest matching symptoms.
  - **Why:** Farmers sometimes struggle to describe subtle lesions in text. Using a vision model (e.g., Gemini API or a dedicated sunflower leaf classifier) to **pre-select symptoms**—while keeping the deterministic rule engine as the transparent final scorer—combines AI convenience with agronomic explainability.
  - **Steps:**
    1. Complete Phase 1.1 (cloud media storage) first.
    2. Add an optional `POST /api/v1/diagnosis/analyze-photo` endpoint returning suggested symptom codes + confidence.
    3. Pre-check suggested symptoms in `CheckerPage` so the grower can confirm or adjust them before running the rule engine.

### 5.2 Regional Outbreak Map & Seasonal Risk Alerts
- [ ] Add optional province/district tagging to diagnoses and visualize regional outbreak clusters in `/admin`.
  - **Why:** Gives agricultural researchers and extension officers early warning of regional sunflower disease outbreaks (e.g., Downy Mildew during cool, wet seasons).
  - **Steps:**
    1. Add nullable `region_code` (province/district — no exact GPS required for privacy) to `diagnosis_sessions` and `field_observations`.
    2. Add an aggregated regional breakdown endpoint under `/api/v1/analytics` and a regional chart/map card in `/admin`.

---

## Recommended Execution Order (Quick Summary)

| Priority | Item | Effort | Impact |
|---|---|---|---|
| **1** | Phase 0: Git sync & cleanup (`Makefile`, `weights_to_review.csv`) | Low | High (clean baseline) |
| **2** | 1.1 Cloud Media Storage (Supabase Storage / R2 / S3) | Medium | Critical for cloud prod |
| **3** | 1.2 Harden `render.yaml` (`/health/ready`, auto-migrate, proxy/metrics) | Low | High |
| **4** | 2.1 Add `mypy` to CI + 2.3 Add i18n parity test | Low | High |
| **5** | 3.1 Global ErrorBoundary + 404 Page | Low | Medium-High |
| **6** | 4.1 Cloud-Synced Field Journal (PostgreSQL + offline sync) | Medium-High | High user value |
| **7** | 4.2 Forgot Password & Email Reset + 4.3 Log Out All Devices | Medium | High user value |
| **8** | 2.2 Expand Playwright E2E suite | Medium | High reliability |
| **9** | 1.3 Automated backups/cleanup + 1.4 Sentry/Uptime monitoring | Low-Medium | High ops confidence |
| **10** | 4.4 Ruleset Simulator & Phase 5 (Vision AI / Regional Map) | High | Strategic growth |
