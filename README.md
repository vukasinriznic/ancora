# Ancora

Full-stack AI web app that gives thoughtful, dignified relationship advice: a user describes a situation and has a streaming conversation with an AI advisor. Built with a React + TypeScript frontend and a FastAPI + PostgreSQL backend, with replies streamed from Google Gemini.

**Live demo:** [ancora-ai.vercel.app](https://ancora-ai.vercel.app)
**Live API docs:** [ancora-7wgt.onrender.com/docs](https://ancora-7wgt.onrender.com/docs) (Swagger UI)
(Hosted on free tiers — the backend may take ~30–60s to wake on the first request after it has been idle.)

![React](https://img.shields.io/badge/React-20232A?style=flat&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat&logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat&logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-316192?style=flat&logo=postgresql&logoColor=white)
![Google Gemini](https://img.shields.io/badge/Google_Gemini-8E75B2?style=flat&logo=googlegemini&logoColor=white)

---

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite, TypeScript |
| Styling / UI | Tailwind CSS, Framer Motion |
| Routing / i18n | react-router-dom, i18next / react-i18next (English + Serbian) |
| Markdown | react-markdown, remark-gfm |
| Backend | FastAPI (Python), Uvicorn |
| ORM / DB | SQLAlchemy 2.0, PostgreSQL (psycopg 3) |
| Validation | Pydantic v2, pydantic-settings |
| Auth | JWT (PyJWT), bcrypt |
| AI | Google Gemini (`gemini-2.5-flash`) via `google-genai` |
| Email | Brevo transactional HTTP API (SMTP fallback for local dev) |

---

## Architecture

```mermaid
flowchart LR
    B["Browser"]
    FE["React + Vite SPA<br/>(Vercel)"]
    BE["FastAPI backend<br/>(Render)"]
    DB[("PostgreSQL<br/>(Supabase)")]
    AI["Google Gemini API"]
    MAIL["Brevo email API"]

    B -->|loads SPA| FE
    B -->|"REST JSON + text stream, Bearer JWT"| BE
    BE -->|SQLAlchemy| DB
    BE -->|streaming| AI
    BE -->|transactional email| MAIL
```

The frontend is a static SPA served by Vercel. It talks to the FastAPI backend over HTTPS using JSON for regular requests and a chunked text stream for AI replies. The backend owns all data access, authentication, AI calls and email.

---

## Data model

Three tables, created by SQLAlchemy at startup (see [Known limitations](#known-limitations) — there is no migration tool).

- **User** — a registered account. Password is stored only as a bcrypt hash; `description` is a free-text self-description used as context for the AI; `ai_profile` is a separate, AI-maintained summary of traits learned from the user's conversations (exposed by the API as `aiProfile`); `is_verified` gates login until the email is confirmed.
- **Chat** — a conversation owned by one user, with an AI-generated `title` and a `person_description` (the situation the user wants advice on).
- **Message** — a single `user` or `assistant` message inside a chat.

Relationships: a User has many Chats, a Chat has many Messages. Both foreign keys use `ON DELETE CASCADE`, so deleting a user removes their chats, and deleting a chat removes its messages.

```mermaid
erDiagram
    USER ||--o{ CHAT : owns
    CHAT ||--o{ MESSAGE : contains

    USER {
        string id PK
        string first_name
        string last_name
        string email UK
        string hashed_password
        text description
        text ai_profile
        bool is_verified
        datetime created_at
    }
    CHAT {
        string id PK
        string user_id FK
        string title
        text person_description
        datetime created_at
        datetime updated_at
    }
    MESSAGE {
        string id PK
        string chat_id FK
        string role
        text content
        datetime created_at
    }
```

Primary keys are UUID strings. `role` is `"user"` or `"assistant"`.

---

## API

Base URL: the backend origin (e.g. `http://localhost:8000`). Interactive OpenAPI docs are available at `/docs` ([live](https://ancora-7wgt.onrender.com/docs)).
"Auth" means the request requires an `Authorization: Bearer <access token>` header.

### Authentication — `routers/auth.py`

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/auth/register` | No | Create an account (name, email, password, self-description). Sends a verification email in the background. |
| POST | `/auth/verify` | No | Verify the email with a token from the link; returns an access token + user (auto-login). |
| POST | `/auth/resend-verification` | No | Resend the verification email. |
| POST | `/auth/login` | No | Log in; returns an access token + user. Returns 403 if the email is not yet verified. |
| POST | `/auth/forgot-password` | No | Send a password-reset email. |
| POST | `/auth/reset-password` | No | Set a new password from a reset token. |
| GET | `/auth/me` | Yes | Return the current user (includes `aiProfile`, the AI-learned profile). |
| PATCH | `/auth/me` | Yes | Update first name, last name and/or self-description (partial update). |
| POST | `/auth/change-password` | Yes | Change password (verifies the current one first). |
| DELETE | `/auth/me/ai-profile` | Yes | Clear the AI-learned profile for the current user. |
| DELETE | `/auth/me` | Yes | Delete the account and, by cascade, all of its chats and messages. |

Registering with an email that is already in use returns 409. For `forgot-password` and `resend-verification` the response is the same whether or not the email exists, so the API does not reveal which addresses are registered.

### Chats — `routers/chats.py`

All chat endpoints require auth and operate only on chats owned by the current user.

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/chats` | Yes | Create a chat from a situation description; the title is generated by the AI. |
| GET | `/chats` | Yes | List the current user's chats, most recently updated first. |
| GET | `/chats/{id}` | Yes | Get one chat with its messages. |
| PATCH | `/chats/{id}` | Yes | Rename a chat. |
| DELETE | `/chats/{id}` | Yes | Delete a chat and, by cascade, its messages. |
| POST | `/chats/{id}/messages` | Yes | Send a message and stream back the AI reply (see below). |

### Health — `main.py`

| Method | Path | Auth | Description |
|---|---|---|---|
| GET / HEAD | `/health` | No | Liveness check (no database access). |
| GET / HEAD | `/health/db` | No | Readiness check — runs a `SELECT 1` against the database. |

---

## Authentication flow

Authentication is stateless JWT. On login/verify the backend issues a signed access token; the frontend stores it in `localStorage` and sends it as a Bearer header on protected requests. The backend's `get_current_user` dependency validates the token signature and expiry and loads the user. Tokens carry a `purpose` claim (`access`, `verify`, or `reset`) so a token minted for one flow cannot be used for another; verification tokens last 24h and reset tokens 1h.

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Frontend
    participant BE as Backend
    participant DB as PostgreSQL
    participant AI as Gemini

    U->>FE: Register (name, email, password, about you)
    FE->>BE: POST /auth/register
    BE->>DB: create user (is_verified = false)
    BE-->>U: verification email (background, Brevo)

    U->>FE: Click verification link /verify?token=...
    FE->>BE: POST /auth/verify { token }
    BE-->>FE: access token (JWT) + user  (auto-login)

    Note over U,FE: Returning users instead call POST /auth/login

    U->>FE: Open a chat, send a message
    FE->>BE: POST /chats/{id}/messages  (Bearer JWT)
    BE->>DB: save user message, load recent history
    BE->>AI: stream reply (system prompt + history)
    AI-->>BE: text chunks
    BE-->>FE: text/plain stream (relayed chunks)
    BE->>DB: save assistant reply (on success)
```

---

## AI chat streaming

Streaming the AI reply is the core backend feature.

**Endpoint:** `POST /chats/{chat_id}/messages`, auth required, request body `{ "content": "<message>" }`.

**Backend** (`routers/chats.py` + `core/ai.py`):

1. The incoming user message is saved to the database.
2. The context sent to the model is assembled: a system prompt built from the user's name and self-description plus the chat's situation description, followed by the last 20 messages of the conversation. Consecutive same-role messages are de-duplicated before the call, because Gemini requires strictly alternating `user` / `model` roles.
3. `stream_reply()` is an async generator. It calls Gemini's async streaming API (`generate_content_stream`) and yields each text chunk as it arrives.
4. The endpoint wraps that generator in a FastAPI `StreamingResponse` with media type `text/plain; charset=utf-8` — a raw chunked text stream (not Server-Sent Events, JSON, or WebSocket).
5. If the model fails before producing any text (for example a Gemini rate limit), the stream emits a single sentinel token — `[[ANCORA_ERR:rate_limit]]` or `[[ANCORA_ERR:generic]]` — instead of a reply.
6. The assistant reply is written to the database only if a non-empty reply streamed successfully, and the chat's `updated_at` is bumped.

Without a `GOOGLE_API_KEY`, the backend streams a canned mock reply word by word, so the full flow works offline.

**Frontend** (`lib/api.ts` → `chatApi.streamMessage`):

The client issues the POST and reads the response body with a `ReadableStream` reader and a `TextDecoder`, appending each decoded chunk to the UI as it arrives. It buffers the first bytes to detect the error sentinel; if present it raises a typed error that the UI maps to a localized message, otherwise it renders the streamed text live.

---

## Running locally

### Prerequisites

- Python 3.11+
- Node.js 20.19+ (or 22.12+) — required by Vite 8
- PostgreSQL
- Optional: a Google Gemini API key (free at [aistudio.google.com](https://aistudio.google.com/apikey)). Without it, the app returns mock AI replies.

### Backend

```bash
git clone https://github.com/vukasinriznic/ancora.git
cd ancora          # the cloned repo root
cd backend

python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

pip install -r requirements.txt

cp .env.example .env           # then edit .env (see below)
uvicorn app.main:app --reload --port 8000
```

Configure `.env` from `.env.example`. Key variables (full list and comments are in `backend/.env.example`):

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string (`postgresql+psycopg://...`). |
| `JWT_SECRET` | Secret used to sign JWTs. |
| `CORS_ORIGINS` | Comma-separated list of allowed frontend origins. |
| `FRONTEND_URL` | Base URL used to build email links. |
| `BREVO_API_KEY` | Brevo API key for sending email. Empty → SMTP fallback, or console output in dev. |
| `GOOGLE_API_KEY` | Gemini API key. Empty → mock AI replies. |
| `GOOGLE_MODEL` | Gemini model name (default `gemini-2.5-flash`). |

The API runs on `http://localhost:8000`, with interactive docs at `/docs`. Database tables are created automatically on first startup.

### Frontend

```bash
# in a second terminal, from the repo root (the cloned `ancora` folder):
cd frontend
npm install
npm run dev
```

The client runs on `http://localhost:5173`. By default it calls `http://localhost:8000`; set `VITE_API_URL` to point at a different backend.

---

## Running with Docker

A `docker-compose.yml` at the repo root runs the backend together with a PostgreSQL 16 database:

```bash
docker compose up --build
```

- `backend` is built from `backend/Dockerfile` (`python:3.12-slim`, runs as a non-root user) and listens on `http://localhost:8000`. Its Docker `HEALTHCHECK` calls `/health/db`.
- `db` is `postgres:16` with a named volume for persistence; the backend waits for it to be healthy before starting.
- Email and Gemini keys are left unset in compose, so verification links print to the backend logs and AI replies use the built-in mock. Set `BREVO_API_KEY` / `GOOGLE_API_KEY` in the `backend` service to enable them.

> Note: this Docker setup has not been run on the development machine (Docker is not installed there), so it has not been verified locally.

---

## Deployment

The live deployment runs entirely on free tiers:

- **Frontend — Vercel.** Built from `frontend`. `vercel.json` adds a rewrite so client-side routes (e.g. `/verify`, `/reset-password`) are served `index.html` instead of 404ing. `VITE_API_URL` points at the backend.
- **Backend — Render.** Runs the FastAPI app with Uvicorn from `backend`. Environment variables mirror `.env.example`.
- **Database — PostgreSQL on Supabase.**

### Keep-alive workflow

`.github/workflows/keep-alive.yml` is a scheduled GitHub Actions job that `curl`s the backend's `/health/db` endpoint on a cron schedule (every 5 minutes within a daytime UTC window). Its purpose:

- Render's free tier spins the backend down after inactivity, which adds a ~30–60s cold start to the next request. Pinging it keeps it warm during the window.
- Because the ping hits `/health/db` (which runs a `SELECT 1`) rather than the plain `/health`, it also generates database activity, which keeps the free-tier database from auto-pausing after prolonged inactivity.

The job is restricted to a time window rather than running 24/7 to stay within free-tier compute limits. (GitHub disables scheduled workflows after 60 days of repository inactivity; they can be re-enabled from the Actions tab.)

---

## Key technical decisions and trade-offs

- **Plain-text streaming over SSE/WebSocket.** The AI reply is relayed as a raw chunked `text/plain` response and consumed with a `fetch` stream reader. This is simple to implement on both ends; the trade-off is that there is no structured event channel, so errors are signaled with an in-band `[[ANCORA_ERR:...]]` sentinel.
- **Stateless JWT with purpose-scoped tokens.** No server-side session store, which keeps the backend simple and horizontally scalable. The trade-off is that tokens cannot be revoked before they expire, which is why verification (24h) and reset (1h) tokens are short-lived.
- **Pydantic schemas separate from ORM models.** Request/response shapes are validated independently of the database models, and response schemas omit sensitive fields (for example `UserOut` never exposes `hashed_password`).
- **Email via Brevo HTTP API, SMTP as a fallback.** Render blocks outbound SMTP, so production email goes through Brevo's HTTPS API; raw SMTP is kept for local development.
- **Bounded AI context.** Only the last 20 messages are sent to the model to keep calls fast and cheap; the full history is still stored in the database.
- **Resilient startup.** `create_all` is wrapped in a try/except so the service still starts (and serves `/health`) when the database is temporarily unavailable, and reconnects via `pool_pre_ping` when it returns.
- **UUID primary keys** rather than auto-increment integers, so identifiers are non-sequential and non-guessable.

---

## Known limitations

- **No automated tests.** There is no test suite yet.
- **No database migrations.** Tables are created with `create_all` at startup; there is no Alembic (or equivalent) migration tooling, so schema changes are not versioned.
- **No pinned dependency versions.** `requirements.txt` lists packages without version constraints, so a fresh install may pull newer, potentially breaking releases.
- **No rate limiting.** Auth endpoints and the AI endpoint are not rate-limited, so brute-force and abuse are not throttled at the application layer. Input is validated (Pydantic field constraints, e.g. password length, email format), but request frequency is not.
- **Blocking database calls in the streaming route.** `POST /chats/{id}/messages` is an `async` route but uses a synchronous SQLAlchemy session, so its database calls run on (and block) the event loop rather than a thread pool.
- **No containerization.** There is no Dockerfile or docker-compose setup.
- **Minimal CI.** The only GitHub Actions workflow is the keep-alive job; there is no test/build/lint pipeline.
- **Email deliverability.** Mail is sent from a single verified sender address without a custom domain (no custom DKIM/DMARC), so messages can land in spam.
- **Free-tier runtime constraints.** The backend cold-starts after idle periods, and the AI is subject to Gemini free-tier rate limits (shared across all users via a single API key).
- **No UI for the learned profile.** The `aiProfile` field is exposed by the API and can be cleared via `DELETE /auth/me/ai-profile`, but there is no screen to view or clear it yet.
- **Extra AI calls for profiling.** About every 6 messages the backend makes an additional Gemini call to refresh the user's `ai_profile`, drawing on the same free-tier quota as the chat replies. It is best-effort and skipped when the quota is exhausted.

---

## Author

Vukašin Riznić — [github.com/vukasinriznic](https://github.com/vukasinriznic)
