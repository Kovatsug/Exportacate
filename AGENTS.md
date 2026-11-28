# AGENTS.md — Exportacate

## Project Overview
Avocado export management system (Flask API + Next.js frontend). Full cycle: harvest → quality inspection → packaging → shipment → import orders → payment.

## Architecture
- **Backend**: Python 3.11+, Flask, SQLAlchemy, PostgreSQL/MySQL, managed with **Poetry**
- **Frontend**: Node.js 18+, Next.js 14 (App Router), React 18, Tailwind CSS
- **3-layer backend** (`backend/app/`):
  - `models/` — SQLAlchemy entities (11 entities)
  - `services/` — Business logic (no HTTP knowledge)
  - `routes/` — Flask Blueprints (REST endpoints)
  - `config.py` — Config classes (development/production/testing)
  - `__init__.py` — `create_app()` factory
- **Frontend** (`frontend/app/`) — Next.js pages

## Key Domain Entities (11)
Fazenda → Pomar → LoteColheita → InspecaoQualidade → Embalagem → Embarque → Pedido/ClienteImportador → DocumentoExportacao/Pagamento
Funcionario links to InspecaoQualidade (inspetor) and Embarque (responsável)

## Local Development

### Backend
```bash
cd backend
poetry install              # creates venv, installs deps
cp .env.example .env        # configure DATABASE_URL, SECRET_KEY
poetry shell                # or prefix commands with `poetry run`
flask db upgrade            # runs migrations (Alembic)
python run.py               # runs on http://localhost:5000
```
- Uses SQLite by default (`instance/exportacate.db`), no PostgreSQL needed locally
- Seed script (`app/seed.py`) implemented: `poetry run python -m app.seed`
  (idempotent, transactional, never destructive, never runs at server startup)

### Frontend
```bash
cd frontend
npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:5000" > .env.local
npm run dev                 # runs on http://localhost:3000
```

## Testing (Backend)
```bash
cd backend
poetry run pytest                   # all tests
poetry run pytest --cov=app --cov-report=term-missing  # with coverage
```
- Tests use in-memory SQLite (`TestingConfig`)
- Fixtures in `tests/conftest.py`: `app`, `client`, `db`

## Linting/Typechecking (Backend)
```bash
cd backend
poetry run ruff check .      # lint
poetry run ruff format .     # format
poetry run mypy app          # typecheck
poetry run black .           # format (alternative)
```

## Environment Variables

### Backend (`.env`)
| Variable | Required | Default | Notes |
|----------|----------|---------|-------|
| `FLASK_ENV` | No | `development` | `development`, `production`, `testing` |
| `SECRET_KEY` | **Prod** | dev placeholder | Generate: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DATABASE_URL` | No | SQLite | Prod: `postgresql://...` or `mysql+pymysql://...` |
| `FRONTEND_URL` | No | `http://localhost:3000` | Comma-separated for multiple origins |
| `SQLALCHEMY_ECHO` | No | `false` | Log SQL queries |
| `PORT` | No | `5000` | For production hosting |

### Frontend (`.env.local`)
| Variable | Required | Description |
|----------|----------|-------------|
| `NEXT_PUBLIC_API_URL` | Yes | Backend API URL (e.g., `http://localhost:5000`) |

## Conventions
- **3-layer backend**: routes → services → models (services contain all business logic)
- **REST API** with JSON, CORS enabled for `FRONTEND_URL`
- **JWT auth** planned between frontend/backend
- **Migrations**: Flask-Migrate (`flask db upgrade`, `flask db migrate -m "msg"`)
- **Code style**: Black (100 cols), Ruff (select E,W,F,I,UP,B,C4,SIM,T20), mypy (strict-ish)

## Deployment
- **Frontend**: Vercel (auto-deploy from `main`), set `NEXT_PUBLIC_API_URL` in Vercel env
- **Backend**: Render/Railway/similar (persistent Flask + DB), set `FLASK_ENV=production`, `SECRET_KEY`, `DATABASE_URL` (PostgreSQL), `FRONTEND_URL`
- **poetry.lock** must be versioned for reproducible builds

## Documentation References
- `docs/miniworld.md` — domain model & relationships
- `docs/architecture.md` — technical architecture & structure
- `README.md` — setup & run instructions