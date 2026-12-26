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

Run backend tests from `backend`: `pip install pytest httpx && pytest tests`. By default, tests use a new temporary SQLite database. To run the same API, migration, and checkpointer tests against PostgreSQL, create a **fresh disposable** database whose name includes `test`, then set `TEST_DATABASE_URL` and run the suite. For example, in Windows PowerShell:

    $env:TEST_DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/mess_test"
    py -3.13 -m pytest tests -q

The test module rejects SQLite and database names without `test` when `TEST_DATABASE_URL` is set. Never point it at a database containing real data. Apply new schema changes with `alembic upgrade head` before starting the app. For an existing database created by an earlier version, run the migration command once before deploy; the initial migration adopts existing tables and adds the password-reset table.

The 30-question Groq tool-use set is in `backend/tests/agent_eval.json`. Run `python tests/evaluate_agent.py` from `backend` with `GROQ_API_KEY` set to evaluate expected tools and answer content. It uses a dedicated `agent_eval.db`; set `AGENT_EVAL_DATABASE_URL` only to a disposable evaluation database.

## Deploy
1. Create a managed PostgreSQL database and copy its URL.
2. Render web service: root `backend`, build `pip install -r requirements.txt`,
   start `alembic upgrade head && uvicorn main:app --host 0.0.0.0 --port $PORT`. Set the variables from `.env.example`, including SMTP settings.
3. Vercel: root `frontend`, set `VITE_API_URL` to the Render URL.
4. Set `CORS_ORIGINS` on Render to the Vercel URL. Do not run seed.py on the live database; add real menus in Admin.

The login token is kept in localStorage. Set `JWT_SECRET` to at least 32 random bytes; the API refuses to start if it is missing or too short rather than silently generating a restart-unstable key.

## Current security scope

This version is a **single shared mess**, not a multi-mess application. Menus, notices, dishes, and admin actions are not scoped to a mess. Only `student` and `admin` roles are implemented; mess owners and editors are not supported. Do not use it for multiple independent messes until tenant ownership and authorization are implemented and tested. There is no file-upload endpoint in the current API.

## Admin insights and weekly menu paste

Admins can select a Monday to view per-dish feedback counts and average ratings for that week. The database calculates both values; the explanation request sends only those aggregate rows to the LLM, never student comments. Without `GROQ_API_KEY`, the app shows a short static explanation.

To add a week in bulk, paste one row per meal in this format:

    2026-12-28 | breakfast | Poha, Tea | Serve hot
    2026-12-28 | lunch | Dal, Rice

Preview reports parsed rows and validation errors without writing anything. Saving requires the explicit **Approve and save** action. The API re-parses the same text, checks it matches the preview, rejects existing meals, and writes the full import atomically.
