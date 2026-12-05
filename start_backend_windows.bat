@echo off
cd /d "%~dp0backend"
if not exist .venv\Scripts\python.exe py -3.11 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist .env copy .env.example .env
echo Edit backend\.env and set BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD before first login.
python -m uvicorn app.main:app --reload
