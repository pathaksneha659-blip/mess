# Hostel Mess Menu Agent

React (Vite, Tailwind) -> FastAPI -> services.py -> SQLAlchemy (SQLite locally, PostgreSQL in production)
Chat: authenticated question -> per-user LangGraph checkpoint -> model <-> menu tools -> streamed answer

## Run locally (Python 3.11+, Node 22+)
    cd backend
    python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    alembic upgrade head
    cp .env.example .env                                 # edit it; add your Groq key
    set -a; source .env; set +a                          # Windows: skip, use --env-file below
    python seed.py                                        # optional demo data; omit for a real menu
    uvicorn main:app --reload --env-file .env            # API docs: http://localhost:8000/docs

    cd frontend && npm install && npm run dev            # http://localhost:5173

Without GROQ_API_KEY the chat does simple keyword lookup only. Configure `SMTP_HOST` (and SMTP credentials if required) to enable password reset email. Reset links expire after 30 minutes. Signup is limited to 10 requests/hour, login to 5/minute, chat to 20/minute, and reset requests to 3/hour per client IP; these limits are in-process and should use shared storage before running multiple API instances. Reset email delivery failures are logged, while the public response remains the same for known and unknown addresses.

Chat history is stored server-side by the LangGraph checkpointer, separately for each authenticated user; SQLite uses a local `mess.db.checkpoints` file and PostgreSQL uses its own checkpointer tables. The browser loads history from `/chat/history` and does not send history or user IDs to the chat API. Chat replies stream over `/chat/stream`, including tool names. A rating requested in chat is only staged; it is written to feedback after the student confirms.

Students can save food types, allergies, and dislikes in the Preferences tab. Admins maintain exact dish names and dietary tags in Admin. Allergen names are explicit admin-entered data; use the same names for student preferences and dish records. An admin must mark the full allergen list verified before allergy-aware recommendations can include a dish. Dishes without verified allergen information are excluded whenever the student has saved allergies. Recommendations only use dishes present in the current or next six days of the database menu; they are not a medical or cross-contact safety guarantee.

Students can submit one editable rating per menu meal with overall, taste, quality, quantity, and hygiene scores, feedback tags, and an optional comment. They can also submit food requests, vote for other requests, and review their own request history. Repeated request titles in the same mess are rejected so students can vote on the existing request. Admins can change request status and add a response.

The Admin Analytics page reads stored feedback and requests for overall/dimension ratings, liked and disliked dishes, complaint tags, request votes, and weekly/monthly trends. Reports can be downloaded as CSV or PDF. AI feedback reports include database-derived rating counts, sentiment buckets, complaint groups, source feedback IDs, and an insufficient-data warning for small samples. AI-generated text is an explanation of those records; the displayed metrics and evidence are the authoritative values.

Admins can generate a weekly menu recommendation from historical menus, ratings, and request votes. Saved dietary preferences are applied; when an allergy is saved, a dish is eligible only when its allergen record is verified and has no matching allergen. Generation creates an editable **draft** only. Admin approval is required before publishing, and published menus are not changed automatically.

Run backend tests from `backend`: `pip install pytest httpx && pytest tests`. By default, tests use a new temporary SQLite database. To run the same API, migration, and checkpointer tests against PostgreSQL, create a **fresh disposable** database whose name includes `test`, then set `TEST_DATABASE_URL` and run the suite. For example, in Windows PowerShell:

    $env:TEST_DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/mess_test"
    py -3.13 -m pytest tests -q

The test module rejects SQLite and database names without `test` when `TEST_DATABASE_URL` is set. Never point it at a database containing real data. Apply new schema changes with `alembic upgrade head` before starting the app. For an existing database created by an earlier version, run the migration command once before deploy; the initial migration adopts existing tables and adds the password-reset table.

The 30-question Groq tool-use set is in `backend/tests/agent_eval.json`. Run `python tests/evaluate_agent.py` from `backend` with `GROQ_API_KEY` set to evaluate expected tools and answer content. It uses a dedicated `agent_eval.db`; set `AGENT_EVAL_DATABASE_URL` only to a disposable evaluation database.

## Deploy
The repository includes a Render Blueprint (`render.yaml`) and Vercel build settings (`frontend/vercel.json`). The Render start command deliberately does **not** run migrations automatically; back up and verify the target database first.

1. Connect the private source repository to Render and Vercel. Do not include `.env`, database files, backups, or uploaded PDFs in source control.
2. Create or select a managed PostgreSQL database. Use its private/internal connection URL for `DATABASE_URL`; never paste it into source files or chat. The local database in this workspace is SQLite at revision `0004`; `alembic upgrade head` changes schema only and does not copy SQLite records into PostgreSQL. If that SQLite database is the source of production users, menus, ratings, or feedback, migrate its data to PostgreSQL separately and verify counts before switching traffic.
3. Before changing the PostgreSQL schema, take the provider's database snapshot and a `pg_dump` backup. Verify each backup by restoring it to a separate disposable database and checking its Alembic revision and application data. Only then run `alembic upgrade head` against the intended production URL, verify revision `0005`, and confirm user/menu/feedback counts are unchanged. Never run seed data against production.
4. Configure Render with root `backend`, build command `pip install -r requirements.txt`, and start command `uvicorn main:app --host 0.0.0.0 --port $PORT`. Set `DATABASE_URL`, `JWT_SECRET` (at least 32 random bytes), `GROQ_API_KEY`, `CORS_ORIGINS`, `FRONTEND_URL`, and the initial admin credentials in the Render dashboard. Configure SMTP variables if password-reset email is required. Render's health check uses `/health`.
5. Vercel uses root `frontend`, build command `npm run build`, and output directory `dist`. Set `VITE_API_URL` to the deployed backend origin. Set Render `CORS_ORIGINS` to the exact Vercel origin (no trailing slash).
6. Uploaded PDFs live on the backend filesystem. Attach persistent storage to Render and set `UPLOAD_DIR` to a directory on that disk before uploading or migrating PDFs; the default instance filesystem is not a durable backup. Keep the existing PDF files and database `stored_path` records consistent.

The login token is kept in localStorage. Set `JWT_SECRET` to at least 32 random bytes; the API refuses to start if it is missing or too short rather than silently generating a restart-unstable key.

## Current security scope

This version is a **single shared mess**, not a multi-mess application. Menus, notices, dishes, and admin actions are not scoped to a mess. Only `student` and `admin` roles are implemented; mess owners and editors are not supported. Do not use it for multiple independent messes until tenant ownership and authorization are implemented and tested. There is no file-upload endpoint in the current API.

## Admin insights and weekly menu paste

Admins can select a Monday to view per-dish feedback counts and average ratings for that week. The database calculates both values; the explanation request sends only those aggregate rows to the LLM, never student comments. Without `GROQ_API_KEY`, the app shows a short static explanation.

To add a week in bulk, paste one row per meal in this format:

    2026-12-28 | breakfast | Poha, Tea | Serve hot
    2026-12-28 | lunch | Dal, Rice

Preview reports parsed rows and validation errors without writing anything. Saving requires the explicit **Approve and save** action. The API re-parses the same text, checks it matches the preview, rejects existing meals, and writes the full import atomically.
