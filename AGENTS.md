# Repository Guidelines

## Reminder: go live (not done yet)

The project owner asked every AI tool (Claude, Codex, Antigravity or any other) to give this reminder.

1. At the start of each new session, read `docs/tracking/go-live-checklist.md`.
2. If a box there is still empty, begin your first reply with a short reminder: say which step is next, and link the file. Then do what the user asked. Remind once per session.
3. When the user says that a step is done, tick its box. Do not guess, and never ask for or write down a secret value.
4. Do not merge pull request 7 into `master` before steps 1 and 2 are done, because that updates the live website.
5. When all boxes are ticked, set the status in the checklist to DONE and delete this section from `AGENTS.md` and `CLAUDE.md`.

## Project Structure & Module Organization

This repository is a full-stack web accessibility assistant.

- `backend/`: FastAPI app, SQLAlchemy models, Alembic migrations, repositories, services, and backend tests.
- `frontend/`: Next.js app under `frontend/src/`, shared components, Auth.js configuration, and Vitest tests.
- `docs/`: architecture notes, implementation logs, guides, and feature tracking.
- `database/`: database-related project assets.
- `.github/`: CI workflows.
- `docker-compose.yml` and `docker-compose.dev.yml`: production-style and development Docker stacks.

Keep feature docs in sync when behavior changes, especially `README.md`, `docs/architecture/system-architecture.md`, `docs/tracking/feature-checklist.md`, and `docs/tracking/implementation-log.md`.

## Build, Test, and Development Commands

Backend:

```powershell
cd backend
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m compileall app
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Frontend:

```powershell
cd frontend
npm install
npm run dev
npm run build
npm test
npx.cmd tsc --noEmit --incremental false
```

Docker:

```powershell
docker compose up --build
docker compose -f docker-compose.dev.yml up --build
```

## Coding Style & Naming Conventions

Use Python type hints and small repository/service helpers for backend logic. Keep FastAPI route handlers thin when possible. Use TypeScript, React function components, and existing shadcn/Tailwind utility patterns on the frontend. Prefer descriptive names such as `create_password_reset_token` or `PasswordStrengthMeter`. Avoid committing generated cache files such as `.next/`, `__pycache__/`, and `frontend/tsconfig.tsbuildinfo`.

## Testing Guidelines

Backend tests use `pytest`; name files `test_*.py` and keep API smoke tests separate from unit tests. Frontend tests use Vitest and Testing Library. Add or update tests for every behavior change, especially auth, persistence, queue state, and report mapping.

## Commit & Pull Request Guidelines

Recent history uses both imperative summaries and conventional prefixes, for example `feat: persist issue screenshots...` and `Refactor code structure...`. Prefer concise imperative commits, using `feat:`, `fix:`, or `docs:` when helpful. PRs should include a short summary, test results, migration notes, env var changes, and screenshots for visible UI changes.

## Security & Configuration Tips

Do not commit `.env` or `frontend/.env.local`. Compose requires `AUTH_SECRET` and `AUTH_JWT_SECRET` from the shell or root `.env`. Use `EMAIL_DELIVERY=log` on your own computer: account emails are printed and nothing is sent. Never use `log` on a public server (see `docs/guides/account-emails.md`). Run Alembic migrations after schema changes.

Whenever you explain code or write documentation, assume I am learning. Explain what happens, why it happens, and how it connects to the rest of the application. Always use simple English, real examples, and step-by-step explanations. Never use complicated technical terms without explaining them.
