# writer-mvp

Transparent writing workbench backend (FastAPI + SQLModel + Alembic), deployed to a single server via systemd/nginx and GitHub Actions SSH.

## Stack

- Python 3.11
- FastAPI + Uvicorn (dev)
- Gunicorn + UvicornWorker (prod)
- SQLModel + Alembic + PostgreSQL
- spaCy + langdetect
- systemd + nginx

## Canonical API (`/v1`)

### Documents and versions

- `POST /v1/documents` -> create document + initial version
- `GET /v1/documents/{id}` -> document metadata
- `GET /v1/versions/{vid}` -> version metadata + text
- `POST /v1/documents/{id}/versions` -> create new version from `{text}` or `{patch}`

### Analysis and findings

- `POST /v1/versions/{vid}/analyze` -> persist analysis payload
- `GET /v1/analyses/{aid}` -> stored analysis payload
- `GET /v1/analyses/{aid}/findings?pass=WORD` -> findings by pass

### Tools

- `GET /v1/analyses/{aid}/tools/adverbs`
- `GET /v1/analyses/{aid}/tools/descriptions`
- `GET /v1/analyses/{aid}/tools/tense_pov_distance`
- `GET /v1/analyses/{aid}/tools/kwic?term=...`

### Actions

- `POST /v1/versions/{vid}/actions/remove_adverbs`

### Lore and timeline

- `GET /v1/documents/{id}/lore/entities`
- `GET /v1/documents/{id}/lore/timeline`

### Voice lock

- `POST /v1/documents/{id}/voice/profile`
- `POST /v1/versions/{vid}/voice/check`

### Legacy compatibility wrappers

The prior endpoints are still available as wrappers that call the new logic:

- `GET /v1/documents/{id}/analysis`
- `GET /v1/documents/{id}/adverbs`
- `POST /v1/documents/{id}/actions/remove_adverbs`
- `GET /v1/documents/{id}/descriptions`

## Local setup

1. Install Python 3.11 and PostgreSQL.
2. Create DB + user (example):

```bash
psql -U postgres -c "CREATE USER writer WITH PASSWORD 'writer';"
psql -U postgres -c "CREATE DATABASE writer_mvp OWNER writer;"
```

3. Create environment and install deps:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-dev.txt
```

4. Configure env:

```bash
cp .env.example .env
# set DATABASE_URL and app settings
```

5. Install spaCy models (recommended):

```bash
python -m spacy download en_core_web_sm
python -m spacy download de_core_news_sm
```

If models are unavailable, the app falls back to blank spaCy pipelines and lexical heuristics.

6. Run migrations:

```bash
alembic upgrade head
```

7. Start API:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

8. Run checks:

```bash
ruff check .
pytest -q
```

## Testing DB behavior

- CI uses PostgreSQL service (`.github/workflows/ci.yml`).
- Local tests default to sqlite fallback via `tests/conftest.py`:
  - if `DATABASE_URL` is not set, tests run on `sqlite:///./test.db`
  - if `DATABASE_URL` is set (for example Postgres), tests use it

## Deployment (no Docker)

Production remains Docker-free:

- systemd unit: `deploy/writer-mvp.service`
- nginx site: `deploy/nginx-writer-mvp.conf`
- remote deploy script: `scripts/remote_deploy.sh`
- GitHub Actions SSH deploy: `.github/workflows/deploy.yml`

## Notes

- Text is never overwritten in place; edits always create `doc_versions` rows.
- Findings are deduplicated by `(analysis_id, type, start, end)`.
- Analysis payload includes offsets/tokens/sentences so tools run without re-running spaCy.
