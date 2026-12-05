#!/usr/bin/env bash
# Setup + launch for Linux/macOS
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && . .venv/bin/activate && pip install --upgrade pip && pip install -r requirements.txt; }
. .venv/bin/activate
[ -f .env ] || cp .env.example .env
python scripts/make_sample_docs.py && python scripts/seed_demo.py
uvicorn api.main:app --port 8000 &
API_PID=$!
trap "kill $API_PID" EXIT
sleep 6
streamlit run app/streamlit_app.py
