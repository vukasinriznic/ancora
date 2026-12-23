# Ancora — Case Study

Engineering notes for Ancora, a full-stack AI relationship-advice app (React + FastAPI + PostgreSQL + Google Gemini). This document records decisions and problems that are visible in the code and git history; commit hashes are cited so each claim can be checked. Anything not verifiable from the code or history is marked `TODO(author)`.

See the [README](README.md) for the architecture diagram, API reference, and data model.

## Overview

A signed-in user describes a situation and holds a streaming conversation with an AI advisor. The backend owns authentication, data, AI calls, and email; the frontend is a React single-page app. The advisor's persona and reply style are defined as a system prompt in `backend/app/core/ai.py`.

`TODO(author)`: what was the motivation for choosing relationship advice as the problem domain?

## Selected engineering problems

### Email delivery from a host that blocks SMTP
Production email (verification and password reset) is sent through Brevo's HTTPS API rather than SMTP, because the backend's host (Render) blocks outbound SMTP. `backend/app/core/email.py` tries Brevo first (`BREVO_API_URL`), falls back to SMTP for local development, and finally prints the link to the console when neither is configured.
- `7222029` — Send email via Brevo HTTP API (Render blocks outbound SMTP)
- `0622326` — Localize verification/reset emails (EN default, SR for Serbian users)

### Background shapes repositioning on mobile scroll
The animated canvas on the landing and auth pages had a mobile bug. A first change targeted jank; the actual reported problem was that the background shapes jumped to new positions while scrolling. On mobile, hiding/showing the browser URL bar changes the viewport height and fires a `resize` event, and the canvas was re-randomizing shape positions on every resize. The fix rebuilds shapes only when the width changes — see the `lastW` guard and the explaining comment in `frontend/src/components/DiamondCanvas.tsx`.
- `3da37cd` — Fix mobile canvas jank: static diamond canvases, disable cursor effects on mobile
- `5b3535f` — Fix diamonds repositioning on mobile scroll (only rebuild on width change)

### Keeping a free-tier stack alive
The app runs on free tiers (Vercel, Render, Supabase), which introduces two runtime issues handled in code:
- The backend sleeps after inactivity and the database auto-pauses after prolonged inactivity. A scheduled GitHub Actions job (`.github/workflows/keep-alive.yml`) pings `/health/db`, which runs a `SELECT 1`, so a single ping keeps both the backend warm and the database active.
  - `f91eaa2` — Add /health/db endpoint and point keep-alive at it (prevent Supabase auto-pause)
  - `c998273` — limit keep-alive to a daytime window
  - `10a030d` — answer HEAD on /health so uptime checks pass
- Startup is resilient to a missing database: `backend/app/main.py` wraps `create_all` in try/except, so the service still starts and serves `/health`, and reconnects (via `pool_pre_ping`) when the database returns.
  - `4cc010b` — Don't crash on startup when DB is unreachable (resilient create_all)

### Client-side routing on a static host
Deep links such as `/verify` and `/reset-password` returned 404 on the static host until a rewrite was added so every route serves `index.html` (`frontend/vercel.json`).
- `c8029b1` — Add Vercel SPA rewrite so client-side routes (verify, reset) don't 404

### Repository structure
The project originally nested the code under `ancora/ancora/...`; it was flattened so `backend/` and `frontend/` sit at the repo root, using `git mv` to preserve history.
- `a543979` — move backend/ and frontend/ to repo root (flatten nested ancora/ dir)

## Testing and CI
- `backend/tests/` is a pytest suite covering: the auth flow (register, duplicate-email conflict, login gating on verification, invalid credentials, verify-then-login), chat ownership isolation, streaming (including the error-sentinel path where a failed AI reply is **not** persisted), the account-deletion cascade, and the role-dedup helper. The suite runs on SQLite locally and on PostgreSQL in CI, selected with `TEST_DATABASE_URL`.
  - `581682a` — add pytest suite
- `.github/workflows/ci.yml` runs the tests against a Postgres service, builds the backend Docker image and checks `/health/db` through docker-compose, and builds the frontend. Frontend lint currently reports 2 errors and is run non-gating.
  - `474761c` — add CI workflow

## What I would do differently
- **Async database access.** `POST /chats/{id}/messages` is an `async` route but uses a synchronous SQLAlchemy session, so its database calls block the event loop. Moving to async SQLAlchemy (or offloading sync DB work to a thread) would remove that.
- **Rate limiting.** Auth endpoints and the AI endpoint are not rate-limited; per-IP / per-user limits would reduce brute-force and abuse exposure.
- **Alembic migrations.** Tables are created with `create_all` at startup; adding Alembic would make schema changes versioned and reviewable rather than implicit.
- **Frontend lint and tests.** Fix the two `react-hooks/set-state-in-effect` lint errors, add a frontend test suite (there is none today), and then let lint and tests gate CI.

## Open questions

- `TODO(author)`: motivation for the product domain (relationship advice)?
- `TODO(author)`: why Google Gemini specifically, rather than another LLM provider?
- `TODO(author)`: why English + Serbian — who is the intended audience?
- `TODO(author)`: was free-tier hosting chosen purely for cost, or also to learn a specific platform?
