#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/writer-mvp"
VENV_DIR="$APP_DIR/.venv"
PYTHON_BIN="python3.11"

if [[ ! -d "$APP_DIR/.git" ]]; then
  echo "Repository not found at $APP_DIR"
  exit 1
fi

if [[ ! -f "$APP_DIR/.env" ]]; then
  echo "Missing $APP_DIR/.env"
  exit 1
fi

cd "$APP_DIR"

git fetch origin main
git reset --hard origin/main

if [[ ! -d "$VENV_DIR" ]]; then
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

pip install --upgrade pip
pip install -r requirements.txt

ensure_spacy_model() {
  local model="$1"

  if ! python - "$model" <<'PY'
import importlib.util
import sys

model_name = sys.argv[1]
if importlib.util.find_spec(model_name) is None:
    raise SystemExit(1)
PY
  then
    python -m spacy download "$model"
  fi
}

ensure_spacy_model "de_core_news_sm"
ensure_spacy_model "en_core_web_sm"

set -a
# shellcheck disable=SC1091
source "$APP_DIR/.env"
set +a

alembic upgrade head

sudo systemctl restart writer-mvp
sudo systemctl status writer-mvp --no-pager --lines=5

echo "Deployment completed"
