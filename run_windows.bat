@echo off
REM One-click setup + launch (Windows). Double-click or run from the VS Code terminal.
cd /d %~dp0
if not exist .venv (
    echo Creating virtual environment and installing packages (first run only)...
    python -m venv .venv
    call .venv\Scripts\activate
    python -m pip install --upgrade pip
    pip install -r requirements.txt
    set FIRST_RUN=1
) else (
    call .venv\Scripts\activate
)
if not exist .env copy .env.example .env >nul
python scripts\make_sample_docs.py
python scripts\seed_demo.py
if defined FIRST_RUN (
    echo Building reports and presentation with the real embedding model...
    python scripts\build_docs.py
)
echo Starting the API on http://localhost:8000 ...
start "Knowledge Hub API" cmd /k "call .venv\Scripts\activate && uvicorn api.main:app --port 8000"
timeout /t 8 /nobreak >nul
echo Starting the dashboard on http://localhost:8501 ...
streamlit run app\streamlit_app.py
