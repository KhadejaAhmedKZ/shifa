#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
original="${SANADI_HOME:-$HOME/Desktop/Coding Projects/shifa}"
python_bin="$PWD/.venv/bin/python"
if [[ ! -x "$python_bin" ]]; then python_bin="$original/.venv/bin/python"; fi
if [[ ! -x "$python_bin" ]]; then
  echo "Install requirements.txt in .venv first. See docs/HACKATHON.md."
  exit 1
fi
if [[ ! -f frontend/dist/index.html ]]; then
  VERCEL=1 npm run build --prefix frontend
fi
if [[ "${1:-}" == "--online" ]]; then
  echo "Online mode uses the API keys configured for this project and may spend credits."
  if [[ ! -f .env && -f "$original/.env" ]]; then
    export SANADI_MODEL_ENV="$original/.env"
  fi
else
  export ANTHROPIC_API_KEY="" GEMINI_API_KEY="" VITALLENS_API_KEY=""
  echo "Record-only mode. Visit preparation works without API credits."
fi
echo "Open http://127.0.0.1:8188 after startup. Press Ctrl+C to stop and clear this demo."
exec "$python_bin" demo_server.py
