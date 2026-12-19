#!/usr/bin/env bash
set -euo pipefail

echo "⚡ Setting up DeepTech & Climate VC Evaluator (lightweight Mac environment)..."

PYTHON_BIN="python3"
if command -v python3.12 >/dev/null 2>&1; then
  PYTHON_BIN="python3.12"
elif command -v python3.11 >/dev/null 2>&1; then
  PYTHON_BIN="python3.11"
fi

echo "Using Python: $($PYTHON_BIN --version)"
$PYTHON_BIN -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example — paste your GEMINI_API_KEY inside .env"
fi

echo ""
echo "✅ Setup complete! Start the lightweight Web UI with:"
echo "   source .venv/bin/activate && streamlit run app.py"
